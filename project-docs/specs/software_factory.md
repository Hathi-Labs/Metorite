# The software factory: every report lands once, in the plan, agents pick it up, and the reporter hears when it is live

**Status: ACTIVE (D237, 2026-11-29). Verified against the code on 2026-11-29
(`origin/main` at `76bd6ea94`).** This is the spec of epic 4305, WS-SF. SF-0
is task 4306.

SF-1 (task 4307) is BUILT, dark behind `TASK_VECTORS_ORGS` (§3.1). SF-2
(task 4308) is BUILT, dark behind `SIMILAR_TASKS_ORGS` (§3.2). The pure core
of SF-3 (task 4309) is BUILT, dark, with no caller (§3.3). SF-3d (task 4583)
is BUILT, dark behind `TRIAGE_VERDICT_ORGS`: an exact key costs no embed, and
the daily cap holds the embed (§3.3, §3.3b). SF-7b (task 4585) is BUILT,
dark behind the same flag: a GitHub item gets a verdict, paid by the admin of
its repo (§3.3c).

SF-4 (task 4310) is BUILT and dark (§3.4). SF-4b (task 4415) is BUILT: one
report count, of the reports that the reader can open (§3.4).
SF-4c (task 4606) is BUILT: an index serves the ruling arm of the count, so
no step reads all the rulings of the organization (§3.4).

SF-7 (task 4314) is BUILT in the backend, dark behind `GITHUB_APP_ENABLED`,
`GITHUB_APP_ORGS` and the opt-in of each repo (§4.2). Its screens are SF-7a.
SF-7a (task 4380) is BUILT, dark, in two pull requests: the backend with the
chat, and the screens (§4.2.1). It is not on production yet.

SF-12 (task 4321) is BUILT as a pure module (§6.2). AMR-18 (task 4301) is its
first caller, built and dark. The write half of SF-10 (task 4318) is BUILT
(§5.3). Apart from the slices below, nothing else in §3 to §8 is built.

**SF-10c (task 4387) is BUILT, dark behind `AGENT_PERSON_REVIEW_ORGS`
(2026-12-06, not merged).** A member records a review verdict under an open
run of that member, through the SF-10 route (§5.3). It adds no migration.

**SF-11 (task 4319) is BUILT (2026-11-30, §5.4).** It adds the kit page
`kit/factory-protocol`, the prompt `factory_protocol`, their fence and the
conformance scenario `factory`. Both texts sit behind `PLAYBOOK_ORGS`. No live
client run is done.

**SF-3b (task 4384) is BUILT, dark behind `TRIAGE_VERDICT_ORGS`
(2026-11-30).** It stores the triage verdict in the shared findings store
`pm_alignment_findings` (§3.3b).

**SF-2b (task 4381) is BUILT, live with no flag (§3.2).**

**SF-9 (task 4317) is BUILT, behind `AGENT_MAP_ORGS` (§5.2, 2026-11-30).** It
derives the stage times at read time and adds no table.

**SF-10b (task 4386) is BUILT, behind the map flags (§5.3, 2026-11-30).** It
reads the review records: the rounds of a PR, and the share of PRs that passed
the first review.

**AMR-16 (task 4299) is BUILT, dark behind `WAIT_SHARE_ORGS` (§5.1a,
2026-12-09, not merged).** The summary read and the tree read of the map give
the share of today's run time that waited on an ask to a person. The program
strip draws one fact. It adds no table and no migration.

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
| Jobs of a run | SW-116 `report_job` | The verdict, the round and the PR of the kind `review`. The kind exists (`JOB_KINDS`), so SF-10 adds only those three (SF-10) |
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
   next tasks. A failed identity read parks nothing. A refusal for credits
   (402) counts no failure (task 7289). It only clears the vector of an older
   text, and this job makes no call for the org for 15 minutes. The daily
   reconcile takes the work that needs no credits first. After a top-up it
   makes the vectors, at 500 tasks a day.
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
1. **An exact key.** The same `source` and `source_ref` of a capture in
   `pm_intake` (TKT-3, task 3520). A hit is an exact duplicate.
2. **Similarity.** The nearest open Bug and Ticket tasks by the SF-1 vector,
   with a score.
3. **Lexical.** The plain-text search, when no vector exists yet.

It returns only tasks that the member can open. The same read serves the API,
the chat and the MCP (chat parity).

**The failure fingerprint is not a layer of SF-2.** SF-21 sends the
fingerprint of an app error as the `source_ref` of its capture. Layer 1 then
finds a repeat with no change to this read.

**Status: BUILT (task 4308), dark.** `SIMILAR_TASKS_ORGS` is empty by default.
The build gate is AGENT-SAFE. The flip is OWNER-GATE, gate
`enforcement-flip`. The vector layer also needs `TASK_VECTORS_ORGS` (§3.1).

**What was built:**

| Part | Where |
|---|---|
| The read `find_similar_tasks(db, vis, *, text, task_id, source, source_ref, limit, vector)` | `gateway/routes/projects/similar.py` |
| The vector of a text, made before the session | `similar.query_vector` |
| The stored vector of one task, with the visibility clause | `task_vectors.stored_vector` |
| The route `GET /projects/search/similar?q=&task_id=&source=&source_ref=&limit=` | `gateway/routes/projects/search.py` |
| The flag | `routes/projects/flags.similar_tasks_allowed`, `acb_common/flag_registry.py` |
| The chat tool `find_similar_tasks`, class A, pack `projects-authority` (the words "known bug", "known issue", "reported before" and "seen this bug") | `skill_projects/reads.py`, `acb_skills/tool_packs.py` |
| The MCP tool `find_similar_tasks`, scope `projects:read` | `agent_edge/tools.py` |

**The rules:**
1. A caller gives `text` or `task_id`, and not both. A search by a task takes
   the source and the reference of its own capture, so the call names none.
   A search by a task loads it with `load_visible_task` first, so a hidden
   task is a 404.
2. Layer 1 matches the source with no case, and the reference as it is. No
   unique key exists, so each such capture is a hit, the oldest first, with
   score 1.0.
3. Layer 2 reads only `task_vectors.nearest`. It runs only while
   `TASK_VECTORS_ORGS` names the org. A text search embeds the text once,
   before the session opens. A search by a task reads its stored vector and
   makes no embed call. An outside agent gets no embed call (AD-11). Score:
   1 minus the cosine distance.
4. Layer 3 uses the arms of `filters.text_match_clause`. The words are the
   first 8 distinct words of 3 letters or more, and a hit holds half of them
   at least. Only a Bug or Ticket task, or a task with no type that came
   through intake, is a hit. Score: the share of the words that it holds.
5. Each layer and the answer AND `core.task_visibility_clause` in SQL. The
   answer puts the clause on the row that a layer found, on each step of its
   pointer, on the row that it returns, and on each step back to a reporter.
6. A task in triage is a hit for a member. A closed task is a hit, with its
   status.
7. An outside agent sees no task in triage (`external_agent_access.md` §9.1,
   D11). Each layer, each step of a pointer and the row of the answer leave
   one out for an agent, and a search by such a task is a 404 for an agent.
8. A merged task gives its target, once. A capture that a person ruled a
   duplicate gives its original, once. The walk follows these pointers at most
   5 steps (`similar.MAX_HOPS`), so a duplicate of a duplicate gives the final
   original. A hidden step ends the walk, and an archived end gives no row.
   So a declined capture and an archive give no row.
9. A search by a task leaves out the task, its parents, its subtasks, each
   linked task and the target of its merge.
10. `reporters` is the one report count, `relations.report_counts` (SF-4b,
    task 4415). It counts the task of the answer, and each task that the
    reader can open whose merge, duplicate ruling or `duplicates` link
    reaches it within 5 steps, once each. A hidden step ends that walk. A
    link joins the count only, and rule 8 never follows a link.
11. The order is the exact hits, then the similar and the lexical hits in
    turns: similar 1, lexical 1, similar 2, lexical 2. No score floor applies.
    So a task with no vector yet still shows beside the vector hits. A task
    that two layers find shows once, at its first place.
12. A row is `task_id`, `number`, `title`, `project` (`{id, name}`),
    `status` (`{id, name, category}`), `reporters`, `match` and `score`.
13. The route clips `q` at 2,000 characters (`similar.QUERY_CHARS`),
    `source` at 100 (`SOURCE_CHARS`) and `source_ref` at 500
    (`SOURCE_REF_CHARS`). A NUL byte in any input gets 422, never 500.
14. With the flag off, the route answers 404 with
    `agent_oauth.SIMILAR_TASKS_OFF`, and it sends no SQL and no embed call.
    The flag gates the route, not the read.

**Known limit, before the flip.** The verifier measured the read on 100,000
tasks before the fix round. The lexical layer took about 2.7 s, and the
answer statement took about 0.6 s. The fix round changed the answer
statement: it reads the pointers of the org once, and it counts the
reporters in one pass, not once for each row. Nobody measured the new
statement at that size. The lexical layer did not change. Measure both on a
copy of production before the owner flips `SIMILAR_TASKS_ORGS`.

**Known limits of the build:**
- An outside agent gets no exact row for the original of a capture that a
  person ruled a duplicate. The walk starts at that capture, which is still
  in triage, and an agent cannot see a task in triage. So the read fails
  closed. SF-3 and SF-5 decide if an agent needs that row.
- The first step of the answer statement reads each merge pointer and each
  duplicate ruling of the org on each call. Nobody measured it.
- The read clips each `source_ref` at 500 characters, in both directions.
  A search by a task clips the stored reference of its capture. So a stored
  reference longer than 500 characters finds no exact twin. A search by text
  clips the reference that it sends. So a reference longer than 500
  characters matches a stored reference equal to its first 500 characters.

**Change to the approved signature:** the read takes one more keyword,
`vector`. No session may stay open across a call of the embed door, and the
caller holds the session. So the caller makes the vector first with
`similar.query_vector`, and the read never embeds a text itself.

**Done when:** an R8 test on a real database shows these facts:
- an exact hit comes first, with score 1.0
- a task with a vector and no shared word is a similar hit
- a task with no vector is a lexical hit, also beside more vector hits than
  the limit
- a private project hides its task in each layer, and its owner and its
  assignee still see it
- each step of a pointer and each step back to a reporter is under the
  visibility clause
- a duplicate of a duplicate gives the final original
- two orgs never meet
- an outside agent gets no embed call and no task in triage
- a NUL byte gets 422
- with the flag off, the route answers 404, with no SQL and no embed call

**Verify:**

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_similar_tasks.py tests/unit/test_similar_tasks_r8.py -rs

**SF-2b (task 4381): BUILT, live with no flag.** The email capture had a
private `_find_similar_tasks` in `routes/tasks/capture_email.py`. SF-2b
moved that logic into `routes/projects/similar.py`, as
`find_my_similar_tasks`. The capture preview and the reply-commitment detect
route call it. `capture_email.py` keeps no similarity check.

The rules of SF-2b:
1. The read is the member's own lens. It reads `item_source()` only: the
   open tasks of the member, of any type, not done and not in the trash.
2. The thread hits come first. A thread hit is a task whose
   `pm_tasks.origin` holds the same `thread_id`. The task of the email itself
   is not a thread hit. The part gives at most 4 (`similar.MINE_MAX`), score
   1.0. An empty thread id skips this part.
3. Then the title hits. A title hit is an open task of the member that the
   thread part did not give. Its title overlaps the draft title by 0.5 or
   more (`MINE_TITLE_THRESHOLD`, a Jaccard of the words). The best come
   first, at most 4. So one task shows once.
4. A row holds the fields of `SimilarTaskModel` (`MINE_KEYS`). The reason is
   `same-thread` or `similar-title` (`MINE_REASONS`). The UI reads it.
5. The read has no flag. `SIMILAR_TASKS_ORGS` gates the company read only.
   It makes no embed call, and it sends no SQL of its own.
6. The company read `find_similar_tasks`, its route, its chat tool and its
   MCP tool did not change.

**Why a second function and not a mode of `find_similar_tasks`.** The
company read sees each task that the member can open, and it ranks only Bug
and Ticket tasks. The capture list sees only the member's own lens, of any
type. A mode would change the scope of one of them. So the one module holds
two reads, and one owner holds the similarity logic.

**Known limits of SF-2b, kept as they were:**
- The detect route sends an empty email id to exclude. So a thread task with
  no `email_id` in its origin is not a thread hit on that route.
- The title part does not exclude the task of the email itself. So the
  preview of a captured email can show that task as `similar-title`, beside
  `already_captured`. A thread task that the cap of 4 cut can show there too.
- The title words are ASCII letters and digits. So a title in another script
  gives no title hit.

**Done when:** `tests/unit/test_capture_email_similar_parity.py` shows the
same list as before the move. It passed on the code before the move, with
no change. It pins these facts, with the flag off and on:
- the thread hits come first, and the thread part leaves out the email itself
- each part gives at most 4, and the floor is 0.5
- a task in both parts shows once
- an empty thread id and an empty title
- no embed call

The tests that pinned the private names moved to the new names.

**Verify:**

    uv run pytest tests/unit/test_capture_email_similar_parity.py tests/unit/test_my_tasks.py -rs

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

**Status: the pure core is BUILT (task 4309), dark. AGENT-SAFE.** No route,
job, chat tool or table calls it. The ALN checker is still a stub
(`align/check.py`, ALN-7 is task 1381), so this slice adds no check kind.

**The seam.** One decide feature, `projects.triage_verdict`, in
`FEATURE_TABLE` of `gateway/decide_features.py`. It reads the flag
`projects_decide_orgs` and bills `projects`. It adds no flag, no table and
no job.

**What was built:**

| Part | Where |
|---|---|
| The verdict: `Candidate`, `SimilarFinder`, `default_finder`, `default_query_vector`, `decide_skip`, `parse_verdict`, `rung_zero`, `settle`, `build_request`, `read_decision`, `triage_verdict` | `apps/services/gateway/gateway/align/verdict.py` |
| The feature | `apps/services/gateway/gateway/decide_features.py` |
| The tests | `tests/unit/test_triage_verdict.py`, `tests/unit/test_triage_verdict_r8.py` (R8), `tests/unit/test_decide_seam.py` |
| The eval | `evals/triage_verdict/` |

