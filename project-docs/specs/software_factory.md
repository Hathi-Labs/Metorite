# The software factory: every report lands once, in the plan, agents pick it up, and the reporter hears when it is live

**Status: ACTIVE (D237, 2026-11-29). Verified against the code on 2026-11-29
(`origin/main` at `76bd6ea94`).** This is the spec of epic 4305, WS-SF. SF-0
is task 4306.

SF-1 (task 4307) is BUILT, dark behind `TASK_VECTORS_ORGS` (§3.1). SF-7 (task 4314) is BUILT in the backend, dark behind
`GITHUB_APP_ENABLED`, `GITHUB_APP_ORGS` and the opt-in of each repo (§4.2).
Its screens are SF-7a. Nothing else in §3 to §8 is built.

The owner took the five decisions of §10 on 2026-11-29 (D237). The plan task
is 4291. Its comments hold the research notes ("Research notes, 2026-11-29
(software factory)") and the corrections (`1b47c079`).

**This spec adds no second store, engine, door or plan.** It is a preset over
the core blocks (`building_blocks.md` §4.2, "Software team"). Each part
extends the seam that owns it:

| Topic | Owner | What this spec adds |
|---|---|---|
| The entry of every report | `ticket_queues.md` §3.2, `routes/projects/intake.py` (`capture_intake`) | Four new sources: GitHub issues, the public report page, app errors and Dependabot alerts (§4, §7, §8) |
| Retrieval | `building_blocks.md` §6.2 "Retrieval", `kb_chunks` or the per-app vector pattern | Tasks become one more source (SF-1) |
| Alignment and triage suggestions | `project_alignment.md` (ALN, epic 1368) | One more check: the triage verdict (SF-3) |
| The GitHub connection | `github_integration.md` (WS-54) | Issues in, a status comment back, Dependabot alerts in (§4, SF-22) |
| The stage of a task | `agent_coordination.md` §3.11.7 SW-71, SW-119 (`routes/projects/work_stage.py`) | Stage entry times (SF-9) |
| Jobs of a run | SW-116 `report_job` | The kind `review`, with its round (SF-10) |
| The Agents map | `agent_coordination.md` §3.12.12 and the program-view brief (comment `315078ad` on epic 321) | The map slices AMR-12 to AMR-19 (tasks 4292, 4296 to 4303). metorite-78 decided them in reply `13a9cd98` |
| The plan and its order | `project_management_app.md` §13.9 (WS-ORD), `acb_common/planning.py`, `get_plan` | Nothing new. The forecast is ORD-7 (task 4304), a proposal under WS-ORD |
| Team suggestion and topologies | ORD-6 (task 4210), `orchestration_playbook.md` §6e (task 4138) | The capacity advisor and a paste-in per person (§6) |
| The agent kit | `orchestration_playbook.md` §6a, epic 2547 | The factory protocol (SF-11) |
| The public door | `ai_studio.md` STU-O1 (task 1506), D174.1 | One report page per project (§7) |
| Outside people | `crm_contacts` (STU-Q22, D174.7) | A reporter is a contact |
| The failure store | `tool_failure_log.md` (WS-TOF, D225) | Errors from a customer's own app use the same fingerprint store (SF-21) |
| The learning loop | `orchestration_playbook.md` §6c (WS-LL, epic 2624) | The weekly factory report (SF-23) |

**Owner ask, 2026-11-29, in chat.** The words are the owner's, so they sit in
a block that the linter does not read.

```text
"My goal is for Metorite, along with Metorite's coding package, to become like a
software factory for any coding agent that connects to it. The system also should
be able to suggest to the user that they be able to set up multi-agent
orchestration systems using multiple people in the team and multiple computers ...
we might have a customer-facing or a user-facing landing page where people can log
tickets and issues ... we can see whether those issues are related to existing bugs
or a new bug has to be created ... we need to say, 'Connect to GitHub,' and can even
pick up GitHub issues as well ... not only from a development perspective but also
for maintenance and over-time growth of a product."

"okay, great. I love it. Start building out the project plan for this and include it
in Metorite. Go ahead with your recommendations."
```

## 0. The answer in one screen

The factory is ONE loop on the one task store:

```text
Intake › Triage › Plan › Build › Review › Ship › Live › Watch › back to Intake
```

1. **One door.** Every signal enters through `capture_intake`. A signal can
   be a report, a GitHub issue, an app error, an alert or a feature request.
2. **One triage.** Each new item gets one verdict: duplicate, related or new,
   with its reason and a suggested place in the plan. A person accepts it.
   An exact key attaches with no model (§3).
3. **One plan.** The accepted item is a task in a project, an epic and a rung.
   Agents pull ready work in the order of the plan (D195, D211).
4. **One map.** The Agents map shows the whole line, from Intake to Watch.
   Each station shows only when its source exists (§5).
5. **Advice, not a runner.** Metorite suggests the team, the topology, the
   machines and the people. Each person's own harness starts the agents (§6).
6. **The loop closes.** When the release record shows a fix live, the GitHub
   issue closes (§4.3). A reporter who asked gets one "fixed" notice (§7.5).
   Errors and requests after the release go back to Intake.

The ladder (D211) has six rungs. Each one ends in a demo that the owner uses on
production:

| Rung | The demo | Demo task |
|---|---|---|
| F1 | Paste a customer's email in chat, and get "the same as #N, 3 reports now" or "new, I suggest CRM epic X". One click files it | 4312 |
| F2 | Open a GitHub issue. It lands triaged inside a minute, an agent fixes it, and the issue shows "Live" and closes | 4316 |
| F3 | Open the Agents map and answer "where does work pile up, and why?" in five seconds | 4320 |
| F4 | Ask "how should we staff the CRM backlog?" and get a team, a topology, machines and a paste-in per person | 4324 |
| F5 | A test reporter files on a public page, attaches to a known bug, and gets "fixed in today's release" | 4331 |
| F6 | An app error becomes ONE task with a count, and a Monday report names one change to try | 4336 |

## 1. The evidence

The inventory read `origin/main` on 2026-11-29. The same day, an agent read
the production flags by name, on the box, in the env files of the gateway and
the edge.

- **Intake.** `capture_intake` (`routes/projects/intake.py`) is the one entry
  for the chat, the MCP and the UI. It writes a task in triage and emits
  `pm.intake.captured`. The Triage rail has accept, decline, duplicate and
  snooze. No public page, form or widget exists. TKT-7 (`OPEN_TICKET`) is not
  built.
- **Triage.** A person marks a duplicate by hand. Task search is lexical
  (`ILIKE` with a rank). No task has an embedding. Embeddings exist for mail,
  WhatsApp, CRM notes and the knowledge base. The WS-TOF fingerprint is an
  exact key, and it is dark.
- **GitHub.** The GitHub connection reads pull requests, check runs and
  statuses, links a PR to its task, and moves an agent-worked task to Done on
  merge. It reads no issue and writes nothing to GitHub. `GITHUB_APP_ENABLED`
  is not set on production.
- **Plan.** `acb_common/planning.py` and `get_plan` are live. The Order view
  (WS-ORD) is planned. ORD-6 `suggest_team` (task 4210) has no code.
- **Pickup.** The MCP door is live for every org (`AGENT_ACCESS_ORGS=*`). It
  has `my_work`, `claim_task`, questions, `report_subagent`, `report_job`,
  roles on a claim, and host and model on a claim. `dispatch_task` is not on
  `main`.
- **The map.** The map read is on for every org (`AGENT_MAP_ORGS=*`). The new
  view (`AGENT_LENSES_ORGS`) is on for a list of orgs. The baton, the rail and
  the program strip (AMR-9, AMR-10) are built. A lane holds the work path
  (AMR-11, task 4229) and the release record (SW-72, task 4251).
- **Set-up help.** The topology catalog and `choose_topology` ship behind
  `PLAYBOOK_ORGS=*`. Nothing suggests a person, a reviewer or a machine.
- **Our own factory.** HathiLabs runs a full factory with internal scripts:
  the merge bot, the lane keeper, `hand_over.sh`, the release slots,
  auto-revert and the delivery review. A customer cannot use them. §5.4 moves
  their protocol, not the scripts, into the kit.

## 2. Scope and non-goals

**In scope:** the six rungs of §0, for any org that uses Projects with coding
agents.

**Not in scope:**
- **Metorite runs no agent.** Scheduling belongs to the harness (the project
  brief of MCP & External Agents, D237.5). WS-56 dispatch stays proposed.
- **No dark factory.** Review stays a human gate. The approvals are the
  product.
- **No pricing change.** The cost per task shows as AI credits, with no
  price.
- **No second store** for tickets, contacts, plans, failures or vectors.
- **No public board.** D-PM-14 still holds for public read-only boards. The
  report page writes only. Its one public read is the narrow read of §7.3 and
  §7.4.

## 3. Rung F1: every report lands once, in the right place

### 3.1 Tasks join the one retrieval seam (SF-1, task 4307)

Each open task of type Bug or Ticket gets one embedding of its title and
description. Metorite writes it when `capture_intake` makes the task, and again
when the text changes. A closed task keeps its row for 90 days, so a reopened
report can still match it.

The builder extends the one retrieval seam and names the choice in the PR:
- a new `source_kind` `task` in `kb_chunks`, an expand-only CHECK change
- or a per-app vector table in the shape of `crm_note_vectors`

The read filters by the member's task visibility (D12) in SQL, never after the
fetch. HIGH: migration and tenancy.

**Status: BUILT (task 4307), dark.** `TASK_VECTORS_ORGS` is empty by default.
A flip is gate `enforcement-flip`, and the job also needs `JOB_QUEUE`.

**The seam is (b), a per-app vector table.** `kb_chunks` cannot hold a task
for three reasons:
- its `space_id` is NOT NULL, and a task has no Knowledge space
- its `source_kind` CHECK takes `page`, `file` and `document` only
- `tests/unit/test_kb_visibility_one_seam.py` makes each read of it join
  `kb_pages`

So the table is `pm_task_vectors`, in the shape of `crm_note_vectors`. It
uses the one embed door, `gateway/kb_index/embed.embed`. `search_company`
does not change, and this slice adds no route and no UI. SF-2 is the first
reader.

**What was built:**

| Part | Where |
|---|---|
| The table: `task_id` key, `organization_id`, `content_md5`, `embedding` VECTOR(1536), `embedded_at`, `failures`, `closed_at`. FORCE RLS, a partial HNSW cosine index | `infra/postgres/541_pm_task_vectors.sql`, and the four files of `infra/postgres/generated/` |
| The trigger, the job, the prune and the read, in one module | `gateway/routes/projects/task_vectors.py` |
| The write sites, beside the ALN-1 trigger | `tasks.create_task_in`, `tasks.patch_task`, `tasks.move_task_in`, `intake.capture_intake` |
| The archive sites | the archive and the unarchive in `tasks.py`, and each source of `merge.merge_tasks` |
| The flag | `routes/projects/flags.task_vectors_allowed`, `acb_common/flag_registry.py` |

**The rules:**
1. A task gets a vector when it is open and its type NAME is Bug or Ticket.
   Open means a category other than done and cancelled, and no `archived_at`.
   The match ignores case, because types are the vocabulary of the org.
2. The text is the title and the description. The job skips the door when
   the md5 of the text did not change.
3. A write enqueues one `task.embed` job in its own transaction, in a
   savepoint. A failed enqueue never fails the write.
4. The job reads the current row. It calls the door with no session open.
   The payer is an active member of the org: the creator, or an assignee.
5. A task that closes keeps its row, and `closed_at` starts its 90 days. An
   archive and a merge close the row too, because they set `archived_at` and
   keep the status. The 90 days start at `archived_at`, then `completed_at`.
   An unarchive opens the row again. A task whose type changes away loses its
   row.
6. A daily prune hook deletes each row closed more than 90 days ago. With the
   flag on, it also enqueues each task that a write site did not see. Examples
   are a file import, a template, an automation, a bulk edit
   (`bulk.py`, `apply_task_patch`) and a workflow step (`workflows/service.py`).
   The reconcile repairs each of these within one day.
7. A task with no text or no payer gets a parked row: no vector and the
   maximum failures. It waits for an edit, so the reconcile goes on to the
   next tasks. A failed identity read parks nothing.
8. The read joins `pm_tasks` and puts `core.task_visibility_clause` in its
   WHERE. A task in the personal tree of another member never matches. Its
   assignee still matches it.
9. The read also leaves out a task in triage (`core.triage_exclusion_clause`).
   A caller sets `include_triage=True` to read those tasks.

**Gap, recorded and not fixed:** `capture_intake` writes no `type_id`, and no
"Ticket" type is seeded (TKT-4, task 3521). So a capture alone does not make
a task with a vector today. A member must set the type.

**Done when:** an R8 test on a real database shows these five facts:
- two orgs never see the rows of each other
- a private task never matches for another member
- an edit writes a new md5 and a new vector
- a row closed more than 90 days ago is removed, and a younger row stays
- with the flag off, no row is written and the door gets no call

**Verify:**

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_task_vectors.py tests/unit/test_task_vectors_r8.py -rs

### 3.2 `find_similar_tasks` (SF-2, task 4308)

One read in three layers:
1. **An exact key.** The same `source` and `source_ref` (TKT-3, task 3520), or
   the same failure fingerprint. A hit is an exact duplicate.
2. **Similarity.** The nearest open Bug and Ticket tasks by the SF-1 vector,
   with a score.
3. **Lexical.** The plain-text search, when no vector exists yet.

It returns only tasks that the member can open. The same read serves the API,
the chat and the MCP (chat parity).

The email capture already has a private `_find_similar_tasks`
(`routes/tasks/capture_email.py`). It finds the same thread and a fuzzy title
match. SF-2 moves that logic into the one read and makes the email capture
call it. No second similarity check stays behind.

### 3.3 The triage verdict (SF-3, task 4309)

The verdict is a new check of the ALN engine, not a second engine. A model at
the Router tier that the platform picks reads the item and the top candidates.
It returns one of:
- `duplicate_of` a task, with the reason
- `related_to` a task, with the reason
- `new`, with a suggested project, epic and rung from `get_plan`

The verdict suggests rung 0 for a leak, data loss or a broken live feature
(D211). An exact-key hit skips the model. The verdict changes nothing by
itself (D-PC-13, D237.3).

### 3.4 Accept on the Triage rail (SF-4, task 4310)

- **Accept a duplicate:** this writes the `duplicates` link, adds the reporter
  to the known bug, raises its report count, and closes the intake item.
- **Accept a new bug:** this files the task where the verdict suggests.
- **Dismiss:** the item stays as it is.
- An undone attach is remembered, so the same pair is never suggested again.

### 3.5 In chat and over the MCP (SF-5, task 4311)

A member pastes a report or forwards an email and asks "is this a known bug?"
The assistant captures it, runs the verdict and draws one card with Accept and
Dismiss. These call the same act as the rail. An agent gets the same verdict
over the MCP.

## 4. Rung F2: GitHub issues on the board

### 4.1 The owner's step (SF-6, task 4313)

The owner registers Metorite's GitHub connection on production (GH-0) and turns
it on for HathiLabs (GH-8). Before that, an agent adds three things to the
manifest:
- the Issues permission, read and write
- Dependabot alerts, read
- the `issues` event

This step is OWNER-GATE: it binds Metorite to a third party and makes a
credential.

### 4.2 Issues in (SF-7, task 4314)

**Status: BUILT (task 4314), backend only, dark.** The record is below the
verify command. The repo list screen, the project picker, the Issues filter and
the link write are SF-7a (§4.2.1). No verdict code exists (SF-3, SF-3b).

**Gate:** AGENT-SAFE to build. The App registration (SF-6) and each flip of
`GITHUB_APP_ENABLED` or `GITHUB_APP_ORGS` are OWNER-GATE. No new flag exists.
After GH-8, the opt-in of one repo is the only switch for its issues.

The existing webhook receiver takes the `issues` events of a repo that an
admin opted in. The org comes from the installation, never from the payload.
metorite-78 took the design decisions below on 2026-11-29 (task 4314).

**The data** (one expand-only migration, FORCE RLS on both tables):

- `pm_github_repos`: one row for each repo of an org. It holds the ids of the
  installation and of the repo, and the full name. It holds the opt-in, with
  its time and admin. It holds the intake project, the linked project (§4.2.1)
  and the reconcile cursor. A repo id is unique in an org. The key of a repo is
  its id, so a rename keeps the row.
- `pm_github_repos.writeback_enabled` is the second opt-in of SF-8 (task
  4315). SF-7 adds the column, and it does not read or write it.
- `pm_github_issues`: one row for each issue, unique on org, repo id and issue
  number. It holds the task id, the last GitHub `updated_at`, the last state
  and the hashes of the last text. A deleted task keeps the row, so Metorite
  never creates it again.
- The database refuses a project id or a task id of another org.

**The opt-in.** An admin with `integrations:manage` turns on a repo that the
installation lists. The admin picks the intake project. The admin must be able
to open it, and it must hold tasks. It cannot be personal, archived or sealed.

The list offers the linked project first, then each project with a Ticket type
(`ticket_queues.md` §3.1). Metorite adds no second queue concept. Each person
who can open the intake project can read the issue text.

**One door.** The webhook and `POST /projects/intake` call one capture core in
`intake.py`. The webhook acts as `system:github`. The wrapper holds
`source=github` and `source_ref=<repo>#<number>`. A request cannot send
`source=github`. `pm_tasks.source` stays unset.

**The events:**

| Event | Effect |
|---|---|
| opened | One task in triage in the intake project. The `pm_github_issues` row dedupes a replay and a concurrent reconcile |
| edited | The task text updates while the task is in triage and no person edited it. Otherwise one note says that the issue changed, with its link and no issue text |
| reopened | A done task moves to the default open status. Any other task gets a note |
| closed | One note. The status does not change, because Metorite is the plan of record |
| labeled, unlabeled | The type follows the labels while the task is in triage and no person set the type |

- **Type.** A new issue takes the Bug type of the project when one exists. An
  issue with an `enhancement` or `feature` label takes no type (SF-24). So SF-1
  gives a Bug issue a vector.
- **Payer.** The vector job of a GitHub task can bill the admin who opted in
  the repo, after the creator and the assignees.
- **Limits.** The title holds 500 characters and the body 20,000. One repo
  makes at most 100 new tasks in 24 hours. The reconcile takes the rest later.
- **Order.** An event older than the stored `updated_at` changes nothing. So a
  replay changes nothing, also when Redis is down.
- **Events out.** Only a new task emits `pm.intake.captured`, after the commit.
- **Not an error.** An intake project that cannot take a task makes the
  handler skip the issue with a log line. It does not answer 500.

**The reconcile.** Each tick reads the issues of an opted-in repo that changed
after the cursor. It creates a task only for an open issue that GitHub created
after the opt-in time. It skips pull requests. It holds no database session
during a GitHub call, and it stops on a rate limit.

**The verdict.** SF-7 builds no verdict. SF-3b enqueues it on capture.

**Not in scope:** the old issues of a repo, issue comments, write-back (SF-8),
and a transferred issue, which becomes a new task.

**Done when** an R8 test on a real database shows these facts:

1. With the flag off the route answers 404. An org off the list, an unknown
   installation and a repo with no opt-in write nothing.
2. An opened issue makes one triage task. A replay with Redis down and a
   reconcile of the same issue make no second one.
3. Two orgs on two installations never meet.
4. An edit follows the table, an older edit changes nothing, and the vector job
   has a payer.
5. A reopen moves a done task, and a close changes no status and notes once.
6. The reconcile creates no task for an issue older than the opt-in time.
7. The opt-in route refuses a member with no `integrations:manage`. It also
   refuses a repo that the installation does not list, and a project that the
   member cannot open.

**Files:** `routes/github/webhook.py`, `routes/github/connect.py`,
`github_issues.py`, `github_reconcile_loop.py`, `routes/projects/intake.py`
and `routes/projects/task_vectors.py`, all in
`apps/services/gateway/gateway/`, and one migration.

**Verify:**

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_github_issues_r8.py tests/unit/test_github_webhook_r8.py tests/unit/test_github_reconcile_r8.py -rs
    uv run python scripts/affected_tests.py --run

**What was built:**

| Part | Where |
|---|---|
| The two tables, with FORCE RLS and a same-org trigger on each | `infra/postgres/546_pm_github_issues.sql`, and the four files of `infra/postgres/generated/` |
| The one writer of both tables, the one apply function, the reconcile pass and the GitHub reads | `gateway/github_issues.py` |
| The one capture core | `gateway/routes/projects/intake.capture_task_in` |
| The `issues` event | `gateway/routes/github/webhook.py` |
| The pass of each tick | `gateway/github_reconcile_loop.run_org` |
| `GET /integrations/github/app/repos` and `PUT /integrations/github/app/repos/{repo_id}` | `gateway/routes/github/connect.py` |
| The payer | `gateway/routes/projects/task_vectors.read_state` |
| Fences | `test_github_issues_r8.py` (R8), `test_github_issues_one_writer.py`, `test_pm_fk_same_org_r8.py`, `test_align_trigger.py` |

**The rules that the build added:**
1. A webhook creates a task on `opened` only. The reconcile creates one for an
   open issue that GitHub created after the opt-in time.
2. A refused or capped issue writes no row. So a row with no task means that a
   person deleted the task.
3. GitHub stamps whole seconds. The row keeps a digest of each webhook event of
   its last stamp, so a repeated delivery changes nothing. A list read is the
   state of GitHub now.
4. A task in an archived or sealed project takes no write.
5. A reopen that moves a task emits `pm.task.updated` and
   `pm.task.status_changed`, as the merge rule does. No other change emits an
   event.
6. A text change from GitHub starts no alignment check.
7. The reconcile reads the repository list of the installation first. So it
   follows a rename, and it never reads a name that another repo now holds.
8. The cursor never passes a capped, skipped or failed issue. The updates of
   later issues still apply.
9. A turn from off to on, or a new installation, starts a new opt-in. It
   sets the time and the admin again, and clears the cursor. A save of a repo
   that is on keeps them.
10. The opt-in list gives the suggested projects for each repo. A project that
    the caller cannot open shows nowhere.
11. The new routes have no chat parity row, because no screen sends them yet.
    SF-7a adds the chat act.

#### 4.2.1 A project and its repository (SF-7a, task 4380)

**Owner decision, 2026-11-29, in chat.** It amends D237 and §4.2.

```text
"go ahead with your suggestions for having a project-based repository.
Optionally, we can connect a particular project with the associated GitHub
repository."
```

- An admin with `integrations:manage` links a project that the admin can open to
  one repo of the installation. A sub-project is a project too. A repo links to
  one project at most, and a project to one repo at most.
- The linked project is the DEFAULT place of the verdict (SF-3). A person still
  accepts (D237.3). A repo with no intake project takes the linked one.
- The project gets an **Issues** filter: the tasks of its repo. It is a filter
  of the one task list, so a task in triage stays on the Triage rail.
- A member who cannot open the project sees nothing of the link. A refusal for
  a taken repo names no project.
- An unlink and a project delete keep the tasks. They stop only the default.
- With no installation, the picker shows the Connect GitHub button.
- The chat can link a project, with a card.

This slice also builds the repo list of the connection page for the opt-in of
§4.2. The verdict default waits for SF-3 (task 4309) on `main`.

**Done when** an R8 test shows these facts:

- one repo for each project
- a refusal for the project of another org
- a hidden link for a member with no access

A screen capture shows the picker and the filter in dark, light and 390.

### 4.3 Write-back (SF-8, task 4315)

For a repo that opted in to write-back, which is a second opt-in, Metorite
posts one comment on the issue at each of three steps:
- **Triaged:** the verdict in a few words
- **In progress:** when someone claims the task
- **Live:** when the release record (SW-72) shows the fix live. Then the
  issue closes.

The rules:
- One comment per step. A retry edits its own comment.
- The comment holds the stage words, the public release name and a link,
  never the task text or a private field (D237.2).

## 5. Rung F3: the whole factory line on the map

### 5.1 The map slices

metorite-78 owns the map design (the owner's UX delegation of 2026-11-27). It
decided the additions in reply `13a9cd98` under the program-view brief
`315078ad` on epic 321. The slices sit under epic 321:

| Slice | What | Gate |
|---|---|---|
| AMR-12 (4292) | The arrows: one head size, side lines that do not loop over cards, no stacked heads. Captures first | None |
| AMR-13 (4296) | Intake and Triage stations before the agents, Watch after Live. A station shows only when its source exists | The intake queue. WS-TOF and SW-72 for Watch |
| AMR-14 (4297) | Flow per station, in the tooltip and the filtered view only | SF-9 |
| AMR-15 (4298) | One constraint badge, never below 5 items | AMR-14 |
| AMR-16 (4299) | The share of cycle time that waits on people, never below 5 tasks | None new |
| AMR-17 (4300) | "Blocked by quota" as its own state | SW-77 (1923) |
| AMR-18 (4301) | One suggestion chip | SF-12 |
| AMR-8b (4302) | Line kinds inside a recorded topology frame only | AMR-8 (4209), and the writers SW-118 and SW-59a |
| AMR-19 (4303) | The first-pass rate in the lane dock | SF-10 |

The forecast to a rung demo does not go on the map. It is ORD-7 (task 4304), a
proposal under WS-ORD.

### 5.2 Stage entry times (SF-9, task 4317)

For each task, the time it entered each stage of the SW-119 order. The builder
picks one of two ways, and names it in the PR:
- **Record it.** The write half of SW-71 (`report_stage`, `pm_task_stages`).
  This adds an expand-only migration, so the slice is HIGH.
- **Derive it at read time** from the run, reference, status and release
  timestamps that exist. An R8 test proves each stage.

There is one stage order. It is the one in `routes/projects/work_stage.py`.

### 5.3 The review-round record (SF-10, task 4318)

`report_job` takes the kind `review`, with a verdict (approve, changes or block),
the round number and the PR reference. A reviewer agent or a person sends one
record per verdict. With no record, there is no figure. Nothing guesses a
round from comment text.

### 5.4 The factory protocol in the kit (SF-11, task 4319)

One kit page and one playbook prompt make a contract of the facts that only
our own scripts send today. A connected agent sends:
- `waiting` with its `ref` (SW-117)
- the handoff `to` (SW-118)
- its role on the claim (SW-59a)
- `report_job` for CI, the merge queue and each review round
- `topology` on its run plan when it leads a team

So a customer's harness draws the same map as ours. The playbook holds no
HathiLabs text (D186).

## 6. Rung F4: "set up my factory"

### 6.1 The team suggestion

ORD-6 (task 4210) owns `suggest_team(plan)`, a pure rule over the waves, the
parallel width, the risk tiers and the apps of the plan. It reads the topology
catalog of `orchestration_playbook.md` §6e. The default is one agent. This spec
adds no second team rule.

### 6.2 The capacity advisor (SF-12, task 4321)

`advise_capacity(scope)` is one pure function with no model call. It returns at
most ONE suggestion, with its reason and its numbers. The first rule that
fires wins:

1. **Review is the constraint.** Add a reviewer lane, or name a second person
   who can review this app.
2. **A lane is blocked by quota.** Add a machine on another account, or move
   the lane.
3. **One person holds most of the open approvals.** Route the approvals for
   this app to a second person (PJP-8 `find_constraint`).
4. **Ready work waits, and a machine is idle.** Start a lane on that machine.
   The member's harness starts it.
5. **The first-pass rate is low.** Improve the briefs before you add agents.

A rule with no source never fires. Each rule has a floor of 5 items. The
advisor never starts, stops or assigns anything (D-PC-13, D237.5).

### 6.3 A paste-in per person (SF-13, task 4322)

From the suggested team, Metorite renders one paste-in for each person or lane.
Each one holds:
- the role
- the model routing
- the project to pull from (D183)
- the topology and the person's place in it
- the factory protocol
- the lane rules

It holds no secret and no token. Each person connects with their own OAuth.

### 6.4 In chat and over the MCP (SF-14, task 4323)

"How should we staff the CRM backlog?" returns one card. The card shows:
- the team
- the topology with its reason
- the machines and accounts it needs
- a Copy button for each person

The MCP prompt `set_up_factory` returns the same result. The card has no
button that starts, assigns or dispatches.

## 7. Rung F5: customers report, and hear back

This rung is HIGH. Each slice gets the Opus review and R8 tests.

### 7.1 The report page (SF-15, task 4325)

An admin turns on one "Report a problem" page for a project. The one public
door (STU-O1, task 1506, D174.1) serves it. The page has these fields:
- a title
- a description
- the steps to reproduce
- an optional screenshot
- the reporter's email
- the box "tell me when it is fixed"

A submit writes through `capture_intake` (`source=public_page`) into that
project's intake. The org and the project come from the page's own key, never
from a form field.

### 7.2 Abuse controls and identity (SF-16, task 4326)

These controls run in order, before any model or agent reads the text:
1. a CAPTCHA token checked on the server
2. the shared limit of the door, per IP and per org, which answers 429
3. a honeypot field
4. a block on disposable mail domains
5. a duplicate-submit check

The reporter confirms the email by a link. An unconfirmed report stays in
intake, marked "unconfirmed". The reporter becomes or matches one `crm_contacts`
row (D174.7).

### 7.3 Similar public bugs before submit (SF-17, task 4327)

While the reporter types, the page shows up to 3 similar known bugs. A bug
shows only when an admin marked it "public". A task has no audience today, so
SF-17 adds one mark to a Bug task, with a public title. It uses the audience
words of KS-11 (task 2725): internal, customer-safe and public. Only the public
title and the public status show.

"Me too" attaches the
report to that bug. A bug with no public mark never shows, even when it is
similar.

### 7.4 The status page of one report (SF-18, task 4328)

The confirm mail holds one unguessable link, stored hashed. It shows the
reporter's own text and one public status: Received, Known bug, In progress or
Live. It never shows an internal title, a comment, an assignee, a project name
or another reporter.

### 7.5 The "fixed" notice (SF-19, task 4329)

The page declares one send, "your report is fixed". D174.2 covers a send that
the manifest declares and an admin approves at publish. D237.4 extends it to
this later send, on Live. An admin approves its template at publish. When the release record shows the fix live, Metorite
sends it once to each reporter of that bug who asked for it. Such a reporter
confirmed the email and ticked the box.

It goes from the org's own domain (D174.5), with an opt-out. Every
other send to a reporter still asks (D131.7, D175.3). The switch that lets an
org send mail to an outside person stays the owner's (`CLAUDE.md` §3a rule 3).

### 7.6 The embed snippet (SF-20, task 4330)

One HTML line shows the report page inside the customer's own site. The admin
lists the sites that may frame it. The snippet uses the same door and the same
controls.

## 8. Rung F6: the factory looks after itself

### 8.1 Errors from a customer's own app (SF-21, task 4332)

A project gets one signed webhook address. The first shape is a Sentry issue
alert. Each error becomes one fingerprint in the one failure store (D225). The
first one opens one task through `capture_intake`, and a repeat raises the
count. The error text stays out of the task until the customer turns on text
consent for the project (D126, D225).

### 8.2 Dependency and security alerts (SF-22, task 4333)

The `dependabot_alert` events of an opted-in repo enter through `capture_intake`,
with the alert id as the key. A critical or high alert gets the rung-0
suggestion. A fixed alert closes its task.

### 8.3 The weekly factory report (SF-23, task 4334)

Each Monday, one project update for each factory project. It holds:
- the slowest station
- the rework (PRs that needed a second review round)
- the tests that failed and then passed with no change, when the harness
  reports them
- the AI credits per merged task
- the wait share
- ONE change to try

A figure with no source is left out, never shown as 0. The report ranks no
person.

### 8.4 Feature requests with a count (SF-24, task 4335)

The F1 verdict also knows a feature request. A request attaches to an open
Feature task, or files a new one. The feature shows its count of requests, the
orgs and the people who asked, and the newest quote. There is no vote button.

## 9. Privacy and safety

- **R5.** Every new table is tenant-scoped with FORCE RLS, through the
  `get_db()` seam. A public surface takes its org from its own key, never from
  input.
- **D12.** No verdict, candidate, map station, status page or report shows a
  task, a name or a project that the reader cannot see.
- **Outside sends.** The only automatic sends are the confirm mail and the
  "fixed" notice, both declared under D174.2. Every other send asks.
- **Third parties.** A GitHub comment holds stage words and a link only.
- **Consent.** App error text needs consent (D126, D225).
- **Abuse.** The controls of §7.2 run before any model reads public text.

## 10. Decisions (D237, 2026-11-29)

The owner took the recommendation on each one, in chat: "Go ahead with your
recommendations."

| Id | Decision |
|---|---|
| D237.1 | A public report page per project is rung F5, after F1 to F3. It is write-only. Its public reads are §7.3 and §7.4 only. D-PM-14 still holds for public boards |
| D237.2 | GitHub: Metorite reads issues, posts one status comment at each step, and closes the issue on Live. Each repo opts in. Metorite stays the plan of record |
| D237.3 | Duplicates: Metorite suggests, and a person accepts with one click. Only an exact key (the same issue, the same fingerprint) attaches with no person |
| D237.4 | The reporter gets one "fixed" notice on Live. D237.4 extends D174.2 to this later declared send. It goes only after a confirmed email and a ticked box |
| D237.5 | Set-up help is advice only: the team, the topology, the machines and a paste-in per person. Metorite starts no session |

## 11. What other apps do

The research of 2026-11-29 is on task 4291 (comment "Research notes, 2026-11-29
(software factory)"). A sub-agent made 24 searches and opened 5 pages, so treat
the gaps as "not found", not "does not exist".

- **GitHub Agent HQ** (vendor, 2025-10-28). One list of agent sessions with
  status, PR, diff and a "needs input" flag. It is tied to a repo, not a plan.
  We take the "needs you" flag.
- **Linear agents and Triage Intelligence** (vendor, 2025-07 to 2025-12). An
  agent is a delegate, and the human stays the assignee. Duplicates come from
  semantic search and a model verdict with a reason, and a person accepts. We
  take the three-way verdict and the human accept. We do not take auto-apply
  for duplicates.
- **Sentry grouping** (vendor docs). A fingerprint first, then a similarity
  merge, and an unmerge that stays. We take the layers and the remembered
  undo.
- **Canny, Featurebase** (vendor help pages). They show similar posts while a
  user types. We take that. We do not take vote ranking.
- **Arcjet, Cloudflare** (third-party). Layered abuse controls on a public
  form. We take all of them.
- **Anthropic, multi-agent research system** (vendor, 2025-06-13). Vague
  briefs gave duplicate work. Effort rules set the number of sub-agents. We
  take one brief per task, and the default of one agent.
- **Osmani, "Software factories"** (third-party, 2026-07-20). Review is the
  limit, not code generation. We show the review gate and its queue.
- **Not found by this search:** a fleet view across vendors and machines that
  is tied to a plan, and advice on capacity from queue data.

## 12. The slices

| Row | Rung | What | Tier | Task |
|---|---|---|---|---|
| SF-0 | F1 | This spec, D237, the INDEX and work-plan rows, the preset row | LOW | 4306 |
| SF-1 | F1 | Tasks join the retrieval seam | HIGH | 4307 |
| SF-2 | F1 | `find_similar_tasks` | HIGH | 4308 |
| SF-3 | F1 | The triage verdict in ALN | STANDARD | 4309 |
| SF-4 | F1 | Accept on the Triage rail | STANDARD | 4310 |
| SF-5 | F1 | "Is this a known bug?" in chat and over the MCP | STANDARD | 4311 |
| SF-6 | F2 | Owner act: the GitHub connection with issues | OWNER-GATE | 4313 |
| SF-7 | F2 | Issues into `capture_intake` | HIGH | 4314 |
| SF-7a | F2 | A project links to its GitHub repository (§4.2.1) | HIGH | 4380 |
| SF-8 | F2 | Write-back to the issue | HIGH | 4315 |
| SF-9 | F3 | Stage entry times | HIGH if a table | 4317 |
| SF-10 | F3 | The review-round record | STANDARD | 4318 |
| SF-11 | F3 | The factory protocol in the kit | STANDARD | 4319 |
| SF-12 | F4 | The capacity advisor | STANDARD | 4321 |
| SF-13 | F4 | A paste-in per person | STANDARD | 4322 |
| SF-14 | F4 | "Set up my factory" in chat and over the MCP | STANDARD | 4323 |
| SF-15 | F5 | The report page | HIGH | 4325 |
| SF-16 | F5 | Abuse controls and identity | HIGH | 4326 |
| SF-17 | F5 | Similar public bugs before submit | HIGH | 4327 |
| SF-18 | F5 | The status page of one report | HIGH | 4328 |
| SF-19 | F5 | The "fixed" notice | HIGH | 4329 |
| SF-20 | F5 | The embed snippet | STANDARD | 4330 |
| SF-21 | F6 | Errors from a customer's own app | HIGH | 4332 |
| SF-22 | F6 | Dependabot alerts | STANDARD | 4333 |
| SF-23 | F6 | The weekly factory report | STANDARD | 4334 |
| SF-24 | F6 | Feature requests with a count | STANDARD | 4335 |

The demo tasks are 4312 (F1), 4316 (F2), 4320 (F3), 4324 (F4), 4331 (F5) and
4336 (F6). The board holds the order and the "blocks" links. Metorite is the
state authority (D118).

**Rows that this spec reuses and does not repeat:**
- TKT-1 (3518) and TKT-3 (3520)
- STU-O1 (1506) and KS-11 (2725)
- ORD-6 (4210), and the topology catalog (4138)
- roles SW-59 (4135)
- SW-72 (4251) and SW-77 (1923)
- TOF-2b (3543)
- the epics 978, 2478 (triage suggestions, customer requests), 1368 (ALN),
  2547 (kit) and 2624 (WS-LL)

## 13. Fences

Each slice names its fence when it builds (R7). The fences that bind now:

| Rule | Fence | State |
|---|---|---|
| One door: no new route writes a task outside `capture_intake` | `tests/unit/test_mcp_edge_coverage.py`, `tests/unit/test_chat_parity.py` for the doors that SF-2, SF-5 and SF-14 add | Binds per slice |
| No second vector store: tasks use `pm_task_vectors` only, and only `task_vectors.py` names it | `test_no_second_vector_store_for_tasks` in `tests/unit/test_task_vectors.py` | Binds now |
| The task vector read filters by visibility in SQL, and two orgs never meet | `tests/unit/test_task_vectors.py`, `tests/unit/test_task_vectors_r8.py` | Binds now |
| Tenancy of every new table | `tests/unit/test_tenancy_boundary.py` | Binds at SF-1, SF-9, SF-15 to SF-19, SF-21 |
| A D-number is unique | `tests/unit/test_decision_ids.py` | Binds now |
| The public reads show only public fields | A security test in SF-17 and SF-18 | Advisory until those slices build |