**The rules:**
1. The verdict runs SF-2 as the member of the item, never as the payer. A
   second read through `core.task_visibility_clause` keeps only the
   candidates that the member can see. So the model never sees a task that
   the member cannot see.
   A candidate that the member opens only as its assignee can sit in a
   project that the member cannot see. It stays, with no project name.
2. An `exact` candidate skips the model. The verdict is `duplicate_of`, with
   the score 1.0 and the reason "same source reference".
3. Else the module reads the visible runnable projects and the visible open
   epics. Then it closes the session and makes ONE decide call. No session is
   open during the call.
4. The item, each candidate, each project name and each epic title go into
   the state inside one untrusted frame.
5. The decide tier gives typed choices and no free text. So the server
   writes the one-line reason from closed words and the task number.
6. `parse_verdict` fails closed. A task that is not a visible candidate, a
   bad kind or a reason over 200 characters gives no verdict.
7. A rung is only a task tag `Rung N` in the code. The verdict takes the rung
   from the tag of the epic that the model picks. A flag of the closed set
   (leak, data loss, broken live feature) sets rung 0 (D211).
8. `get_plan` suggests no project and no rung. It orders the slices under
   one root, so the verdict does not call it.
9. `triage_verdict` takes `default_project_id`, None today. It serves only
   for `new`, when the model names no visible project, and only when the
   member can see it. SF-7a (task 4380) gives the read of the project that
   links to the repository (§4.2.1). The job of SF-3b passes it.
10. The finder is `similar.find_similar_tasks` (§3.2). `default_finder` and
    `default_query_vector` import it lazily. With no `similar.py`, the verdict
    gets no candidate and no vector.
11. `Candidate.of` reads the row of §3.2 rule 12. It keeps the project name,
    the status name and the `reporters` count. It drops a row that it cannot
    read, and it logs the key. It never raises. The model request does not
    show the count.
12. The verdict sends a text search: `text`, `source`, `source_ref`, `limit`
    and `vector`. It never sends `task_id`, because a fresh capture has no
    stored vector (§3.1, the gap). A text search leaves nothing out. So the
    verdict asks for one row more when the item has a task. Then it drops that
    task. A parent, a subtask or a linked task of the item can be a candidate.

**The vector rule.**
- The verdict makes the vector with `similar.query_vector` before it opens its
  session. The read never embeds a text.
- With the feature `off`, the verdict sends no embed call. The exact and the
  lexical layers need none.
- The org is the bound tenant. An org off `TASK_VECTORS_ORGS` gets no call.
- The call runs in `job_member_scope` of the payer, or of the member with no
  payer. So one person pays for the embed and for the model call.
- A payer that is not an address gets no embed call.
- A failed embed gives no vector. The verdict then runs on the exact and the
  lexical layers.
- The probe (SF-3d, task 4583). With the feature not `off`, and an item with a
  source and a reference, one short session reads the exact layer only
  (`find_similar_tasks(..., exact_only=True)`). It asks for one row more,
  because the item's own intake row holds the same reference.
- An exact-key hit on the probe returns at once. It makes no embed call, no
  reservation and no model call. An item with no reference gets no probe.
- After a probe miss, the verdict calls its hook `reserve`, with no session
  open. False ends the run: no embed call and no model call. The caller knows
  the reason from its own hook. Then the embed runs. An embed draws no credit
  (D19.2).
- With the mode `off`, the verdict runs no probe and calls no `reserve`.
- No caller of the verdict serves an outside agent (AD-11).

**Done when:** a pure test covers the skip on an exact key and the rung-0
rule. The scripted eval of 32 labelled cases has the duplicate answer right
in 80% of the cases or more. Without a model, the live eval prints SKIP.

**Verify:**

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_triage_verdict.py tests/unit/test_triage_verdict_r8.py tests/unit/test_decide_seam.py -rs
    uv run python -m evals.triage_verdict.run --scripted

**DEFERRED.** SF-3b (task 4384, HIGH: migration, R5) builds the shared ALN
findings store `pm_alignment_findings`, which ALN-7 (task 1381) names. The
verdict is its first check kind. A job computes it on capture and stores one
row for each intake item. An edit runs it again. The rail (SF-4) and chat
(SF-5) read that row. metorite-78 took this decision on 2026-11-29.

### 3.4 Accept on the Triage rail (SF-4, task 4310)

- **Accept a duplicate:** this writes the `duplicates` link, adds the reporter
  to the known bug, raises its report count, and closes the intake item.
- **Accept a new bug:** this files the task. Today it takes the default lane
  only (rule 16).
- **Dismiss:** the item stays as it is.
- An undone attach is remembered, so the same pair is never suggested again.

**Status: BUILT (task 4310), dark.** SF-4 shipped a stub read that returned
no rows. SF-3b (task 4384) added `pm_alignment_findings` and its read.
SF-4d (task 4649, §3.4.1) replaced the stub with a read of the route
`GET /projects/intake/verdicts`. That route is dark behind
`TRIAGE_VERDICT_ORGS`. With no rows, the rail looks and acts as it did before.

**What was built:**

| Part | Where |
|---|---|
| The attach: `attach: true` on `POST /projects/intake/{task_id}/duplicate`. It writes the `duplicates` link and one activity on the known bug, and it returns `report_count` | `routes/projects/intake.py` (`duplicate_intake`, `report_count`, `reporter_of`) |
| The undo: `POST /projects/intake/{task_id}/undo-duplicate` | `routes/projects/intake.py` (`undo_duplicate_intake`) |
| The verdict line, Accept, "Dismiss suggestion" and Undo | `src/app/projects/components/TriageRail.tsx` |
| The one report count (SF-4b, task 4415), on the relations read (`report_count`), in SF-2 (`reporters`) and in the attach | `routes/projects/relations.py` (`report_counts`, `report_counts_sql`, `get_relations`) |
| The verdict type, the read (a stub until SF-4d) and the undone pairs | `src/app/projects/lib/triageVerdict.ts` |
| The undo in the chat: the `undo_duplicate` action of `triage_intake`. Its card and its receipt say what happens to the link (rule 10) | `skill_projects/inbox.py` (`_undo_link_line`) |

**The rules:**
1. A report link is a `duplicates` row of `pm_task_links`. Its
   `source_task_id` is the intake item, and its `target_task_id` is the
   known bug.
2. The report count holds the bug itself. It also holds each task that the
   reader can open and that reaches the bug within 5 steps. A merge, a
   duplicate ruling and a report link are the steps. Each task counts once. A hidden step ends the walk. No column and no
   table holds the count. `relations.report_counts` is the one count.
3. The attach writes the link through `relations.insert_task_link`, in the
   transaction of the ruling.
4. The activity on the bug holds one short label and no number. The label
   is the `source` word of an outside capture, such as "email". For a member
   capture, it is the member. It holds at most 80 characters.
5. The activity on the bug holds no id, no `source_ref` and no text of the
   intake item. A reader of the bug may not see the item.
6. The attach writes no watcher, no assignee and no mail (D-PC-13).
7. The ruling activity on the intake item records `link_id` and
   `attached`. It also records `attached_link_preexisting` when a member made
   the link by hand before. Only readers of the item see this row.
8. The undo is legal only from the status `duplicate`. It puts the item back
   in the queue. No route did this before. `unarchive_task` leaves the
   wrapper at `duplicate`.
9. The undo reads the newest ruling activity of the item. It removes only
   that `link_id`, through `relations.delete_task_link`.
10. The undo removes no link after a plain ruling. It keeps a link that
    existed before the attach, and it answers `link_kept: true`.
11. The undo answers 404 when it finds the link and cannot remove it. This
    happens to a signed agent whose pin hides the bug. Nothing is written.
12. The undo answers 422 when the item was archived again after the ruling.
13. Each of the five rulings locks the `pm_intake` row (`FOR UPDATE`). So
    two rulings on one item run one after the other.
14. The rail remembers an undone pair in the browser, under the key
    `cc-triage-undone:<project id>`.
15. Dismiss changes nothing on the server.
16. Accept on a new bug uses the accept route, into the default lane. No
    route takes a project, an epic and a rung in one call. So the suggestion
    shows as words, and the member moves the task.
17. A candidate that the member cannot open hides the verdict line (D12).
18. A duplicate line reads "Same as #N title, 2 reports". The title opens
    the known bug. The count is the CURRENT count, before this attach.
19. The rail reads the count from `report_count` on
    `GET /projects/tasks/{id}/relations`. It counts only the reports that the
    reader can open. SF-2 search and the attach give the same number.
20. When the count read fails, the line shows no count.
21. A related line shows the title as a link that opens the task, and the
    sentence. It has no Accept, because a related task is a suggestion only.
22. A new-bug line shows "Suggested: Project > Epic" and a rung chip. The
    rail reads the project name from `GET /projects/nodes/{id}`. It reads the
    epic title from the task read.
23. The line leaves out each name that the member cannot read. It never
    shows an id.
24. A rung 0 chip uses the danger tone of `Badge`. Another rung uses the
    neutral tone.
25. Each line has "Dismiss suggestion". The item row keeps Decline.

**Privacy of the count (owner ruling, 2026-11-30, "visible only"):** each
"N reports" count holds only the reports that the reader can open. A report
from an item that the reader cannot see does not count, and the walk does not
go on behind it. So the number gives no data about a hidden item (D12). The
`links` list of the same read also shows only the tasks that the reader can
see. SF-4b (task 4415) built this.

**What the timeline still shows:** each attach writes one "Reported again"
row on the bug. The row stays when the reader cannot open the item. It holds
the reporter's label and no number. So a reader of the bug can see that a
report exists, and who reported it. The reader cannot open the item, and the
row holds no id, no title and no `source_ref` of it. The owner's ruling keeps
this row and its label.

**Cost of the count:** each step of the walk reads only the rows that point
at the task of that step. `idx_pm_tasks_merged_into` serves the merges, and
`idx_pm_task_links_target_task_id` serves the links. On tables with no
statistics, the planner can take the organization index for a step. The R8
plan test runs ANALYZE first.

**SF-4c (task 4606) removed the read of all the rulings.** Before SF-4c, no
index held `pm_intake.duplicate_of_task_id`. So the statement read each
ruling of the organization into a CTE, and each step of the walk scanned that
CTE. Migration 565 adds the partial index `idx_pm_intake_duplicate_of` on
`duplicate_of_task_id`, for the rows with the status `duplicate`. The ruling
arm is now a third step arm of the walk, like the merge arm and the link arm.

The count does not change: the same visibility, the same depth and the same
dedupe. The R8 plan test proves that each arm looks up by the step value. The
old form of the statement fails the same test. An R8 test compares the old
and the new counts on one graph.

**Follow-up (not in SF-4c):** SF-2 search still reads all the rulings of the
organization once for each search. `POINTER_EDGES_SQL` of `relations.py`, which `similar.py` uses, holds
that read, and the new index does not serve it. A later slice can make that
walk a lateral walk too.

**Verify:**

    uv run pytest tests/unit/test_projects_intake_attach.py tests/unit/test_projects_intake.py tests/unit/test_similar_tasks.py
    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_intake_attach_r8.py -rs
    npx vitest run src/app/projects/lib/triageVerdict.test.ts src/app/projects/components/TriageRail.test.ts

#### 3.4.1 The verdict route for the Triage rail (SF-4d, task 4649)

**Status: BUILT, dark (2026-12-01). HIGH: a tenancy read.** The route
answers no rows until the owner adds an org to `TRIAGE_VERDICT_ORGS`.

**Scope.**
- `GET /projects/intake/verdicts?project_id=` in `routes/projects/intake.py`.
  The first statement reads the flag (`flags.triage_verdict_allowed`). With
  the flag off, the route answers `{"rows": []}`. It opens no session and
  sends no SQL.
- The guard is the guard of `GET /projects/intake`. A hidden `project_id` is
  a 404.
- The items are the page of the queue that `GET /projects/intake` serves.
  The route reads them through the same SQL, with the same `Page` cap.
- `align.triage.read_triage_findings` reads the verdicts of those items in
  one statement. It uses the one builder `read_sql` and the one row rule of
  `read_triage_finding`. So each read rule of §3.3b holds.
- A request never asks for a `shadow` row. A GET writes nothing, so
  `surfaced_at` does not change.
- Each row holds `task_id`, `verdict`, `target_task_id`, `reason` and
  `suggested` (`project_id`, `epic_id`, `rung`). It holds no `visibility`
  and no `score`.
- The client reads the route through `intakeApi.verdicts`. `readVerdicts`
  maps each row to the `TriageVerdict` type. A failed read gives no rows.
- The manifest row of the route is class X, and `intakeApi.verdicts` is in
  `UI_EXEMPT`. This is the idiom of `releaseSession` (SW-62). A class A row
  needs a tool. A PLANNED tool in `UI_ACTIONS` adds debt, and the ratchet of
  `acb_skills.chat_parity` has no Projects wave to pay it. SF-5b builds
  `triage_verdict`, makes the row class A and moves the method to
  `UI_ACTIONS`.
- The route is in no door set (no `MCP_ROUTES` row).

**Done when.**
1. A member reads only the verdicts that the read rules allow. A hidden
   subject or target hides the row. A hidden suggestion comes back empty.
2. Two orgs never meet.
3. With the flag off, the route sends no SQL.
4. A shadow row, a stale hash and a ruled item are absent.
5. A hidden project is a 404.
6. With the flag off, the rail draws what it drew before.

**Files.**

| Part | Path |
|---|---|
| The batch read | `apps/services/gateway/gateway/align/triage.py` (`read_sql`, `_finding_of`, `read_triage_findings`) |
| The route | `apps/services/gateway/gateway/routes/projects/intake.py` (`list_intake_verdicts`) |
| The manifest rows | `apps/skills/skill-projects/skill_projects/manifest.py` |
| The client | `src/app/projects/lib/api.ts` (`intakeApi.verdicts`), `src/app/projects/lib/triageVerdict.ts` |
| The tests | `tests/unit/test_triage_verdict_route_r8.py`, `tests/unit/test_alignment_findings.py`, `triageVerdict.test.ts`, `TriageRail.test.ts` |

**Verify.**

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_triage_verdict_route_r8.py tests/unit/test_alignment_findings.py tests/unit/test_alignment_findings_r8.py -rs
    uv run pytest tests/unit/test_projects_chat_coverage.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_projects_field_parity.py tests/unit/test_projects_ui_actions.py -q
    npx vitest run src/app/projects/lib/triageVerdict.test.ts src/app/projects/components/TriageRail.test.ts

**Gate.** The route and the client are AGENT-SAFE, HIGH. The flip of
`TRIAGE_VERDICT_ORGS` is OWNER-GATE.

### 3.5 In chat and over the MCP (SF-5, task 4311)

A member pastes a report or forwards an email and asks "is this a known bug?"
The assistant captures it, reads the verdict and draws a card for the ruling.
Approve calls the same act as the rail. No MCP tool reads the verdict. The
owner kept D11 on 2026-12-01 (SF-5c below).

The spec audit of 2026-11-29 split SF-5. A chat tool and an MCP tool can
name only a route that is on main. `test_projects_chat_coverage.py` and
`test_mcp_edge_coverage.py` refuse a row for a missing route.

**The similar-search doors are in SF-2 (task 4308).** SF-2 ships the route GET
/projects/search/similar, the chat tool `find_similar_tasks` (pack
`projects-authority`) and the MCP tool `find_similar_tasks`. SF-5 builds none
of them.

**SF-5b: the verdict card in chat (task 4385). STANDARD.** SF-3b, SF-4 and
SF-4d are on main, so it can start. The spec audit of 2026-12-01 replaced the
first text of this slice, because that text could not be built.

- **Two steps and two cards.** A write tool shows exactly one card, and only
  reads come before it (`tests/unit/test_projects_agent_writes.py`). So
  `capture_intake` captures the text with its own card. Then
  `check_known_bug(task_id)` reads the verdict of that item and shows one held
  `_confirm` card. The card is "needs the member" (`projects_ai_chat.md`
  §24.2), never a second answer card.
- **The wait (PROPOSED).** A job computes the verdict after the capture. So the
  route gets one optional `task_id` filter, with the same read rules and no
  second route. The tool reads it again and again, for at most 45 seconds.
  A `task_id` read also gives `waiting`, and the tool stops when it is false.
- **No verdict.** The tool shows no card. It says "No verdict is available
  yet." It names no cause, because the route answers the same empty list for
  each cause.
- **Approve and Reject.** `duplicate_of`: Approve calls the duplicate route of
  SF-4 with `attach: true`. `new`: Approve calls the accept route, and the item
  goes to the default lane (§3.4 rule 16). `related_to`: no Accept and no card
  (§3.4 rule 21). Reject writes nothing. No server route dismisses a verdict
  (§3.4 rule 15).
- **Tools.** `check_known_bug` is class B. The read tool `triage_verdict` is
  class A. It moves the verdict route from class X to class A. The route row
  leaves `PENDING_TOOL` in `test_projects_chat_x_pin.py`. The F3 row maps
  `intakeApi.verdicts` to `check_known_bug` in `manifest.UI_ACTIONS`.
- **Non-goals.** No MCP tool, no new route, no Dismiss route, no suggested
  project or epic on Accept, and no change to `TOOL_PACKS`.
- **Done when** the new ops eval case PO-29 passes, the card vitests pass, and
  the F3 row is in place.
- **Preview before the merge (D218).** The two tools show in chat while
  `TRIAGE_VERDICT_ORGS` is off. So this slice waits for the owner preview
  before it merges. The captures show the duplicate verdict and the new
  verdict. Each is in `/chat` and in the Projects rail chat, in dark and light,
  at 1440 and 390 px.

**Status: BUILT (2026-12-01). The owner approved the preview on
2026-12-01.** The route reads the flag first, so with `TRIAGE_VERDICT_ORGS` off
the tool says "No verdict is available yet." The build made three choices
that this text did not record:

- The wait reads the verdict each 3 seconds, and `asyncio.wait_for` stops it
  at 45 seconds. A test replaces the pause (`inbox._sleep`).
- A target that the member cannot open hides the verdict, as on the rail. The
  tool then says "No verdict is available yet."
- `projects-authority` holds 12 tools now, and that is more than
  `tool_packs.REACH_MIN_TOOLS`. So `REACH_NOT_WORK` names it, and the reach
  test of the loader acts as it did before. `check_known_bug` joins the
  `task.update` write kind, beside `triage_intake`.

**Files.** `apps/skills/skill-projects/skill_projects/` (`inbox.py`,
`manifest.py`, `__init__.py`), `routes/projects/intake.py` (the filter),
`packages/acb_common/acb_common/app_manifests/projects.py`,
`apps/agents/agent-projects/config.json`, `skill_families.py`, the egress pin,
the pack `projects-authority`, `chatPlacement.ts`, `ProjectToolCards.tsx` and
`evals/projects_ops/`.

**SF-5c: the MCP read (task 4660). CLOSED: not built.** D11 says that a
connected agent sees no task that waits in triage (§3.2 rule 7). Each subject
of a verdict waits in triage. So an MCP tool `triage_verdict` needs D11 relaxed
for verdicts.

The owner ruled on task 4660 on 2026-12-01: keep D11, and build no MCP verdict
tool. A person reads the verdict in chat (SF-5b) or in the Triage rail (SF-4).
A new MCP verdict read needs a new owner ruling first.

**Fences.** Run them for SF-5b:

    uv run pytest tests/unit/test_mcp_edge_coverage.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_chat_x_pin.py tests/unit/test_projects_door_coverage.py tests/unit/test_projects_field_parity.py tests/unit/test_projects_ui_actions.py tests/unit/test_chat_placement_classes.py tests/unit/test_projects_ops_eval.py tests/unit/test_projects_agent.py tests/unit/test_projects_agent_writes.py tests/unit/test_projects_packs.py tests/unit/test_pack_guards.py tests/unit/test_pack_requests.py tests/unit/test_delegation_no_egress.py -q
    cd workbench/control_plane && npx vitest run src/lib/chatPlacement.test.ts src/lib/chatCardConformance.test.ts src/lib/cardFields.test.ts

**Gates.** The build is AGENT-SAFE. Each flag flip is OWNER-GATE after the owner
preview. A live model sweep on the production Router spends credits, so it is an
OWNER-GATE too.

### 3.3b The stored verdict in the shared findings store (SF-3b, task 4384)

**Status: BUILT, dark (2026-11-30). HIGH: a migration, a new table (R5) and
money.** The flag `TRIAGE_VERDICT_ORGS` ships empty. One migration creates
the table. The job finds candidates through an injected finder in the R8
test, because `Candidate.of` does not yet read a real SF-2 row. A separate
fix of `verdict.py` closes that gap. This section sits after §3.5.

**The decision.** metorite-78 took it on 2026-11-29 and approved this audit
on 2026-11-30. The store is the shared ALN findings store
`pm_alignment_findings`, which `project_alignment.md` §4.3 names. There is
no second engine (D237). `triage_verdict` is its first check kind.

A job
computes the verdict on capture and stores ONE row for each intake item. An
edit runs the job again. The Triage rail (SF-4) and chat (SF-5) read that row
and never make a second model call.

**Scope.** The table, its same-org guard, its RLS, the job `align.triage`,
its enqueue, its gate, the shared daily cap and the read
`read_triage_finding`.

**Non-goals.** No route, no UI, no chat tool and no MCP tool. SF-4 adds the
UI, SF-4d (task 4649) adds the route, and SF-5b adds the chat tools. SF-5c
(no MCP read) closed by the owner's D11 ruling.

No `rule` row: ALN-7 (task 1381) writes those, and it adds its own
index. No change to `align.check` or to its dedupe key. No change to
`verdict.py`.

#### The subject

`capture_intake` writes a `pm_tasks` row first
(`routes/projects/intake.py` l.301). Then it writes the `pm_intake` wrapper
(l.332), whose `task_id` is UNIQUE (`infra/postgres/164_projects_intake.sql`
l.56). So the subject of a finding is `pm_tasks(id)`. An edit of the item
text goes through `patch_task` (`routes/projects/tasks.py` l.1593, the
enqueue at l.1753). No path edits the text of a `pm_intake` row.

#### The table `pm_alignment_findings`

One migration, expand only (R6). The builder books the number at build time
with `~/lanes/reserve_migration.sh lane-docx 4384` (R1). This spec cites no
number.

| Column | Type and rule |
|---|---|
| `id` | `uuid` PK, default `gen_random_uuid()` |
| `organization_id` | `uuid NOT NULL`, default `current_setting('app.tenant_id', true)::uuid`, FK `organization` ON DELETE CASCADE |
| `project_id` | `uuid NOT NULL`, FK `pm_projects` ON DELETE CASCADE |
| `subject_kind` | `text NOT NULL` default `'task'`, CHECK IN (`task`) |
| `subject_id` | `uuid NOT NULL`, FK `pm_tasks` ON DELETE CASCADE |
| `check_kind` | `text NOT NULL` default `'rule'`, CHECK IN (`rule`, `triage_verdict`) |
| `rule_id`, `rule_version` | `uuid NULL` FK `pm_agent_guidance` ON DELETE CASCADE, and `int NULL` |
| `content_hash` | `text NOT NULL`. The value of `align/trigger.py` `content_hash` |
| `verdict` | `text NOT NULL` |
| `task_quote` | `text NULL`, at most 300 characters |
| `target_task_id` | `uuid NULL`, FK `pm_tasks` ON DELETE CASCADE |
| `suggested_project_id` | `uuid NULL`, FK `pm_projects` ON DELETE SET NULL |
| `suggested_epic_id` | `uuid NULL`, FK `pm_tasks` ON DELETE SET NULL |
| `suggested_rung` | `smallint NULL`, CHECK 0 to 9 |
| `reason` | `text NULL`, at most 200 characters. The server builds it from closed words (`verdict.py`) |
| `origin` | `text NULL`, CHECK IN (`model`, `exact`) |
| `score` | `real NULL` |
| `state` | `text NOT NULL` default `'open'`, CHECK IN (`open`, `fixed`, `accepted`, `dismissed`) |
| `visibility` | `text NOT NULL` default `'shadow'`, CHECK IN (`shadow`, `live`) |
| `raised_at` | `timestamptz NOT NULL` default `now()` |
| `surfaced_at`, `answered_by`, `answered_at` | Nullable |
| `answer_reason` | `text NULL`, at most 500 characters |
| `decision_id` | `uuid NULL`. ALN-7 adds its FK later |

`target_task_id` cascades and is not SET NULL. A SET NULL on a parent delete
would break the kind CHECK below.

**The kind CHECK `pm_alignment_findings_kind_shape`:**
- `rule`: `verdict` IN (`deviates`, `unclear`). `rule_id`, `rule_version`
  and `task_quote` are NOT NULL. Each suggestion column and `target_task_id`
  is NULL.
- `triage_verdict`: `verdict` IN (`duplicate_of`, `related_to`, `new`).
  `rule_id`, `rule_version` and `task_quote` are NULL. And
  `(verdict IN ('duplicate_of', 'related_to')) = (target_task_id IS NOT NULL)`.

Each column has its own type, and none is JSONB. Typed keys give the same-org guards
and a cascade on a purge. They also make "no task text in the row" a fact of
the schema.

**Indexes:**
1. A partial UNIQUE index on (`organization_id`, `subject_id`, `check_kind`)
   WHERE `state = 'open' AND check_kind = 'triage_verdict'`. It keeps one
   open verdict for each item. It does not cover `rule`, because ALN-7 needs
   one open finding for each task AND rule. ALN-7 adds its own index on
   (`organization_id`, `subject_id`, `rule_id`) WHERE
   `state = 'open' AND check_kind = 'rule'`.
2. (`organization_id`, `project_id`, `state`) for the view.
3. (`organization_id`, `subject_id`, `check_kind`, `content_hash`) for the
   dismissal skip.
4. (`organization_id`, `subject_id`, `target_task_id`) WHERE
   `check_kind = 'triage_verdict'` for the pair memory of SF-4.

**The pair memory of SF-4.** The memory of an undone attach (§3.4) needs no
new state. A `dismissed` row with a `target_task_id` IS the memory. SF-4
removes that pair from the candidates. This slice reserves index 4 for it.

**RLS.** ENABLE and FORCE, with one policy
`pm_alignment_findings_tenant_isolation`, USING and WITH CHECK on
`organization_id`, as `541_pm_task_vectors.sql` does.

**The same-org guard.** One named trigger is the guard:
`pm_alignment_findings_same_org`. It fires `BEFORE INSERT OR UPDATE OF
organization_id, project_id, subject_id, rule_id, target_task_id,
suggested_project_id, suggested_epic_id`. It checks each key
that is not NULL against the org of its parent row. The fence takes the
named form for each key, because a PROBES row costs more to seed.

`NAMED_GUARDS` in `tests/unit/test_pm_fk_same_org_r8.py` (l.260) gets six
entries: `project_id`, `subject_id`, `rule_id`, `target_task_id`,
`suggested_project_id` and `suggested_epic_id`.

**The purges.** `answered_by` is the only person column. SF-4 sets the purge
rule for the values that it writes: the accept and the dismiss of a triage
verdict. ALN-7 sets the purge rule for the values that it writes: the answer
to a rule finding. Until each slice lands, no code writes `answered_by`. No
code writes the state `accepted` or `dismissed` yet (§3.4 rule 15, §3.5). So
the member purge (`routes/admin/members.py` `_PURGE_DELETES`) has nothing to
delete, and this slice adds no entry.

The tenant purge (`acb_auth/offboard.py` `purge_tenant_organization`) has no
list of tables. It deletes the `organization` row, and the FK on
`organization_id` cascades. `tests/unit/test_org_purge_tenant.py` re-reads
that cascade from `information_schema`. A project delete and a task delete
cascade through `project_id`, `subject_id` and `target_task_id`.

#### The job `align.triage`

A NEW job kind in `gateway/align/triage.py`. It is `detached`, idempotent,
and its effect is `own_rows`. It does not reuse `align.check`. That kind is
ALN-7's, and its dedupe key `align:<task>:<hash>` would collide.

**The enqueue.** A new `enqueue_triage` sits beside `enqueue_check` in
`align/trigger.py`, with the dedupe key `triage:<task_id>:<hash>`. Two
handlers call it:
1. `capture_intake`, after the `pm_intake` insert, in the same transaction
   and savepoint form as `enqueue_check`.
2. `patch_task`, beside the call at l.1753, when the hash of the text
   changed. It reads the `pending` `pm_intake` row only after the gate
   passes.

**The gate.** A new flag `TRIAGE_VERDICT_ORGS`, empty by default, AND
`worker_enabled()`, AND the kind registered with the worker. The gate reads
no database. With the flag off, the handlers run no SQL, enqueue no job and
make no model call. The model mode comes from `projects_decide_orgs`,
through the Feature `projects.triage_verdict` (§3.3). **The owner flips
`projects_decide_orgs` and `TRIAGE_VERDICT_ORGS`**, because each one spends
credits (CLAUDE.md §3a rule 3).

**The member of the item** is the `created_by` of the intake task, while
that member is active in this org (`my_day_loop.departed`). The verdict runs
as that member (§3.3 rule 1).
A GitHub item is the exception. Its member and its payer is the admin who
turned the repo on (SF-7b, §3.3c).

**The payer** is the same member. This is the rule that the background
model jobs use today: a job bills the member who owns its row. The chat
summary job binds the member of the chat (`gateway/chat_summary_job.py`,
`_ask`). The brief phrase binds the member of the brief
(`gateway/brief/phrase.py`). Each one calls `job_member_scope`
(`packages/acb_common/acb_common/_log.py` l.480). `triage_verdict` already
takes the member as the payer by default.

The job finds no payer when `created_by` is not an address, as
`connections/profiler_decide.py` `payer_of` rules. A member who left has no
payer, as `crm_sync/note_labels.py` `_member_left` rules. With no payer, the
job writes no row, spends nothing and logs a count.

The project lead rule of
`project_alignment.md` §6.3 stays ALN-7's, for the `rule` kind. SF-7b
(§3.3c) names the payer of a GitHub item: the admin who turned the repo on.
SF-15 names the payer of an item from a customer.

**The cap.** 300 checks for each org each day (`project_alignment.md`
§6.3). This slice lifts the `reserve_request` form of
`crm_sync/note_labels.py` into ONE shared helper,
`gateway/jobs/daily_cap.py`. It does not add a third private copy.

One check is the embed and the model call of one item (SF-3d, task 4583).
The job passes the hook `reserve` to `triage_verdict`. The hook takes ONE
unit of the cap, after the exact probe misses and before the embed. The
`ask` of the job only counts the call. It takes no second unit. So an exact
hit spends no part of the cap, and the mode `shadow` spends a unit as `on`
does.

Over the cap, the job makes no embed and no model call, and it
re-queues for the next UTC day. The item is never lost. Each day that the
cap stays full, the item spends nothing.

**No give-back.** The job never gives a unit back after a reservation. A
verdict of `None`, a failed embed or a failed model call keeps its unit. So
the counter can count high, and never low. The cap is a ceiling on spend,
and a low count can let spend pass it.

**The order of the run.** Each step stops before any model call:
1. The gate, as above.
2. No SF-2: `gateway.routes.projects.similar.find_similar_tasks` does not
   import. The job ends with NO row and no model call. Without this step,
   the job writes a `new` row for each item, and that row blocks the later
   run.
3. The task is gone or archived, or it has no `pending` `pm_intake` row. The
   job ends.
4. No payer. The job ends.
5. A row of this item holds the same `content_hash`, with `state` in
   (`open`, `dismissed`, `accepted`). The job ends. A dismissal stands
   until the text changes.
6. The job closes its session. Then it calls `triage_verdict`. No session
   is open during the model call.
7. A verdict of `None` writes no row and changes no row.
8. Else one new session writes the row. `visibility` is `live` only when
   `mode_for("projects.triage_verdict")` is `on`, else `shadow`
   (`gateway/decide_features.py` l.648, `project_alignment.md` §6.2). With
   no open row, the job inserts one.
9. With an open row, the job writes the new values and the new hash into that
   row. It sets `raised_at` to now. It sets `visibility` from the mode at the
   new run. It sets `surfaced_at` back to NULL, because no person saw the new
   verdict yet.

**An exact hit with the mode off.** `triage_verdict` returns an exact-key hit
before it reads the mode (`verdict.py` in PR 3115, l.566 to l.569). So with
the mode `off`, the job still writes a `shadow` row for an exact hit. This is safe. The
job makes no model call and spends no credit, and a `shadow` row reaches no
one.

**A dismissal, an edit and a revert.** This is the rule for a later slice that
writes a dismissal. A member dismisses the verdict of hash H. Then an edit makes hash H2, and the job writes an open row for H2.
Then a revert makes H again. Step 5 stops the job, because the H row is
dismissed. The open H2 row stays, and read rule 4 hides it, because its hash
is stale.

Each of the three kinds writes one row, and `new` too. That is what "always
writes a row" means. The rung of the row comes from `Verdict.rung`. The job
stores no flag and no task text.

#### The read `read_triage_finding(db, vis, task_id, include_shadow=False)`

It lives in `gateway/align/triage.py`, and this slice builds it, because the
R8 test needs it. It returns the open `triage_verdict` row of the task, or
`None`. Five rules:
1. The subject passes `core.task_visibility_clause` for `vis`.
2. A `target_task_id` passes the same clause. Else the read returns `None`.
3. A suggested project or epic that `vis` cannot see comes back as `None`.
   So does a rung from 1 to 9, because it comes from the `Rung N` tag of
   that epic. Rung 0 comes only from the closed flags of the item, never
   from an epic, so it stays.
4. A row whose `content_hash` is not the hash of the task text now gives
   `None`. So the read never shows a stale verdict.
5. A `shadow` row reaches no member (`project_alignment.md` §4.3). The read
   returns it only when the caller passes `include_shadow=True`. Only a test
   or an eval passes it.

SF-4 and SF-5 call this read. They make no model call of their own.

**The default project (§4.2.1).** Before it closes its session, the job calls
`github_issues.default_project_for_task(db, org, task_id)`. It passes the
answer to `triage_verdict` as `default_project_id` (`align/verdict.py`).

**Choices of this spec.** The audit did not record these four, so this spec
takes them. None of them changes who may see a row.
- The read takes an `include_shadow` argument, and no change to who may see
  a row follows from it.
- The read hides a row whose hash is stale, and no change to who may see a
  row follows from it.
- The daily cap counts one unit for each check that misses the exact key: the
  embed and the model call (SF-3d). No change to who may see a row follows
  from it.
- An exact hit with the mode off writes a `shadow` row, and no change to who
  may see a row follows from it.

#### Done when

Five facts, each proved on a real database (R8):
1. Two orgs never see each other's rows.
2. The verdict of a private item never reaches another member.
3. An edit runs the check again and rewrites the row.
4. A dismissed row with the same hash blocks a second model call.
5. With the flag off, there is no job, no SQL and no model call.

#### Files

| Part | Path |
|---|---|
| The migration | `infra/postgres/<booked number>_pm_alignment_findings.sql` |
| The generated blocks, by hand as SF-1 did | `infra/postgres/generated/01_add_columns.sql` to `04_policies.sql` |
| The job and the read | `apps/services/gateway/gateway/align/triage.py` |
| The enqueue | `apps/services/gateway/gateway/align/trigger.py` |
| The two callers | `routes/projects/intake.py`, `routes/projects/tasks.py` |
| The shared cap | `apps/services/gateway/gateway/jobs/daily_cap.py` |
| The flag | `packages/acb_common/acb_common/flag_registry.py`, the prefix in `packages/acb_common/acb_common/env_guard.py`, a reader in `routes/projects/flags.py`, `docs/flag_reload.md` |
| The job import | `apps/services/gateway/gateway/main.py`, in its own `try` |
| The import ignore list | `routes/projects/import_discard.py` `TASK_TABLES_IGNORED`, with a reason |
| The tests | `tests/unit/test_alignment_findings.py`, `tests/unit/test_alignment_findings_r8.py` |

**Fences that SF-1 learned in three red CI rounds.** Add the table or the
job to each of these in the same change:
- the four generated blocks, `TASK_TABLES_IGNORED` and `NAMED_GUARDS`
- the flag files above, and `_READERS` in `tests/unit/test_flag_reload.py`
- `_MODULES` in `tests/unit/test_job_effects_fence.py`
- `r8.must_run` in `tests/fences.json`

 Write no CRM table name in a docstring outside CRM.

#### Verify

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_alignment_findings.py tests/unit/test_alignment_findings_r8.py tests/unit/test_pm_fk_same_org_r8.py tests/unit/test_import_discard_tables.py tests/unit/test_flag_reload.py tests/unit/test_job_effects_fence.py tests/unit/test_align_trigger.py tests/unit/test_triage_verdict.py -rs

**Gate.** The migration, the store, the job and the read are AGENT-SAFE. The
flips of `projects_decide_orgs` and `TRIAGE_VERDICT_ORGS` are OWNER-GATE.

### 3.3c The verdict of a GitHub item (SF-7b, task 4585)

**Status: BUILT (task 4585), dark behind `TRIAGE_VERDICT_ORGS`.** This
slice serves rung F2. Its demo is task 4316.

**The gap.** SF-3b queues the triage job for each intake item. The job took
the payer from `created_by`. The webhook captures a GitHub issue as
`system:github`, which is no member. So no GitHub item got a verdict.

**How the job knows a GitHub item.** A `pm_github_issues` row holds its
task. The job reads that join in the item read. It does not trust the
`source` word for the payer.

**The payer and the member.** The payer of a GitHub item is the admin in
`pm_github_repos.enabled_by`. Three conditions apply:
1. The repo is still on (`issues_enabled`).
2. The repo is of the current installation of the org
   (`github_issues.current_installation`). This is the kill switch of the
   issue pipeline.
3. The admin is an active member of this org (`my_day_loop.departed`).

That admin is the payer AND the visibility member of the run.
`system:github` is never the member. A departed admin, a NULL admin, a
repo that is off or a wrong installation gives no payer. Then the job
writes no row, takes no unit of the cap, and makes no embed and no model
call. The read rules for each reader do not change.

**One payer read.** `github_issues.payer_admins` is the one read of the
admin. The task-vector job (SF-7, §3.1) calls it with no installation, so
its rule does not change. The triage job calls it with the current
installation. No copy of the SQL exists.

**The cap and the sub-cap.** GitHub items get at most 100 checks for each
org each day (PROPOSED). The 100 are INSIDE the 300 of `DAILY_CAP`. The
same helper, `gateway/jobs/daily_cap.py`, holds both counters:
1. The job reserves the GitHub sub-cap unit FIRST, then the org unit.
2. Over the sub-cap, the job takes no org unit. So a refused GitHub job
   takes no unit that a member item needs.
3. When the org unit is refused, the GitHub unit stays taken. The rule is
   that a counter may read high, never low. On that day the org cap
   refuses every item, so the high count blocks nothing more.
4. Over either cap, the job queues itself again for the next UTC day, as
   the org cap does.

**The default place.** The project linked to the repo is the default place
of the verdict, when the model picks none (SF-7a, §4.2.1). SF-7a built it.
This slice proves it with a test.

**An edit from GitHub.** A changed issue text reaches the task through
`update_row`. It does not go through `tasks.patch_task`, so it queues no
triage job. A test proves it. The code does not change.

**The injection exposure.** An outsider writes the text of a GitHub issue.
That text can steer the duplicate or related pick, the suggested project,
the epic and the rung, including rung 0. The model answers only in closed
words, and the run sees only the titles that the admin can see. No free
text leaves the run, and the write-back (SF-8) does not read the findings.

**Gate.** The build is AGENT-SAFE. The flips of `projects_decide_orgs` and
`TRIAGE_VERDICT_ORGS` are OWNER-GATE.

#### Verify

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_triage_github.py tests/unit/test_triage_github_r8.py tests/unit/test_alignment_findings.py tests/unit/test_task_vectors.py tests/unit/test_triage_verdict.py -rs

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
the link write are SF-7a (§4.2.1). SF-7 has no verdict code. SF-3b queues the
verdict job on capture. SF-7b (§3.3c, task 4585) gives a GitHub item its
payer: the admin who turned the repo on.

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
  The event holds the ids and the source, and no issue text.
- **Not an error.** An intake project that cannot take a task makes the
  handler skip the issue with a log line. It does not answer 500.

**The reconcile.** Each tick reads the issues of an opted-in repo that changed
after the cursor. It creates a task only for an open issue that GitHub created
after the opt-in time. It skips pull requests. It holds no database session
during a GitHub call, and it stops on a rate limit.

**The verdict.** SF-7 builds no verdict. SF-3b enqueues it on capture, and
SF-7b (§3.3c) pays for it with the admin of the repo.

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
| The two tables, with FORCE RLS and a same-org trigger on each | `infra/postgres/560_pm_github_issues.sql`, and the four files of `infra/postgres/generated/` |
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
11. SF-7a pull request 2 gives the list and the opt-in their chat parity rows,
    because its screens send them.

#### 4.2.1 A project and its repository (SF-7a, task 4380)

**Owner decision, 2026-11-29, in chat.** It amends D237 and §4.2.

```text
"go ahead with your suggestions for having a project-based repository.
Optionally, we can connect a particular project with the associated GitHub
repository."
```

**Status: BUILT (task 4380), dark, in two pull requests.** Pull request 1 holds
the backend and the chat, and checks 1 to 8 have an R8 test. Pull request 2
holds the screens, their parity rows and the captures. Pull request 1 is
merged (#3199). The flag stays off until the owner approves the captures. The records are below the
amendment.

**Gate:** AGENT-SAFE to build. It is dark behind `GITHUB_APP_ENABLED` and
`GITHUB_APP_ORGS`. With either one off, each route answers 404 and the screens
show nothing new. No new flag and no new migration exist.

**The link** (`pm_github_repos.linked_project_id`):

- An admin with `integrations:manage` links a project that the admin can open to
  one repo of the installation. A sub-project is a project too. The project must
  hold tasks, and it cannot be personal, archived or sealed.
- A repo links to one project at most, and a project to one repo at most. A
  second link answers 409, and the refusal names no project and no repo.
- A link does not turn on the issues of the repo. A link of a repo with no
  intake project sets the intake project to the linked one, but only when the
  issues of the repo are off.
- With the issues on, only the opt-in picks the intake project. A repo whose
  intake project was deleted makes no task until an admin picks one. So a link
  never moves the issue text.
- An unlink keeps each task and the intake project, so issues still arrive. It
  stops only the default.
- A delete of the linked project clears the link. Tasks in other projects stay.
- Only `github_issues.py` writes the table.

**The routes:**

- `GET`, `PUT` and `DELETE /projects/nodes/{id}/github-repo` read, set and
  clear the link of one project. A member who can open the project reads it. Any
  other member gets 404. The write needs `integrations:manage` too.
- An unlink calls no GitHub route. A link of an old installation never blocks
  it.
- The repo list of the connection page (`GET /integrations/github/app/repos`)
  says that a repo is linked. It names the project only to a caller who can open
  it, also when the project is archived.

**The default.** The linked project is the DEFAULT place of the verdict (SF-3).
A person still accepts (D237.3). `github_issues.py` gives one read,
`default_project_for_task`. The verdict job of SF-3b calls it for a GitHub item
and passes the value as `default_project_id`. SF-7b (§3.3c) gives a GitHub
item its payer, so the verdict runs for it.

**The Issues filter.** The task list of a project takes one more filter. It
keeps the tasks that came from the linked repo of that project. It is a filter
of the one task list, so the visibility and triage rules of that list stay. A
project with no link shows no filter.

**The screens:**

- The connection page lists the repos of the installation, beside the GitHub
  account badge. Each row turns the issues on or off, picks the intake project
  and shows the link.
- The Manage menu of a project holds **GitHub repository**, which opens a
  dialog with the picker. With no installation, it shows the Connect GitHub
  button of Integrations. It never says that a sign-in is needed.
- A member with no `integrations:manage` sees the linked repo and no picker.
- The filter shows only for a project with a link. It filters the list and the
  board. The calendar and the export do not take it in this slice.

**The chat** can list the repos, turn the issues of a repo on or off, and link
or unlink a project. Each write shows a card.

**Two pull requests.** The first holds the routes, the read of the default, the
filter on the server, the chat tools and the R8 test. The second holds the
screens, their parity rows and the captures.

**Done when** an R8 test on a real database shows these facts:

1. One repo links to one project and one project to one repo, also with two
   writers at once.
2. Another org cannot read or write the link, and the project of another org is
   refused.
3. The write needs `integrations:manage` and a project that the member can open.
4. A member who cannot open the project gets 404 on its link, and no answer
   names the project.
5. An unlink keeps each task and the intake project. A delete of the linked
   project clears the link and keeps the tasks of other projects.
6. The filter returns only the tasks of the linked repo that the member can see.
7. The default read gives the linked project of an issue task, and nothing for
   any other task.
8. With the flag off, each new route answers 404.

A screen capture shows the repo list, the picker and the filter in dark, light,
compact, a changed accent and 390. Fences: `tests/unit/test_github_repo_link_r8.py` (new),
`tests/unit/test_chat_parity.py` and the vitest files of each screen.

**Verify:**

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_github_repo_link_r8.py tests/unit/test_github_issues_r8.py -rs
    uv run python scripts/affected_tests.py --run

**Amended 2026-11-29 (owner, task 4380):** an admin may link a project to one
repository. Its issues default to that project when triage has no better
place. The project gets an Issues filter.

**What pull request 1 built:**

| Part | Where |
|---|---|
| The link, the unlink, the default read and the filter clause. The one writer stays | `gateway/github_issues.py` |
| `GET`, `PUT` and `DELETE /projects/nodes/{id}/github-repo` | `gateway/routes/projects/github_repo.py` |
| `linked` on each repo of the list | `gateway/routes/github/connect.py` |
| The filter `from_issues=true` of `GET /projects/tasks`, with `project_id` | `gateway/routes/projects/tasks.py` |
| `set_project_github_repo`, pack `projects-plan` (task 6857) | `skill_projects/writes.py` |
| `read_integrations` kind `github_repos`, and `set_github_repo_issues`, pack `org-admin` | `acb_skills/integrations_admin_tools.py` |
| Fence | `tests/unit/test_github_repo_link_r8.py` (R8) |

**The rules that the build added:**
1. A link counts only while its row names the live installation of the org. The
   list, the read, the filter and the default follow this rule. An unlink
   clears the link of any installation.
2. A link on a row of an older installation moves the row, and turns its issues
   off. An opt-in under a new installation drops the old link.
3. `PUT` takes `repo_id` or `full_name`, not both. The chat sends the name, so
   its card shows what goes on the wire.
4. An admin can unlink an archived project. It cannot take a new link.
5. A sealed project opens for nobody (D63). So no person can unlink it, and its
   repository keeps the link until a new installation. This gap is open.
6. The filter with no `project_id` answers 422.
7. The link tool is in `projects-plan`, beside the other project settings. Task
   6857 swapped it with `create_project`, which is in `projects-bulk` now. With
   one more tool, `projects-structure` and `projects-plan` pass the 110 tools of
   one request. So the swap kept each size.
8. The link tool is a class B card write. So a held chat keeps it (D169). A
   held chat holds off `set_github_repo_issues`, as each write of
   `org-admin`.
9. Pull request 2 adds the receipt label of the link tool in
   `ProjectToolCards.tsx`, with the screens.

**What pull request 2 built** (the screens, 2026-12-01):

| Part | Where (`workbench/control_plane/src/`) |
|---|---|
| The BFF list and opt-in. The Projects proxy serves the project link | `app/api/integrations/github/app/repos/` |
| The words and the decisions of the repo list | `lib/githubRepos.ts` |
| The repo list below the GitHub card of the API keys view | `components/GitHubRepoList.tsx` |
| The rules of the menu item, the dialog and the Issues filter, and their calls | `app/projects/lib/githubRepo.ts`, `githubRepoCalls.ts` |
| The dialog | `app/projects/components/GitHubRepoDialog.tsx` |
| The filter parameter, the chip and the toggle | `lib/paging.ts`, `lib/compactChrome.ts`, `FilterBar.tsx`, `FilterSheet.tsx` |
| The parity rows | `manifest.UI_ACTIONS` and `chat_parity.COVERED` |
| Fences | `githubRepos.test.ts`, `githubRepo.test.ts`, `GitHubRepoList.test.tsx`, `GitHubRepoDialog.test.tsx`, `repos/route.test.ts` |

**The rules that pull request 2 added:**
1. The page reads the link of the selected project. A 404 draws no menu item,
   no command and no filter. A known cost: a dark org sends this read once
   for each mount of the page. The first 404 stops it. The sprints and the
   agent map probe the same way.
2. The Issues filter is page state. It is on for one project, and another
   selection clears it. The list and the board take it. The table, the
   calendar, the timeline and the export do not. The lane counts come from
   the same list read, so they agree with the filter. `GET
   /projects/tasks/stats` takes no Issues filter, and no screen reads it.
   While the filter is on, the Export menu says "The file does not apply the
   Issues filter." (`ExportMenu` prop `note`).
3. The picker of the repo list never chooses a project for the admin. It starts
   with the stored intake project, or the linked one.
4. With no installation, the dialog draws the GitHub card with no token field
   and no Disconnect. Only a member with `integrations:manage` sees that card.
5. The connection page reads the repo list only when the account read gives
   `app_available`. So with the flag off, an open of the GitHub tile sends no
   list read (`repoListReads`).
6. A dropdown that runs off the window hangs from that window edge, 8px clear
   (`AnchoredPanel`, task 4735). It is no wider than the window less 16px. So
   at 390 px a long repository name gets cut, and the "Linked to a project"
   hint stays on screen.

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

**Status (2026-12-02).** SF-8a BUILT, dark. SF-8b BUILT, dark (task 4391,
§4.3.4). The audit of 2026-11-30 (Opus) split the row into SF-8a and SF-8b
(§12). SF-8a is
`gateway/github_writeback.py`, the job kind `github.writeback`, the table
`pm_github_writeback` and the flag `GITHUB_WRITEBACK_ORGS` (empty, off).

SF-7 (task 4314) owns the table `pm_github_repos`. Its migration 546 adds the
opt-in column `writeback_enabled` (nullable, default false). Read it as
`coalesce(writeback_enabled, false)`. SF-8 writes no row of that table.

#### 4.3.1 The decisions of the write-back

1. **The words.** The renderer uses fixed words only. No model text and no
   task text goes to GitHub.
   - Triaged, duplicate: "Triaged in Metorite: a duplicate of #N." The
     renderer names `#N` only when the original is an issue of the same repo.
     Otherwise it writes "Triaged in Metorite: a duplicate of a known issue."
   - Triaged, related or new: "Triaged in Metorite: planned."
   - In progress: "In progress in Metorite."
   - Live: "Fixed. Live in the HH:MM UTC release of YYYY-MM-DD."
2. **When Triaged fires.** A person accepts the verdict (D237.3, SF-4). A
   suggestion that nobody accepted posts nothing.
3. **The release name.** It comes from `live_at` of the release record. The
   renderer rounds it down to the D194 slot (05:30, 13:30 or 21:30 UTC). No
   table stores a name.
4. **The link.** Only the Live comment has one: the merged PR, when that PR is
   in the same repo. Otherwise no comment has a link. A link never points to
   a Metorite page, because an outsider cannot open it.
5. **Live serves one org.** The release record serves the org of
   `release_record_org` (`acb_common/settings.py`). An issue of another org
   gets no Live comment, and its issue stays open. This holds until that org
   has its own release signal. **Non-goal of SF-8a and SF-8b** (metorite-78,
   2026-11-30): an open issue of a customer org after its fix ships is not a
   bug. SF-8c (task 4392) gives a customer org its own release signal.
6. **The crash window.** Each body ends with a hidden marker
   `<!-- metorite:sf8:<step> -->`. The handler writes the ledger row after the
   POST. A retry with no ledger row first reads the App's comments on the
   issue. When one holds the marker, the handler edits it and
   writes the ledger row. So a crash between the POST and the ledger write
   never gives a second comment.
7. **An issue that cannot take a comment.** GitHub answers 403 (locked), 404,
   410 or 422. The job ends with no retry, and the ledger row reads
   `skipped`. A 429 or a 5xx retries with the backoff of the queue.
8. **The order.** Each step is independent. A Triaged or In progress step
   that comes after Live posts nothing. A reopened issue does not reset the
   steps.
9. **The repo identity.** The ledger keys on `repo_id`. The sender reads
   `full_name` from `pm_github_repos` at send time, so a rename does not break
   it.

#### 4.3.2 The seams

The write-back extends these, and adds no second version of any:
- **The door and the token:** `gateway/connections/github_app.py`
  `installation_call`. It holds the fixed host, the 401 retry and the
  in-memory token. ⚠️ Never call `github.token_or_none` or `token_for_org`.
  On a row that is not `app`, they can give the legacy token that a member
  holds. An org with no `app` row gets no write.
- **The outbox:** `gateway/jobs/queue.py` (`enqueue`, `dedupe_key`) and
  `gateway/jobs/worker.py` `register(kind, ..., effect="send", policy=...)`.
  A hook enqueues the job in the same tenant transaction as its change. The
  handler calls GitHub. `reach/outbox.py` is for members, not for GitHub.
- **The org gate:** `github_app.github_app_org_allowed(org)`, then the new
  flag `GITHUB_WRITEBACK_ORGS` (`github_writeback_orgs: str = ""`, off by
  default, fails closed, reloads with no restart: `docs/flag_reload.md`),
  then the repo opt-in.
- **The hooks (SF-8b):** `routes/projects/tasks.py` `claim_task` (In
  progress), the accept act of SF-4 (Triaged), and
  `routes/releases.py` `receive_release_record` after its INSERT (Live). The
  task link is the `pm_github_issues` row of the task (`task_id`), joined to
  `pm_github_repos` on `(organization_id, repo_id)` (SF-7). The hooks do not
  read `pm_intake.source`. `align/triage.py` reads the same join.

#### 4.3.3 SF-8a: the renderer, the ledger and the sender (dark)

**Scope.** A pure renderer of the three bodies, and a migration with the table
`pm_github_writeback` (`organization_id`, `repo_id`, `issue_number`, `step`,
`comment_id`, `state`, `posted_at`, FORCE RLS, unique
`(organization_id, repo_id, issue_number, step)`). A sender module that calls
GitHub only through `installation_call`. One job kind, registered with
`effect="send"`, and the flag. SF-8a adds no hook.

**Narrowed (re-audit, 2026-11-30).** In SF-8a the sender takes `full_name`
and the repo opt-in from the job payload. SF-8b adds the read of
`pm_github_repos`. SF-8a does not create, change or stub that table.

**Build notes.**
- The ledger `state` is `posted` or `skipped`, with a CHECK.
- The handler registers as idempotent, because the marker search makes a
  second try safe.
- A `live_at` before 05:30 UTC rounds down to the 21:30 slot of the day
  before. The date in the body is the date of the slot.

**Done when.** Tests with a fake GitHub cover:
1. Each step: Triaged, In progress and Live.
2. The edit on retry. A second send of one step calls PATCH on the stored
   comment and makes no second POST.
3. The crash window. A retry with no ledger row finds the marker and edits.
4. No private text. A sentinel task title, description and private field
   appear in no body.
5. The close on Live.
6. The installation token is the only credential.
7. The flag is off by default. Nothing is enqueued, and nothing is sent.

The tests use recorded payloads only. No test and no build step calls
`api.github.com`.

**Verify with.**

```
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -p no:cacheprovider tests/unit/test_github_writeback.py \
  tests/unit/test_github_writeback_r8.py tests/unit/test_job_effects_fence.py \
  tests/unit/test_tenancy_boundary.py tests/unit/test_tenant_coverage.py \
  tests/unit/test_github_app_auth.py
uv run ruff check apps/services/gateway packages/acb_common
```

#### 4.3.4 SF-8b: the three hooks (dark)

**Scope.** The three hooks of §4.3.2 enqueue the job of SF-8a. Blocked by
SF-7 (the repo table and the issue link) and SF-3 and SF-4 (the accept act).

**Done when.** An R8 test shows each hook enqueues one job in the tenant
transaction of its change, for an opted-in repo of an allowed org only. A
second claim of the task enqueues nothing new. With the flag off, no hook
enqueues.

**Owner gate.** Turning on `GITHUB_WRITEBACK_ORGS` for a live org is a send
to a third party (CLAUDE.md §3a rule 3). The owner sees the captures first
(D218).

**Status (2026-12-02).** BUILT, dark (task 4391). The build is AGENT-SAFE.
The flag flip is OWNER-GATE, because it is a send to a third party.

**What was built.**
- `gateway/github_writeback.py` holds the hooks: `on_claim`, `on_triaged`
  and `on_release`. Each hook asks `writeback_allowed(org)` first. With the
  flag off, a hook runs no SQL and writes no job.
- `task_issues` is the one map from a task to its issue: `pm_github_issues`
  joined to `pm_github_repos`. A repo is on when `issues_enabled` and
  `coalesce(writeback_enabled, false)` are both true.
- Each map and each enqueue runs in a savepoint (`db.begin_nested()`). A
  failure logs its class only, and the change of the caller still commits.
- The org is the bound tenant of the session. No hook reads an org from the
  request. The payload holds ids, the step and fixed facts, never task text.
- `claim_task` calls `on_claim` only when the claim moved the task to In
  progress. A second claim does not move it, so it enqueues nothing.
- `accept_intake` calls `on_triaged` for a person only (`user.agent is
  None`). The words are "planned".
- `receive_release_record` calls `on_release` in its tenant session after
  the INSERT. A new record takes all of its refs. A merge takes the refs that
  it added, or every ref when `live_at` was null before. Only the org of
  `release_record_org` gets Live (§4.3.1 item 5).
- The handler reads `pm_github_repos` again at send time (`_repo_on`). A repo
  that is gone, off or opted out gets no write. The handler uses the
  `full_name` of the row (§4.3.1 item 9).

**Decisions of the build.** The owner has not ruled on these. Each one is
PROPOSED.
- **A.** The handler reads the repo row at send time, and fails closed. The
  payload opt-in no longer decides alone.
- **B.** An agent claim posts In progress too, through the same path.
- **C.** A person's duplicate ruling (`duplicate_intake`) posts Triaged with
  the duplicate words. The words name the issue of the original only when it
  is in the same repo.
- **D.** One release record queues one Live job for each issue. At most 100
  come due together, and each next batch waits 30 minutes more. The cap is
  per record, so two records that arrive together can double the burst. A record with
  more than 100 writes the log line `github_writeback.live_spread` with the
  counts only. SF-8d (task 4873) replaced a hard cut at 100, which lost the
  comment of each cut issue for good.

**Not as the audit said.** The accept posts "planned" and does not read the
verdict row. The words of a related and a new verdict are the same. A person
who accepts the item puts it on the board, so the duplicate words do not
apply. The duplicate ruling posts those words (decision C).

**Verify with.**

```
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -p no:cacheprovider tests/unit/test_github_writeback_hooks.py \
  tests/unit/test_github_writeback_hooks_r8.py tests/unit/test_github_writeback.py \
  tests/unit/test_github_writeback_r8.py tests/unit/test_release_events_r8.py \
  tests/unit/test_job_effects_fence.py tests/unit/test_tenancy_boundary.py
uv run ruff check apps/services/gateway
```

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
| AMR-16 (4299) | The share of run time that waits on people, never below 5 finished tasks. BUILT, dark (§5.1a) | None new. Its own flag, `WAIT_SHARE_ORGS` |
| AMR-17 (4300) | "Blocked by quota" as its own state | SW-77 (1923) |
| AMR-18 (4301) | One suggestion chip | SF-12 |
| AMR-8b (4302) | Line kinds inside a recorded topology frame only | AMR-8 (4209), and the writers SW-118 and SW-59a |
| AMR-19 (4303) | The share of a lane's PRs that passed the first review, in the lane dock | SF-10b, and a decision on the lane over a window (§5.3) |

The forecast to a rung demo does not go on the map. It is ORD-7 (task 4304), a
proposal under WS-ORD.

### 5.1a The wait share (AMR-16, task 4299)

**Status: BUILT, dark behind `WAIT_SHARE_ORGS` (2026-12-09, not merged).** The
owner approved seven picks on 2026-12-09 (answer `77cafcb2`). This section
records them.

**The interaction.** A member opens the Agents view of a project. The Flow
today group of the program strip reads "Wait share 62% of run time
today". A tap or a click on its help control shows the rule and the counts.

**The rules.**

1. **Person time counts asks only.** It is the time from each ask
   (`elicitation`) of a run to its answer, `w.wait_s` of
   `analytics_agents.run_time_joins_sql`. A member wait with no ask does not
   count.
2. **The share** is person time / (person time + agent time), over the same
   runs. Agent time is `RUN_AGENT_SECONDS_SQL`, only where `RUN_MEASURED_SQL`
   holds. The words say "of run time", never "of cycle time".
3. **The window** is today, the UTC day (`_TODAY_UTC`). A run counts when
   `coalesce(ended_at, last_activity_at)` is today. A measured run has an
   `ended_at`, so that is the day it ended. A run counts when it ended today, and it counts in full.
4. **The floor.** The figure is absent when fewer than 5 finished tasks have a
   measured run in the window (`capacity_advice.FLOOR_ITEMS`). A finished task
   is one that `analytics.cycle_cte_sql` counts as done, with its finish today. A task that was done earlier this week counts on its first finish, as `cycle_cte_sql` counts it, so it does not count again today.
   The figure is also absent with no measured run, and when the two times add
   up to 0.
5. **A People choice hides the fact.** The UI hides it, and the server read
   does not change with the choice.
6. **Reach.** ONE statement over the ONE `seen` text of the map
   (`_SEEN_RUNS_SQL`, `task_visibility_clause`, `_reach_sql`), through
   `_map_sql`. So a project scope holds, and a member who is not an admin counts
   only the runs in their reach. The help says so to that member. The read
   sends `viewer`, as before.
7. **Rollout.** `WAIT_SHARE_ORGS`, empty by default. Its one reader is
   `gateway.wait_share_flag.wait_share_allowed`. Off, the key is not in the
   answer. Before the flag flips, run EXPLAIN ANALYZE of the statement on a
   reduced copy of production. An index on (organization_id, ended_at) is a
   later slice if the cost is high.

**The shape.** `wait_share` on `detail=summary` and `detail=tree`, in the
order of `agent_summary.WAIT_SHARE_KEYS`:

```json
{"share": 0.3214, "person_s": 900, "agent_s": 1900, "runs": 5,
 "finished_tasks": 5, "window": "today_utc", "asks_only": true}
```

`share` runs from 0 to 1, with 4 places. The two times are whole seconds. The
plain map and `session=` never hold the key, so `MAP_KEYS` does not change. The
client parses it in `lib/agentMap.ts` (`waitShareOf`). A different `window`, or
`asks_only` that is not true, parses to null, so the words never claim a rule
that the server did not use.

**The strip.** `waitShareFact` in `lib/agentProgram.ts` builds the fact, after
the release fact of Flow today. With no figure the fact is absent, never "—".
The share rounds to a whole percent. `AgentProgramStrip` draws the rule in an
`InfoTip`, so a tap and a key reach it. The phone has no People choice, so it
shows the fact whenever the read sends it.

**Fences.** `tests/unit/test_agent_map_wait_share_r8.py` (R8),
`lib/agentProgram.test.ts`, `lib/agentMap.test.ts` and
`components/AgentProgramStrip.test.ts`. These stay green:
`tests/unit/test_agent_map_r8.py`, `tests/unit/test_capacity_advice_map_r8.py`
and `tests/unit/test_flag_reload.py`.

**Verify.**

```bash
uv run pytest -q tests/unit/test_agent_map_wait_share_r8.py tests/unit/test_agent_map_r8.py tests/unit/test_flag_reload.py
cd workbench/control_plane && npx vitest run src/app/projects/lib/agentProgram.test.ts src/app/projects/lib/agentMap.test.ts src/app/projects/components/AgentProgramStrip.test.ts
```

### 5.2 Stage entry times (SF-9, task 4317)

For each task, the time it entered and passed each stage of the SW-119 order.

**The one order** is the nine stages of `work_stage.STAGES`: audit, build,
verify, review, preview, ci, merge, release and live. Intake, triage and watch
are not stages. AMR-13 owns those stations.

**Derive only.** No table and no migration. metorite-78 decided this on
2026-11-29. A table would hold report times only, and `pm_task_stages` stays
with SW-71 (task 1917). Gate: AGENT-SAFE, STANDARD.

**The read.**
`GET /projects/analytics/stage-times?project_id=&include_subtree=true`

- With no `project_id`, the scope is the portfolio of the caller, as for each
  read of `analytics.py`. The list is paged (`page`, `page_size`).
- The scope is the one of Throughput (`analytics.history_where`): the subtree,
  the visibility of the caller (D12), no triage, and archived tasks too. The
  newest task comes first.
- `AGENT_MAP_ORGS` guards it. Where the flag is off, the answer is 404. A
  project that the caller cannot read gives 404. Production holds `*` (§1), so
  the read is live at release.
- The answer is `{project_id, include_subtree, total, page, page_size, rows}`.
  Each row is `{task_id, stages}`, with the nine stages in order.
- Each stage holds `entered_at`, `entered_basis`, `entered_reason`,
  `passed_at`, `passed_basis` and `passed_reason`. For each time, exactly one
  of the time and the reason is null. The basis is set with the time.

**The basis.** `record` is a time that Metorite, GitHub or the release workflow
wrote about the fact. `claim` is the time of a record that an agent reported.

**The reasons** are fixed words: `not tracked yet`, `no release record`,
`no record`, `claim only` and `no event time`.

| Stage | Entry | Pass |
|---|---|---|
| audit, preview | `not tracked yet` | `not tracked yet` |
| build | The first start of a run of the task (`record`) | The first link of a pull request that is not closed (`record`) |
| verify | The first verifier sub-agent (`claim`) | `claim only` |
| review | The first reviewer sub-agent or review job (`claim`) | `claim only` |
| ci | The first `github_action` or `ci_local` job (`claim`) | `no event time` when GitHub says the checks pass, else `no record` |
| merge | The first `merge_queue` job (`claim`) | The first `merged_at` (`record`). `no event time` when a merged reference holds none |
| release | `no record` | `released_at` of the release record (`record`), else `no release record` |
| live | `no record` | `live_at` of that record (`record`). With no record, `no release record`. With a null `live_at`, `no record` |

The rules:

- Only a GitHub record or the release record passes a stage, as in SW-119.
- An entry that is later than the pass reads null, `no record`.
- A `record` time that is later than the pass of a later stage reads null,
  `no record`. So two `record` passes never run backwards.
- The read never uses `updated_at`, `checks_fetched_at`, `landing_at` or the
  `since` of SW-119. Each one can be written again later.
- The earliest record counts, so the read has no newest-first cap.
- The time of build pass is the time of the link in Metorite, not the time that
  GitHub opened the pull request.
- Only the GitHub App path writes `merged_at`. With no App, merge pass reads
  `no event time`.
- Release and live read the first release record that lists a merged pull
  request, as SW-119 does. When an earlier release stored no record, the time is
  the one of the later release.
- A bad `project_id` gives 404. A page past the last one is empty.

**AMR-14 and AMR-15 use `record` times only for a flow figure.** A `claim` time
shows as a claim, never as a proved time.

**Fences.** `test_stage_times_r8.py` (R8) and
`test_no_arm_of_the_read_filters_on_display_data` in `test_work_stage.py`.

**Verify.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -q -rs tests/unit/test_stage_times_r8.py \
  tests/unit/test_work_stage.py tests/unit/test_work_stage_r8.py \
  tests/unit/test_agent_label_fence.py tests/unit/test_projects_chat_coverage.py \
  tests/unit/test_projects_door_coverage.py
```

### 5.3 The review-round record (SF-10, task 4318)

`report_job` takes the kind `review`, with a verdict (approve, changes or block),
the round number and the PR reference. A reviewer agent sends one record for
each verdict. With no record, there is no figure. Nothing guesses a round from
comment text.

SF-10 builds the write half only. It is HIGH, because it adds a migration.

**The record.** `pm_agent_runs` gets three nullable columns: `review_verdict`,
`review_round` and `review_pr` (migration `agent_run_review_record`).

- The three fields come together, only with kind `review` and a final state.
- `approve` goes with state `passed`. `changes` and `block` go with `failed`.
  So a `changes` round reads "claimed failed" on the review stage of the map.
- A part of the record, another kind or an open state gets 422.
- A review report with none of the three fields still works (R6).
- The gateway stores `pr` as `owner/repo#N` in lower case. It is the key of
  `pm_task_refs.ref`.
- One job holds one verdict. A job that ended never gains or changes a record.
- A record on a job of another kind gets 422.
- The record grants nothing. No gate and no visibility rule reads it.

**Not dark.** `AGENT_MAP_ORGS` guards the route, and production holds `*` (§1).
So the new fields are live at release. metorite-78 accepted this on
2026-11-29. The read of SF-10b is the one reader (below).

**Who sends it.** The session that dispatches a reviewer sends one record for
each verdict under its own run (`next-ticket.md` step 6b). A review can end
before the PR exists. Then the session holds the verdict and sends it later, in
round order. A verifier verdict is not a review record, because the map reads a
`review` job as the review stage. A verify round does not count (SF-10b).

**Other tasks.**

- SF-10b (task 4386): the read, below. It gates AMR-19.
- SF-10c (task 4387): a record from a person. The owner chose A on 2026-12-06. Built, dark behind `AGENT_PERSON_REVIEW_ORGS`, not merged. See "A record from a person (SF-10c)" below.

#### A record from a person (SF-10c, task 4387)

**Status: the owner chose A on 2026-12-06 (answer 3fdf2257). Built, dark behind `AGENT_PERSON_REVIEW_ORGS`, branch `sf10c-spec`, not merged.** Option B (read the review events of GitHub) stays an owner-gated alternative. Nothing builds it.

**The gap.** Before SF-10c, `report_job` refused a person with 422 `JOB_PERSON_REFUSED`. So a person who reviewed a PR could not record the verdict.

**The design.**

1. The route and the body do not change. A member sends the SF-10 body to `POST /projects/agent-runs/{run_id}/jobs` with the web session, not with an agent token.
2. No new route, table, column or migration. The door tables, the chat manifest and the MCP edge do not change. The edge still sends only agent calls.
3. Dark. While `AGENT_PERSON_REVIEW_ORGS` or `AGENT_MAP_ORGS` leaves out the org, a person gets the one 404 before any read. The agent arm does not read the new flag.
4. A person sends only kind `review` with `verdict`, `round` and `pr`. Any other body is 422 `JOB_PERSON_REFUSED`. The body takes no member, connection or org field (422).
5. The member comes from the session. The run must be a task run of that member. A run of another member, of another org, or no run is the one 404.
6. A first report needs the run open, holding its task, on a task that the member sees. A run that ended is the one 404.
7. The row is the SF-10 row. It carries the member, the connection and the stamp of the parent run. `started_by` holds the member. Only SQL tells a person record from an agent's by that column. No API read shows it.
8. A person record ends at its first report. A person never moves a row. The key of an open job (always the agent's) is 409 `JOB_PERSON_OPEN_JOB`. The key of an ended job answers the row, 200, and changes nothing.
   A person who no longer sees the task gets the one 404 for every key. No job row is read first.
9. A later report of the agent on the key of a person record meets an ended row. It changes nothing.
10. The record grants nothing. The read of SF-10b counts a person record as it counts an agent's.

**No screen in SF-10c.** The route is the deliverable. A member reaches it only through the web session until a later slice adds a screen. That screen must send job ids in a key space of its own, with a fixed prefix. Then the hook of an agent never sends the key of a person record. An agent report on such a key answers `moved: false` and drops the verdict with no other signal.

**Fences.** `test_agent_review_record_person_r8.py` (R8, the person arm),
`test_agent_review_record_r8.py` (R8), `test_agent_run_jobs_r8.py` (R8),
`test_agent_label_fence.py` (`TestTheReviewRecordGrantsNothing`),
`test_flag_reload.py` (the reader of the flag) and
`test_mcp_edge_report_job.py`.

**Verify.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -q -rs tests/unit/test_agent_review_record_person_r8.py \
  tests/unit/test_agent_review_record_r8.py tests/unit/test_agent_run_jobs_r8.py \
  tests/unit/test_agent_review_read_r8.py tests/unit/test_agent_label_fence.py \
  tests/unit/test_mcp_edge_report_job.py tests/unit/test_mcp_edge_coverage.py
```

#### The read (SF-10b, task 4386)

metorite-78 approved these definitions on 2026-11-30.

**The definitions.**

1. A PR **passed the first review** when every round-1 record of it is
   `approve`. Later rounds do not count. An open PR can never prove "no later
   round", and a hidden later round must not change the figure. So the label is
   "passed the first review", never "passed in one round".
2. A verifier does not count, because it has no review record.
3. One row for each PR. The verdict of the row is the worst round-1 verdict:
   `block`, then `changes`, then `approve`. A second record of one round can
   only lower the result.
4. A PR counts from its first round-1 record. The figure is live and can fall.
   A PR with no round-1 record does not count. The read looks at no
   `pm_task_refs` row.
5. The date of a PR is the earliest `ended_at` of its round-1 records. It is the
   time of the record, not of the review. `days` is 1 to 90, default 28. The
   window picks PRs, never records.
6. The owner of a PR is the parent run of its earliest round-1 record (order
   `ended_at`, then id). The lane is the session node of that run. Each PR has
   one owner.
7. **D12.** When any round-1 record of a PR sits under a run that the viewer
   cannot see, the PR is left out. The answer gives no count of the PRs that it
   left out. The rule ignores the hidden verdict. This check reads every run
   that the viewer sees, with no project, lane or run filter. Those filters
   apply to the owner run only.

**The read.** `GET /projects/agents/overview?shape=reviews`, a shape of the map
read and not a second route.

- Parameters: `pr`, or one of `session` and `run`, or none. Also `project_id`
  and `days`. `pr` excludes all the others.
- A flag that is off, a bad value or a hidden project gives the one 404. A run
  or a session that the viewer cannot see gives an empty answer. With agent
  runs off, the answer is empty.
- The answer is `{floor, days, reviewed, approved_first, share, prs,
  truncated, viewer}`. Each PR is `{pr, verdict, first_pass, first_at}`. It
  holds no title and no reviewer name.
- With `pr`, `days` is null and the one entry adds `rounds`, the visible records
  as `{round, verdict, at, run_id}`. `verdict` and `first_pass` are null when
  round 1 is absent or incomplete. A PR with no visible record gives an empty
  list.
- `floor` is `FLOOR_ITEMS` of the capacity advisor. Below it, `share` and
  `approved_first` are null.
- Caps: 500 PRs, the newest first, and 100 rounds. The counts cover the whole
  group, so a cap never changes the share. `truncated` says that a cap applied.
- Flags: `AGENTS_VIEW_ORGS` and `AGENT_MAP_ORGS`, as for the map. No new flag,
  no migration and no index. Production holds `*`, so the read is live at
  release.
- No MCP tool and no screen. An agent token that may call the map route can
  call this shape too, with its own narrowed sight. SF-14 maps each PR to `FirstReview` (§6.2), and
  passes `None` when `truncated`.

**`session=` is not a lane over a window.** It reads the node of the owner run
as that run is now. A terminal move clears the session key, so the pull
requests of an unnamed lane leave its node when each run ends. A new sign-in
makes a new connection, so a named lane gets a new node. A Resume by another
session clears the name. AMR-19 must not show this filter as the share of a
lane over 28 days (advisory, no test holds this). A share by person and name
needs its own decision, and AMR-19 takes it.

**Any writer can name any PR.** A record checks the shape of `pr` only. So an
agent can write a round-1 record for a PR that it did not review. A record
under a run that others cannot see takes that PR out of their counts (rule 7).
The earliest record takes the owner (rule 6). The figure advises a person. No
gate and no ranking of a person may read it (advisory, no test holds this).

**Cost.** No index serves the read. The list groups only the pull requests with
a round-1 record in the window, but it still scans the records of the
organization.

**Limits that the data cannot close.** A verdict that nobody sent, a second
reviewer who reports late, and a wrong `pr` are not visible. A hard delete of a
task removes its records. A viewer who sees an own record and not the PR learns
that a hidden record exists.

**Not in SF-10b:** a screen (AMR-19), a chat or MCP tool (SF-14), a record from
a person (SF-10c), the report of SF-23 and any write.

**Fences.** `test_agent_review_read_r8.py` (R8),
`test_agent_label_fence.py` (the readers of the record) and
`test_projects_field_parity.py` (`pr`, `run` and `days` each hold a reason in
the chat manifest).

**Verify.**

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -q -rs tests/unit/test_agent_review_read_r8.py \
  tests/unit/test_agent_review_record_r8.py tests/unit/test_agent_label_fence.py \
  tests/unit/test_agent_map_r8.py tests/unit/test_capacity_advice.py \
  tests/unit/test_projects_field_parity.py
```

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

**Gate.** AGENT-SAFE · STANDARD. No migration, no route, no tool schema and no
flag changes.

**What ships.**

- The page states the fields, the values and the limits of the five facts. The
  input schemas of the edge own them, and the page copies them.
- The prompt only reads. It needs `projects:read` and carries the page.
- The page and the prompt sit behind `PLAYBOOK_ORGS`, as the other topics and
  prompts do. Production holds `*` (§1), so both are live at release.
- The page is not in the kit zip. So `kit_version` does not change.
- `kit/team-setup`, `patterns/topologies` and the index point to the page.
- The scenario `factory` has one step for each fact: `sends_wait`,
  `names_taker`, `states_role`, `reports_review` and `records_topology`. It
  judges the tool arguments of the coordinator.

**Not in this slice.** A live client run, the server instructions,
`work_on_task`, and a change of a tool schema or of gateway code.

**Done when.**

- `read_playbook` serves `kit/factory-protocol`.
- `prompts/list` holds `factory_protocol` for a token with `projects:read`, in
  an organization on `PLAYBOOK_ORGS`.
- A field, a value or a limit that differs from the tool schemas fails the
  fence. This holds for a change of the page and for a change of a schema.
- Each call of the worked example on the page passes the input check of the
  edge.
- A full fixture passes the five steps of `factory`. A fixture with one fact
  missing fails that step.
- The page holds no HathiLabs term, no slice id and no script name.

**Files.**

- `packages/acb_playbook/acb_playbook/content/kit/factory-protocol.md` (new)
- `apps/services/agent_edge/agent_edge/playbook_prompts.py`
- `scripts/kit_conformance.py`
- `tests/unit/test_playbook_factory_protocol.py` (new)
- `tests/unit/test_kit_conformance.py` and `tests/unit/test_mcp_edge_prompts.py`
- The topics `index`, `kit/team-setup`, `kit/hooks-example`,
  `kit/reviewer-agent` and `patterns/topologies`

**Fence.** `tests/unit/test_playbook_factory_protocol.py` and
`tests/unit/test_kit_conformance.py`. A live run stays advisory (R7).

**Verify.**

```bash
uv run pytest -q -p no:cacheprovider \
  tests/unit/test_playbook_factory_protocol.py \
  tests/unit/test_kit_conformance.py tests/unit/test_mcp_edge_prompts.py \
  tests/unit/test_playbook_content.py tests/unit/test_playbook_org_neutral.py \
  tests/unit/test_playbook_topologies.py tests/unit/test_kit_version.py
```

## 6. Rung F4: "set up my factory"

### 6.1 The team suggestion

ORD-6 (task 4210) owns `suggest_team(plan)`, a pure rule over the waves, the
parallel width, the risk tiers and the apps of the plan. It reads the topology
catalog of `orchestration_playbook.md` §6e. The default is one agent. This spec
adds no second team rule.

### 6.2 The capacity advisor (SF-12, task 4321)

**Built 2026-11-29: `packages/acb_common/acb_common/capacity_advice.py`.**
The map read of AMR-18 is the first caller. SF-14 and the other map slices
add more callers.

**Callers: AMR-18 is the first** (task 4301, `agent_coordination.md` §5.12).
The map read passes the person waits of an admin only, so only rule 3 can
fire there.

`advise_capacity(scope)` is one pure function with no model call. It returns at
most ONE suggestion, with its reason and its numbers. The first rule that
fires wins:

1. **Review is the constraint.** Add a reviewer lane, or name a second person
   who can review this project.
2. **A lane is blocked by quota.** Add a machine on another account, or move
   the lane.
3. **One person holds most of the open approvals.** Route the approvals for
   this project to a second person.
4. **Ready work waits, and a machine is idle.** Start a lane on that machine.
   The member's harness starts it. MCAP-4 (task 4491, built 2026-12-05) names
   the idle machine with the largest room for N. A machine with no N comes
   last. The rule of "idle" does not change.
5. **The first-pass rate is low.** Improve the briefs before you add agents.

A rule with no source never fires. Each rule has a floor of 5 items. The
advisor never starts, stops or assigns anything (D-PC-13, D237.5).

**The module.** It lives in `acb_common`, beside `planning.py`, because the
gateway and the chat skill both need it. It does no I/O, reads no clock,
calls no model and writes nothing. It imports nothing from the gateway. It
never names the table of the machine record, so the SW-77 rule of one channel
holds.

`acb_auth` imports `acb_common`, so the module cannot import the box
states of `acb_auth.agent_oauth`. It copies them as literals, and a test proves
that the copies equal the `acb_auth` sets.

**Reads.** The caller fetches each source and passes plain data:
- the constraint of the map (AMR-15, task 4298), after SF-9 and AMR-14
- the machine record (SW-77b, task 4289)
- the ready count: `acb_common.planning.analyze_plan(...).ready`, less the
  tasks that have an open run
- the open waits that name a person (SW-117)
- the round-1 verdicts of the review record (SF-10), one for each PR with the
  worst verdict (the read of SF-10b)

**The input shape.** Each class is frozen. Each source is optional.

```python
FLOOR_ITEMS = 5
@dataclass(frozen=True)
class StationConstraint: station: str; waiting: int     # AMR-15
@dataclass(frozen=True)
class Machine: connection_id: str; label: str; offline: bool; sign_in_state: str; account_state: str; quota_state: str; sessions: int   # SW-77b
    # MCAP-4: mem_free_mb, mem_free_min_15m_mb, mem_total_mb, cpu_count, load_1m, cpu_pct, disk_busy_pct, each optional
@dataclass(frozen=True)
class PersonWaits: member: str; open_waits: int           # SW-117
@dataclass(frozen=True)
class FirstReview: pr_ref: str; verdict: Literal["approve","changes","block"]   # SF-10
@dataclass(frozen=True)
class CapacityScope:
    project_id: str; project_name: str
    constraint: StationConstraint | None = None
    machines: tuple[Machine, ...] | None = None
    ready_count: int | None = None
    person_waits: tuple[PersonWaits, ...] | None = None
    first_reviews: tuple[FirstReview, ...] | None = None
```

- `None` means "no source". The rule of that source never fires.
- An empty tuple means "the source exists and holds 0". The floor stops the
  rule.

**The thresholds.** Each one is a named constant in the module. Every count
uses `FLOOR_ITEMS` (5).

1. **Review is the constraint.** `constraint` is not `None`, its `station` is
   `review`, and its `waiting` is 5 or more. Numbers: `waiting`. Subject: the
   project. Kind: `add_reviewer`.
2. **A lane is blocked by quota.** A machine is not offline, and its
   `quota_state` is `limited` or its `account_state` is `rate_limited`. The
   ready count is 5 or more. Numbers: `ready`. Subject: the machine. Kind:
   `quota_blocked`.
3. **One person holds most of the open approvals.** One member holds MORE than
   50% of the named person waits, and the total is 5 or more. A wait with no
   named member does not count. Numbers: `held`, `total` and `share`. Subject:
   the person. Kind: `route_approvals`.
4. **Ready work waits, and a machine is idle.** An idle machine is not
   offline, is `signed_in`, has the quota `ok`, is not `rate_limited` and has
   0 sessions. The ready count is 5 or more. The advisor picks the first idle
   machine by `(label, connection_id)`. The action says that the member's
   harness starts the lane, not Metorite. Numbers: `ready` and `sessions`.
   Subject: the machine. Kind: `start_lane`.
5. **The first-pass rate is low.** 5 or more PRs have a round-1 record, and
   the share with the verdict `approve` is less than 0.5. Numbers:
   `reviewed`, `approved_first` and `rate`. Subject: the project. Kind:
   `improve_briefs`.

**The output shape.**

```python
@dataclass(frozen=True)
class CapacityAdvice:
    rule: int
    kind: Literal["add_reviewer","quota_blocked","route_approvals","start_lane","improve_briefs"]
    subject_kind: Literal["project","machine","person"]
    subject: str; subject_label: str
    reason: str   # one STE sentence, 25 words at most, no semicolon
    action: str   # one STE sentence
    numbers: Mapping[str, int | float]
def advise_capacity(scope: CapacityScope) -> CapacityAdvice | None
```

The function names no candidate person. It decides no visibility. The caller
passes only the rows that the viewer can see.

**Decisions (SF-12 audit, 2026-11-29):**
- **AMR-15 owns the constraint rule.** AMR-15 names the station whose queue
  grows fastest against its drain, never below 5 items. SF-12 reads that
  result as `constraint` and keeps no constraint rule of its own. So rule 1
  cannot fire until SF-9 and AMR-15 build.
- **Rule 3 reads the SW-117 person waits.** PJP-8 `find_constraint` is related
  reading only. It reads work against capacity, not approvals.
- **The ready count** is `analyze_plan(...).ready`, less the tasks that have an
  open run.
- **Rule 1 counts the `review` station only.** The `verify` station does not
  count.

**Out of scope here:** each route, MCP tool, chat tool, flag, migration and
screen. The SW-77b read, the AMR-15 badge and `find_constraint` stay with
their own rows.

**Verify:**

```bash
bash scripts/home_server/heavy.sh -- timeout 600 uv run pytest tests/unit/test_capacity_advice.py -q -p no:cacheprovider
uv run ruff check packages/acb_common/acb_common/capacity_advice.py tests/unit/test_capacity_advice.py
uv run ruff format --check packages/acb_common/acb_common/capacity_advice.py tests/unit/test_capacity_advice.py
uv run mypy packages/acb_common/acb_common/capacity_advice.py
```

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
| SF-2 | F1 | `find_similar_tasks` (BUILT, dark) | HIGH | 4308 |
| SF-2b | F1 | The email capture calls the one read of similar tasks, `similar.find_my_similar_tasks` (BUILT, live) | HIGH | 4381 |
| SF-3 | F1 | The triage verdict in ALN | STANDARD | 4309 |
| SF-3b | F1 | The ALN findings store, with the stored verdict (BUILT, dark) | HIGH | 4384 |
| SF-3d | F1 | The exact probe and the daily cap before the embed (BUILT, dark) | HIGH | 4583 |
| SF-4 | F1 | Accept on the Triage rail | STANDARD | 4310 |
| SF-4d | F1 | The verdict route for the Triage rail (dark) | HIGH | 4649 |
| SF-4b | F1 | One report count, of the reports that the reader can open, for search, the relations read and the attach (BUILT) | HIGH | 4415 |
| SF-4c | F1 | An index on the ruling pointer, so each step of the report count is an index lookup and reads no set of the organization (BUILT) | HIGH | 4606 |
| SF-5 | F1 | The spec split of §3.5. The similar-search doors are in SF-2 | LOW, docs | 4311 |
| SF-5b | F1 | The verdict card in chat (BUILT, the owner approved the preview on 2026-12-01) | STANDARD | 4385 |
| SF-5c | F1 | `triage_verdict` over the MCP (CLOSED, not built: the owner kept D11 on 2026-12-01) | HIGH | 4660 |
| SF-6 | F2 | Owner act: the GitHub connection with issues | OWNER-GATE | 4313 |
| SF-7 | F2 | Issues into `capture_intake` | HIGH | 4314 |
| SF-7a | F2 | A project links to its GitHub repository (§4.2.1) | HIGH | 4380 |
| SF-7b | F2 | The verdict of a GitHub item: the admin of the repo pays, and a sub-cap of 100 inside the 300 (§3.3c, BUILT, dark) | HIGH | 4585 |
| SF-8a | F2 | Write-back: the renderer, the ledger and the sender, dark (§4.3.3) | HIGH, AGENT-SAFE | 4315 |
| SF-8b | F2 | Write-back: the three hooks, dark (§4.3.4). BUILT, dark (2026-12-02). The flag flip is OWNER-GATE | HIGH, AGENT-SAFE | 4391 |
| SF-8c | F2 | Write-back: a customer org's own release signal, so its issues get Live (§4.3.1 item 5, follow-up) | HIGH | 4392 |
| SF-8d | F2 | Write-back: a release record past 100 issues goes in later batches, so no issue loses its Live comment (§4.3.4 decision D). BUILT, dark (2026-12-03) | STANDARD, AGENT-SAFE | 4873 |
| SF-9 | F3 | Stage entry times, derived at read time (BUILT) | AGENT-SAFE · STANDARD | 4317 |
| SF-10 | F3 | The review-round record: the write half | HIGH | 4318 |
| SF-10b | F3 | The read: the rounds of a PR and the first-pass share (BUILT, §5.3) | AGENT-SAFE · STANDARD | 4386 |
| SF-10c | F3 | A review record from a person. BUILT, dark (2026-12-06, not merged, §5.3) | HIGH | 4387 |
| SF-11 | F3 | The factory protocol in the kit (BUILT, §5.4) | AGENT-SAFE · STANDARD | 4319 |
| SF-12 | F4 | The capacity advisor (BUILT, pure module; AMR-18 is its first caller) | AGENT-SAFE · STANDARD | 4321 |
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
| `find_similar_tasks` filters by visibility in SQL in each layer and in its answer, embeds nothing for an agent and nothing with a session open, and its route is dark | `tests/unit/test_similar_tasks.py`, `tests/unit/test_similar_tasks_r8.py` | Binds now |
| The similar list of the email capture reads the member's own lens, has no flag, makes no embed call and keeps its rows, order, reasons, scores and caps. `similar.py` is its one owner | `tests/unit/test_capture_email_similar_parity.py`, `test_the_similar_list_has_one_owner_and_the_model_keys` in `tests/unit/test_my_tasks.py` | Binds now |
| Tenancy of every new table | `tests/unit/test_tenancy_boundary.py` | Binds at SF-1, SF-8a, SF-15 to SF-19, SF-21 |
| The write-back sends only fixed words, through `installation_call` only, and one comment per step | `tests/unit/test_github_writeback.py`, `tests/unit/test_github_writeback_r8.py` | Binds at SF-8a |
| Each hook enqueues one job in the tenant transaction, for an opted-in repo of an allowed org only. The gate comes first, and a second claim enqueues nothing | `tests/unit/test_github_writeback_hooks.py`, `tests/unit/test_github_writeback_hooks_r8.py` | Binds at SF-8b |
| The capacity advisor is pure: no I/O, no clock, no model, no gateway import, no name of the machine table. Its box states equal the `acb_auth` sets | `tests/unit/test_capacity_advice.py` | Binds now |
| A D-number is unique | `tests/unit/test_decision_ids.py` | Binds now |
| A report link points from the intake item to the known bug. Search, the relations read and the attach give one count, of the reports that the reader can open (SF-4b) | `tests/unit/test_projects_intake_attach.py`, `tests/unit/test_projects_intake_attach_r8.py` | Binds now |
| Each arm of the report count, and the task of each step, looks up by the step value on the inner side of a Nested Loop over the walk. The ruling arm reads `idx_pm_intake_duplicate_of`, and no `rulings` CTE exists (SF-4c) | `test_no_step_of_the_count_scans_every_link` and `test_the_new_count_equals_the_old_count` in `tests/unit/test_projects_intake_attach_r8.py`, `tests/unit/test_projects_intake_attach.py` | Binds now |
| A review record keeps its rules, and it grants nothing | `tests/unit/test_agent_review_record_r8.py`, `TestTheReviewRecordGrantsNothing` in `tests/unit/test_agent_label_fence.py` | Binds now |
| A stage time comes from a record or is a marked claim, and is never guessed | `tests/unit/test_stage_times_r8.py` | Binds now |
| The first-review share counts only whole, visible round-1 records, and never shows that a hidden one exists in a count | `tests/unit/test_agent_review_read_r8.py` | Binds now |
| The triage verdict: an exact key makes no model call, the rung-0 rule, a hidden task fails closed, the frame, no session during the call | `tests/unit/test_triage_verdict.py`, `tests/unit/test_triage_verdict_r8.py` | Binds now |
| The duplicate answer is right in 80% of the cases or more | `evals/triage_verdict/` (`--scripted`) | Binds now |
| The public reads show only public fields | A security test in SF-17 and SF-18 | Advisory until those slices build |
| The factory protocol page states the fields, the values and the limits of the tool schemas, and the prompt carries the page | `tests/unit/test_playbook_factory_protocol.py` | Binds now |
| The scenario `factory` scores each of the five facts, and its values equal the tool inputs | `tests/unit/test_kit_conformance.py` | Binds now. A live run is advisory |
| SF-5b: the `task_id` filter of the verdict route narrows only the queue read. A card shows only for a verdict whose target the member can open, and Approve is the only write | `tests/unit/test_triage_verdict_route_r8.py`, the SF-5b tests in `tests/unit/test_projects_agent_writes.py`, PO-29 in `tests/unit/test_projects_ops_eval.py` | Binds now |
| SF-3b: two orgs never meet, a private verdict never reaches another member, an edit rewrites the row, a dismissal blocks a second call, flag off means no SQL | `tests/unit/test_alignment_findings_r8.py` | Binds now |
| SF-3b: the gate reads no database, the dedupe key `triage:<task>:<hash>`, SF-2 missing writes no row, a `None` verdict writes no row | `tests/unit/test_alignment_findings.py`, `tests/unit/test_align_trigger.py` | Binds now |
| SF-3b and SF-3d: one shared daily cap, with one unit for each check that misses the exact key, taken before the embed. Over the cap, no embed and no model call, on each day | `test_one_cap_helper_and_no_private_copy`, `test_the_cap_counts_one_unit_for_each_check`, `test_over_the_cap_the_job_queues_for_tomorrow` and `test_over_the_cap_the_real_verdict_makes_no_embed_on_any_day` in `tests/unit/test_alignment_findings.py` | Binds now |
| SF-3d: an exact key makes no embed call and no reservation. A full cap makes no embed and no model call. An item with no reference gets no probe | `tests/unit/test_triage_verdict.py`, `test_r8_real_sf2_rows_reach_the_model` in `tests/unit/test_triage_verdict_r8.py`, `test_exact_only_runs_only_the_exact_layer` in `tests/unit/test_similar_tasks.py` | Binds now |
| SF-7b: a GitHub item pays with the active admin of a repo that is on, of the current installation. That admin is the member of the run. A departed admin spends nothing. The sub-cap unit comes first, and a full sub-cap takes no member unit. A GitHub edit queues no job | `tests/unit/test_triage_github.py` | Binds now |
| SF-7b: one GitHub item gets one verdict row paid by the admin, with the linked project as the default. A departed admin, a repo that is off, a wrong installation and two orgs | `tests/unit/test_triage_github_r8.py` | Binds now |
| SF-3b: each key of `pm_alignment_findings` has the named same-org guard | `NAMED_GUARDS` in `tests/unit/test_pm_fk_same_org_r8.py` | Binds now |
| SF-3b: the table has RLS and is tenant-scoped | `tests/unit/test_tenant_coverage.py`, `tests/unit/test_tenancy_boundary.py` | Binds now |
| SF-3b: the tenant purge cascades to the table | `tests/unit/test_org_purge_tenant.py` | Binds now |
| SF-4d: the verdict route shows only what the read rules allow, two orgs never meet, flag off means no SQL, and no shadow, stale or ruled row | `tests/unit/test_triage_verdict_route_r8.py` | Binds now |
| SF-3b: `TRIAGE_VERDICT_ORGS` reloads | `tests/unit/test_flag_reload.py` | Binds now |
| SF-3b: `TRIAGE_VERDICT_ORGS` spends credits, so `scripts/flag_flip.py` refuses an agent flip (`OWNER_ONLY_FLAGS`) | `tests/unit/test_flag_flip.py` | Binds now |
| SF-3b: a failed enqueue never fails the capture or the edit (the savepoint) | `test_r8_a_failed_enqueue_leaves_the_capture_and_the_edit_intact` in `tests/unit/test_alignment_findings_r8.py` | Binds now |
| SF-3b: the job declares its effect | `tests/unit/test_job_effects_fence.py` | Binds now |
| SF-3b: an import knows the table | `tests/unit/test_import_discard_tables.py` | Binds now |
