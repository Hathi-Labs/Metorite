# Projects App — Master Plan (native project management; ~~ClickUp retirement path~~ **the PM system of record**)

> 🔴 **READ §12 FIRST — 2026-08-24, D52/D53 re-cut this spec's premise.**
> ClickUp is **retired outright, not cut over**: there is no connector, no importer,
> no sync and no coexistence window. **§6's ClickUp binding and the whole of §7's
> migration path are SUPERSEDED** — they describe a staged inversion against an
> external system that no longer exists in this product. §11's parity backlog stays
> valuable as the *record of what parity required*, and its verdicts still stand;
> read it as history, not as a plan. Board row **WS-39**.
> The second half of §12 is the one every reader gets wrong: **Projects is now also
> the store behind the Tasks app** (D53) — `pm_tasks` + `pm_task_personal` are the
> only task store, and `routes/projects/personal.py` is the lens Tasks renders.

> **Product:** Metorite · **Feature:** Projects (the primary work-management
> module, sliced into every other Center) · **Created:** 2026-08-05 · **Updated: 2026-12-29**
> 📋 **LOG PLANNED 2026-12-29** (§3.8a, D288, task 7162). A change log that the database writes, and it survives a delete for one year.
> 🟢 **LOG-1 BUILT 2026-12-30** (§3.8a.9, §3.8a.10, task 7213). It shows the project history that is already saved.
> It has no migration, and it is dark behind `PROJECTS_HISTORY_ORGS`. LOG-2 is on main (PR 5479).
> 🟢 **LOG-3 and LOG-4 are on main** (§3.8a.3, §3.8a.5, tasks 7215 and 7216, migrations 915 and 923). The database saves each
> change of a project, of its sharing, of a task and of its people. `scripts/pm_change_log.py` reads the log.
> 🟢 **LOG-5 to LOG-8 BUILT 2026-12-31 and 2027-01-01, not merged** (one pull request, after LOG-4).
> - **LOG-5** (§3.8a.5, task 7217, migration 927). The log also holds each change of a status, a type, a field, a tag, a link, a
>   repeat rule and an epic contract. The owner added pinned pages, answer stand-ins, agent policies and agent rules on 2026-12-31.
> - **LOG-6** (§3.8a.9, task 7218). Two lookup routes and the chat tool `find_deleted_work`, for an admin.
>   Dark behind `PROJECTS_DELETED_LOOKUP_ORGS`. Turn the flag on only after LOG-5 is live, because its index serves the links.
> - **LOG-7** (§3.8a.10, task 7219). The section "Deleted work" of Projects settings. It draws only where the flag of LOG-6 is on.
> - **LOG-8** (§3.8a.11, task 7220). A row goes after 365 days, in the daily prune job.
> 🟢 **Task 7122 BUILT 2026-12-29, not merged** (§9.8.5a, no flag, no migration). A Done or Stopped project takes its
> open tasks off each member's lists. The paused half of §9.8.5 stays open.
> 🟢 **Task 7243 BUILT 2027-01-01, not merged** (§9.8.5a, no flag, no migration). `my_work` over the MCP offers no such task.
> 🟢 **Task 6850 BUILT 2026-12-25, not merged** (§12.4, no flag). Two first captures of a member at once make one personal project.
> 📋 **EM PLANNED 2026-12-29** (§13.10, epic task 7172, D285). A member reads "milestone" and never "epic": a New milestone
> dialog, a Plan tab with a state for each one, and Mira sets it up. No new table. The owner approved the mock.
> 🟢 **H-444 gap 1 BUILT 2026-12-01, not merged** (§6.4, task 4693). A cap limits the live dispatched runs of a member.
> It holds across gateway workers, because it counts rows of the new table `pm_agent_dispatch_runs` (migration 575). No flag.
> `PROJECTS_AGENT_DISPATCH` stays OFF. The owner confirms the three defaults (task 4693). Gaps 2 to 5 stay open.
> 🟢 **WS-39 WM-5 BUILT 2026-11-11, not merged** (§13.6a, migration 516, task 984). The Goal type
> (`pm_task_types.is_goal`) and the Goal of an epic (`pm_tasks.goal_task_id`). `GET /projects/tasks/{id}` rolls a Goal
> up over its linked epics. Dark behind `PROJECTS_GOALS_ORGS`. No UI. The chat and MCP tool fields are gap G27.
> 🟢 **WS-39 T-1 MERGED 2026-11-27** (PR 2090, §14.9, task 2532). `GET /projects/teams` gives the teams of
> the member and the spaces of each. A `team` value narrows the tree, the node list, the task list, the count and
> the search. Dark behind `TEAMS_ORGS`. No table, no migration, no UI and no chat tool. Fence: `test_teams_read_model_r8.py`.
> 🟢 **SP-8a BUILT 2026-11-08, not merged** (§13.3, §13.6 row SP-8, migration 402, branch
> `mt-1cb9f2de-sp8-epic-contract`). An epic has a contract: the store, the routes, `epic_contract`
> in `get_task` and `get_task_context`, the MCP block and the chat tool `set_epic_contract`.
> It ships dark behind `EPIC_CONTRACT_ORGS` (repair round 1, 2026-11-09).
> SP-8b, the page of a milestone in the app, is built and dark (PR 5493, §13.10.4).
> 🟢 **Task 3852 slice 1 MERGED 2026-11-30** (PR 3092, §14.9 rule 4). Each node that the gateway returns carries `parent_hidden`.
> `move_node` refuses a move to the top level of a node with a hidden parent. No table and no flag.
> 🟢 **Task 3885 (slice 2) MERGED 2026-12-23** (PR 4794, row HP-2 of §14.9). The gateway sends no id of a hidden parent.
> The status set masks a hidden owner. No table and no flag. Verified against the code on 2026-12-23.
> 🟢 **Task 6484 (row HP-3a of §14.9) MERGED 2026-12-23** (PR 4885). No node body names a hidden archive root. No list or
> create echo of a type, a tag or a field names a hidden owner. No table and no flag.
> 🟢 **Task 6656 (row HP-3b of §14.9) BUILT 2026-12-24, not merged.** No task body and no move preview gives the id of a hidden root.
> No table and no flag.
> 🟢 **WS-39 task 2886, part 1 MERGED** (PR 2715, §14.9). No group may take the slug `all`.
> `routes/admin/groups.py` refuses it with 400, and `RESERVED_GROUP_SLUGS` holds the word once. No table and no flag.
> The T-1 team filter must import that set. Part 2, a hidden parent id in `/projects/tree` and `/projects/nodes`,
> is task 3852. Slice 1 merged. Slice 2 is task 3885 (row HP-2).
> 🟢 **Task 2886, item 3 BUILT 2026-12-23, not merged** (§14.9, "One pass for every team"). `GET /projects/teams` costs the same
> number of SQL statements for many teams as for one. The answer does not change. No table, no migration and no new flag.
> 🟢 **WS-39 T-7 MERGED 2026-11-11** (PR 2060, §14.9, task 2538). The isolation fence of teams,
> `tests/unit/test_team_scope_isolation_r8.py`, binds rules 2 and 4 for the surfaces that it lists, on a real database.
> It does not cover all of rule 4. Its docstring names the reads that it leaves out as follow-up. No table and no flag.
> 🟢 **WS-39 LP-1a BUILT 2026-11-08, not merged** (§14.2a, migration 383, task 988). A member posts a project update
> with a health that the author picks. The Overview shows the newest one. Dark behind `PROJECTS_UPDATES_ORGS`.
> 🟢 **WS-39 SP-3a BUILT 2026-11-09, not merged** (§13.6 row SP-3a, migration 505, task 962). A node has a work
> style, Flow or Sprints, set in "How this team works". A Sprints node shows a Backlog canvas: the planned sprints
> over the backlog, a drag or "Move to sprint" with Undo, and "Plan a sprint". Dark behind `PROJECTS_SPRINTS_ORGS`.
> 🟢 **WS-39 SP-5a BUILT 2026-11-09, dark, not merged** (§13.2, task 964, branch
> `mt-555bb0d6-sp5a-cycle-chat`). Six chat tools in `skill_projects/cycles.py`: `list_cycles` and
> `cycle_detail` (A), `create_cycle` and `plan_cycle` (B), `start_cycle` and `close_cycle` (C). They
> sit in the new pack `projects-cycles`. `get_task` and `get_task_context` show the open cycle of a
> task. The key is null while `PROJECTS_SPRINTS_ORGS` leaves the org out. **Deferred:** the MCP
> writes (SP-5b: a class C act needs a preview and a confirm step, EA3-53). Also `update_cycle` and
> `delete_cycle` in the chat. Also the capacity, the cooldown and the credit budget as tool fields.
> 🟢 **WS-39 SP-1 BUILT 2026-11-08, merged 2026-11-09** (§13.2a, migration 372, task 960). The cycle
> store: four tables and nine routes, dark behind `PROJECTS_SPRINTS_ORGS`. No UI and no chat tool.
> Fix round 2 (2026-11-08): a task that leaves the node of its open cycle also leaves the cycle.
> Fix round 3 (2026-11-08): a task sits in one open cycle at most, and a closed cycle is history.
> Fix round 4 (2026-11-09): migration 364 became 372. A race of a cycle write answers 409, never 500.
> 🟢 **WS-39 TPL-1b BUILT 2026-11-09, dark, not merged** (§14.2 row TPL-1b, §14.8, Metorite task
> 2461, branch `mt-6d6a5c2d-tpl1b-template-screens`). The project menu has "Save as template",
> and a row has "New from template…" with a picker (blank, or a template with its counts, and a
> start date). Both show only while `PROJECTS_TEMPLATES_ORGS` holds the org. Frontend only, over
> the routes of TPL-1a. Code: `projects/lib/templates.ts`, `SaveAsTemplateDialog.tsx`,
> `NewFromTemplateDialog.tsx`. Fence: `projects/lib/templates.test.ts` (advisory).
> 🟢 **WS-39 TPL-1a BUILT 2026-11-08, dark, not merged** (§14.2 row TPL-1a, §14.8,
> migration 384, branch `mt-8d741fc0-tpl1a-templates`, Metorite task 18). A member saves
> a project as an org-wide template and makes a project from it, through three routes,
> one MCP read and three chat tools, with no web UI. `PROJECTS_TEMPLATES_ORGS` ships
> empty. TPL-1b (the project menu and the picker) is built, see above.
> 🟢 **Task 2454 BUILT 2026-11-28, dark, not merged** (§14.8, "The apply" and "A failed fill"). The
> apply of a template makes the empty project in a short transaction of its own, then fills it.
> A rename of the parent no longer waits for the fill. A failed fill leaves nothing, and a
> refused apply spends no task number. Fence: `test_pm_templates_r8.py` (R8).
> · **Previously updated 2026-10-25**
> 🟢 **WS-55 MCP-G7 BUILT 2026-10-25, not merged** (§9.10.3, migration 304). A comment or a link
> on a task no longer gives 412 to a pending write with the old `If-Match`. A field change still does.
> · **Previously updated 2026-08-25**
> 🟢 **WS-27bg SLICE 2 REMAINDER — RENAME — BUILT 2026-08-21 on `ws-27bg-project-rename`
> (PR #47), NOT merged and NOT deployed** (§11.36's narrowed list, corrected) — a project can
> be renamed for the first time: inline on the tree row, frontend only, **no migration and no
> API change** (`PATCH /projects/nodes/{id}` already accepted `name`). This closes the
> "no project-editing UI at all" finding in §9.8.1's measurement table. ⚠️ Fenced by 5 unit
> cases and 8 Playwright cases, and **nothing in CI runs `e2e/`** — H-27. ·
> **Previously updated 2026-08-11**
> (**WS-27be built — §11.33, migration 170**; **WS-27ak's narrowed slice built — §11.31**;
> **WS-27bc's one dispatchable slice built — §11.34**;
> **WS-27am's — §11.29**; **WS-27bd's — §11.30**;
> each narrowed, and what each STRUCK is the more useful half of the record) ·
> 🟢 **WS-27be BUILT 2026-08-11 on `ws-27be-trgm-search-index`, NOT merged and NOT deployed**
> (§11.33) — `pg_trgm` + `gin_trgm_ops` on `pm_tasks.title`/`.description` and a plain btree on
> `task_number`, in `infra/postgres/170_projects_search_trgm.sql` (number taken at build time,
> R1; **re-check at merge**). `idx_pm_tasks_fts` — dead since migration 146, because `ILIKE`
> cannot use a `to_tsvector` index — is **kept**, additive-only per R6; its drop and the
> `pg_stat_user_indexes.idx_scan` trigger for it are recorded in §11.33. `MIN_QUERY` moved from
> `search.py` to `filters.py`, so the list endpoint's `?q=` now enforces the same minimum the
> palette always did and answers `{"rows": []}` rather than 422 or the whole board. Verified
> against a **real Postgres** at 60k rows (R8): `Filter:` → `Index Cond:`, 652.9 ms → 0.71 ms on
> search, 441.7 ms → 0.31 ms on the list — `tests/live/live_ws27be.py`, 23 checks green.
> ⚠️ **Two things are owed:** the `idx_pm_tasks_fts` drop, and a product decision on raising
> `MIN_QUERY` to 3 — trigram indexes cannot serve a 2-character pattern, so the shortest
> ACCEPTED query is the longest UNSERVABLE one (127 ms, measured). ·
> 🟢 **WS-27bc's `pagedPicker` BUILT 2026-08-11 on `ws-27bc-paged-picker`, NOT merged and NOT
> deployed** (§11.34) — `app/projects/lib/pagedPicker.ts`: a 48px scroll-threshold predicate
> whose boundary is inclusive, page accumulation that dedupes by id (the list is ordered by
> `updated_at`, so a row legitimately crosses a page boundary), a terminal state **derived** from
> a short page rather than a `hasMore` flag that can disagree with the rows, and a min-length
> gate that **imports** `MIN_QUERY` and `isCurrent` from `./search` — fenced by a source scan,
> because no behavioural test can tell a shared constant from a second copy. Pure module, 31
> cases, 9/9 mutants red; **no component, no endpoint change, no call site wired, no debounce.**
> 🔴 **WS-27bc as a whole remains NO-GO** (§9.5.2): its central "leading-wildcard scan"
> justification is **struck as false** (the predicate is `ILIKE '%…%'` either way and `pg_trgm`
> appears zero times in `infra/`; the minimum bounds the RESULT SET), its 300ms contradicts
> seven ad-hoc debounce copies with no shared helper, and `/projects/search` (capped-not-paged,
> by decision) versus `/projects/tasks` (paged, unranked) is a decision nobody has taken. Its
> surface half is re-sequenced **behind** WS-27ak, not beside it. ·
> 🟢 **WS-27ak item (1) `Modal` BUILT 2026-08-11, REPAIRED the same day on
> `ws-27ak-modal-repair` (repair round 1 of 2 — two behavioural fixes, three corrected
> records, one new structural fence), NOT merged and NOT deployed** (§11.31) —
> `src/components/ui/Modal.tsx` over **`@base-ui/react@1.7.0`**
> (D-PM-15), the **only** file in the tree allowed to import the substrate (conformance rule
> **8**, which is why this slice necessarily edited the root `CLAUDE.md`), and all **six** of
> `/projects`' hand-rolled dialogs render it. `app/projects/page.tsx` was **not touched** and
> `overlayOpen` still reports the truth — the wrapper is strictly controlled and holds no open
> state, pinned by a Playwright case that presses `g t` under an open dialog and asserts the
> page does not navigate. Frontend only — no migration, no API change; one new dependency.
> 🔴 **Two of the ticket's done-whens were factually impossible against the substrate the
> decision chose, and are restated here rather than reported as met** — see §11.31: there is no
> `outsidePressEvent` prop on `Dialog.Root` in 1.7.0 (the behaviour is right, the mechanism is a
> rendered `Dialog.Backdrop`), and **`@base-ui/react` never sets a real `inert` attribute** — it
> marks the background `aria-hidden` and contains focus with guard nodes, so a screen reader
> cannot walk in but **find-in-page still can**. Items (2) Tooltip, (3) Toast, (4) Combobox and
> (5) Skeleton are **not built**. ·
> **Previously updated 2026-08-10**
> (status truth pass + tenancy alignment — R4; **WS-27ag shell/mobile slice built the same
> day**; **S4 convergence slice built the same day — §11.21**; **S6 card-pills slice built the
> same day — §11.23**; **WS-27ac calendar week/overflow slice built the same day — §11.24**;
> **WS-27ab view-ergonomics slice — §11.25**; **WS-27ae's export third — §11.26**;
> **WS-27ae's delta-sync + small-columns thirds — §11.27, migration 168**;
> **WS-27al's narrowed thirds — §11.28**; **WS-27bd's two of five — §11.30**) ·
> 🟢 **WS-27al (1)(2)(5-narrowed) BUILT 2026-08-11, merged onto `claude/paca-research-task-management-a1f6zd`, NOT
> merged and NOT deployed** (§11.28) — `ControlLink` on the list and table task titles (the
> app's first `<a href>` on a task at all, so cmd/ctrl/shift/middle-click finally open a new
> tab), the shared `data-prevent-outside-click` walker consumed by `NotificationBell`, and
> **My Work's overdue predicate folded onto the shared one — it had NO completion check.**
> ⚠️ It also had **no in-app caller**, so this was a latent divergence, not a visible bug;
> an earlier draft of this bullet claimed a finished task read as overdue in My Work and
> that was wrong (§11.28). Frontend only — no migration, no API change.
> ⚠️ **Three of the ticket's six items are struck, not deferred silently** — numbered as
> §9.4.2 numbers them, not as the build order: **(3)** lazy tooltip mounting is unbuildable
> here (zero `Tooltip` components exist; the native `title=` attribute has no machinery to
> mount lazily → WS-27ak(2), Wave 2); **(4)** selected-first ordering names no target
> multi-select; **(6)** selection self-heal is **already shipped** (`app/projects/page.tsx`
> prunes off `onScreen` via `src/lib/selection.ts`). Built: **(1)**, **(2)** and the
> narrowed **(5)**.
> 🔴 **The ticket body's "seven predicates" and "today counts as due" are both wrong** and were
> deliberately NOT acted on: there are three (plus one deliberately-different waiting
> predicate under its own contract), and `<` vs `<=` is pinned by two tests with explanatory
> comments — the day-boundary question is a doc blocker for the owner, not an agent's call. ·
> **Status:** ✅ **WS-27 a–t MERGED AND DEPLOYED** (a b d e f i j k l m n via #390/#393/#394/#398;
> o–t via **#399**; **u–z via #408**, 2026-08-10) — migrations **146, 147, 150, 152, 155, 156,
> 160, 161, 164, 165, 166 are applied on prod** (164/165/166 log-verified on the 2026-08-10
> deploy). The earlier "not deployed and never run" status is **struck**; what remains never-run
> is the **ClickUp import against the live workspace**, which is OWNER-GATE (§6 WS-27 (a)).
> 🟡 **c** two-way sync (waits on WS-1 BO-1a+BO-1b) · 🔴 **g** cutover/retirement · 🟡 **h**
> `gtd_items` retirement (data move 🔴) · 🟢 **u–z shipped**, their owner activation steps in
> HANDOVER §1 ·
> 🟢 **ae (delta-sync + small columns) BUILT 2026-08-10, on branch, NOT merged and NOT
> deployed** (§11.27) — `GET /projects/delta/tasks` with a keyset cursor, an explicit
> `removed[]` over migration **168**'s `pm_task_tombstones`, satellite `updated_at` bumps,
> `pm_task_types.is_epic` and `pm_view_user_state`. **Migration 168 is NOT applied on prod**
> (verified only against a scratch Postgres 16). The CSV-export third of the basket is a
> separate slice. ·
> 🟢 **ag BUILT 2026-08-10 — MERGED to `main` and DEPLOYED** (#421) (§11.20) — the app joins
> the house shell and gets a mobile layout at all: `AppShell` learns `isProjectsPage`
> (Projects · Views · Search), the tree and the mode picker become drawer sheets, an opened
> task is full-screen on a phone, the desktop rail collapses at Tasks' `w-60`, and the
> six-purpose header splits into a title row and an action row. Frontend only — no migration,
> no API change. ⚠️ **The phone-viewport and four-theme visual pass is still owed**: no
> browser was runnable in the build environment (§11.20's closing note). ·
> 🟢 **S1 BUILT 2026-08-10 — MERGED to `main` and DEPLOYED** (#421) (§9.2, under WS-27ad) —
> the /tasks board card and column adopt /projects' chrome under the owner's ruling that
> *"the Tasks app is only a slice of the Projects app"*: one column shape and surface, one
> gutter, the shell's `completed` and `atCursor` props finally passed by their /tasks caller,
> the shared `AvatarStack` instead of a private copy, the selection checkbox moved OUT of the
> card as a sibling target, and the title clamped to two lines in the shared file — which
> **amends ad's recorded "modal select-mode is KEPT" decision on the card side**. Frontend
> only — no migration, no API change. ⚠️ Visual pass still owed for the same reason as af/ag. ·
> 🟢 **S3 (selection/bulk parity) BUILT 2026-08-10 for the /tasks LIST surfaces, on branch
> `ws-s3-selection-bulk-parity`, **MERGED to `main` and DEPLOYED** (#421) (§9 ticket "S3") — WS-27ad's
> kept modal select-mode is **reversed by owner ruling** ("Projects is canonical, Tasks
> conforms"): `selectMode` is now a derived mirror of "something is selected" and gates only
> the bulk bar, the checkbox is permanent and sits outside the row content, shift-sweep is
> ungated, the bar moved to the top onto Projects' chrome and primitives, and select-all
> exists. ⚠️ The board card (`TaskCard`/`TaskBoard`, sibling slice S1) and `WaitingForView`
> are still modal, and no browser was run here either. ·
> 🟢 **S4 BUILT 2026-08-10 — MERGED to `main` and DEPLOYED** (#421) (§11.21) — the three
> findings where **Projects**, not Tasks, carried the defect: `MyWork`'s active pill moves
> off `bg-accent` onto the house `bg-primary/10 text-primary` (now fenced by a **sixth
> conformance rule**, per-file and ratcheted), `MyWork`'s bespoke fourth task row is rebuilt
> on `TaskCardShell`/`TaskMeta`/`StatusChip`, and the board's one conflated empty state
> becomes two — filtered-to-nothing (with **Clear filters**) vs genuinely empty — off the
> existing `isFiltered` predicate, through a promoted `src/components/EmptyState.tsx`.
> Frontend only — no migration, no API change. ⚠️ **The four-theme sweep is owed** for the
> same reason: no browser runs in this environment. ·
> 🟢 **S5 BUILT 2026-08-10, on branch `ws-s5-projects-task-panel`, NOT merged and NOT
> deployed** (§11.22) — the second reversed-direction finding: `/projects`' `TaskPanel`
> adopts `/tasks`' `ItemDetail` **composition** (header chip row → grouped details cells →
> discrete labelled sections → pinned composer, one scroll region) and loses its two raw
> controls. **`Select` is added to `src/components/ui/Input.tsx`** — the themed
> single-choice field the tree never had, which 38 files had each hand-rolled — and the file
> input is hidden behind a `<Button>` that lists what is uploading. **Conformance grows a
> seventh rule** for both. Frontend only — no migration, no API change. ⚠️ Same owed check:
> no browser runs here, so the phone viewport and the four-theme sweep are for review. ·
> 🟢 **S6 BUILT 2026-08-10, on branch `ws-s6-projects-card-pills`, NOT merged and NOT
> deployed** (§11.23) — the board/list card finally draws the facts its own row already
> carries: a **priority chip** off `importance` and **named, registry-coloured tag pills**
> instead of a bare count — both of which `DEFAULT_SHOWN` has promised since WS-27x while only
> the spreadsheet honoured them, so **no shown-fields default moved** — plus `estimate_mins`,
> which `taskFacts` had silently dropped behind a comment claiming the column did not exist.
> The shared vocabulary is **extended, not forked**: `MetaTone` gains `warning`, `MetaChip`
> gains an optional `hue` (a NAME, resolved by `TaskMeta` alone) and `TaskFacts.tagCount`
> becomes `tags`. Frontend only — no migration, no API change. ✅ **The four-theme × two-mode
> visual sweep was actually run this time** (Playwright + the pre-installed Chromium, fixtures
> at the network boundary), which closes the check af/ag/S1/S3/S4/S5 all left owed *for this
> surface*; one honest finding recorded in §11.23 about Material dark's pale `--warning`. ·
> 🟢 **WS-27ab BUILT 2026-08-10 — merged onto `claude/paca-research-task-management-a1f6zd`, in PR #422 — **MERGED to `main` 2026-08-11** (`ebf68f4`);
> the ~~NOT on `main` and NOT deployed~~ clause is struck, it was true only while #422 was open** (§11.25) — view ergonomics, from Plane research P-14/15/16: the task panel gains
> **peek → side → full**, persisted per user, and Escape hands focus back to the card that
> opened it; the saved-view association **survives an edit** and `FilterBar` grows a
> dirty-view row (**Update view · Save as new · Reset**) driven by ONE pure
> `grouping.viewDivergence` over the `toConfig`/`fromConfig` round trip; the palette's
> commands become a **declared registry** (`lib/commands.ts`) that `g`/`v` key sequences run
> and the `?` sheet is *printed from*. Plus the WS-27x gap S6 recorded: the list's **Status
> and Assignees columns now obey `shown_fields`** like every other field — **no default
> moved**, both keys have been in `DEFAULT_SHOWN` since WS-27x. Frontend only — no migration,
> no API change (the view update uses the existing `PATCH /projects/views/{id}`). ✅ Browser
> driven, and the four-theme × two-mode sweep run. ·
> 🟢 **WS-27ac BUILT 2026-08-10 — merged onto `claude/paca-research-task-management-a1f6zd`, in PR #422 — **MERGED to `main` 2026-08-11** (`ebf68f4`);
> the ~~NOT on `main` and NOT deployed~~ clause is struck, it was true only while #422 was open** (§11.24) — the calendar gains a **week** layout, an **exact** `+N more` that
> expands, and a drop that says why it refused. The week is the month grid's own row, not a
> second calculation: `mondayOffset` and `runOfDays` are shared, `MonthGrid` became
> `CalendarGrid` with a `layout` discriminator, and `calendarWindow`/`taskDays`/`placeTasks`/
> `rescheduleTo` never learned there was a second layout — so a week asks the SAME endpoint
> for ten days and gets the same filters and the same `triage` default. Done-when 5 landed as
> a window-shape parametrisation of the §11.16 coverage rule. Frontend plus one gateway test
> file — **no migration, no API change, no new query parameter.** ✅ Four-theme × two-mode
> sweep and every gesture (overflow, quick-add, drag-reschedule, refusal) driven in a real
> browser, pinned to UTC+5:30. ⚠️ One honest limit recorded in §11.24: of the two drop
> refusals only the foreign-payload one is reachable today. ·
> 🟢 **WS-27ae (EXPORT THIRD) BUILT 2026-08-10 — merged onto `claude/paca-research-task-management-a1f6zd`, in PR #422 — **MERGED to `main` 2026-08-11** (`ebf68f4`);
> the ~~NOT on `main` and NOT deployed~~ clause is struck** (§11.26) — `GET /projects/export/tasks.csv`: the caller's
> current filters through the one shared `build_task_filters`, the view's `shown_fields` as
> the columns (in the vocabulary's order, which is what the table draws), `#` and `Title`
> unconditional, and a toolbar `Export` button. **No migration** (R1: no number taken; 168 is
> the sibling agent's for the delta-sync and small-columns thirds, which are NOT built).
> ⚠️ **The ticket's "export-job pattern" does not exist in this repo** — verified absent;
> what shipped is a synchronous bounded response instead. ⚠️ **The cap is a refusal, not a
> truncation**: past 5000 matching rows the endpoint answers 422 naming the real count,
> because a partial CSV is byte-indistinguishable from a complete one. CSV-injection cells
> (`=`/`+`/`-`/`@`/TAB/CR) are apostrophe-prefixed, bare numbers exempt. ⚠️ **A browser WAS
> run for this slice** — the export triggered from the real toolbar with a filter applied,
> the downloaded bytes are the gateway's own, and the four-theme × two-mode sweep plus a
> 390 px viewport were checked; and it caught a real defect (`Response.text()` strips the
> UTF-8 BOM, so the saved file differed from the bytes the endpoint produced). It also found
> a **hermetic-fake defect**: `_projects_fakes` read `?status_category=` as "hide closed
> work", so `status_category=done` returned the OPEN tasks — fixed here.
> 🔧 **Correction 2026-08-11: the BOM fix above was only half applied, and this export has
> served BOM-less CSV ever since it began serving at all.** ⚠️ **What is evidenced, stated
> exactly** (an earlier draft of this line said "in production" and was asked to justify it,
> correctly): WS-27ae is on `main` — `1de846a` is an ancestor of `origin/main`, merged by
> `ebf68f4` (PR #422) — and the `deploy` workflow reported **success** on `ebf68f4` at
> 2026-08-10T23:53:53Z. That is strong but it is *a green job*, and CLAUDE.md
> non-negotiable 8 says delivery is verified by evidence and never by one: nobody has read a
> ledger line or a deployed SHA back for this change. So: **almost certainly live, not
> proven live.** The defect is real either way — it is in the merged code — and the fix does
> not depend on which it is. `saveCsv` kept the last hop as bytes, but the BFF proxy
> (`src/app/api/projects/[...path]/route.ts`) did `await res.text()` and rebuilt the
> response — the same UTF-8 decode one hop earlier, so the BOM was already gone. Measured on
> node v22 through the real handler: `EF BB BF 4E 61 6D` in, `4E 61 6D 65` out. Found and
> fixed while building the CRM's copy of the arm (WS-26i-export, `crm_app.md` §9); the proxy
> now reads `res.arrayBuffer()` and also forwards `X-Export-Rows`. Fence:
> `src/lib/export.test.ts` runs both proxies end to end over a BOM'd body. **The fix rides
> the WS-26i-export branch and is not deployed.** ·
> 🟢 **WS-27am BUILT 2026-08-11 (NARROWED), merged onto `claude/paca-research-task-management-a1f6zd`, NOT merged to `main`
> and NOT deployed** (§11.29) — §9.4.2's item 3 in full plus item 1 as a primitive.
> **The tree had no error boundary anywhere** (zero `componentDidCatch`, no `error.tsx`), so
> one malformed group shape blanked the whole app: `src/components/LayoutBoundary.tsx` now
> wraps `/projects`' canvas region, keyed by layout and project, and its **Retry re-mounts by
> bumping a key** — arithmetic kept pure in `src/lib/layoutBoundary.ts` because vitest here is
> node-env and cannot render. `EmptyState` gains the triad's **third arm**: a CTA drawn
> **disabled rather than hidden** (`disabled`/`disabledReason` + `emptyStateCopy`'s
> `canCreate`), all optional, defaults unchanged, **wired at no call site** — the three list
> surfaces were held open by sibling slices and an additive prop needs no edit there.
> 🔴 **§9.4.2's item 2 (the loader/empty/error HOC) is STRUCK, not built**: "one HOC per
> layout" names no layouts and reads tree-wide, so it cannot be closed as written — a doc
> blocker, not a build. Frontend only — no migration, no API change. ⚠️ Two claims are
> **review-only and not fenced** ("a malformed shape must not blank the app", "Retry
> re-mounts rather than re-crashing"): both need a render with a throwing child, and adding a
> DOM substrate to this runner is a decision above this ticket's pay grade. Four-theme sweep
> owed. ·
> 🟢 **WS-27bd (NARROWED to items 5 and 2) BUILT 2026-08-11, merged onto
> `claude/paca-research-task-management-a1f6zd`, NOT merged to `main` and NOT deployed**
> (§11.30) — the right-click
> menu arrives on `/projects`' cards as a **promotion, not a build**: the working generic menu
> at `app/tasks/components/ContextMenu.tsx` moves to `src/components/ContextMenu.tsx` behind a
> re-export shim (/tasks' five call sites unedited), and its items come from a new declared
> registry `lib/taskMenu.ts` read by **both** `TaskBoard` and `MyWork`. `TaskCardShell` is
> **unchanged** — it has accepted `onContextMenu` since S1 and /projects simply never passed
> it. Item 2 lands as `lib/rowState.ts`, a pure `pending: Set` / `errors: Map` reducer wired
> into `RelationsBlock`'s unlink rows. Frontend only — no migration, no API change, no new
> prop from `page.tsx`. **Three of the five items were STRUCK before any code**: (1) the
> shortcut registry is a third keyboard seam, not a papercut, and nothing binds `Mod+F`
> anyway; (3) clipboard-failure-never-claims-success is **already true** at all eight
> `writeText` sites; (4) no dismissible banner with a persist-forever key exists. ⚠️ **Cards
> only** — the row half is deferred, and §9.5.2's "reading the same action registry the
> palette already uses" is **corrected in §11.30**: `lib/commands.ts` is the page registry and
> holds no task-scoped action to resolve to, so the two registries are held **disjoint** by
> test instead. ⚠️ Fences mutation-measured (22/22); the pointer/Escape behaviour is
> **review-only** (node test env, no DOM) and the four-theme sweep is owed. ·
> **Owner:** vjvarada · **Board row: WS-27**
>
> **Tenancy (audited 2026-08-10 — this spec previously cited no tenancy decision at all).**
> The canonical architecture is **D15** — tenant = `organization_id`, enforced by Postgres
> FORCE ROW LEVEL SECURITY bound at the `get_db()` seam (`project-docs/specs/saas_multitenancy.md`;
> its `_implementation.md` holds the shapes). **Cite D15, never `multi_tenancy.md`'s D-MT-*,**
> which is the earlier narrower record and carries a superseded-for-architecture banner.
> All **19** `pm_*` tables are tenant-keyed (17 by migration 161, `pm_intake`/`pm_task_watchers`
> at CREATE time) and `routes/projects/` is clean against R5: one shared seam, no Redis, no
> route reads a tenant from request input. **Two known non-mechanical conversion sites are
> recorded where the tenancy agents will see them** — `core.resolve_organization_id` (handover
> H2) and `automation.run_lifecycle_sweep` (MT-1d). Do not "fix" either from this spec.
>
> **Commercially (D23/D24):** Projects is **not** an a-la-carte module. It rides inside
> **every Center package** as one of the base cross-cutting slices (with Knowledge Base and
> Dashboards); the paid Projects surfaces are what a Center package buys, and the
> `project_management_app` feature slug is gated by the entitlement seam, never sold alone
> (`saas_multitenancy.md` §2.4b).
>
> **Verified 2026-08-06:** 140 hermetic cases across
> `test_projects_{routes,grants,migration,import_mapping}.py` (no DB, no ClickUp, no LLM),
> plus the unchanged org-access and CRM fences — 298 passed on the combined set.
> Frontend: **315 vitest cases** and `tsc --noEmit` clean.
> **Fifteen mutants measured red and reverted byte-identical:** WS-27a's five (unscoped
> visibility clause, dropped assignee escape, transition skipping its activity,
> `completed_at` never cleared on reopen, removed Epic-root rule), WS-27b's four
> (applying the suggestion instead of the confirmed mapping, refusing to import an unmapped
> Space, a plan that writes, and a re-import that duplicates), and WS-27d's six (an unknown
> Center yielding an empty forest, `planDrop` never materialising, a board drop hard-coding
> status, unpositioned tasks sorting to the top, a missing nav pane, a Center linking at a
> forked route). **WS-27e adds six more:** an overlay keyed by task rather than per member,
> a personal-only completion that leaves the board behind, `is_triaged` always true, an
> inbox that drops its personal-project arm, a disposition filter matching only the stored
> value, and a tickler that ignores `defer_until`. ⚠️ Two of those first **survived** and
> the fake was at fault, not the tests — it applied the inbox's arms unconditionally instead
> of keying them off the statement, the exact mirror failure `_projects_fakes.py`'s own
> docstring warns about. Found by mutation, not by review.
>
> **Not built, on purpose:** no sync (WS-27c — blocked on BO-1a/BO-1b), no automation or
> agent dispatch (WS-27f), no `gtd_items` retirement (WS-27h), and
> `schema.generated.sql` was NOT regenerated — it needs a migrated live DB and is stale
> repo-wide, so it stays an owner-run chore (the WS-26a precedent).
>
> **Not in WS-27a, on purpose:** sprints, custom fields, time tracking, a docs/wiki surface,
> and the ACP-style "hand a task to the owner's local coding CLI" — all recorded as non-goals
> or later phases in §1, so their absence is a decision, not an omission.
>
> **Reversed in part, 2026-11-08 (D195):** sprints are now in scope, for people and agents. §13 holds the design.
>
> **Research provenance (2026-08-05):**
> - `Paca-AI/paca` @ master (v0.11.0) — **Apache-2.0: patterns adopted, no code translated**
>   (stack mismatch). Full findings + adopt/adapt/refuse verdicts:
>   `research/paca_pm_research_2026-08.md` (reference-only; this spec owns all work).
> - Metorite full-tree sweep — every ClickUp touchpoint, `gtd_*` anchor, and Centers
>   convention cited below was verified in-tree on the date above.

---

## 1. Product vision and scope

**Who this is for:** all of Fracktal Works. Today the company's work lives in ClickUp
(departments as Spaces, projects as Folders/Lists, tasks/subtasks) and Metorite's
`/tasks` app is a *personal* GTD lens over it. This spec adds the missing middle: a native,
org-level project-management system — **departments → projects → subprojects → tasks →
subtasks**, ClickUp/Paca-grade — that lives in the People Center and projects scoped slices
into every other Center.

**What it replaces:** ClickUp. Today ClickUp is the system of record (root `AGENTS.md`
constraint 8) and Metorite holds two mirrors of it (§2). The native Projects app
inverts that in stages: **first two-way coexistence sync, then Metorite becomes the
system of record, then ClickUp is retired.** The inversion is deliberate and staged in §7 —
a reviewer should read it as the same import-and-retire move WS-26 made for Zoho, with the
extra middle phase two-way sync demands.

**What "done" means (end state, WS-27g):**
1. Departments, projects, subprojects, tasks, and subtasks live in `pm_*` tables with a
   working UI (project tree + list + board + task panel + activity timeline) at `/projects`.
2. The People Center shows the whole portfolio; every other Center sees exactly the
   projects granted to its `org_group` — **(app + scope) projections per
   `department_centers.md` §1 rule 2, never forks.**
3. Every member's personal `/tasks` app surfaces the `pm_tasks` assigned to them, with
   their GTD overlay intact (§6.1) — the org board and the personal system are two lenses
   on one fact.
4. Task events drive the existing `/workflows` automation app, and assigning a task to
   `agent:<name>` dispatches a real agent run whose progress is visible on the task (§6.3,
   §6.4).
5. All ClickUp data is imported with provenance (`clickup_id`), counts verified; the sync,
   both ClickUp code paths, their webhook, cron, and credentials are retired (§7.4).

**Non-goals (v1 — record departures here per `user_management_contract.md` §7):**
- ~~**Sprints.** Paca has them. We don't run Scrum. The schema leaves room (nothing blocks a
  later `pm_sprints` + a `sprint` view context). No table now.~~ **REVERSED 2026-11-08 (D195,
  tasks 979 and 959).** Cycles and sprints are in scope, for people and agents. §13 holds the
  design, and SP-1 adds the table. The struck text stays as history.
- ~~**Custom fields.**~~ Paca's `field_key`→JSONB pattern was the recorded additive path,
  and **WS-27l took it 2026-08-07** (§11.9). The departure from the recorded plan is one
  line: deleting a definition also strips its values, which Paca does not do.
- ~~**Tags as a first-class registry.**~~ v1 was `tags TEXT[]` on tasks (searchable, no
  colors) and the registry was named as additive later; **WS-27m added it 2026-08-07**
  (§11.10). The array stayed — the registry sits beside it, not instead of it.
- **Time tracking, docs/wiki, dashboards-in-app.** Notes and the Center dashboards
  (WS-15) own those concerns; the Projects app binds, never rebuilds (§6).
- **A second automation engine.** ADR-028/D6: `/workflows` is the only engine; WS-27
  contributes events and node types to it (§6.3).
- **A second realtime stack.** The Control Plane's existing polling/SSE conventions apply;
  no Socket.IO sibling.
- **ClickUp *feature* parity.** Whiteboards, chat, goals, forms — out. The retirement bar
  is "our work-management needs", not "ClickUp's feature list".

---

## 2. Current state — the two ClickUp systems and the personal store, measured 2026-08-05

**ClickUp integration exists twice, independently, and neither is an org-level PM store.**

| What | Where |
|---|---|
| **System A — Phase-0 graph mirror** (read-only, shallow: comments/subtasks/custom fields ignored) | `apps/services/ingestion/ingestion/sources/clickup/{client,normaliser,webhook}.py` → `task`/`project`/`person` rows in `acb_graph` (`infra/postgres/01_schema.sql`). Webhook HMAC-verified, fail-closed; `taskDeleted` logged and skipped. Consumers: `orchestrator/sales_views.py`, `scripts/reconciler.py`, `acb_graph/resolver.py` |
| **System B — per-user Tasks-app connector** | `gateway/routes/tasks/providers.py` — `BaseTaskProvider` + `ClickUpProvider`; `task_accounts` (per-user, encrypted creds, `schema_cache`, `last_delta_token`); pull via `POST /tasks/sync`; push via `_broker_gate` |
| Personal store the connector fills | `gtd_projects` + `gtd_items` (`source 'LOCAL'\|'SYNCED'`, `provider_task_id`, `sync_state`, GTD overlay never clobbered on re-sync) — `infra/postgres/48_task_manager_gtd.sql` + ~20 extensions (59 subtasks, 60 spaces/folders, 91 assignees…) |
| The `/tasks` app over it | `gateway/routes/tasks/` — 21 modules, ~11.8k lines, ~68 endpoints behind `require_feature_router("tasks")`; **27 `user_id = :` predicates in `items.py`** (owner-scoped by design) |
| People substrate | `people` (+ resumes, `capability_embedding vector(1536)`); WS-24 N4: directory open, HR fields restricted |
| Centers scaffold | `lib/centers.ts` (People Center's five sub-apps all `status:"planned"`), `140_center_features.sql` + `141_seed_center_groups.sql`, `center.people` in `FEATURES` — **Centers gate navigation, not data** (migration 140's own header) |
| Broker chokepoint for ClickUp writes | `providers.py::_broker_gate` → `broker_handlers._WRITERS`. **BO-1a + BO-1b landed 2026-08-11**: all 6 gated actions have handlers (AST-derived fence), and `_push_pending_item` honours the pending marker (`sync_state='awaiting_approval'`). ⚠️ Still open — **BO-1d**: four *other* callers index the marker as a result (`accounts.py:335`/`:403`, `planning.py:377` → HTTP 500 under enforcement; `items.py:790` swallows a queued update). **That is what blocks the `ACTION_BROKER_ENFORCE` flip**, not BO-1a/BO-1b |

Consequences that shape this plan:
- **There is no org-level native store to extend in place.** `gtd_*` is per-user by
  construction (the 27 predicates are the measurement); an org PM store has opposite
  visibility semantics. That is the D-PM-1 question (§8).
- **A ClickUp write path already exists and already goes through the broker** — unlike
  WS-26, which faced a read-only mirror. Two-way sync therefore inherits **BO-1a and BO-1b
  as named prerequisites** (§9 WS-27c), not discoveries.
- **The two ClickUp systems retire on different schedules**: System B's ClickUp arm goes
  when personal mirroring repoints to `pm_*`; System A goes at WS-27g when the graph-mirror
  consumers repoint (the §6 repoint D-CRM-1 already owes has the same shape here).

---

## 3. Data model

All tables in one migration at the **next free number at build time** (R1 — resolve from
`infra/postgres/`, never from a spec). Idempotent per `infra/postgres/README.md`:
`CREATE TABLE IF NOT EXISTS`, `INSERT … ON CONFLICT DO NOTHING`, guarded `DO $$`. PKs
`UUID DEFAULT gen_random_uuid()`, timestamps `TIMESTAMPTZ DEFAULT now()`, indexes
`idx_<table>_<cols>`, new-status columns as CHECKs. `schema.generated.sql` is **not**
regenerated (owner-run chore, per the WS-26a precedent).

The spine is Paca's shape — two self-FKs for the whole hierarchy, statuses/types as data,
per-view fractional ordering, one activity spine — with Metorite's provenance columns
(`source`, `clickup_id`) and actor strings (`email` or `agent:<name>`).

### 3.1 `pm_projects` — departments, projects, and subprojects are one table
`id` · `name TEXT NOT NULL` · `description TEXT` · `parent_project_id UUID REFERENCES
pm_projects(id) ON DELETE CASCADE` (NULL = root; arbitrary depth, cycle-checked in code) ·
`task_prefix TEXT` (root projects only — human ids like `RND-42`) · `status TEXT NOT NULL
DEFAULT 'active' CHECK (status IN ('active','on_hold','done','archived'))` · `lead TEXT`
(email or `agent:<name>` — assignment, not ACL) · `position DOUBLE PRECISION` (sibling
order in the tree) · `source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN
('manual','import','agent'))` · `clickup_id TEXT UNIQUE` · `clickup_kind TEXT CHECK
(clickup_kind IN ('space','folder','list'))` (a Space, Folder, or List may each become a
project — the importer flattens ClickUp's container zoo into this one self-FK, §7.1) ·
`created_by TEXT NOT NULL` · `created_at` · `updated_at` · `archived_at TIMESTAMPTZ`.
Index: `parent_project_id`, `status`, `clickup_id`.

**A department is a root `pm_project` whose grant row names a Center's group** (§3.2). No
department table: the Center *is* the department (`department_centers.md` §1), and the
grant is what makes a subtree "belong" to it.

### 3.2 `pm_project_grants` — the scoping primitive (D12/D13's vocabulary, this store's table)
`id` · `project_id UUID NOT NULL REFERENCES pm_projects ON DELETE CASCADE` · `subject TEXT
NOT NULL` (**exactly the shipped vocabulary: `email` \| `group:<slug>` \| `org`** —
`tenancy_and_visibility.md` §3.2 is binding; do not invent a second one) · `created_by TEXT
NOT NULL` · `created_at` · `UNIQUE (project_id, subject)`.

Grants apply to the project **subtree** (a grant on a root project covers its
subprojects/tasks). Read model in §4. This is a *sibling* of WS-14 C1's `gtd_project_grant`
(D13) — same vocabulary, different store; C1 remains the personal Tasks app's ticket and is
unchanged by this spec.

### 3.3 `pm_task_statuses` — statuses as data (D-CRM-2 / Paca convergence)
Scoped to a **root** project (subtree inherits): `id` · `project_id NOT NULL REFERENCES
pm_projects ON DELETE CASCADE` · `name TEXT NOT NULL` · `color TEXT NOT NULL DEFAULT
'gray'` · `position INT NOT NULL` · `category TEXT NOT NULL CHECK (category IN
('backlog','todo','in_progress','done','cancelled'))` · `is_default BOOLEAN NOT NULL
DEFAULT false` · `UNIQUE (project_id, name)`. The `category` is the machine-readable
semantic: `done`/`cancelled` drive completion, mirror-to-personal disposition (§6.1), and
the automation `predecessor_done`-style gates; name/color/position are free, so the
importer can represent ClickUp's actual per-list status names (the D-CRM-2 argument,
verbatim). Root-project creation seeds Backlog/To do/In progress/Done.

### 3.4 `pm_task_types` — types are semantics, hierarchy is structure
`id` · `project_id NOT NULL REFERENCES pm_projects ON DELETE CASCADE` (root-scoped) ·
`name TEXT NOT NULL` · `icon TEXT` · `color TEXT` · `is_system BOOLEAN NOT NULL DEFAULT
false` · `UNIQUE (project_id, name)`. Seeded per root project: Task (default), Bug,
**Epic (`is_system`)**. Paca's two hard rules adopted: an Epic-typed task cannot have a
parent, and Paca demoted "Subtask" from system type to convention — a subtask is just a
task with a parent, so we never mint a Subtask type at all.

### 3.5 `pm_task_counters` + `pm_tasks`
`pm_task_counters(project_id UUID PRIMARY KEY REFERENCES pm_projects ON DELETE CASCADE,
last_value BIGINT NOT NULL DEFAULT 0)` — root projects only; atomic
`UPDATE … SET last_value = last_value + 1 RETURNING`.

`pm_tasks`: `id` · `project_id NOT NULL REFERENCES pm_projects ON DELETE CASCADE` (may be
any node in the tree) · `root_project_id UUID NOT NULL REFERENCES pm_projects ON DELETE
CASCADE` (denormalized for the counter, status/type scope, and subtree reads; maintained by
code, re-stamped on move) · `task_number BIGINT NOT NULL` · `UNIQUE (root_project_id,
task_number)` · `parent_task_id UUID REFERENCES pm_tasks(id) ON DELETE SET NULL`
(subtasks, arbitrary depth; Paca's depth-50 ancestor cycle walk at write time) ·
`type_id UUID REFERENCES pm_task_types ON DELETE SET NULL` · `status_id UUID NOT NULL
REFERENCES pm_task_statuses ON DELETE RESTRICT` · `title TEXT NOT NULL` · `description
TEXT` (Markdown — the platform's format; no block JSON) · `importance SMALLINT`
(higher = more urgent; bucketed in UI) · `estimate_mins INT` · `start_date DATE` ·
`due_at TIMESTAMPTZ` · `completed_at TIMESTAMPTZ` (stamped when status crosses into
`done`) · `tags TEXT[] NOT NULL DEFAULT '{}'` (GIN) · `created_by TEXT NOT NULL` ·
`source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN
('manual','import','email','agent','automation'))` · `clickup_id TEXT UNIQUE` ·
`clickup_snapshot JSONB` (last-synced provider field state — the three-way-merge base,
§7.2) · `clickup_synced_at TIMESTAMPTZ` · `created_at` · `updated_at` · `archived_at`.
Index: `(project_id)`, `(root_project_id, status_id)`, `parent_task_id`, `due_at`,
`clickup_id`, GIN on `tags`, FTS GIN on `title || description`.

### 3.6 `pm_task_assignees` — humans and agents, one vocabulary
`task_id UUID NOT NULL REFERENCES pm_tasks ON DELETE CASCADE` · `assignee TEXT NOT NULL`
(email, case-folded on write, or `agent:<name>`) · `assigned_by TEXT NOT NULL` ·
`assigned_at` · `PRIMARY KEY (task_id, assignee)`. Index: `lower(assignee)` — the personal
lens (§6.1) and "assigned to me" predicates read `lower(assignee) = :email` (R10). Paca's
member-row indirection is refused (D-PM-4): the platform's actor convention is already the
string vocabulary, and a join table to `app_user` would exclude agents.

### 3.7 `pm_task_links`
`id` · `source_task_id` · `target_task_id` (both `NOT NULL REFERENCES pm_tasks ON DELETE
CASCADE`) · `link_type TEXT NOT NULL CHECK (link_type IN
('blocks','relates_to','duplicates'))` · `created_by TEXT NOT NULL` ·
`UNIQUE (source_task_id, target_task_id, link_type)` · `CHECK (source_task_id <>
target_task_id)`.

### 3.8 `pm_activities` — the single timeline spine (comments = activities)
`id` · `task_id UUID REFERENCES pm_tasks ON DELETE CASCADE` · `project_id UUID REFERENCES
pm_projects ON DELETE CASCADE` · **CHECK: at least one target non-NULL** (the
`crm_activities` move) · `type TEXT NOT NULL CHECK (type IN
('comment','status_change','field_change','link','assignment','agent_run','sync',
'system','attachment','mention'))` · `parent_id UUID REFERENCES pm_activities ON DELETE
SET NULL` (comments only — see Replies below) · `body TEXT` · `meta JSONB` (`field_change` carries
`{"changes":[{field,old,new}]}` — the Paca diff-and-revert shape; `agent_run` carries
`{run_id, agent}`; `sync` carries the conflict record, §7.2) · `created_by TEXT NOT NULL`
(email, `agent:<name>`, or `system:sync` / `system:workflow:<id>`) · `created_at` ·
`updated_at` · `deleted_at` (comments only). Index: `(task_id, created_at)`,
`(project_id, created_at)`.

One transition, three effects (the CRM's `apply_status_transition` lesson): a status PATCH
writes the new `status_id`, a `status_change` activity, and `completed_at` when crossing
into/out of `done` — one helper, called by every mutator including sync and automation.

**Replies (migration 208, owner request 2026-09-21).** `parent_id UUID REFERENCES
pm_activities ON DELETE SET NULL` makes a comment an answer to another comment. Index:
`(parent_id) WHERE parent_id IS NOT NULL`.

⚠️ **One level, and the cap is application code.** A CHECK sees one row, and every
question here is about the other row — is it a comment, is it on this task, is it already
a reply. So the migration enforces only what a constraint can see (a row is not its own
parent, the parent exists) and `activities.py::_parent_comment` enforces the rest, with a
422 rather than a silent re-parent. Fences: `tests/unit/test_projects_comments.py` and
`tests/live/live_comment_threads.py`.

⚠️ **`SET NULL`, not `CASCADE`, and the reasoning is worth keeping.** A comment delete
here is a SOFT delete, which no foreign key ever sees — so a cascade would not fire on
the operation it appears to describe. Making it fire would mean one person tidying away
their own comment silently destroys other people's replies. A hard delete therefore
PROMOTES a reply to top level, and the client does the same for a reply whose root is
soft-deleted or simply off the page.

**Two lists, one table.** `GET /tasks/{id}/timeline?kind=all|comments|events` narrows the
read. The split is a filter on the one endpoint, never a second route and never a second
store: `comments` is `type = 'comment'` and `events` is `type <> 'comment'`, which
partition the stream so nothing can fall out of both. `total` is narrowed with the rows,
because the panel's "Show N older" is computed from it. Each list paginates separately —
one `all` page of 50 on a busy task is 48 field changes and two comments, and splitting
that in the browser shows two while claiming fifty.

**This table is the feed of members, and it is not the permanent record.** Its rows go with
the task or the project. §3.8a owns the change log, which stays for one year after a delete (D288).

### 3.8a The change log: who changed a project or a task, kept for one year (LOG, task 7162, 2026-12-29)

**Status: ACTIVE (D288).** The owner approved the plan in chat on 2026-12-29 with "approve the change log plan". LOG-1 to LOG-8 are built (2026-12-30 to 2027-01-01). The status lines at the top of this file say what is on main. §3.8a.12 holds the slices, and §3.8a.14 the non-goals. Verified against code on 2026-12-29 (main c232db4142).

**Intent page.** `project-docs/research/project_change_log_2026-12/README.md`.

#### 3.8a.1 The owner's ask

```text
"we should log who created the project, made changes to the project, etc., as well as the individual tasks in the project"
"This log has to be saved somewhere for us to later debug how projets/tasks was saved"
```

**The plan has four steps.** Step 1 shows the history that is already saved. Step 2 makes the database save every change to projects, tasks, assignees and sharing. Step 3 adds statuses, custom fields, tags, links and repeating tasks. Step 4 gives admins a lookup of deleted work, and it removes old entries.

#### 3.8a.2 What exists, and what is missing (read from the code, 2026-12-29)

| Part | Today | Missing |
|---|---|---|
| Project history | `create_node`, `patch_node`, `move_node`, convert, archive and the Share routes write project rows to `pm_activities` | LOG-1 lists them behind its flag (2026-12-30). Before it, no route did |
| A delete | `pm_activities` goes with its task or project (`ON DELETE CASCADE`). `delete_node` (`tree.py`) and `delete_task_in` (`tasks.py`) write no row | Who deleted it, and what it held |
| The tombstone | `pm_task_tombstones` keeps the task id, the number and the time | `deleted_by` is always empty. Migration 168 reads `app.actor`, and nothing sets it |
| Tags | `bulk.py` and the rename, merge and delete of `tags.py` change `pm_tasks.tags` with no row | Each changed task |
| Statuses and fields | `patch_status` changes a status with no row. `delete_status`, the status-set switch and `delete_field` change many tasks, with no row for each task | The change, and each changed task |
| Automatic access | `grant_creator`, `grant_lead`, `grant_personal_owner` and the maker in `item_lens.py` write no row. `authority.py` does write one when an assign adds a person | Each grant |
| Repeating tasks | `set_recurrence` and `clear_recurrence` write no row | The rule before and after |
| Undo of an import | `import_discard.py` deletes tasks, projects and `pm_activities` rows | All of it |
| The text of a task | A run of edits of `description` folds into one row, with no time limit, until another act comes between (`_folds_into`) | The versions between |

#### 3.8a.3 The store: `pm_change_log`

One new table, in a migration at the next free number. It takes the shape of the Change record block (`building_blocks.md` §2, D164.5), as `crm_change_log` does. It has no foreign key to a project or a task, so a delete cannot take its rows.

| Column | What it holds |
|---|---|
| `seq` | The key: a growing number. It gives the order inside one transaction. No route sends it. `next` is an opaque cursor, because a gap in the numbers shows how much hidden work exists |
| `organization_id` | The tenant, with `ON DELETE CASCADE` from `organization`. The trigger copies it from the changed row |
| `at`, `tx_id` | The clock at the write, and the id of the transaction. One act that changes many rows has one `tx_id` |
| `entity`, `entity_id`, `entity_key` | `project`, `grant`, `task` or `assignee`, and the kinds of LOG-5. `entity_key` holds the person or group of a grant or an assignee, and the second task of a link |
| `project_id`, `task_id` | What the row is about. Plain ids with no reference |
| `action` | `create`, `change`, `delete`, `became_shared` or `became_private` |
| `actor`, `on_behalf_of` | An address, `agent:<name>` or `system:<name>`. Empty when nobody is known. `on_behalf_of` is the member of a dispatched run |
| `channel`, `stamp` | `app`, `chat`, `agent`, `import`, `automation` or `direct`. `stamp` keeps the raw `X-Actor-Via` value |
| `db_role` | `session_user`. It names the login of a direct fix |
| `before`, `after` | JSON objects. A create has no `before`, and a delete has no `after`. A change holds only the changed columns |
| `labels` | The names at that time: the title, the human id, the project, the status and the type. So a row reads well after a delete |
| `cut` | The columns whose value was too long (§3.8a.6) |
| `is_private`, `private_owner` | §3.8a.7 |

**The indexes.** `(organization_id, task_id, seq)`, `(organization_id, project_id, seq)`, `(organization_id, at)`, and `(organization_id, at)` for the delete rows only. LOG-4 adds one for the deleted projects of a transaction, and LOG-5 adds one for the second task of a link.

**The write right.** Only the trigger functions `pm_change_log_write`, `pm_change_log_write_task` (LOG-4) and `pm_change_log_write_part` (LOG-5) write the table. No route, tool or script inserts a row. The function runs with the rights of the writer, as migration 168 does.

**A row never changes.** The trigger `pm_change_log_guard` (new) refuses each UPDATE. It refuses a DELETE of a row younger than 365 days, unless the organization itself is gone.

**Undo.** The log has none. It is a record and not a bin, and no route restores from it. A restore of deleted work needs a new plan from the owner.

#### 3.8a.4 How the person and the channel reach the trigger

**One place sets them.** `tenant_session()` in `packages/acb_common/acb_common/db.py` sets `app.tenant_id` with one `set_config` statement. LOG-2 adds `app.actor`, `app.on_behalf_of`, `app.channel` and `app.stamp` to that statement. So a session costs no more round trips.

1. **The source.** `bind_actor()` (new) sits beside `bind_tenant()`. `get_current_user` in `acb_auth/deps.py` calls it at the end of each of its branches. Only there are the member, the agent, the sandbox and the connection all known. No write of a logged table comes before that call. No header, body or query names the actor.
2. **One stamp variable.** `ACTOR_VIA` moves from `routes/projects/core.py` to `acb_common/db.py`, and `core.py` imports it. Its writers do not change. The rules of `capture_actor_via` move into the auth dependency, so a write from Email, Tasks or Notes gets a channel too.
3. **The channel.** The import job and the discard bind `import`. `chat:` reads as `chat`. `mcp:` and `dispatch:` read as `agent`, and a dispatched run has the actor `agent:<name>`. The stamps `github` and `whatsapp` read as `automation`. A member with any other stamp, or none, reads as `app`.
4. **A pooled connection.** The settings are local to the transaction, so the next borrower never gets them. Each session sets all of them, empty ones too. A commit inside the block ends them, and it ends the tenant too, so a later write in that block is refused as today. `clear_tenant()` and `release_tenant()` also end the actor of a request. A nested `bind_tenant()` keeps the actor, and its release gives the outer actor back.
5. **A session that is already open.** A writer that changes the actor or the stamp inside a session, as `github_issues.py` does, calls `set_session_actor(db)` (new).
6. **A background job.** A job binds its own name, such as `system:github`, or the member who started it. A job that binds no name gets an empty actor and the channel `automation`. The service identity `system:internal` writes with that name and the channel `automation`.
7. **A direct SQL fix.** No session of ours ran, so `app.channel` is not set. Not set means NULL or an empty string, because a reused connection gives an empty string after a commit. Read each setting with `nullif(current_setting(..., true), '')`. The trigger then writes `direct`, and `db_role` names the login. The person may name themselves first, inside `BEGIN`, with `SELECT set_config('app.actor', 'fix:<name>', true)`.
8. **An error text.** A database error on the setup statement can show the address of the member in the log of the server. That log already holds addresses, so this is accepted (LOG-3).
9. **An unknown actor** reads "Unknown person" on a screen, with the channel and the time. The log never guesses a name.

After LOG-2, migration 168 fills `pm_task_tombstones.deleted_by` for new deletes with no other change.

#### 3.8a.5 The triggers

1. **Create and change.** Two `AFTER` triggers, one for INSERT and one for UPDATE, run once for each statement. Each reads its rows as a set, and it writes all log rows with one INSERT. Postgres refuses one trigger for both events here. So a tag delete over 500 tasks adds one INSERT, and not 500. The bulk door writes task by task, so it gets one small INSERT for each write, and no new round trip.
2. **Delete.** One `BEFORE DELETE` trigger for each row writes the full row. The task row also carries its assignees, and the project row carries its grants. The database removes those children by itself after that. The trigger of a child looks for its parent row first. A missing parent means a cascade, so the trigger writes nothing. A parent that is still there means a direct unassign or a direct revoke, so it writes a row. This rule is for a grant, an assignee and the tables of LOG-5 (items 14 and 15). A subproject always writes its own `delete` row, because LOG-4 reads it. Migration 168 measured the same fact for an organization. The project row also carries its statuses and types from LOG-4, because the database removes them before the tasks. The task trigger reads each label from its own table first, by `status_id` and `type_id`. If that row is gone, it finds the id in the statuses and types of any project `delete` row with the same `tx_id`. A subproject often uses the statuses of a parent, so the row of its own project is not enough. A shared row never takes a label from a private project row. LOG-5 adds the epic contract and the repeat rule to the task row, and the fields and tags to the project row. A link still writes its row when one of its two tasks stays.
3. **Why before.** A project delete removes its tasks. The project of a task is usually gone at that moment. In a tree of three levels, the project of the lowest level can still be live. So the task trigger reads the live project first. If it finds none, it reads the name and the privacy in the `delete` row with the same `tx_id`. An older row of the project is never the source.
4. **The last state is the `delete` row.** In a delete of an archived tree, the database can empty `archived_root_id` of a project before it deletes that project. The `change` row of that update can have a higher `seq` than the `delete` row. So LOG-4 and LOG-6 read the `delete` row, and never the newest row.
5. **With the change, or not at all.** The log row is in the transaction of the change. A change that rolls back leaves no log row, and a change that commits always has one.
6. **It must not stop a normal write.** The function shortens each long value. An actor over 320 characters is cut, and a channel that is not empty and not known becomes `app`. An empty channel is `direct`. The table has no size CHECK.
7. **An organization delete** writes no row. The function stops when the `organization` row is gone, as in migration 168.
8. **The off switch.** The write has no flag, because the database cannot read our flags and a direct fix must be saved too. If a trigger breaks writes, the operator runs `ALTER TABLE <table> DISABLE TRIGGER <name>`. The migration file names each statement.
9. **Two updates of one task in one statement.** A delete can empty two references of one task that stays, such as its parent and its duplicate. The trigger then sees both versions together. It removes the step in between, and it writes one row for the full change.
10. **A subtask.** When only the parent task goes, the subtask stays. It gets a `change` row, because its parent is now empty.
11. **The people.** A row of `pm_task_assignees` has the entity `assignee`, and `entity_key` holds the person. `entity_id` is empty. A `became_shared` row of a task also holds its people, because the team did not see the earlier rows.
12. **A move.** The row holds the labels of the place where the task is after the act. The columns hold the old and the new ids of the project and the status.
13. **A repeat.** The next task of a repeat rule has the actor and the channel of the person who closed the last one.
14. **The other tables (LOG-5).** One trigger function, `pm_change_log_write_part`, writes the kinds `status`, `type`, `field`, `tag`, `link`, `repeat`, `contract`, `authority`, `stand_in`, `policy` and `guidance`. The project row carries its fields, tags, repeat rules, pinned pages, policies and rules for agents. The task row carries its repeat rule and its epic contract. So a cascade writes no row for them.
15. **A link.** `task_id` holds the first task of the link, and `entity_key` holds the second one. A delete of one task removes its links, and each link writes a row while the other task stays. If both tasks go in one statement, no row names the link. The row takes the name and the private answer of a deleted task from its `delete` row with the same `tx_id`. A merge of two tasks moves the link, and that row is in the story of the task that stays.
16. **Rules and access lists (LOG-5).** The owner decided on 2026-12-31 to log four more tables (task 7217). `pm_agent_policies` and `pm_agent_guidance` keep each version as a row, so a save gives a `create` row. The project row carries the newest version of each. `entity_key` holds the page of a pin, the person who may answer for a member, or the lane, member or box of a policy. A page has its own readers, so the log holds its id, no title and no quote of it. A retired rule is not in the project row, because it has its own row. A row with no project is shared. That is a stand-in, a policy or a rule of the whole organization, and a policy of a lane, a member or a box.

#### 3.8a.6 What the log saves, and what it leaves out

- **Each column is saved unless the trigger names it as left out.** So a new column is saved by default, and the fence asks its author to decide.
- **Left out of `pm_tasks`:** `updated_at`, `fields_at`, `recurrence_spawned_at`, `check_last_run_at`, `check_last_result`, `check_last_evidence` and the ClickUp sync columns.
- **Left out of the other tables:** `updated_at`, `position` and the ClickUp sync columns. On `pm_projects` those are `clickup_id` and `clickup_kind`. On `pm_task_links`, `note_read_at` stays out too, because it says that somebody read a note. On `pm_recurrences`, the counter `occurrences_made` stays out, because the row of the next task shows the repeat. On `pm_agent_guidance`, `quote` stays out, because it holds the words of a page that has its own readers.
- An update that changes only left-out columns writes no row. A comment moves only `updated_at`, so it writes none.
- **Secrets.** No logged table has a credential column, and no such column may be added to the log. The log cannot see a password that a person types in a task. That text is in the log for a year, as it was in the task.
- **An approval card of a workflow is a task.** So the log keeps the text of the card, with each record value that the card shows. The card is a private task of the owner of the workflow, so its row is private and no screen shows it. The row stays for a year, also after a delete of the card.
- **Size.** A text value keeps its first 100,000 characters. A JSON value over 100,000 characters keeps its keys only. `cut` names the column and its full length.
- **The reduced copy of production.** `infra/staging/minimise.sql` empties `pm_change_log` before its first delete and again before its token check. Without that, one token in a task text stops the nightly export.

**Not in the log.** Comments, files, watchers, personal plans (`pm_task_personal`), views, cycles, agent runs and GitHub mirrors have no log row. So a deleted task loses its comments and its files, as today. The exempt list of the fence holds each table with its reason.

#### 3.8a.7 Private work stays private, also after it is gone

**Private** means the work sits in a project with a `personal_owner` or a `sealed_at`. A sealed tree is the closed personal tree of a member who left, and no admin reads it (D63). That is the test of `_TENANT_PROJECTS_SQL` in `core.py` (D-OP-15). A project that only its members can open is a shared project here, because an admin reads it today.

1. **The row decides alone.** The trigger reads `personal_owner` and `sealed_at` of the project at the time of the change, and it writes `is_private` and `private_owner`. No later read needs the project or the task.
2. **When in doubt, private.** This rule applies only when the row names a project. If the trigger then finds neither the project nor the `delete` row of that project with the same `tx_id`, it writes `is_private = true` with no owner. A row with no `project_id`, such as a tag, a policy or a stand-in, belongs to the whole organization, and its row is shared.
3. **A link** is private when one of its two tasks is private. A shared row holds no name of a private thing. It then keeps the id and no label. A repeat rule stays in the project where a member made it. So when a repeating task leaves private work, the later changes of its rule stay private.
4. **Private to shared** (`move_task`). The trigger writes two rows. One private row holds both sides. One shared row, `became_shared`, holds only the task as it is now. Older rows stay private. A project whose private answer changes, by `personal_owner` or `sealed_at`, follows the same rule.
5. **Shared to private.** `assert_move_keeps_privacy` refuses this for a move. Two ways stay: a direct fix, and the seal of a personal tree (`seal_personal_tree` in `seal.py`), which can seal a shared node inside it. The trigger writes a private row with both sides. It also writes a shared row, `became_private`, with only the old side. Rows from the shared time stay shared, because the team saw them.
6. **The database holds the rule.** The table has FORCE row level security with the normal tenant policy. A second, restrictive policy is `FOR SELECT` only, and it hides each private row from each read of the app. It does not bind an INSERT, so the trigger can save a private row that its own session cannot read. The function uses no `RETURNING`, because that needs the read right. A DELETE that names a column needs the read right too. So the retention job sets `app.change_log_all`, and so does the script with `--private`. No other code sets it.
7. **Nobody in the app reads a private row,** and that includes its owner. The owner still reads the timeline of a private task while it exists.
8. **This is not a third visibility mechanism** (D12). It grants nothing and names no person or group. It only removes rows from every app reader. Who may open the lookup stays a permission check in the route.

#### 3.8a.8 The log is not a second feed

`pm_activities` stays the ONE feed that members read (§3.8). Its writers do not change. The project history of step 1 reads `pm_activities`, and it never reads the log. The log answers two questions only: "who deleted this?" for an admin, and "how was this saved?" for the person who runs the database. No analytics, search, chat context, My Day card or report reads it.

#### 3.8a.9 Who reads what, and the request shapes

| Read | Who | Private work |
|---|---|---|
| Project history (step 1) | Each member who can open the project (`load_visible_project`) | The owner sees their own. Nobody else sees it |
| Lookup of deleted work (step 4) | A member with both `admin:access:manage` and `data:org:read`, which an admin holds. Any other member gets 403 in words | Never. A private item answers 404, as an unknown id does |
| The script (step 2) | A person who has the database login today. Not the Operator Console (D64.5) | Only with `--private` |

**`GET /projects/nodes/{project_id}/history?before=&limit=`** (LOG-1). `limit` is 50 by default and 100 at most. `before` is the `next` value of the last answer.

- The answer holds `created_by`, `created_at`, `lead`, `rows` and `next`. A person is an address and a name.
- A row holds `id`, `at`, `by`, `via`, `text` and `changes` (`label`, `old`, `new`). The server makes `text` in plain words.
- It sends no other key of `meta`. A move says "Moved the project" and names no parent, because the reader may not see it.
- An archived project still answers. With the flag off, the route answers 404.

**`GET /projects/deleted?kind=&q=&by=&since=&until=&before=&limit=`** (LOG-6). `kind` is `project` or `task`. `q` searches the name and the human id. `by` is an address. With the flag off, both lookup routes answer 404.

- A row holds `kind`, `id`, `name`, `ref`, `project_name`, `deleted_at`, `deleted_by`, `on_behalf_of` and `channel`.
- A project row also holds the count of its tasks. A task that went with its project holds `deleted_with`, the name of that project.
- Only a delete row that is shared is listed. So a task that was private at its delete is not found.

**`GET /projects/deleted/{kind}/{id}?before=&limit=`** (LOG-6) gives the item as it was at its delete, and its shared changes, newest first.

- The answer holds the keys of a list row, then `fields` (`label`, `value`), `changes` and `next`. A change holds `at`, `by`, `on_behalf_of`, `channel`, `text` and `changes` (`label`, `old`, `new`).
- An id goes out as the name that it had. If the log holds no name for it, the value reads "not known".
- `q` is a part of the name, or the human id with or without its `#`. `until` is not in the range. A time with no zone is UTC.
- `tasks` counts the tasks of the project itself. A subproject that went with it has its own row, with its own count.
- A policy or a rule for agents gets a new row at each save, so the words say "saved" or "retired", and never "added".
- ⚠️ Turn the flag on only after LOG-5 is live. Its index serves the link half of the story of a task. Without it, each open of a task can read the whole log of the organization.
- The cursor holds a time and a count, and never `seq`, because `seq` counts the private rows too.

All three are reads, so no write contract exists. A dispatched run gets 404 on the two lookup routes. An outside agent gets the 401 of each route that is not on its list. The one reader of the table is `routes/projects/change_log.py` (new).

**The chat twin.** `project_history` (LOG-1) and `find_deleted_work` (LOG-6) are class A tools with a row in `acb_common/app_manifests/projects.py`. The routes decide who may read. Neither is open at the MCP door (`off_door`), because nobody asked for them there. Names and text go to the model as `untrusted_text`.

**The flags.** `PROJECTS_HISTORY_ORGS` opens step 1. `PROJECTS_DELETED_LOOKUP_ORGS` opens the lookup. Both are empty by default, and both reload with no restart. The project flag of the router still applies.

#### 3.8a.10 The screens

**Project history.** The Overview of a project gets one line in its body. The header keeps its one plain line, and this section adds nothing to it (`one_projects_app.md` §9e, HDR-1). The line reads: "Created by Mahesh on 3 November · Lead: Priya · History". A click on History opens a `Modal`. The row menu of a project, a folder and a space has the same entry.

- A row reads as a sentence: "Priya renamed the project", then "Launch → Launch 2027", then the time.
- The channel shows only when it is not the app: "in chat", "by an agent", "by an import" or "automatically".
- The empty state says "No changes yet." An error keeps the line and offers "Try again".

**Deleted work.** Projects settings gets one more section in the Organization group (`projects_settings.md` §4.4). It has a search field, a choice of Projects or Tasks, a person and a date range. Each row says the name, who deleted it, when and how. A click opens the item as it was, and its changes.

- A member who is not an admin sees the section and reads "Only an admin can look up deleted work."
- The page says "Entries stay for one year. Private work is never shown here." It has no Restore button.
- On a phone, both screens are full-width lists, and the filters open in a sheet.
- The tree answer has the key `deleted_lookup: true` only where the flag is on. Without the key, the section does not draw.
- The days of the range are days of the reader, and the last day is in the range.

Every part comes from `DESIGN_SYSTEM.md`: `Modal`, `Input`, `SelectButton`, `SearchPicker`, `ShowMore`, `Badge` and `Skeleton`. `crm/components/ChangeHistory.tsx` is the model for a row.

#### 3.8a.11 One year, and the rules of a delete

- **Retention.** The daily job `jobs.prune` deletes each row older than 365 days. A hook in `worker.prune_hooks`, `gateway/change_log_prune.py` (new), does it, as `member_action_prune.py` does. It deletes 5,000 rows in one statement, and 20 such batches for each organization in a day. All prune hooks share one transaction, so this hook sets `app.change_log_all` back to an empty string before it returns. The hook writes the line `change_log.pruned` on each run, also when no row is old.
- ⚠️ `jobs.prune` runs only where `JOB_QUEUE` is on. LOG-8 is not done until its log line shows on production.
- **Tombstones.** The same hook does not touch `pm_task_tombstones`. Their retention stays open (§11.27).
- **An organization delete** removes its log rows with the cascade.
- **A member purge** keeps the rows. "Purge the person, keep their work" is the rule (`colleague_onboarding.md`), and a purge deletes no `pm_` row (D63). LOG-3 adds the count to `_PURGE_KEEPS` and to its twin in `packages/acb_skills/acb_skills/org_admin_more_tools.py`. The count leaves out private rows, and the text says so.
- **An erasure request.** No rule in the repo erases one person from `pm_` rows today. This section adds none. A row can hold a person's text for a year, and backups keep their own time (`backup_and_restore.md`).
- **A data export.** No export of one organization exists yet (`saas_multitenancy.md`). When it is built, it must leave out private log rows, because an admin receives the file.
- **The script.** `scripts/pm_change_log.py` (new, LOG-4) prints the story of one task or project by id, and the newest deletes of one organization. It only reads. It prints no private row unless the person gives `--private`. It asks for `--org` (the id of the organization) and `--reason`, and it refuses to run without them. It also refuses when the box has no journal. Each run writes one line to the journal of the box: the login, the organization, the id, the reason and the `--private` choice. That line holds no task text.
- **D64.5 stands.** No Metorite staff role and no console page reads the log. On an organization of a customer, a person runs the script only when the owner asks for it. Each demo uses a test project of our own organization.

#### 3.8a.12 The slices

| Slice | Task | Scope | Risk | Depends on | Fence |
|---|---|---|---|---|---|
| **LOG-1** | 7213 | Step 1. The history route, the line, the dialog and `project_history`. No migration. Dark behind `PROJECTS_HISTORY_ORGS` | STANDARD UI | None | `tests/unit/test_project_history_r8.py`, `projects/lib/projectHistory.test.ts` |
| **LOG-2** | 7214 | Step 2. §3.8a.4: the actor and the channel on each transaction, and the name of each job that writes a logged table. No migration | HIGH | None | `tests/unit/test_session_actor_r8.py` (new) |
| **LOG-3** | 7215 | Step 2. The table, its two policies, the guard, the write function, and the triggers of `pm_projects` and `pm_project_grants`. Also `minimise.sql`, `_PURGE_KEEPS` and the coverage fence | HIGH, migration | LOG-2 live in an earlier release | `tests/unit/test_pm_change_log_r8.py` (new), `tests/unit/test_pm_change_log_coverage_r8.py` (new) |
| **LOG-4** | 7216 | Step 2. The triggers of `pm_tasks` and `pm_task_assignees`, the statuses and types on the `delete` row of a project, the privacy rules on a move and on a cascade, and the script | HIGH, migration | LOG-3 | `tests/unit/test_pm_change_log_privacy_r8.py` (new) |
| **LOG-5** | 7217 | Step 3. The triggers of `pm_task_statuses`, `pm_task_types`, `pm_custom_fields`, `pm_tags`, `pm_task_links`, `pm_recurrences`, `pm_epic_contracts`, `pm_project_authorities`, `pm_answer_stand_ins`, `pm_agent_policies` and `pm_agent_guidance` | HIGH, migration | LOG-4 | The fences of LOG-3 and LOG-4, extended |
| **LOG-6** | 7218 | Step 4. The two lookup routes and `find_deleted_work`. Dark behind `PROJECTS_DELETED_LOOKUP_ORGS` | HIGH | LOG-4 | `tests/unit/test_deleted_work_r8.py` (new) |
| **LOG-7** | 7219 | Step 4. The Deleted work section | STANDARD UI | LOG-6 | `projects/lib/deletedWork.test.ts` (new) |
| **LOG-8** | 7220 | Step 4. The retention hook | HIGH | LOG-3 | `tests/unit/test_pm_change_log_prune_r8.py` (new) |

**Done when.**

- **LOG-1.** A project shows its maker, its lead and its changes. A member who cannot open the project gets 404. A move from a hidden parent names no parent.
- **LOG-2.** Two requests on one pooled connection never share an actor. A job, a chat write, an agent write and a dispatched run each give the right pair. A task delete fills `deleted_by`. The count of statements for each session does not change.
- **LOG-3.** A create, a rename, a new lead, a Share, an automatic grant, a move and a delete each write one row. A rollback writes none. A direct SQL change reads `direct`, also on a connection that ran a tenant session before. An UPDATE of the log fails. An organization can still be deleted. The export of `minimise.sql` passes with a token in a logged text. "One row" means one row for each changed row of each statement. So a move to the top level can write two rows, because `move_node` sends two updates. A delete of an archived tree can also write a `change` row for `archived_root_id`, which the database empties.
- **LOG-3, privacy.** A personal project, a sealed project and their grants give private rows. The app role writes them with no error, and it reads none of them. A project that becomes private, or shared, gives the two rows of §3.8a.7. The shared row names nothing private.
- **LOG-4.** Deleting a project with 3 levels keeps each task with its text, its people and its project name. Each task keeps its status name and its type name, also when a parent project owns them, and when only a subproject is deleted. An import discard does too. A comment writes no row. A tag delete over 500 tasks adds one INSERT. A bulk edit of 500 tasks and an import of 2,000 tasks each take at most 20% longer than before, for the whole request. If one takes longer, the builder stops and reports the numbers on the task before the merge. The method: one database, with the old code and the new code in turn, and the pairs compared. The suite holds no clock limit, because the load of the box moves the time. The time of a project delete grows in a straight line with its tasks. The index `idx_pm_change_log_gone_projects` (migration 923) holds that.
- **LOG-4, privacy.** Each case of §3.8a.7 holds after the project is gone: a private delete, a project cascade, both moves and a missing project. The app role creates, changes and deletes a private task with no error, and then it reads no row of that task. A sealed tree counts as private. A direct unassign writes a row, and a cascade writes no second row.
- **LOG-5.** A change of an organization-wide tag is a shared row. A tag rename over 40 tasks writes one tag row and 40 task rows with one `tx_id`. A status delete shows where each task went.
- **LOG-6.** An admin finds a deleted shared task and its deleter. A member gets 403. A private task, a task of another organization and an unknown id give the same 404. An agent gets 404.
- **LOG-7.** `visual-review` passes at four widths, in light mode, at compact density and under a changed accent.
- **LOG-8.** A row of 366 days goes, and a row of 364 days stays, private rows too. Another organization keeps its rows.

**The commands and the gates.** Each backend slice runs `bash scripts/dev_db.sh` first, because an R8 test skips without a database. Each command starts with `uv run pytest -q -p no:cacheprovider`. The build of each slice is AGENT-SAFE.

| Slice | The tests of the command | OWNER-GATE part |
|---|---|---|
| LOG-1 | `tests/unit/test_project_history_r8.py tests/unit/test_chat_parity.py tests/unit/test_projects_chat_coverage.py tests/unit/test_projects_ui_actions.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_flag_reload.py`. Then `npx tsc --noEmit && npx vitest run projectHistory` in `workbench/control_plane` | The flip of `PROJECTS_HISTORY_ORGS` |
| LOG-2 | `tests/unit/test_session_actor_r8.py tests/unit/test_tenancy_boundary.py tests/unit/test_projects_actor_via.py tests/unit/test_tenant_request_binding.py` | None |
| LOG-3 | `tests/unit/test_pm_change_log_r8.py tests/unit/test_pm_change_log_coverage_r8.py tests/unit/test_pm_change_log_writers.py tests/unit/test_tenancy_boundary.py tests/unit/test_admin_member_purge.py tests/unit/test_org_admin_more_tools.py tests/unit/test_staging_minimise_r8.py` | None. The release applies the migration |
| LOG-4, LOG-5 | The LOG-3 command and `tests/unit/test_pm_change_log_privacy_r8.py`. LOG-5 adds `tests/unit/test_pm_change_log_parts_r8.py` | A run of the script on production |
| LOG-6 | The LOG-1 command, with `tests/unit/test_deleted_work_r8.py` in place of the first file | The flip of `PROJECTS_DELETED_LOOKUP_ORGS` |
| LOG-7 | `npx tsc --noEmit && npx vitest run deletedWork` in `workbench/control_plane` | None |
| LOG-8 | `tests/unit/test_pm_change_log_prune_r8.py` | A flip of `JOB_QUEUE`, if it is off |

**The coverage fence** fails in each of these cases. `test_pm_change_log_coverage_r8.py` holds cases 1 and 2, and `test_pm_change_log_writers.py` holds cases 3 and 4 with no database:

1. A `pm_` table of the real database has no log trigger for insert, update and delete, and it is not on the exempt list with a reason.
2. A logged table has a column that is on neither the saved list nor the left-out list of the test.
3. A module writes a logged table and is not on the writer list. The list says for each one: a request, a job that binds a name, or exempt with a reason.
4. Code outside the migrations turns a trigger off, empties a `pm_` table, sets `session_replication_role`, or names `pm_change_log` or `app.change_log_all` outside the known files.

LOG-3 adds the table to `infra/postgres/generated/`. Each fence is advisory until its slice builds (R7).

#### 3.8a.13 The ladder (D211)

| Rung | The demo on production | Slices |
|---|---|---|
| **1. See who changed a project** (demo task 7221) | Open a project. Read who made it, who leads it and what changed | LOG-1 |
| **2. Nothing gets lost** (demo task 7222) | Delete a test project with two tasks. The script then shows who deleted it, when, through what, and the text of both tasks | LOG-2, LOG-3, LOG-4 |
| **3. Everything else** (demo task 7223) | Rename a tag and delete a status on a test project. The script shows each task that changed | LOG-5 |
| **4. An admin finds deleted work** (demo task 7224) | Open Projects settings, then Deleted work. Find the test task by name and read who deleted it. Ask Mira the same question | LOG-6, LOG-7, LOG-8 |

The first year of rows ends one year after LOG-3. So the demo of rung 4 shows the log line of the retention job, and the R8 test proves the delete.

#### 3.8a.14 Out of scope

A restore of deleted work. A log of who READ something. Comments and files of a deleted task. The change logs of CRM, Knowledge and email. A log before LOG-3 ships: the past cannot be made again. A lookup for project leads. An export of the log.

### 3.9 `pm_views` + `pm_view_task_positions` — saved views and manual order
`pm_views`: `id` · `project_id NOT NULL REFERENCES pm_projects ON DELETE CASCADE` ·
`name TEXT NOT NULL` · `view_type TEXT NOT NULL CHECK (view_type IN ('list','board'))` ·
`config JSONB NOT NULL DEFAULT '{}'` (**presentation top-level** — `fields`, `column_by`,
`sort_by`, `swimlanes`; **query constraints under `config.filters`** — status/assignee/
type/tag arrays + `include_subtree BOOLEAN`) · `position DOUBLE PRECISION` · `created_by` ·
timestamps. Each node has one Board view at position 200 (`column_by: status`, manual sort),
made with the node (task 6725). A root space also gets the List view "All tasks".

**The order board (task 6725, HIGH, AGENT-SAFE, no flag).** The page keeps the hand order and
each member's Subtasks mode on the first board view of the OPEN project. Before this task only
a space had one, so a drag in a child project did not hold. `core.seed_order_board` makes the
view on each path that creates a node. A migration gives it to each older node.

- **V1.** The route, a template, an import, a personal root, an area and a plan each give a new
  node exactly one board view at position 200. Folders count.
- **V2.** After the migration, each node of each organization has a board view below position
  300. The new row has the organization, `created_at` and `created_by` of its project. A second
  run adds no row.
- **V3.** The migration gives the same rows as a bound owner under FORCE RLS and as a superuser.
- **V4.** An import that ended before the migration can still be discarded. A saved view of a
  member still blocks the discard.
- **V5.** A drag inside a column of a child project holds after a reload. The order of the
  parent does not change.
- **V6.** A child with a saved board view keeps the chip of that view. Drags write to "Board".
- **V7.** The Subtasks mode of a child holds after a reload, per member.
- **V8.** A folder that becomes a project has its board.

Fences: `tests/unit/test_project_board_views_r8.py`, `tests/unit/test_project_board_creators_scan.py` and `projects/lib/board.test.ts`.
**Known gaps.** The chat can delete "Board" by name (`delete_view`), and then the order has no
home again. A member who sees a child and not its space gets the dashboard on that child, with
no task board.

`pm_view_task_positions`: `id` · `view_id NOT NULL REFERENCES pm_views ON DELETE CASCADE` ·
`task_id NOT NULL REFERENCES pm_tasks ON DELETE CASCADE` · `position DOUBLE PRECISION NOT
NULL` · `group_key TEXT` · `UNIQUE (view_id, task_id)`. Fractional indexing exactly per
`paca_pm_research_2026-08.md` §2.4: no rank column on `pm_tasks`; unpositioned tasks sort
by `created_at`; the first drag materialises the group. **This is what lets the People
Center master board and a Sales-slice board order the same task differently without
fighting.**

### 3.10 What is deliberately absent
No `pm_sprints` (**reversed by D195: SP-1 adds a cycle table, §13**), no `pm_custom_field_definitions`, no attachments table (bind `/tasks`'s
`gtd_attachments` pattern later or reuse the email/notes storage seam — additive), no
notifications table (the platform inbox owns notification concerns), no closure table, no
`position` on `pm_tasks`.

---

## 4. API surface

Layout mirrors `routes/crm/`: a `routes/projects/` package where `core.py` is the leaf
(router + entity registry + models + SQL helpers) and feature modules register routes on
the shared router as an import side effect; every path is a literal, so import order is not
load-bearing. Registered in `main.py` with the standard fail-soft `try/except`, listed in
`tests/unit/test_org_access_enforcement.py::GATED_ROUTERS`.

```python
router = APIRouter(
    prefix="/projects", tags=["projects"],
    dependencies=[require_feature_router("projects")],
)
from gateway.db import get_db as _get_db  # the shared engine seam (BO-10 / D-CRM-4)
```

**The engine seam is non-negotiable:** `routes/projects` contains **zero**
`create_async_engine` calls; it consumes `gateway/db.py` (the seam WS-26a built and proved
on tasks). No engine 13.

| Module | Endpoints |
|---|---|
| `tree.py` | `GET /projects/tree` (the granted forest, nested) · `GET/POST /projects/nodes` · `GET/PATCH/DELETE /projects/nodes/{id}` · `POST /projects/nodes/{id}/move` · grants: `GET/POST/DELETE /projects/nodes/{id}/grants` |
| `tasks.py` | `GET/POST /projects/tasks` (list contract: allowlisted sorts, `?q=` FTS, filters incl. `project_id` + `include_subtree`, keyset pagination) · `GET/PATCH/DELETE /projects/tasks/{id}` · `POST /projects/tasks/{id}/move` · assignees `PUT/DELETE` · links `POST/DELETE` |
| `activities.py` | `GET /projects/tasks/{id}/timeline` · `POST /projects/tasks/{id}/comments` · `PATCH/DELETE /projects/comments/{id}` · `POST /projects/activities/{id}/revert` (field_change only) |
| `admin.py` | statuses + types CRUD per root project (`RESTRICT` delete answers 409 naming the count in use) |
| `views.py` | views CRUD · `PUT /projects/views/{id}/positions` (bulk upsert) |
| `me.py` | `GET /projects/assigned-to-me` — the flat "what is mine" read |
| `personal.py` (WS-27e) | `GET /projects/my/inbox` · `GET/POST /projects/my/project` · `POST /projects/my/tasks` · `PATCH /projects/tasks/{id}/personal` · `POST /projects/tasks/{id}/{complete,defer}` · `GET /projects/my/contexts` |
| `mapping.py` (WS-27b) | no routes — the three suggestion signals and their combination, kept apart from the importer because a proposal and an application are different acts (D-PM-10) |
| `import_clickup.py` (WS-27b) | `POST /projects/import/clickup/plan` (proposes a Center per Space, writes nothing) · `POST /projects/import/clickup` (applies the confirmed mapping) |
| `sync.py` (WS-27c) | `POST /projects/sync` · `GET /projects/sync/status` · `GET /projects/sync/conflicts` |

Patterns carried from `routes/crm/core.py`: the frozen `Entity` registry dict (segment
matched against it, never interpolated), sort keys as an allowlist (unknown = 422), typed
JSONB/timestamptz binds, two models per entity (output = column names 1:1; one all-optional
input for POST+PATCH with create-time requirements on the registry).

**Read model (D-PM-3):** a project (and its subtree) is visible to a caller when a grant
row on it or an ancestor matches `org`, `group:<slug>` for a group the caller belongs to,
or the caller's email (case-insensitive) — **or** the caller is assigned to the specific
task ("assigned-to-me always sees its own tasks"). Non-visible ⇒ **404, never 403** (R5).
Full-portfolio view (the People Center's "all departments") additionally requires
**`data:org:read`** — the slug D14 measured at zero consumers; this is deliberately its
first consumer, making `manager`'s org-wide visibility a mechanism instead of a name.
Writes: task-level writes for any caller who can see the project; project/status/type/grant
admin for the project's `lead`, `created_by`, or `admin:members:manage` holders.

**Rules that bind** (`user_management_contract.md`): identity from `X-User-Email` only
(R3); no `PUBLIC_ROUTES` additions — the BFF proxies everything (R2); server-side checks
first (R9); email comparisons case-insensitive both sides (R10); destructive deletes report
what cascaded (R7/R8) — deleting a project names the subtree/task/activity counts.

**Events:** every mutation emits `pm.task.created|updated|status_changed|assigned|
comment_added` and `pm.project.*` through `ingestion/event_hooks.emit_event` — the same
path ClickUp webhooks use today, which is what makes §6.3's automation binding one seam
instead of a new bus.

---

## 5. UI

```
workbench/control_plane/src/app/projects/
  page.tsx                      # tree sidebar + active view (list | board)
  components/*.tsx              # ProjectTree, TaskListView, TaskBoardView, TaskPanel,
                                #   TimelinePane, ViewSettings, StatusAdmin
  lib/*.ts + *.test.ts          # pure helpers: fractional positions, grouping, filters
src/app/api/projects/[...path]/route.ts   # BFF proxy (gatewayHeaders(), force-dynamic,
                                          #   AbortSignal.timeout, byte-exact passthrough)
```

**Registration — the five-place checklist does NOT apply** (this is an app, not a Center),
but the app-slug half does, and it is both-ways invariant-tested:
1. `acb_auth.permissions.FEATURES` gains `"projects"` (beside `"tasks"`).
2. `feature_catalog` row in the WS-27a migration: `('projects','Projects','Departments,
   projects and team tasks','/projects','apps', 56, false)` — **`is_default false`**, the
   D-CRM-3 posture: reaches `*`-holders and `admin` until an admin grants it.
3. `nav.ts` `PANES` entry + `access.ts` `HREF_FEATURES` `/projects → projects`.
4. `tests/unit/test_org_access_control.py` — the existing catalog↔FEATURES both-ways
   invariants pick the slug up automatically; add the named
   `test_projects_is_registered_on_both_sides` per the WS-26a precedent.

**Center projections (the (app + scope) rule, `department_centers.md` §1 rule 2):**
- `lib/centers.ts` People Center: flip a sub-app to
  `{label: "Projects & work", status: "live", href: "/projects"}`.
- Every other Center gains/updates a sub-app `{status: "live", href:
  "/projects?center=<slug>"}`. The query param is **presentation only** — it pre-filters
  the tree to projects granted `group:<slug>`; the server's grant model is what actually
  scopes data, so a hand-edited URL shows nothing the caller couldn't already see (R9).
- **Refuse any per-Center fork of the app in review.**

Conventions: Tailwind v4 semantic tokens only; Lucide icon names as strings; zustand +
pure `lib/` helpers with colocated vitest; drag-drop writes one `pm_view_task_positions`
upsert per drop (the board's cross-column drag patches whatever field `column_by` names).

---

### 5.1 The tree grammar — space, folder, project, subproject

**Owner directive, 2026-08-31.** Migrations 193 and 194. The tree had one
node type and no depth limit. Real trees grew five levels of identical rows,
and no row showed what it was.

The grammar is now:

```
space (root) -> [folder] -> project -> [folder] -> subproject
```

**Projects count toward the depth. Folders do not.** A space is generation 1,
a project is 2, and a subproject is 3. Three is the limit. A folder groups
the nodes below it. A folder does not nest, it holds no tasks, and it is
never a root.

`pm_projects.kind` holds `project` or `folder`. NULL reads as `project`
(R6). The grammar itself is one pure function,
`core.assert_node_grammar`. It is not a CHECK constraint, because the rules
must read the parent chain, and a CHECK cannot walk one. Create and move
both call it. A PATCH cannot change a kind: a folder that became a project
would move past every rule.

**A LEVEL is derived, and never stored.** `core.node_level` reads the kind
and the generation. A stored level and the tree can disagree, and the tree
is the fact.

**What each level does:**

| Level | Shows | Run state | Icon | Holds tasks |
|---|---|---|---|---|
| space | a dashboard of the whole subtree | no | its own | no |
| folder | a dashboard of the projects below | no | folder glyph | no |
| project | its views, with the subtree folded in | yes | run-state dot | yes |
| subproject | its own views | yes | run-state dot | yes |

**Status of "Holds tasks: no": ENFORCED 2026-10-26 (WS-64).** Until then the
server refused only a folder, and the chat filed six tasks on a space. The
rule is one helper, `core.assert_holds_tasks`. Create, single move, bulk
move and intake capture call it.

A space is a team root. A personal root is not a space, because it holds the
member's Inbox. `tree.move_node` refuses to move a project to the top while
the project holds live tasks of its own. A task that already sits on a space
still reads, edits and moves out.

The chat refuses a space before its card and lists the projects inside. The
picker and the Move dialog mark a space as no home for a task. Fences:
`test_projects_space_holds_no_tasks.py`, its `_r8` twin,
`test_projects_chat_space_rule.py` and `pickerTree.test.ts`.

**A space is not a project.** It shows a roll-up, and it has none of a
project's views. A folder does the same for the projects below it. A
project that holds subprojects keeps its views and adds the subtree to
them. To see one subproject alone, click that subproject.

**Only a project or a subproject has a run state.** A space summarises and a
folder groups. Neither does work, so neither starts, pauses or stops.
`core.assert_run_state_allowed` refuses the write. The menu also hides the
control, but the refusal is the fence.

**One endpoint feeds every roll-up.** `GET /projects/nodes/{id}/summary`
counts the subtree in two grouped queries. It gives the totals, the counts
for each category, the overdue count, and one line for each direct child.
Every count passes through the caller's own task-visibility clause. A
roll-up that added rows the reader cannot open is a disclosure channel in a
summary's clothes.

⚠️ **A parent's OWN tasks are a row, and the row comes first.** Owner
question, 2026-09-17: *"If a project has subprojects, and the project itself
has tasks in addition to subprojects."* The subtree walk starts below the
node, so the node is never among its own descendants. The totals counted its
tasks and no child row carried them. A project with 12 of its own tasks and
13 below it showed 25 over rows that added to 13.

The endpoint returns an `own` block beside `children`, and it guarantees
this: `own.tasks + sum(children.tasks) == tasks`. The dashboard draws `own`
as the first row, labelled **Direct work**.

**The row is absent in two cases, and each one is a rule.** A leaf has no
children, so its own work is the whole dashboard and the Progress card
already states it. A parent that delegates everything owns nothing, and a
row reading 0 beside real rows looks like a figure that failed to load.

⚠️ **A scope toggle was rejected in its place.** A toggle hides the answer
behind a control, so the arithmetic only reconciles if the reader thinks to
click. The failure here is a page that does not add up on FIRST read.

**Fences:** `tests/unit/test_projects_node_summary.py` pins the server
invariant against a real Postgres (R8).
`src/app/projects/lib/dashboardRows.test.ts` pins when the row draws. Both
halves matter. A correct `own` block that the client declines to draw is the
same defect one layer up.

**The portfolio adds one row for each project** (AH-2, task 5129, built
2026-12-04, not merged). `GET /projects/summary` keeps each key it had, and
adds `project_rows` for the Projects Home (`navigation_shell.md` §4.6.7).
The rows obey these counting rules:

1. **Which projects.** Each project at level `project` in the forest of the
   route, with its status. Its count covers its subtree, and it equals
   `GET /projects/nodes/{id}/summary` of that project. The forest leaves out
   each personal, sealed and archived node. A task that the task clause
   admits in such a node counts nowhere.
2. **A project under a hidden parent.** A member can see a project through
   a grant on that project alone. Such a project gets a row with `space_id`
   null. One batched read (`tree._GENERATIONS_SQL`) gives its true level. A
   subproject under a hidden parent gets no row. A node with an archived
   node above it gets no row. The old keys do not change: `children`, the
   totals and `projects` stay as they were.
3. **The counts.** `tasks`, `overdue`, `due_next_7d` and `by_category` come
   from the one grouped read of the route (`tree.portfolio_counts_sql`).
   `overdue` is the rule of `due_day.overdue_sql`. `due_next_7d` is open work
   due from the reader's today to six days later, the rule of
   `analytics.load_sql`.
4. **The health.** `latest_update` holds `health` and `posted_at` of the
   newest live update, from one read (`rollup.latest_update_heads`). The key
   is absent when the project has no live update, or while
   `PROJECTS_UPDATES_ORGS` leaves the org out. The body and the author never
   leave this read.

The chat tool `project_summary` names, for the portfolio, the projects with
overdue tasks or a latest update at risk or off track. It says "among the
projects listed", because the rows hold only what the member can open. Fence:
`tests/unit/test_projects_summary_r8.py` (R8).

**AH-3 (task 5130) adds `home_totals`** to the same route, additively. It
holds `projects_active`, `overdue` and `due_next_7d`, over the tasks of the
old totals plus the tasks under a project row with `space_id` null. The old
`overdue` key does not change. Fence: `TestTheHomeTotals` in
`tests/unit/test_projects_summary_r8.py` (R8).

**Space Settings** changes the name, the icon and the icon colour. Open it
with a right-click on the space. `pm_projects.icon` holds a themed icon
NAME, and `pm_projects.icon_slot` holds a slot from 1 to 8 on the
categorical ramp. Neither column holds a colour. The theme decides which
pack draws the glyph, and what the hue is in light mode and dark mode. A
hex value in these columns is the one thing `DESIGN_SYSTEM.md` rule 1
refuses, and a later re-theme cannot reach it.

🔭 **FUTURE — a space belongs to a team.** When departments, teams and
groups exist, a space gets an owning team. The space then appears in that
team's Center. The seam is already here: a `pm_project_grants` row with a
`group:<slug>` subject is how a Center gets its slice today (D12). So the
future column names an owner. It is not a second grant mechanism, and it is
not a second dialog — it is a third field in Space Settings.

**Fences:** `tests/unit/test_projects_node_kind.py` and
`tests/unit/test_projects_space_identity.py` read each CHECK out of its
migration, then exercise every refusal.
`workbench/control_plane/src/app/projects/lib/tree.test.ts` pins the UI
half: `childCreationOptions`, `levelOf`, `hasRunState`, `showsDashboard` and
`spaceMarker`. It also asserts that every icon the picker offers is present
in the themed registry.

#### 5.1a Amendments of 2026-08-31 — owner directives, patterned on Plane

The owner asked for six changes on 2026-08-31. Each shape below follows a
named surface in Plane (github.com/makeplane/plane at commit `effd0c5`).
The colours and controls stay ours: every hue resolves through
`statusAccent` or the categorical ramp, never a hex value.

**The ramp holds twelve slots, and the hash uses eight.** Migration 195
widens the `icon_slot` CHECK to 1..12. Slots 9 to 12 are for an explicit
choice only. `hashSlot` keeps its modulus at 8, so no hash-assigned
context, tag or label repaints. The fence is "never lands outside the HASH
range" in `categorical.test.ts`. The icon picker offers 64 names, and
`tree.test.ts` checks every name against the themed registry.

**A project can show the dashboard beside its views.** `overview` joined
the view modes. It draws the same `NodeDashboard` a space shows, from the
same summary endpoint. It is never the default canvas. The filter bar, the
composer, the bulk bar and the triage rail hide on it.

**Analytics is a KPI strip over a per-space table.** One row for each
space, one column for each lane, an overdue column, and a totals footer.
The table reads the same `/summary` endpoint as the dashboards, so the two
surfaces cannot disagree. Plane's created-vs-resolved chart needs a time
series the endpoint does not carry, so `AnalyticsView.tsx` records it as
future work instead of drawing invented data.

**"My work" left the Projects sidebar.** `/tasks` is the personal lens
over the one store (D52 to D54). A second door inside Projects taught the
split that the D-PM-6 revision removed. The `my/*` gateway routes stay,
and `/tasks` serves them.

**The header holds view controls and one overflow menu.** Custom fields,
Tags and Lifecycle open from the overflow menu, not from three buttons
beside the view switcher. The composer bar shows only on the timeline
canvas, which has no in-place capture, and when the assign-work pre-fill
needs a visible place to land. Every other canvas captures in place
through `QuickAdd`, which inherits the group it sits in.

---

### 5.x The standalone app groups by Center (D22 amendment, 2026-08-10)

`department_centers.md` §5's dual-access rule names this app its first consumer:
the top-level `/projects` surface's primary grouping is **by Center** — the
caller sees each Center they hold access to (D12 membership or `group:` grant),
containing that Center's projects and tasks; org-tier holders see all Centers in
the same layout; a Center the caller cannot access never renders as a group
header. This is an IA requirement on the portfolio/list views, not a new
permission model — visibility resolves through the same grants as everything
else. Carry into the acceptance of whichever remaining letter first touches the
portfolio/grouping views.

## 6. Integrations — bind, don't rebuild

### 6.1 Personal tasks (`/tasks`) — the org↔personal seam this spec exists for
The requirement: a `pm_task` assigned to a member appears in their personal GTD system, and
completing it in either place is one fact. **Since 2026-08-06 that is true by construction
rather than by synchronisation** — there is one row, and the personal view is a lens over
it (D-PM-6 revised). What follows describes the superseded mirror; it is kept for the
reader who needs to know what was rejected. ~~Mechanism is the Tasks app's
existing provider machinery mirrors `pm_tasks` where `lower(assignee) = user` into
`gtd_items` as `source='SYNCED'` rows (internal provider `metorite`, no credentials,
no broker gate — it is not an outward write). The GTD overlay (disposition, context,
energy, refile) is **never clobbered on re-sync** — the discipline `sync.py` already
enforces for ClickUp rows; completion state flows both ways (provider-of-record =
`pm_tasks`). The GTD lens maps `category` → disposition exactly as the ClickUp lens maps
stages today (done→DONE, backlog→SOMEDAY, assigned-to-me→NEXT, assigned-elsewhere→WAITING
with a `gtd_waiting` row). Result: clarify, calendar/timeboxing, Waiting-For, and delegation
all work on org tasks with **zero** changes to their code.

### 6.2 People (`people`) — assignment intelligence
Assignee pickers and the delegate flow read the existing directory + capability layer
(`fetch_people_for_clarify`, `capability_embedding`) — suggestion, never auto-assignment.
WS-24 N4's HR-field projection applies unchanged; the Projects app reads only directory
fields. The People Center's "Directory & org chart" sub-app remains WS-13's read view —
this spec does not build a parallel people store.

### 6.3 Workflows (`/workflows`) — automation, one engine
WS-27f emits `pm.*` events into `event_hooks.emit_event` → `workflows/triggers.
dispatch_event` (the path that already exists) and contributes **two node types**: a
`pm.update_task` action (multi-field patch through the ordinary service, so it gets
validation + a `field_change` activity with `created_by='system:workflow:<id>'` — Paca's
"mutate through the ordinary service" rule) and a `pm.task_event` trigger config (project/
status/assignee filters). Paca-grade engine uplifts — multi-branch switch conditions,
per-step input/output snapshots, due-date-offset triggers, the derived dependency map —
are **`workflows_app.md` backlog items** (single owner, D6); this spec records the demand
and stops.

**Written down 2026-08-06 — `workflows_app.md` §13.** The demand is no longer only recorded
here as a sentence: the engine spec now carries a full Paca-referenced uplift backlog,
**U1–U8**, each with the Paca design, this engine's measured current state, and a done-when.
The mapping from this section is exact: **U1 is the `pm.update_task` node** (WS-27f's first
half) and **U7 is agent dispatch** (§6.4, WS-27f's second half); U2/U3/U6 are the switch,
step snapshots and due-date trigger named above; **U4** (task retargeting over
`parent|children|blocks|…`) is the item this section had not named and is what makes "when
every child is Done, move the parent to Done" expressible at all. Nothing in §13 is built —
it is the reference an implementer picks up, so WS-27f no longer has to re-derive the engine
work from Paca's source.

### 6.4 Agents — assignment is dispatch
Assigning `agent:<name>` (WS-27f): the `pm.task.assigned` event carries the agent target; a
consumer creates the run through the existing orchestrator dispatch (the same seam chat
delegation uses), records an `agent_run` activity on the task immediately (Paca's
`agent.session.started` move — the handoff is visible in the timeline before the agent
says anything), and the agent works the task through a `skill-projects` tool family over
this API under its own `agent:<name>` identity — permission-intersected with the acting
member via `EffectiveAccess.intersect()`. Run completion/failure posts a closing activity.
**Agent edits are ordinary edits (D-PM-9):** during coexistence an agent may work linked
tasks as well as native ones, and its changes reach ClickUp through the WS-27c sync
chokepoint on exactly the same terms as the owner's own — auto-applying while
`ACTION_BROKER_ENFORCE` is off, attributable and timeline-reversible either way. Read
D-PM-9's Cost paragraph before building this: it names what that does and does not
guarantee.

> **Dark by default, 2026-10-04 (PR #622).** The run is behind
> `PROJECTS_AGENT_DISPATCH`, default OFF. With it OFF, the sink starts no run.
> It writes one `agent_run` row, "Assigning work to an AI agent is not
> switched on for this workspace.", and logs `projects.agent_dispatch_disabled`.
> The flip is the owner's, because a run spends credits (`work_plan.md` §6.1).
>
> ⚠️ The run has no acting member yet. The event carries no assigner, so the
> agent can reply on the timeline and cannot edit the task. H-240 owns that gap.
>
> **Status, 2026-11-07 (H-240, task 688): the run acts for the assigner.**
> `set_assignees`, `create_task` and `claim_task` put the signed-in member on
> `pm.task.assigned` as `assigned_by`. The emitter reads the verified session,
> never the body (`agent_dispatch.assigning_member`). The sink passes that
> member to `run_agent` as `session_user` and as the run's `user_email`. So
> each call that reaches this API comes as the member. The server then limits
> it to what the member may do. A `skill-projects` write shows a card first, and
> a run with no chat cannot pass it (gap 3 below).
>
> The event names nobody when the assigner is a signed outside agent, a
> service caller or a suspended member. Since H-444 gap 1, the cap refuses that
> event, and no run starts. A second run of one
> agent on one task does not start while the first run is live.
>
> The flag stays OFF. H-444 holds five gaps for the flip:
>
> 1. No cap limits the live runs. Built 2026-12-01 (task 4693), see below.
> 2. A workflow node does not wait for the run.
> 3. A `skill-projects` card denies in a run with no chat. The `skill-my-tasks`
>    writes (`my_tasks_delegate`, `my_tasks_update`, `my_tasks_move`) send no card.
> 4. The run acts with the full access of the assigner. The code does not yet
>    intersect it with the agent identity through `EffectiveAccess.intersect()`.
>    Task text from another member then drives a run with the assigner's access.
>    The flag must not flip before this gap closes.
>    **Built 2026-12-01 (task 4692), for the reads.** The owner chose the reach
>    rule (answer 88bdf55e, §9.12.10). The "Gap 4, the build" block holds it.
>    The writes become approvals in gap 3 (task 4695).
> 5. A write shows the assigner and `chat:projects-assistant`, not the agent.
>    **Built 2026-12-01 (task 4696).** A write of a dispatched run now shows
>    `agent:<name>`, with the assigner in `meta.on_behalf_of`. The next block
>    holds the rule.
>
> Fences: `tests/unit/test_projects_agent_dispatch_run.py` (the real sink and
> the real executor, on the R8 database) and `tests/unit/test_projects_automation.py`.
>
> **Status, 2026-12-01 (H-444 gap 1, task 4693): a cap on live runs.**
> `_RUNS` and `_LIVE` live in one process, so they cannot cap two workers.
> The cap reads the ledger table `pm_agent_dispatch_runs`, which migration 575
> adds. The ledger keeps one row for each run, with FORCE RLS on the org.
> Its `task_id` has no foreign key, so a task delete does not free a slot.
> The cap does not read `pm_activities`, so that table needs no new index.
>
> `agent_dispatch._admit` runs in the transaction that writes the "started" row.
> It takes `pg_advisory_xact_lock` on the org and the member. Then it counts the
> open ledger rows of that member and inserts a row for each run it admits.
> A row is open until the close of its run sets `closed_at` by `run_id`.
> A row older than 660 seconds does not count. That is the run timeout plus 60 seconds.
>
> A refused agent gets one `capped` row that tells the member to assign the
> task again later. The sink logs `projects.agent_dispatch_capped` and starts
> no run. A database error in the cap starts no run. The timeline keeps the
> "started" and closing rows, and both carry `run_id` and `assigned_by`.
>
> The three defaults are in `agent_dispatch.dispatch_cap`. **The owner confirmed all three on 2026-12-01 (task 4693, answer 59d4bf30):**
>
> 1. The limit is `CHAT_MAX_RUNS_PER_MEMBER` (D-3, 5 for each member), read
>    through `run_cap_limit`. No cap applies to the org as a whole.
> 2. An event with no member starts no run.
> 3. A limit of 0 starts no run. Chat reads 0 as "no cap".
>
> Acceptance, each a test in `tests/unit/test_projects_agent_dispatch_cap_r8.py`:
>
> 1. With limit N and N live runs, assignment N+1 starts no run and writes a
>    `capped` row.
> 2. The cap refuses a second worker that holds none of the runs.
> 3. Two assignments at once on two connections start exactly N runs.
> 4. A "started" row older than the window holds no slot. A run that ended
>    holds no slot.
> 5. An event with no member starts no run. A limit of 0 starts no run.
> 6. With the flag OFF, the `disabled` row does not change.
> 7. A task delete during a live run does not free its slot.
> 8. A run frees its slot by its run id when it fails, times out or stops on a restart.
> 9. A database error in the count or the insert starts no run.
> 10. The ledger refuses a task of another org.
>
> Verify:
> `uv run pytest tests/unit/test_projects_agent_dispatch_cap_r8.py tests/unit/test_projects_agent_dispatch_run.py tests/unit/test_projects_automation.py -q -rs`
> with the R8 database up. Expect 0 skipped.

> **Gap 5, the build (task 4696, AGENT-SAFE, D-PM-9).** Status, 2026-12-01:
> BUILT, and `PROJECTS_AGENT_DISPATCH` stays OFF. One signal carries
> the agent of a dispatched run to the gateway. It has three shared names, and
> gap 4 (task 4692) reuses them:
>
> - the ContextVar `acb_common.settings.RUN_AGENT`, bound only by the sink
>   `agent_dispatch._run_and_record` around its `run_agent` call.
> - the header `X-Run-Agent: <name>`, which `internal_auth_headers()` adds
>   only while the ContextVar is bound.
> - the field `UserContext.run_agent`, which only branch 1a of
>   `get_current_user` sets. Branch 1a reads the header from the request,
>   after the bearer checks. The branch-0 scan allows that read only in a
>   bearer branch, so branch 0 never reads it. It is not a `Header`
>   parameter, because each one made each app build slower (task 4842).
>
> The header does not use the `X-Agent-` prefix, because branch 0 takes each
> such header. Branch 1a reads the header only when the internal bearer
> checks, and only when it comes once. A valid name matches
> `[a-z0-9][a-z0-9._-]{0,63}`, the rule of the agent registry, so a name of 64
> characters works. `core.DISPATCH_VIA_PATTERN` holds `dispatch:<name>` for
> that length, for this prefix only. A name outside the rule sends no header
> and logs a WARNING. Each other branch, and each other value, ignores the
> header.
>
> **Done when, the write.** A write of a dispatched run has `created_by` set
> to `agent:<name>`. Its `meta.via` is `dispatch:<name>`, and its
> `meta.on_behalf_of` is the assigner. `capture_actor_via` binds that value
> and ignores the `X-Actor-Via` header, as it does for a sandbox call. It
> drops an `X-Actor-Via` header that starts with `dispatch:`, because that
> header is forged.
>
> **Done when, the rest of the run.** A field change of a dispatched run never
> folds into a prior row (`record_field_change`). A comment notice and a
> mention notice of a comment, or of a comment edit, name `agent:<name>` as
> the actor. A link and a reminder of the run
> keep the source `chat`. A child of the run (`call_agent`,
> `call_agents_parallel`, `call_agent_background`) writes as
> `agent:<child>`, for the same assigner.
>
> **Done when, the controls.** A run that is not a dispatch keeps the member
> and `chat:projects-assistant`. A forged `X-Run-Agent` with no valid bearer,
> or on a member request, changes nothing.
>
> **The comment rule.** A dispatched run may edit or delete only a comment of
> `agent:<name>` whose `meta.on_behalf_of` is the run's own member. It never
> changes a person's comment, the assigner's included. When a person edited
> the agent's comment, the run gets the 403 of MCP-G9 rule 1.
>
> The route checks the reach of the task first, so a comment out of reach
> stays a 404. The run reads the comment with a row lock, so it waits for a
> correction in flight. Its edit sets no person mark, and its delete leaves
> the trace of a person's delete. A person may edit or delete their own
> comment, and a comment of an agent whose `meta.on_behalf_of` is that
> person. No other member may.
>
> **Open after gap 5.** The notices of `routes/projects/tasks.py` (an
> assignment and a mention in a description) still name the assigner as the
> actor. That file is in an open pull request, so a follow-up task changes
> them. A child of `call_agent_background` outlives the parent run and keeps
> its own `RUN_AGENT`. Its reach does not change, and gap 4 must bound it.
>
> **Fence:** `tests/unit/test_projects_agent_dispatch_actor_r8.py` (R8, the
> real `get_current_user`). Verify with
> `uv run pytest tests/unit/test_projects_agent_dispatch_actor_r8.py tests/unit/test_projects_agent_dispatch_run.py tests/unit/test_projects_actor_via.py -q -rs`,
> with 0 skipped.

> **Gap 4, the build (task 4692, owner answer 88bdf55e).** Status,
> 2026-12-01: BUILT for the reads, and `PROJECTS_AGENT_DISPATCH` stays OFF.
> The owner's rule (§9.12.10): a dispatched run reads only the assigned task
> and the project tree of that task. It reads no personal project of the
> assigner, and no task that an email grant alone shows. Gap 3 (task 4695)
> makes each write an approval.
>
> Gap 4 extends the signal of gap 5 and adds no second one. The shared names:
>
> - the ContextVar `acb_common.settings.RUN_TASK`. The same binder,
>   `run_agent_scope(agent, task_id)`, binds it beside `RUN_AGENT`. A child
>   of the run keeps the task of its parent.
> - the header `X-Run-Task: <task id>`. `internal_auth_headers()` adds it
>   only beside `X-Run-Agent`, so only with the bearer.
> - the field `UserContext.run_task`. Only branch 1a of `get_current_user`
>   sets it, from a read of the request (not a parameter, task 4842), and
>   only beside a valid `run_agent`. The header must come once and hold a
>   valid UUID (`run_task_id`).
> - `core.run_scope`, which turns the run into an `AgentScope`, and
>   `core.run_reach`, which narrows the personal lens.
>
> **The reach rule.** `core.resolve_visibility` gives a call of a run the
> scope of `core.run_scope`. `core._narrow_for_agent` then narrows each
> read, as it narrows an outside agent. It narrows both arms of
> `task_visibility_clause`. The rules are these.
>
> - the pin is the root of the task's tree, so the reach is that tree.
> - `include_personal` is false, so no personal project is in reach.
> - `email_grants` is false for a member without `data:org:read`. A project
>   stays in only when an `org` grant or a `group:` grant reaches it.
> - `run_task` keeps the task itself in reach, inside the member's own
>   visibility.
>
> A run with no task, or with a task that the member cannot see, sees
> nothing. The personal lens (`/projects/my/inbox`, `/my/tasks/{id}`, its
> lanes and `/my/calendar`) ANDs `core.run_reach`. `/my/project` answers 404
> and `/my/areas` answers no row for a run.
>
> **The run gate (fix round 2).** A run reaches only the routes of
> `gateway/routes/projects/run_gate.py` `RUN_ALLOWED_ROUTES`. The gate is
> the app dependency `acb_auth.require_authenticated(run_allowed=...)`, and
> `main.py` attaches it to the whole app. So each route passes it. When
> `UserContext.run_agent` is set, a route off the list answers 404 with no
> detail. It never falls back to the member's reach. An app that names no
> list serves a run nothing.
>
> Each route on the list names its R8 narrowing test:
>
> - the reads of the run's task and its tree: `/projects/tasks`,
>   `/projects/tasks/{task_id}`, its timeline, and `/projects/nodes`.
> - the personal lens: `/my/inbox`, `/my/tasks/{task_id}` and its lanes,
>   `/my/areas`, `/my/led`, `/my/contexts`, `/my/calendar`,
>   `/my/calendar/estimate-stats` and `/assigned-to-me`. `/my/project` is
>   off the list, because it has nothing to give a run.
> - the writes of gap 5: a comment, its edit and its delete, a task edit,
>   and a link. Each reads its task through the seam first.
>
> **The run permission.** Before gap 4 the path of an assignment never
> checked `agents:run:<name>`. So a member denied an agent could run it, if
> they assigned a task to it. Now `agent_dispatch.on_event` checks the
> member with `assert_can_run_agent`, the check of chat (`run_check`). The
> access is the member's access in the organization of the event. The check
> comes after the skips of the sink (a paused project, a run that is live)
> and before the cap of gap 1 (`_admit`). So an event that the sink skips writes nothing
> more, and a refused agent takes no slot. A refused agent gets one
> `agent_run` row with `state='refused'`, and the sink logs
> `projects.agent_dispatch_not_permitted` at WARNING. A read that fails
> writes `state='not_started'` with the reason `check_failed`.
>
> `_run_and_record` checks again when the run starts. A refusal there
> closes the "started" row and the ledger row of gap 1 through
> `_record_outcome`, so the slot of the cap is free at once. An event with
> no member is the case of gap 1.
>
> **A child of a run.** A child whose name fails `RUN_AGENT_PATTERN` does
> not start (`agent_tools._delegation_refusal`). Its calls would otherwise
> carry no `X-Run-Agent`, and the member's full reach.
>
> **Done when.** A run reads its task and the rest of its tree. It does not
> read a task in another tree, a personal task of the assigner, or a task
> that only an email grant shows. Each route off the allowlist answers 404
> to a run. A run with no valid task reads nothing. A member denied the
> agent gets one `refused` row and no run. A chat run, and a request with
> `X-Run-Task` and no valid bearer, read as before.
>
> **Open after gap 4.** These stay closed to a run, or outside the gate.
>
> - the `/tasks` router. That is the AI routes, `/tasks/plan`,
>   `/tasks/insights` and the calendar routes. A tool of `skill-my-tasks`
>   that calls one of them fails for a run.
> - `/projects/decisions`, `/projects/search`, `/my/reminders`,
>   `/my/focus-sessions` and the planner's `POST` routes.
> - the other gateway routes: email, notes, the knowledge base and the rest.
> - the paths that do not pass the gateway. Integration credentials
>   (`_integration_authorizer`) run in the process of the run. A run can
>   also call another service directly. The gate does not see these.
> - `write_artifact` registers a workspace with a bearer that it builds
>   itself, with no run signal. It reaches only the fixed routes under
>   `/agent/workspace/{session}` as the service principal.
> - A run that makes a schedule, a workflow or a later job starts work that
>   is not a dispatched run. That work reads as the member.
>
> **The signal, path by path (fix round 3).** The gate sees a run only by
> its two headers. Each way a run reaches the gateway keeps them, or fails
> closed:
>
> - an in-process skill and a sync tool (MAF runs it with `to_thread`), and
>   a child or a background task: each copies the context.
> - a child process: `child_env()` gives it no internal token.
> - a sandbox: `sandbox_capabilities.mint` refuses while a run is bound.
> - a call with the signal and no member: branch 1b answers nobody (401),
>   not the service principal.
>
> **Fence:** `tests/unit/test_projects_agent_dispatch_reach_r8.py` (R8, the
> real `get_current_user` and the real sink). Its probe test calls each
> route of the allowlist on the real app, as the run, and finds no id or
> title out of reach. A key with no probe fails.
> `tests/unit/test_run_gate_covers_every_route.py` sends a run to every
> other route of the real app. `tests/unit/test_run_signal_paths.py` holds
> the signal paths. Run the four R8 suites with 0 skipped:
> `test_projects_agent_dispatch_reach_r8.py`,
> `test_projects_agent_dispatch_actor_r8.py`,
> `test_projects_agent_dispatch_run.py` and `test_projects_actor_via.py`.
> A dispatched run of a task in reach shows no id of a parent out of reach,
> in any list, in the single read, or in the answer of a PATCH
> (`filters.attach_parent_context` and `hide_run_parents`).

### 6.5 Email / WhatsApp / Notes
Bind at the activity spine: email-to-task capture (`capture_email.py`) gains a `pm_tasks`
target beside `gtd_items`; Notes' action-item HITL (`actions.py`) gains "create as project
task". Both are thin: one insert path each, reusing §3.8's helper. Deeper linking
(`entity_ref`-style) follows the WS-26d pattern later.

### 6.6 The graph mirror (`acb_graph`)
`project`/`task` mirror rows keep flowing from ClickUp untouched until WS-27g, which
repoints the consumers (`reconciler.py`'s quiet-deal escalation reads deals, not tasks —
the task-side consumers are `resolver.py` and any org-brain queries) to `pm_*`, then
retires System A's ClickUp arm.

---

## 7. The migration path — coexistence, inversion, retirement

**Constraint-8 amendment, stated plainly:** root `AGENTS.md` #8 ("source systems are
authoritative") holds through WS-27a–c with ClickUp as the PM source of truth. WS-27g
inverts it **for project management only** — Metorite becomes the system of record and
ClickUp is retired — the same recorded inversion `crm_app.md` §1 made for Zoho. The
amendment lands in root `AGENTS.md` in the WS-27g PR, not before.

### 7.1 Import (WS-27b) — plan, then apply

**Step 1 — the mapping plan (D-PM-10).** `POST /projects/import/clickup/plan` reads the
workspace and returns one row per Space: the Space, its task/subtask counts, a **suggested
Center**, a confidence, and the evidence behind the suggestion. Three signals, cheapest and
most reliable first:

1. **Assignee overlap** — the share of the Space's task assignees who are members of each
   `org_group`. Deterministic, no LLM, and the strongest signal the platform already holds.
2. **Name match** — the Space name against Center names, slugs, and their aliases.
3. **Content classification** — a sampled set of task/subtask titles classified through
   `acb_llm`'s tiered routing. **EVAL-LOCKED**, like `routes/tasks/ai.py::propose`.

The plan is **pre-filled from existing grants** on re-run, so a mapping the owner has
already confirmed is stable and a re-import can never silently re-map a Space. Suggestions
are proposals: nothing is applied from this endpoint.

**Step 2 — the import.** The owner's confirmed mapping is passed to
`POST /projects/import/clickup`, which pulls with an owner-connected `task_accounts`
credential: Spaces → root projects, Folders → subprojects, Lists → subprojects (leaf
containers), tasks + subtasks → `pm_tasks` with `parent_task_id`, per-list statuses →
root-project `pm_task_statuses` (union by name, `category` mapped from ClickUp status type),
assignees → emails via the member map `schema_cache` already holds, everything stamped
`source='import'` + `clickup_id`. Each **mapped** Space's root project also gets a
`group:<slug>` grant — that grant is the entire mechanism by which the Space becomes a
Center's slice.

**Unmapped Spaces still import, in full.** They simply receive **no group grant**, which
leaves them reachable in `/projects` for `data:org:read` holders (the People Center's
full-portfolio view) and for anyone assigned to their tasks — so nothing is stranded or
invisible to the owner. Mapping one later is a grant write, never a re-import.

Re-runnable: upsert on `clickup_id`; **during coexistence a re-import is last-import-wins
on ClickUp-sourced fields only** (never on rows/fields the sync marks locally newer, §7.2).
Import summary reports per-entity counts; parity check = ClickUp count vs `pm_*` count per
Space.

### 7.2 Coexistence — two-way sync (WS-27c), the genuinely novel surface
Nothing in the repo does bidirectional reconciliation today; this is designed here, not
inherited:
- **Pull**: scheduled delta pull (`last_delta_token` discipline from `task_accounts`) +
  the existing ClickUp webhook fan-in, both landing on one upsert path.
- **Push**: local `pm_*` edits to ClickUp-linked rows queue as outbound mutations through
  **`_broker_gate`** — the single audited chokepoint (AGENTS.md #4). **Prerequisites,
  named:** **BO-1a** (register the missing `clickup.delete_task`/`archive_task` handlers)
  and **BO-1b** (honour the `pending` marker instead of writing `sync_state='synced'` with
  an empty id). Neither is optional; both are WS-1 tickets this spec depends on.
- **Merge**: three-way, field-level, using `clickup_snapshot` as the base: a field changed
  on only one side takes that side; changed on both sides ⇒ **newest-wins by timestamp,
  and the losing value is written to the timeline as a `sync` activity** (`meta` carries
  `{field, ours, theirs, taken}`) — a conflict is never silent and always recoverable via
  the timeline. Snapshot re-stamped after every successful reconcile.
- **Idempotency discipline** (Paca §9 of the research doc): every sync mutation checks
  "already in target state" first; re-delivery of a webhook or a re-run of a pull is a
  no-op.

### 7.3 Cutover (WS-27g, first half)
Final import + parity counts per Space · flip the sync to **pull-only mirror** (ClickUp
edits still land; pushes stop) · a soak window where the org works in `/projects` · then
stop the pull.

### 7.5 The `gtd_items` retirement (WS-27h) — the cost D-PM-6's revision accepted

One store means the old one goes. Sequenced **after** WS-27e (which is the destination) and
independent of the ClickUp work, because it is a move between two tables we own:

1. `/tasks` reads a **union** of `gtd_items` and `pm_tasks` during coexistence, so the app
   keeps working while rows move.
2. Every `gtd_items` row migrates: `LOCAL` rows into the owner's personal project; `SYNCED`
   rows onto their `pm_tasks` counterpart by `clickup_id`, with the GTD overlay landing in
   `pm_task_personal`. The disposition vocabulary is **unchanged on purpose** (§3.12), so
   this is a copy rather than a translation.
3. `items.py`'s 27 `user_id` predicates retire with the table they scope. They are untouched
   by WS-27e, deliberately — the blast radius WS-14 C1 measured belongs to this ticket.
4. `gtd_projects`, `gtd_spaces`, `gtd_folders` retire with it; `people` does **not** —
   that is the People Center's store (`specs/people_center_app.md`).

⚠️ **Not started, and it is the largest single piece of WS-27 remaining.** Until it lands
there are two personal task stores, which is the state this decision exists to end.

#### 7.5.1 The destination table — every column, named *(added 2026-08-10)*

> **Why this exists.** Step 2 above says "a copy rather than a translation." That sentence is
> true of the **seven** overlay columns `pm_task_personal` already mirrors, and false of the
> rest. `gtd_items` carries **thirty-one** columns plus a `gtd_waiting` side table; fifteen of
> them have no `pm_tasks` home at all. Executed as written, this migration would be a
> **feature deletion wearing the word "copy"** — the founder priority matrix, all of
> timeboxing, and the entire Waiting-For view would simply stop existing. Nobody would notice
> until the data was already gone, because the migration would report success.
>
> So the destination of every column is named here **before** the migration is written. A
> column that reaches the day of the move without a row in this table is a bug in this spec,
> not a judgement call for whoever happens to be executing.

**The governing question for each column is *whose fact is it?*** — because that decides the
table, and getting it wrong is what a mirror-shaped design does to you later:

* a **task** fact is true for everyone looking at the row → `pm_tasks`
* a **member** fact can differ between two people on the same task → `pm_task_personal`

The test that settles the hard cases: *if Ana and Ben are both on this task, can their answers
legitimately differ?* If yes, it is per-member. This is the same argument `147_projects_personal.sql`
already makes for `disposition` (one person is doing it, the other is waiting on it), applied
consistently rather than only where it was first noticed.

| `gtd_items` column | Destination | Why |
|---|---|---|
| `disposition`, `next_action`, `context`, `energy`, `time_estimate_mins`, `is_two_minute`, `defer_until`, `clarified_at` | **`pm_task_personal`** ✅ exists | The seven-plus-one already mirrored 1:1 by migration 147. This is the part that genuinely is a copy. |
| `title`, `description`, `due_at`, `completed_at`, `created_at`, `updated_at` | **`pm_tasks`** ✅ exists | Same name, same meaning. |
| `parent_item_id` | `pm_tasks.parent_task_id` ✅ | Same shape. |
| `archived_at` | `pm_tasks.archived_at` ✅ | Same shape. |
| `assignees` (JSONB, mig 91) | `pm_task_assignees` ✅ | Rows, not JSONB. `assignee` (the older singular, mig 48) folds into the same set. |
| `attachments` (JSONB, mig 52) | `pm_task_attachments` ✅ | Rows, not JSONB. |
| `sort_key` (mig 58) | `pm_view_task_positions` ✅ | D-PM-5: order is per view, not a column on the task. |
| `project_id` → `gtd_projects` | `pm_tasks.project_id` | `LOCAL` rows land in the owner's personal project (§3.11). |
| `workflow_stage` (mig 57) | `pm_tasks.status_id` | Free text → a real status row. The status→stage map already exists; the **colour** already agrees via `src/lib/statusAccent.ts`. |
| ~~**`important`**~~ | 🔴 **OVERRULED 2026-08-13 → NO new column at all (D-PM-28)** | The owner ruled importance is a property of the work, not a per-member judgement — so it is shared. And it **already exists**: `pm_tasks.importance` is a *four-level* scale, strictly richer than this boolean. Adding a boolean beside it would be the CLAUDE.md §5 defect. `/tasks` adopts the four-level control (D-PM-29 rule 4); `importance = 3` is relabelled "Urgent" → "Critical" so it stops making a time claim once urgency is derived. The argument this row used to carry — *"Ana may rate a shared task important and Ben may not"* — is kept struck rather than deleted, because it is the reasoning that was overruled, not a mistake nobody made. |
| **`leveraged`, `kept_mine`** (mig 68) | **`pm_task_personal`** — 🔴 **NEW columns** | The part of the founder matrix that stays personal (D-PM-28): a rare asymmetric upside is my read of a shared task, and `kept_mine` dismisses a suggestion shown only to me. |
| **`urgent_window_hours`** (mig 68) | **Org-level setting** — 🔴 not per-user, not per-task | Urgency is DERIVED and shared (D-PM-28), so a per-user window would have Ana and Ben seeing different urgency on the same task — the exact divergence the decision removes. |
| **`scheduled_start`, `scheduled_end`** (76), **`flexible`** (79), **`actual_start`, `actual_end`** (80) | **`pm_task_personal`** — 🔴 **NEW columns** | Timeboxing. *When I plan to do it* and *when I actually did* are mine; two people on one task book their own calendars. Note `pm_tasks.start_date` is a **different** fact (when the work starts, shared) and must not be conflated. |
| **`deep_work`** (mig 96) | **`pm_task_personal`** — 🔴 **NEW column** | A sibling of `energy`, which is already per-member. My concentration classification, not the task's. |
| `is_hard_date` | **`pm_tasks`** — 🔴 **NEW column** | The one calendar-shaped flag that is *not* personal: a deadline is either immovable or it is not, and that is true for everyone. |
| **`origin`** (JSONB, mig 65) | **`pm_tasks`** — 🔴 **NEW**, or the P-9 `(external_source, external_id)` pair | Email-capture provenance: where this task came from. A task fact. Prefer the generic provenance pair (`plane_pm_research_2026-08.md` P-9) over a second JSONB blob — one provenance vocabulary, not two. |
| `source`, `account_id`, `provider_task_id`, `provider_url`, `provider_status`, `sync_state` | **Retire with WS-27g**, not here | These are the ClickUp arm. They become meaningless when the provider retires, so they are a *legitimate* drop — **but only if WS-27g lands first or concurrently**. ⚠️ If WS-27h runs first, the `SourceBadge` loses its data while the integration is still live. Sequencing constraint, recorded. |
| `is_mine` | **Derived, dropped** | `personal.derive_disposition` already computes it from `pm_task_assignees`. A stored copy of a derivable fact is the mirror problem in miniature. |
| `deleted_at` (mig 67) | **Dropped → `archived_at`** | `pm_*` has no soft-delete and gains none: pervasive soft-delete was **refused** (P-31). Rows with `deleted_at` migrate as archived, and the reason travels with them. |
| `user_id` | **Dissolved** | Becomes `pm_projects.personal_owner` (which project) plus `pm_task_personal.member_email` (whose overlay). One column becomes two because it was doing two jobs. |
| `synced_at` | **Dropped** | Meaningless without the provider arm. |
| 🆕 **`migrated_task_id`** (mig 189) | **No destination — it dies with the table** | Added by **S3b** as scaffolding, not as data: it points at the `pm_tasks` row this became, which makes the backfill idempotent (a re-run skips what it already moved), auditable (old joins to new while both exist), and gives **S3c** its precondition — nothing is dropped while any row is still NULL. It is the one column here whose correct destination is *nowhere*, and it is named anyway because a column that reaches the day of the move without a row in this table is a bug in this spec. ⚠️ Do not "migrate" it into `pm_tasks`: a pointer to a table that no longer exists is worse than no pointer. |
| `horizon_id` → `gtd_horizons` | 🔴 **BLOCKED — WS-21 owns Horizons and is DO-NOT-DISPATCH** (`work_plan.md` §4) | This migration **cannot** decide the fate of a feature another workstream owns. Either WS-21 rules first, or `gtd_horizons` and this FK outlive the retirement as an explicitly-parked island. Do not quietly drop it. |
| **`gtd_waiting`** (table: `item_id`, `waiting_on`, `delegated_at`, `expected_by`, `last_nudged_at`, `resolved`, `created_at`) | 🔴 **NEW table `pm_task_waiting`**, keyed `(task_id, member_email)` | The whole Waiting-For view (WS-18, built 2026-08-02) rests on this. Per-member for the same reason as `disposition`: Ana waits on Ben while Ben waits on a vendor, about one task. A single delegation row per task cannot express that. `item_id` becomes `task_id`; the member half of the key is **new** — the legacy table had no such column because the legacy store was single-user by construction (`gtd_items.user_id`), which is precisely the assumption one store removes. |

**What this changes about the ticket.** WS-27h is no longer "move rows between two tables we
own." It is:

1. a **schema** step — 🔴 twelve new columns on `pm_task_personal`, one on `pm_tasks`, one new
   `pm_task_waiting` table, plus the provenance decision. Expand/contract per **R6**: nullable
   with defaults, tighten later, never rename in place.
2. the **union read** (step 1 above), which is independently valuable — it is what lets the
   Tasks app show a Projects view of the same person's work without the two disagreeing about
   what "my tasks" means. **This is the step to build first**; it unblocks UI parity work
   without touching a single row.
3. the **data move**, which is 🔴 owner-gated.
4. the **predicate retirement** (step 3 above).

**Sequencing constraints, both load-bearing:** WS-27g before or with the provider-column drop;
WS-21's Horizons ruling before `horizon_id` can be resolved either way.

**Done-when, added:** a test asserts every `gtd_items` column and every `gtd_waiting` column
appears in this table with a destination, so a column added to the legacy store after this was
written cannot reach the migration unnoticed — the failure mode this section exists to prevent.

### 7.4 Retirement inventory (WS-27g, second half)
System A ClickUp arm: `ingestion/sources/clickup/` (client, normaliser, webhook),
`scheduler.py`'s ClickUp job, `scripts/clickup_sync.py`, `/webhooks/clickup` from
`PUBLIC_ROUTES` · System B ClickUp arm: `ClickUpProvider` + the four broker handlers +
ClickUp rows in `task_accounts` (the provider *interface* stays — it is the personal app's
abstraction and §6.1's internal provider uses it) · `apps/skills/skill-clickup-sync/` ·
integrations catalog card + OAuth provider entry · graph-mirror consumer repoint (§6.6) ·
**revoke the ClickUp tokens** (owner act) · root `AGENTS.md` #8 amendment + `README.md`
mentions. Each path re-verified at execution time, not trusted from this list.

---

## 8. Decisions

**D-PM-1 — New `pm_*` tables; `gtd_*` is not extended into an org store.**
`DECISION (agent-proposed, owner may overrule).` `gtd_items`/`gtd_projects` are per-user by
construction (owner-scoped 404 model, 27 `user_id` predicates, per-user `task_accounts`
sync) and carry a personal GTD overlay; an org PM store has opposite visibility semantics
and shared mutable state. Extending in place would put one table under two ownership
models — `gateway/AGENTS.md` 12c's exact warning. **Rejected:** growing `gtd_*` org-wide
(every existing predicate becomes a bug surface; the overlay's "never clobber" contract
breaks when rows are shared). **Cost:** assigned tasks exist in two tables during
coexistence (mirrored by §6.1's internal provider — the same duality `SYNCED` rows already
live with), and WS-27g owes the graph-mirror repoint.

**D-PM-2 — Hierarchy is two self-FKs + types-as-data (the Paca shape).**
`DECISION (agent-proposed, owner may overrule).` Departments/projects/subprojects are one
`pm_projects` self-FK; tasks/subtasks one `pm_tasks` self-FK; Epic/Story are `pm_task_types`
rows with the Epic-root rule; depth-bounded cycle walks in code. **Rejected:** per-level
tables (ClickUp's Space/Folder/List zoo — the importer *flattens* it instead) and a closure
table (write amplification nothing here needs). **Cost:** subtree reads are recursive CTEs;
`root_project_id` is denormalized to keep the hot paths flat.

**D-PM-3 — Visibility is grant-based from day one; full portfolio rides `data:org:read`.**
`DECISION (agent-proposed, owner may overrule).` Center slices are this feature's point, so
scoping cannot be deferred the way D-CRM-3 deferred it: `pm_project_grants` ships in
WS-27a using the shipped subject vocabulary, subtree-inherited, 404-not-403. The
all-departments view requires `data:org:read` — deliberately giving D14's zero-consumer
slug its first consumer. **Rejected:** org-visible v1 (contradicts the slice requirement)
and a new `projects:read_all` slug (WS-24 N4 precedent: a new slug is nobody's grant until
an admin acts, which would blank the People Center for the owner too). **Cost:** the read
model is a union query on day one; creation defaults to an `org` grant so a solo org
notices nothing until it starts scoping.

**D-PM-4 — Actors and assignees are the `email | agent:<name>` string vocabulary.**
`DECISION (agent-proposed, owner may overrule).` Paca's member-row indirection is refused;
the platform's convention (`crm_activities.created_by`, broker `actor` strings) already
admits both species, and `EffectiveAccess.intersect()` is our stronger answer to agent
authority. **Rejected:** a `pm_members` table (a third membership store beside `app_user`
and `org_group`). **Cost:** no per-project roles in v1; write floors are lead/creator/
`admin:members:manage` (§4).

**D-PM-5 — Ordering is per-view fractional indexing; no rank column on tasks.**
`DECISION (agent-proposed, owner may overrule).` Per `paca_pm_research_2026-08.md` §2.4;
it is what makes the same task orderable differently in the People Center and a Center
slice. **Rejected:** `gtd_item_sort_key`-style single order (one global order cannot serve
N views) . **Cost:** one side table and materialise-on-first-drag semantics the UI must
implement faithfully.

~~**D-PM-6 — The personal connection is the Tasks app's provider seam, run internally.**
`DECISION (agent-proposed, owner may overrule).` §6.1's mechanism: `pm_tasks` mirrored into
`gtd_items` as `source='SYNCED'` under an internal `metorite` provider…~~
— **SUPERSEDED 2026-08-06.** Kept struck rather than deleted because the replacement is
only legible against what it replaces: the mirror was the thing rejected, and a reader who
finds `pm_task_personal` without this will wonder why the obvious answer was not taken.

**D-PM-6 (revised) — ONE task store. The personal manager is a lens, not a copy.**
`DECISION (owner-directed 2026-08-06: "the personal task manager should be a proper
extension of the project system … a cohesive whole that should fit within each other".)`

`pm_tasks` is **the** task table. Three consequences, and they are the whole design:

1. **Assignment is not a sync.** A task assigned to a member is the row in their inbox.
   Completing it there completes it for the project at the same instant, because there is
   one row and one status. The mirror would have had two rows for one fact, and every
   feature built afterwards — search, calendar, agents, reporting, the weekly review —
   would have had to know about both.
2. **Private work is a personal project.** An ordinary `pm_projects` row carrying
   `personal_owner`, granted to that one address (§3.11). Nothing about tasks, boards,
   timelines, automation or agent dispatch needs a special case; it is a project whose
   grant happens to name a person. Personal projects are excluded from every *team* read —
   "My tasks" is not a department — which is presentation, not access.
3. **The GTD overlay is per-member** (§3.12, `pm_task_personal`). Two people assigned the
   same task hold different dispositions: the person doing it says NEXT, the person who
   delegated it says WAITING. A single column on `pm_tasks` could not express that, and it
   is what delegation looks like rather than an edge case.

**Rejected:** (a) the mirror, above — cohesion was the owner's stated requirement and a
mirror is by construction two things; (b) keeping `gtd_items` for private todos and merging
in the UI (owner-answered: two task tables forever, and every future feature has to handle
both — the seam that quietly drifts); (c) rewriting `/tasks` onto `pm_tasks` in one pass
(same end state, but ~11.8k lines and 68 endpoints at once, and a regression there breaks
the owner's daily driver).

**Cost, and it is real:** `gtd_items` becomes legacy and needs its own retirement
(**WS-27h**, §7.5) — a second retirement project running beside ClickUp's. `/tasks` reads a
union of both stores until it lands. The 27 owner-scoped predicates in `items.py` are
untouched by this ticket and are WS-27h's problem, deliberately.

**A property worth stating because it falls out rather than being built:** `disposition` is
NULL until a member triages, and the read *derives* one from the task's status. So "never
looked at" and "deliberately filed to INBOX" stay distinguishable — which is the only
question the Weekly Review exists to ask, and a column defaulting to `'INBOX'` would have
destroyed it silently.

**D-PM-7 — Sync conflicts: three-way merge, newest-wins per field, conflicts logged to the
timeline.** `DECISION (agent-proposed, owner may overrule).` §7.2. **Rejected:** whole-row
last-writer-wins (silently destroys the other side's edits — the exact class of lie BO-1b
documents) and manual conflict queues (an approval inbox for field merges would drown the
owner). **Cost:** `clickup_snapshot` storage per linked task and a merge function that must
be property-tested (§10).

~~**Open questions for the owner (deliberately unimplemented):** portfolio layer? · agent
writes during coexistence? · first-import scope?~~ — **ALL THREE ANSWERED 2026-08-06.** Kept
struck rather than deleted so the answers below read as decisions taken, not defaults
inherited. They are D-PM-8, D-PM-9 and D-PM-10.

**D-PM-8 — No portfolio/program layer; grants are the only grouping axis.**
`DECISION (owner-answered 2026-08-06).` A project may carry several grants at once, so a
genuinely cross-department initiative appears in both Centers without a second grouping
axis, and the People Center sees the whole forest through `data:org:read` (§4).
**Rejected:** a `pm_programs` table above departments — it is a second axis every view,
filter and picker would have to carry, for an expressiveness the grant model already has.
**Cost:** a cross-cutting initiative is expressed as multiple grants on one project (or a
shared parent project), not as a named program. If named programs are wanted later they are
purely additive — a table plus a nullable column — and nothing in §3 forecloses them.

**D-PM-9 — Agent edits to ClickUp-linked tasks are treated exactly like human edits.**
`DECISION (owner-answered 2026-08-06 — the agent proposed queueing agent-originated pushes
for approval and was overruled).` An agent may work any task it can see, native or linked,
and its edits sync outward through the same `_broker_gate` path as the owner's own.
**Rejected:** (a) asymmetric approval for agent-originated pushes — it would have made
agents second-class actors in a model whose whole point (D-PM-4) is one actor vocabulary;
(b) restricting agents to native-only projects until cutover — that would leave agents
useless on the existing portfolio for the entire coexistence period, which is most of
WS-27's life. **Cost, stated once and plainly:** `_broker_gate` auto-applies by default
(`ACTION_BROKER_ENFORCE` unset), so during coexistence a mistaken agent edit reaches the
live ClickUp workspace with no human in between. Three properties bound that cost and
**none of them is a gate — do not describe them as one**: every agent edit is attributable
(`created_by='agent:<name>'` on the activity, plus the broker audit row), reversible from
the timeline (§3.8's `field_change` carries old and new), and the whole class becomes
queue-on-approval the moment `ACTION_BROKER_ENFORCE` is flipped — itself an owner gate, and
one whose flip-blockers WS-27c already depends on (BO-1a and BO-1b landed 2026-08-11;
**BO-1d, the four callers that index the pending marker as a result, is open and is what
now blocks the flip**). **Consequence that
motivated the call:** WS-27f's agent dispatch is demoable against real portfolio data
during coexistence rather than only against tasks created after cutover.

**D-PM-10 — ClickUp Spaces map to Centers explicitly, from agent-proposed suggestions;
unmapped Spaces still import and stay reachable.**
`DECISION (owner-answered 2026-08-06).` Mechanism in §7.1: a `plan` endpoint proposes a
Center per Space from assignee-overlap, name match, and an EVAL-LOCKED content
classification, with the evidence attached; the owner confirms; the import applies the
confirmed mapping as `group:<slug>` grants. **Rejected:** (a) making the mapping a required
precondition of import — it would block the import on a decision the owner may reasonably
want to take *after* seeing the data; (b) auto-applying suggestions — a wrong auto-map
grants one Center visibility of another department's work, which is the single error class
this app must never make silently; (c) giving unmapped Spaces an `org` grant — harmless
today with one member, wrong the moment colleagues land, and invisible when it turns wrong.
**Cost:** the importer grows a plan endpoint and an LLM-backed suggester carrying its own
eval lock, and the owner performs one confirmation step per import run. **Scope note:** this
supersedes the earlier "pilot Space vs all Spaces" framing — scope is now a per-Space
decision the plan step surfaces, so both a pilot and a full import are the same code path.

**D-PM-11 — The timeline shows a chosen SCOPE, not every task.**
`DECISION (agent-proposed 2026-08-08, owner delegated the choice back — "go ahead with the
decision that you think would be best to make the product as useful as possible").`
**ANSWERED: (b), with (c) underneath.** A Gantt of 400 rows is a
wall nobody reads, so something has to decide which tasks earn a bar. Three candidates, and
they are not equivalent:

* **(a) A task TYPE, the Paca answer.** Paca's Timeline pre-filters to the `Epic` system type
  and its view settings let you add others back. Clean, and it costs us a convention we do
  not have: `pm_task_types` is per-root data with no reserved names, so "Epic" would either
  become a seeded row every project inherits or a name-match, and a name-match is a rule that
  silently stops working the day somebody renames a type.
* **(b) Hierarchy DEPTH.** Top-level tasks get bars; subtasks roll up into the parent's bar
  and expand on click. Needs no new vocabulary — `parent_task_id` already says it — and it
  matches how the tree is already drawn everywhere else in this app.
* **(c) Whatever the current filters select.** No new concept at all: the timeline is the
  board's filters in a third shape, which is the rule §11.16 already holds for the calendar.
  Honest, and it puts the wall back the moment somebody clears the filters.

**Chosen: (b), with (c) underneath it** — depth decides the default and the filter bar
still narrows, so the two compose instead of competing. **Rejected:** (a) as the primary,
because inventing a reserved type name to make a chart legible is a data-model change in
service of a rendering problem, and D-PM-2 put types in the hands of each project on purpose.
**Cost:** a subtask's dates have to roll up into the parent's bar, which means the parent's
bar is sometimes derived rather than stored, and "why does this bar not match the dates I
typed" becomes a question the UI has to answer on the bar itself.

**D-PM-12 — Does a dependency CONSTRAIN the schedule, or only describe it?**
`DECISION (owner-delegated 2026-08-08).` The owner was given the three options and their
costs, and answered *"go ahead with the decision that you think would be best to make the
product as useful as possible"* — so the agent's recommendation was taken as the decision
rather than the question being left open. **ANSWERED: (c) — constrain, but only warn.**
Recorded this way, and not as an agent proposal, because the delegation was explicit and
the reasoning below is what it was delegated on.

This is the one that changes what the data means, which is why it is not agent-proposed.
Jira and ClickUp both offer to **push** a dependent task's dates when you move its blocker.
Adopting that turns `pm_task_links` from a description into a constraint:

* **(a) Describe only.** Drawing an arrow records the dependency and moves nothing. This is
  the straight extension of WS-27p, which states the position explicitly — *"blocked-ness is
  DERIVED and SHOWN, never enforced"* — on the argument that dependencies in a real workspace
  are frequently approximate, and a tool that will not let somebody finish work they have
  finished is a tool they route around. **Cost:** the chart will show arrows pointing
  backwards in time, because nothing stops a blocker being due after the task it blocks.
  Users read that as the feature being broken.
* **(b) Constrain, and auto-push.** Moving a blocker drags its dependents forward. What
  people expect from Jira. **Cost, and it is not small:** one drag becomes an unbounded
  cascade of writes across a project — every one of them a real `PATCH` with a
  `field_change` activity and a revert (§3.8), so a single gesture can produce fifty timeline
  rows and fifty notifications. It also directly contradicts WS-27p's stated position, so
  taking it means striking that paragraph rather than quietly living beside it.
* **(c) Constrain, but only warn.** The arrow goes red and the panel says "this starts before
  its blocker finishes"; nothing is written. Keeps WS-27p's position intact, kills the
  backwards-arrow complaint, and adds no cascade. **Cost:** somebody still has to do the
  rescheduling by hand, which is exactly the work (b) automates.

**Chosen: (c).** It is the only one of the three that neither contradicts a decision already
made nor lets one gesture write fifty rows, and it can become (b) later behind an explicit
per-project setting — whereas (b) cannot become (c) without taking a behaviour away from
people who have started relying on it. **WS-27p's position therefore stands unamended:**
blocked-ness is derived and shown, never enforced, and a schedule conflict is now shown the
same way — a red arrow and a sentence, with nothing written.

**What "useful as possible" actually argued for, since that was the brief.** The reflex
answer is (b), because auto-push is the feature Jira advertises. But the useful half of a
dependency is *knowing* — being told, at the moment you move something, that two tasks now
disagree. (b) delivers that and then also silently rewrites other people's dates, which is
where it stops being useful: the cascade lands in the timeline (§3.8) as fifty
`field_change` rows and fifty notifications with no single act to point at, and the first
time somebody's carefully-negotiated date moves without them touching it, they stop trusting
the dates. (c) keeps the information and drops the part that costs trust. **What it does not
do** is reschedule for you, and if that turns out to be the thing actually wanted, (b) is
still reachable — as an opt-in per project, with the cascade bounded and previewed before it
writes, which is a better version of (b) than the one that would have shipped today.

**D-PM-13 — Project docs live in the KNOWLEDGE BASE; PM links to them, never owns them.**
`DECISION (owner-answered 2026-08-09).` The Plane research (§11.19,
`plane_pm_research_2026-08.md` §6 Q2) surfaced that free-form project documentation was
owned by nobody: this spec assigned it to Notes, and `note_taker_app.md` §1.2 declines it.
The owner's answer, verbatim: *"we have separately a knowledge base, so somehow the PM tool
has to fit in with the knowledge base and be able to do that. Now everybody who creates a
knowledge base will own it, and if it's shared with multiple people or shared across the
team, then depending on the user access, they have access to the knowledge base document."*

What that binds, stated as the integration contract:

1. **PM never grows a docs surface.** Plane's Pages stays refused (P-30); the §5 non-goal
   is now permanent, not provisional. A "project doc" is a knowledge-base document that a
   project or task **links to**.
2. **The KB's access model is: creator owns; shared to people or a team; visibility follows
   the share.** That is grant-vocabulary shaped — the same `email | group:<slug> | org`
   subjects `pm_project_grants` already uses (D12) are the natural encoding of "shared with
   multiple people or across the team", and the KB should reuse that vocabulary rather than
   mint a second one.
3. **Two keys, never one.** Linking a KB document to a task does NOT widen the document's
   audience: a viewer sees the link's title/existence only if they satisfy the *document's*
   grants, independently of satisfying the task's. The converse also holds — a doc reader
   doesn't gain the task. R5 applies on both sides (a non-granted viewer gets 404, never a
   locked-item stub). This is the same two-door lesson S2-8 taught about assignees.
4. **The PM-side shape, when the KB exists as a store:** a `pm_task_links`-style reference
   row (task/project → KB doc id) rendered beside attachments in the panel, with the KB's
   own grant check resolving at read time — never a copied snapshot of the doc, which would
   silently fork access. Until the KB store lands, this decision blocks nothing in the
   beyond-parity queue; it exists so no ticket accidentally builds doc storage inside PM.

**D-PM-14 — Public read-only boards: DEFERRED.**
`DECISION (owner-answered 2026-08-09).` *"For now, let's leave out public read-only boards.
We will revisit it when needed."* Not built, not scheduled. The risk analysis to start from
when revisited is `plane_pm_research_2026-08.md` §6 Q1 — the anchor-capability-URL shape, a
physically separate route module with read-only models, no member-roster endpoint, per-board
kill switch, and the RLS-bypass point that must be resolved before `SET LOCAL app.tenant_id`.
Until then the gateway's posture is unchanged: no anonymous tenant-data read routes exist.
*D237.1 (2026-11-29) does not reopen this for boards. It adds a write-only report page per
project on the public door, with two narrow public reads: the bugs that an admin marked public,
and the status page of one report (`software_factory.md` §7.3, §7.4). Those two reads (SF-17,
SF-18) apply the risk analysis above: a capability URL, a separate route module, read-only
models and the RLS-bypass point. Public boards stay deferred.*

**D-PM-24 — The `inert` gap in `Modal` is ACCEPTED. We do not re-implement `markOthers`.**
`DECISION (2026-08-11, owner-delegated).` WS-27ak slice 1's done-when said *"the background is
`inert`, not merely covered (so find-in-page and a screen reader cannot walk into it)"*.
**`@base-ui/react@1.7.0` cannot deliver the first half** — `FloatingFocusManager:339` passes
`ariaHidden`, `markOthers` defaults `inert: false`, nothing in the package ever passes
`inert: true`, and the only real `inert` sits on the portal's own `InternalBackdrop` while
**closed**. Measured in Chromium: `[inert] = 0`; the background carries `aria-hidden="true"`
plus a `data-base-ui-inert` marker.

**What we actually have, stated precisely so nobody has to re-derive it:** screen readers
**cannot** reach the background · Tab **cannot** leave the dialog (guard nodes) · **Ctrl+F
still finds the page behind the scrim.**

**Accepted, for three reasons.** (1) The two properties that carry real accessibility weight
are both covered; find-in-page reaching background text is an annoyance, not a failure.
(2) **Every dialog we ship is dismissible** — nothing in this product depends on hard
isolation, which is what `inert` is really for. (3) Closing it means the wrapper walking
`document.body`'s children itself, i.e. **a second implementation of `markOthers`** — the
parallel seam CLAUDE.md §5 forbids, and a permanent maintenance liability against an upstream
that will very likely add the flag.

⚠️ **Revisit on either trigger**, and they are cheap to notice: Base UI exposes an `inert`
option (watch `markOthers`' signature, which already accepts one), **or** we design a
non-dismissible confirm gate — a destructive-action modal that must not be escaped is the
first surface where "merely covered" stops being good enough.
**R7: advisory.** No test can assert the *absence* of a substrate feature; what IS fenced is
that the docs no longer claim otherwise (`Modal.tsx`'s header, `DESIGN_SYSTEM.md` §4a, and
§11.31 were all corrected in repair round 1 after two of them shipped the false claim).

**D-PM-21 — UI behaviour is verified in a REAL BROWSER (Playwright), narrowly. No jsdom.**
`DECISION (2026-08-11, owner-delegated: "make the decisions as per what you recommend").`
Wave 2 (WS-27ak: Modal → Tooltip → Toast → Skeleton) is almost entirely behaviour that no
current test in this tree can observe. `vitest.config.ts` is `environment: "node"` with
`include: ["src/**/*.test.ts"]`, so `.tsx` tests are not collected and there is no jsdom,
happy-dom or `@testing-library`: **React rendering is verified by nothing but a human
looking at it.**

**Rejected: jsdom + `@testing-library`.** It is the cheaper-looking option and it buys the
wrong half. jsdom has **no layout engine**, so scroll-lock with scrollbar compensation,
collision-aware positioning, viewport flip and real Tab order are all unverifiable under it
— and those are precisely the behaviours most likely to be silently wrong. Adding it would
mint a second test environment that still cannot answer the questions Wave 2 asks.

**Chosen: Playwright**, because the infrastructure already exists and is idle —
`playwright.config.ts`, six `e2e/*.spec.ts`, Chromium pre-installed at `/opt/pw-browsers`.
This is switching something on, not building it.

✅ **VERIFIED RUNNING 2026-08-11, twice, independently** — `npx playwright test
e2e/theming.spec.ts` → **20 passed**, exit 0. This decision is not a plan; it is a capability
that works today. The exact invocation, from `workbench/control_plane`:

```
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
PLAYWRIGHT_EXECUTABLE_PATH=/opt/pw-browsers/chromium-1194/chrome-linux/chrome \
  npx playwright test e2e/<spec>.spec.ts --reporter=line
```

⚠️ **Corrected 2026-08-11 — the first draft of this paragraph said "a spec *may need* an
explicit `executablePath`", which understated it in both directions.** The escape hatch is
**already wired** at `playwright.config.ts:22-27`, which reads `PLAYWRIGHT_EXECUTABLE_PATH`
into `launchOptions` — it landed with #424. So no config edit is needed. But the two env vars
are **required, not optional**: without them the run fails hard looking for
`chromium_headless_shell-1223` (`playwright-core/browsers.json` pins 1223; `/opt/pw-browsers`
has 1194). ⚠️ **`npm run test:e2e` as written in `package.json` sets neither and therefore
fails** — fixing that script belongs to the first slice that lands a spec.
**Never run `npx playwright install`** — the environment forbids it, and it is not needed.

🔴 **A claim this correction retires.** Every Wave 1 as-built, and several of my own reports,
said the four-theme sweep was "owed at review — no browser runs in this environment."
**A browser runs in this environment**, and `e2e/theming.spec.ts` already asserts
Fluent/Material/Graphite control personality across 20 cases. What is genuinely unfenced is
*cross-app layout continuity*, not "anything in a browser". The weaker claim was repeated
often enough to become received truth, which is exactly how a tree acquires a false
constraint.

**Scope, and it is deliberately narrow: one spec per primitive, asserting only what no other
method can see.** Focus moves in on open · Tab wraps at both ends · the background is
genuinely `inert` (find-in-page and a screen reader cannot walk into it) · Escape is caught
at the dialog, not on `document` · focus returns to the opener, never `<body>` · scroll locks
without the page shifting. **Not** a broad e2e suite — those rot, and a rotting suite is
worse than none because it teaches people to ignore red.

**The evidence this is worth it, from the day it was decided.** Wave 1's adversarial reviewer
raised a P1: making the task title a real `<a>` means Enter escapes the canvas keydown
handler (true — `stepCursor` returns null at `cursor < 0` and `TaskList.tsx:171` returns
*before* `preventDefault`) and therefore performs a full-document GET that reboots the SPA and
discards filters, selection and view mode. Plausible, well-argued, **and wrong**: the default
action of Enter on an anchor is *to dispatch a click*, which `ControlLink` intercepts.
Settled in minutes by driving Chromium against a repro faithful to React's root delegation —
zero navigations, URL unchanged. Under the status quo that is a repair round spent on a
non-bug, every time.
**R7:** the fence is the spec files themselves; there is no test that can force their
existence, so this decision is **advisory** until a WS-27ak slice lands one.

> **Superseded on 2026-11-01 by the owner (RX-5).** A due date is a day. A task is overdue
> when its local due date is before the member's local today. A task due today stays due
> today until that day ends. `calendar_events_reminders.md` §5.11 holds the rule, and
> `routes/projects/due_day.py` holds the code. The text below is the record of the old rule.

**D-PM-22 — "Overdue" stays timestamp-granular: `due_at < now()`. Today does NOT count as
due.** `DECISION (2026-08-11, owner-delegated).` WS-27al(5) inherited *"today counts as due"*
from the upstream reference. **Refused, and recorded so it is not re-proposed.** Our store is
timestamp-granular and the reference is date-granular; these are different models, not a bug
and its fix. Adopting theirs would invert two assertions that deliberately pin `<` over `<=`
and carry their reasoning in comments (`src/lib/taskCard.test.ts:174`,
`src/app/projects/lib/mywork.test.ts:35-42` — *"a task is late once the moment has passed,
not at the moment itself"*), **and** change `gateway/routes/projects/filters.py:182`,
dragging R8 and R6 into a ticket labelled "logic-only, no dependency". What *is* required, and
is now true, is that all four predicates agree on **completion**: a finished task is never
overdue. **Fences already in place:** `taskCard.test.ts`, `mywork.test.ts` (both pinning `<`),
and the SQL's `CLOSED_CATEGORIES` exclusion.

**D-PM-23 — The task-menu registry is a SECOND registry at a different scope, and that is
correct.** `DECISION (2026-08-11, owner-delegated).` WS-27bd's acceptance said its items
derive from `app/projects/lib/commands.ts`. **That criterion was unsatisfiable and the
implementer's deviation is ACCEPTED.** `COMMANDS` holds `go.*`, `view.*`, `panel.*`,
`project.*` and `help.shortcuts` — **nothing task-scoped** — so a card menu whose every item
resolved to it would read *"Widen the task panel · Custom fields · Import from ClickUp"*.
`app/projects/lib/taskMenu.ts` is therefore the task-scoped registry and `commands.ts` stays
the page-scoped one.
⚠️ **This is not a licence to grow registries.** The condition, already fenced in
`taskMenu.test.ts`, is that **the two stay disjoint in both directions** — no shared id, no
shared label, no `task.*` in `COMMANDS`, no non-`task.*` in `TASK_MENU_ACTIONS`. Extending
`commands.ts` to task scope remains possible but is **a ticket, not a side effect**: it also
moves the `g`/`v` key sequences and the printed `?` shortcuts sheet, which are generated from
that registry.
📌 **The process point, which outlives this ticket.** An implementer rewrote its own
acceptance criterion. The reasoning was right and it was disclosed in three places rather than
buried — that is the behaviour we want. But the *decision* to change acceptance is a
reviewer/owner call, and it is being recorded here rather than left inside an as-built,
because acceptance that a builder can silently edit is not acceptance.

**D-PM-25 — a project's RUN STATE and whether it is ARCHIVED are two axes, not one column.**
`DECISION (2026-08-13, owner-directed.)` Migration 146 shipped
`pm_projects.status CHECK (status IN ('active','on_hold','done','archived'))` **and**
`archived_at TIMESTAMPTZ` in the same table, so `archived` is stored twice in two shapes —
and the enum conflates two independent questions: *is work flowing?* and *do you want to see
this?* A project can be done-and-visible (just finished, still on the board) or
paused-and-filed (shelved indefinitely). One column cannot say both. Therefore:

* **`status` is the RUN STATE only** — `queued` · `active` · `on_hold` · `stopped` · `done`.
  Two values are added; **`archived` leaves the axis.**
* **Archive is `archived_at IS NOT NULL`, and nothing else.** That is the shipped task idiom
  (`pm_tasks.archived_at`, excluded at `filters.py:260`), so this extends the existing seam
  rather than minting a second one (CLAUDE.md §5).

⚠️ **`active` and `on_hold` are NOT renamed.** The UI labels them **Ongoing** and **Paused**;
the stored values stand. R6 forbids renaming in place, `active` is the DEFAULT on every
existing row, and display-label-over-stored-value is already how `pm_task_statuses` works
(`name` free, `category` machine-readable). A rename touches every call site and buys a word.

**The expand/contract path (R6 — we cannot roll back).** Widen the CHECK to the union of old
and new values → backfill each `status='archived'` row by stamping `archived_at` and setting a
run state → drop `'archived'` from the CHECK in a **later** release. ⚠️ The backfill population
must be **measured on the live box, not assumed empty**: no UI writes this column, but the API
has accepted it on create and PATCH since 146.

**D-PM-26 — project state DERIVES onto its tasks; it never writes them.**
`DECISION (2026-08-13, owner-ruled.)` Pausing, stopping or archiving a project changes **no
`pm_tasks` row**. Effective state is resolved at read time from the task's project and its
ancestors — a task is paused *because its project is*, exactly as a `pm_project_grants` row on
a root covers the subtree without being denormalised onto children (§3.2).

This is **D-PM-12's ruling applied to a second surface**: an arrow warns, it never reschedules;
a pause derives, it never writes. The five costs a cascade would carry, each of them
measurable rather than aesthetic:

1. **Reversibility.** Resume must restore each task's *prior* status — a stash column or a
   timeline reconstruction, i.e. new state whose only purpose is undoing a write we did not
   need to make.
2. **The timeline.** `pm_activities` is the single spine (§3.8). Four hundred tasks through one
   pause/resume cycle is eight hundred rows nobody will read.
3. **Notifications.** WS-27j fires off task change; a cascade tells every assignee that nothing
   happened.
4. **Delta-sync.** Migration 168's feed keys on `updated_at`, so a cascade bumps every row in
   the subtree and every delta client re-pulls the whole project.
5. **Concurrency.** D-PM-20 is still owed, so writes are last-write-wins; a mass write is the
   worst possible interaction with agents writing beside humans.

~~**The one write that IS correct is the user's act, not the state change's:** stopping a
project **offers** to close its open tasks.~~
🔴 **WITHDRAWN 2026-09-19 by owner ruling — see D-PM-32.** There is no offer and no
close. *"Stopping a project does not change its status, so the status of those individual
tasks remains the same as before. Only the project gets stopped."* The bulk close was never
built, which is the one piece of luck in this record.

**Pause governs attention, not permission** (owner-ruled the same day): a paused project still
accepts comments, re-planning and grooming, because re-planning is usually *why* it was paused.
Archived is read-only.

⚠️ **R8 binds the read side.** Deriving means task reads consult the project, so the plan must
be `EXPLAIN`ed against a real Postgres at realistic row counts before any performance claim is
made. WS-27be is the precedent: an index that *looked* like it covered the case was unusable
for twenty-four migrations and no unit test could have said so.

**D-PM-27 — the project-state hue map, and why it must not route through `keywordHue`.**
`DECISION (2026-08-13, owner-ruled — the owner was shown the collision and its cost and chose
this mapping.)`

| Run state | Label | Hue |
|---|---|---|
| `active` | Ongoing | **green** |
| `on_hold` | Paused | **amber** |
| `stopped` | Stopped | **red** |
| `queued` | Queued | **gray** |
| `done` | Done | **blue** |

⚠️ **This deliberately diverges from the task-status vocabulary on two hues, and the divergence
is recorded so it is not "fixed" later.** `CATEGORY_HUES` maps `in_progress → blue` and
`done → green`; a project tree and a task board sit on the same screen, so green will mean
"running" in one and "finished" in the other. The owner was given that cost and ruled for the
mapping above. **An agent finding this inconsistent should cite this decision and stop, not
repaint it.**

🔴 **The implementation constraint that makes it work.** `PROJECT_STATE_HUES` is a **closed
lookup consulted directly**. It must NOT fall through `resolveHue`'s name-keyword step, because
`keywordHue` maps the literal word **`active` → blue** (`/(progress|doing|active|working|review)/`)
and `done` → green — so routing a project state through the generic resolver produces the
**opposite** of this decision on two of the five states. The map lives in
`src/lib/statusAccent.ts` (rule 4 — extend the shared module, never mint a project-local
palette) and is fenced by a test asserting each state resolves to its ruled hue *and* that the
map is unreachable from `resolveHue`.

⚠️ **Hue is never the only channel.** Each state also carries a glyph through `<Icon name>`: a
dense tree, read at a glance or read by a colour-blind user, must not depend on colour alone.

**D-PM-28 — the three priority axes: importance is SHARED and already exists, urgency is
DERIVED, only `leveraged` is personal.** `DECISION (2026-08-13, owner-ruled: "important and
urgent can be systems that are shared between personal tasks as well as project management
tasks. Only leveraged is an additional thing that appears in the personal task manager.")`

| Axis | Question it answers | Where it lives |
|---|---|---|
| **importance** | how much does this matter? | **`pm_tasks.importance`** (0–3) — shared, **already shipped** |
| **urgent** | how soon? | **derived from `due_at`**, never stored |
| **leveraged** | rare, asymmetric upside? | **`pm_task_personal.leveraged`** — personal, 🔴 new |

🔴 **This overrides §7.5.1's row for `important`**, which sent it to `pm_task_personal` on the
argument that *"Ana may rate a shared task important and Ben may not."* The owner ruled the
other way: importance is a property of the work. The override is recorded here rather than
edited quietly into that table, because a spec row that changes owner without a trace is how a
later reader concludes the table was always wrong.

**No boolean `important` column is added, and that is the point.** `pm_tasks.importance` is
already a *four-level* scale — strictly richer than `gtd_items.important`'s boolean — so adding
the boolean beside it would be the CLAUDE.md §5 defect (a second way to ask an existing
question) in the very decision meant to prevent it. The existing scale **is** this axis. So the
owner's ruling costs **one** new column, not three.

🔴 **`importance = 3` is relabelled "Urgent" → "Critical", and it is not cosmetic.**
`IMPORTANCE_OPTIONS` (`app/projects/lib/table.ts:164`) currently reads
`3 Urgent · 2 High · 1 Normal · 0 Low`. The moment urgency is derived from `due_at`, a
hand-set "Urgent" pill can sit on a card whose due date is months away — **two things called
urgent on one card, one manual and one derived, disagreeing.** One word, one meaning:
importance says how much, urgency says how soon.

**`/tasks` adopts the four-level control; its boolean toggle is retired** (D-PM-29, and the
owner's standing "Projects is canonical, Tasks conforms"). Mapping a boolean onto a 4-level
scale is lossy in the write direction — toggling "Important" off has no single correct level to
return to — so the conforming surface takes the richer control rather than inventing a mapping.

⚠️ **`urgent_window_hours` must be shared, not per-user.** `user_settings` holds it per person
today. If urgency is a shared axis and the window is personal, Ana and Ben see different
urgency on the same task, which is precisely the divergence this decision removes. It becomes
an org-level setting; where exactly is an implementation call, that it is not per-user is not.

**D-PM-29 — Projects is the MASTER schema; `/tasks` reproduces it and may only ADD.**
`DECISION (2026-08-13, owner-ruled: "We want to have the project management settings as the
master and this is just reproduced in the personal apps… Apart from those few additional data
points and fields, it should be exactly the same as the product management field so as to
prevent confusion. Any changes made on the personal tasks should also reflect on the product
management task.")`

This is D-PM-6 ("one row, and the personal view is a lens over it") stated as a **schema**
rule rather than a storage one, and it settles a class of question that keeps recurring:

1. **A field's default home is `pm_tasks`.** Personal placement is the exception and must earn
   itself against §7.5.1's own test — *can Ana's and Ben's answers on the same task
   legitimately differ?*
2. **`/tasks` may add fields Projects does not have** (`leveraged`, and the GTD overlay
   `pm_task_personal` already carries: disposition, next action, context, energy, two-minute,
   defer). It may **not** hold a different version of a field Projects has.
3. **A write from the personal app is a write to the same row.** No mirror, no reconciliation,
   no "which one wins" — the property is already true by construction since 2026-08-06 and this
   decision is what stops a future ticket re-introducing a sync.
4. Where the two disagree on presentation, **Tasks conforms** — including retiring its own
   control when Projects has a richer one for the same fact.

⚠️ **What this does NOT overturn.** Timeboxing (`scheduled_start`/`scheduled_end`/`flexible`)
stays personal on §7.5.1's reasoning, which rule 1 does not defeat: two people on one task book
their own calendars, so their answers legitimately differ. `deep_work` likewise, as a sibling of
`energy`. **`actual_start`/`actual_end` are the genuinely arguable pair** — "how long did this
take" is a question a PM tool must answer at the task level, while "when did *I* work on it" is
mine — and they are flagged here as an owner question rather than resolved by an agent reading
a rule. ✅ **ANSWERED — D-PM-30, shared.**

**D-PM-30 — `actual_start` / `actual_end` are SHARED, on `pm_tasks`.**
`DECISION (2026-08-13, owner-ruled.)` 🔴 **This overrides §7.5.1's row**, which sent them to
`pm_task_personal` alongside timeboxing on the argument that two people on one task book their
own calendars.

The override follows D-PM-29's own rule rather than contradicting it: a field's default home is
`pm_tasks`, personal placement is the exception and must earn itself, and *"how long did this
task take"* is a property of the **work**, not of a person. Projects has `estimate_mins` and
**no actuals at all** today, which means it cannot answer *"did this take as long as we said?"*
— the question a PM tool exists to answer, and one that a per-member column can never answer at
the task level.

⚠️ **What this does NOT decide.** Per-person time tracking ("Ana logged 3h, Ben logged 1h") is
a **timesheet**, a separate concern with its own rows, and nothing here forecloses it. The two
are not alternatives: a shared actual is when the work started and stopped; a timesheet is who
spent what on it. Timeboxing (`scheduled_start`/`scheduled_end`/`flexible`) and `deep_work`
stay personal, unmoved — those genuinely differ between two people on one task.

**D-PM-31 — the task search minimum is 3 characters, not 2.**
`DECISION (2026-08-13, owner-ruled.)` WS-27be left this open and the open state was the worst
of the three available: `MIN_QUERY = 2` **accepts** a two-character query that the `pg_trgm`
index physically **cannot serve** (a trigram is three characters), so the shortest query the
product allows is the longest one it has to answer with a sequential scan — 127 ms, measured
at 60k rows.

Raising it to 3 makes every accepted search index-served. The cost is stated rather than
buried: typing two characters now returns `{"rows": []}` rather than a slow result, on both
`/projects/search` and the list endpoint's `?q=` (WS-27be moved `MIN_QUERY` to `filters.py` so
one constant governs both — that is what makes this a one-line change rather than two).

**Implemented 2026-10-06, with the owner's task-number exception (exact lookup by number).**
Owner ruling, 2026-10-06. The ruling keeps D-PM-31 and adds one exception.

- `MIN_QUERY` is 3 in `filters.py`, in the chat tool (`skill_projects/reads.py`) and in the
  browser (`app/projects/lib/search.ts`).
- A query that is only a task number (`#7`, `7`, `#123`) passes at any length. Both endpoints
  treat it as an exact lookup on `task_number`, and never as a text scan. The lookup keeps the
  tenant and visibility clauses, and an index serves it.
- `/projects/search` answers 422 for 1 or 2 characters of text, and the message says what to
  type. The palette and the pickers check the same rule before they call. The list endpoint
  still answers an empty list. For that case the board and the list show "Type at least 3
  characters to search", not "No tasks match your filters".
- A query that is only digits no longer matches titles that contain those digits.
- `tests/unit/test_projects_search_minimum_lockstep.py` holds the three copies equal (R7). It and
  `search.test.ts` check one case table, `app/projects/lib/searchMinimumCases.json`.
  `tests/unit/test_projects_search_r8.py` runs the route on a real database (R8).

---

## 9. Tickets

> ### 9.0 Reference links — the two upstream repositories, pinned
>
> *(Added 2026-08-10 on the owner's instruction: "link relevant files from their respective
> repositories in those features… so that when we are developing it, we always have a
> reference to the original file to study.")*
>
> Tickets below carry **REF:** lines pointing at the file that inspired them. Both repos are
> pinned to a **commit SHA, never a branch** — `main` moves, and a line number against a
> moving branch is a link to the wrong code within a week.
>
> | Repo | Licence | Pinned commit | Link prefix |
> |---|---|---|---|
> | `makeplane/plane` | **AGPL-3.0** | `31853ab2b8b7810c59dc30d22e52c8f4b5a71a47` (= `v1.4.1-rc2`) | `https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/` |
> | `Paca-AI/paca` | **Apache-2.0** | `09dab28e3caee9e43891697998dcfa7fcf76991c` | `https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/` |
>
> **⚠️ The two licences are not the same rule, and the difference is load-bearing.**
>
> * **Plane is AGPL-3.0.** Reading it and reimplementing a behaviour is fine — functionality
>   and interaction design are not copyrightable. **Copying its source, markup, CSS or assets
>   into this tree is not available to us**, at any size. A REF: link to Plane means *go read
>   this to understand the behaviour*, and nothing more.
> * **Paca is Apache-2.0** (verified: plain, no Commons Clause, no added terms, no NOTICE
>   file). Permissive — reuse in a proprietary product **is** legally available, subject to
>   retaining the copyright and licence notices, carrying the licence text, and stating that
>   the file was modified. **We still default to reimplementation**, for an engineering
>   reason rather than a legal one: anything on our surfaces has to satisfy
>   `DESIGN_SYSTEM.md`, so a copied component gets rewritten anyway. If anyone ever does copy
>   a Paca file substantially, that is a decision to record here with the attribution
>   discharged in the same PR — not a thing to do quietly.
>
> A REF: is **evidence and a reading list, never an instruction to port.** Where the upstream
> is a thin wrapper over a permissively-licensed library, the REF: names the **library**
> instead — that is the more useful reference, and in several cases converts a blocked idea
> into an `npm install`.


**WS-27a — schema + feature registration + core API.** 🟢 AGENT-SAFE.
Done when: (1) the migration exists at the next free number, idempotent, with the
`feature_catalog` row — and the WS-26a-style **static idempotency test** over the migration
text passes; (2) `"projects"` is in `FEATURES` and the both-ways catalog invariants stay
green, including the named `test_projects_is_registered_on_both_sides`; (3) `routes/
projects/` serves §4's tree/tasks/activities/admin/views/me modules behind
`require_feature_router("projects")`, consumes `gateway/db.py` (grep-assertable: zero
`create_async_engine` under `routes/projects`), and is listed in `GATED_ROUTERS`; (4) the
grant read model answers 404-not-403 for a non-granted caller and honours `email`/`group:`/
`org` subjects + assigned-to-me, proven hermetically; (5) status transition writes all
three effects (§3.8); (6) `pm.*` events are emitted through `event_hooks.emit_event`.

**WS-27b — ClickUp org importer + the Space→Center mapping plan.** ✅ **BUILT 2026-08-06**
(`routes/projects/mapping.py` + `import_clickup.py`, 25 hermetic cases, 4 mutants red) ·
🔴 **running either endpoint against the production workspace is still OWNER-GATE** (§6 of
`work_plan.md`) — **neither has been executed**.
Two things the build recorded that this ticket did not ask for, both in `import_clickup.py`:
statuses are derived from the **tasks'** own status types rather than the space workflow
(that is where ClickUp puts the type, and it costs no extra API call), and **subtasks import
as top-level tasks of the right list** — ClickUp carries a parent id only on a detail fetch,
so linking them would cost one call per task; WS-27c's sync already fetches detail and
re-parents them. Recorded rather than silently skipped, because "subtasks became top-level
tasks" is exactly the surprise an importer must not spring.
Done when: (1) `POST /projects/import/clickup/plan` returns one row per Space with counts,
a suggested Center, a confidence, and the evidence, from all three §7.1 signals — and
**writes nothing**, proven by a test that asserts no INSERT/UPDATE reaches the session;
(2) the plan pre-fills from existing `group:` grants, so a re-run of an already-confirmed
mapping proposes the same mapping (fenced by a test — this is what stops a re-import
silently re-mapping a Space); (3) the LLM classifier is EVAL-LOCKED and the plan degrades
to the two deterministic signals when it is unavailable, never failing the whole plan;
(4) `POST /projects/import/clickup` maps Space/Folder/List/task/subtask/status/assignee per
§7.1 with provenance, re-runnably, and applies the confirmed mapping as `group:<slug>`
grants; (5) **a Space absent from the mapping still imports in full and receives no group
grant**, and a test proves it is then visible to a `data:org:read` holder and to an
assignee, and invisible to an unrelated Center's member (the D-PM-10 (c) rejection made
executable); (6) the response reports per-entity imported/updated/skipped counts, the
grants applied, and a parity summary; (7) permission floor is `admin:access:manage` (the
WS-26b finding: `integrations:use:*` gates nothing); (8) a dry-run mode reports counts
writing nothing.

**WS-27c — two-way coexistence sync.** 🟢 **UNBLOCKED for build 2026-08-11 — BO-1a +
BO-1b landed (WS-1)**; AGENT-SAFE · 🔴 enabling push against the real workspace is
OWNER-GATE, and that gate is **also** behind **BO-1d** (the four callers that still index
the broker's pending marker as a result — `accounts.py:335`/`:403`, `planning.py:377`,
`items.py:790`). Read BO-1d before writing criterion (2): it is the same class of bug at a
different layer, and this workstream must not reproduce it.
Done when: (1) delta pull + webhook fan-in share one idempotent upsert path; (2) every
outbound mutation flows through `_broker_gate` and a pending disposition is honoured (the
BO-1b class is fenced by a test that fails on an empty provider id marked synced); (3) the
three-way merge takes the newest side per field and writes a `sync` activity for every
conflict, property-tested over generated edit interleavings; (4) `GET /projects/sync/
status` + `/conflicts` report truthfully (a failed push is never shown synced).

**WS-27d — UI + Center projections.** ✅ **BUILT 2026-08-06**
(`src/app/projects/` + the BFF proxy; 34 vitest cases, 6 mutants red).
One finding recorded: `featureForPath` is fed `usePathname()`, which carries **no query
string**, so `/projects?center=<slug>` never reaches the route guard — the slice URL is
gated on the bare `/projects` path. A first version of the registration test asserted the
query-string form and was wrong about the contract, not about the code; no speculative
query-stripping was added to the shared `access.ts` for a case that cannot occur.
Done when: (1) `/projects` renders tree + list + board + task panel + timeline against the
real API via the BFF proxy; (2) drag-drop writes fractional positions (one upsert per drop)
and cross-column drags patch the `column_by` field; (3) nav/access registration per §5 with
`tsc --noEmit` + vitest green; (4) the People Center sub-app flips live and each Center's
slice pre-filters by its group — with a vitest asserting the `?center=` param filters
presentation only.

**Authoring landed 2026-08-06** (`lib/assignees.ts` + edits to `page.tsx`, `ProjectTree`,
`TaskPanel`; 17 vitest cases, 7 mutants red). WS-27d shipped a UI that could **read and
drag but never create**: `createProject`, `createTask` and `setAssignees` existed in the
client and were wired to nothing, so a member could only work with rows a ClickUp import
had put there. Four surfaces close it, each placed where the answer already is:

- **New department** from the sidebar header, **new subproject** from a `+` on the node
  itself — the parent is on screen, and a dialog that asks "which parent?" is how a
  fifty-node tree acquires mis-parented rows.
- **New task** from a one-field row above the board. Status is deliberately **not sent**:
  the API picks the project's default (`create_task`), so the browser never has to know
  which lane a new task starts in.
- **Subtask** from the task panel. A subtask is a task with a parent (§3.5) — one endpoint,
  one table, so it inherits statuses, timeline and assignment whole.
- **Assignees** as removable chips plus one input. This is where **D-PM-4 stops being a
  schema note**: an agent and a person go in the same field, and the only difference on
  screen is an icon. Handing work to an agent is now literally the same gesture as handing
  it to a colleague — which is the precondition for WS-27f's dispatch being reachable at
  all, since `pm.task.assigned` is what it keys off.

Two details worth keeping: `withAssignee` returns the **same array** when the assignee is
already present, and the caller skips the PUT on that identity — a re-assert must not emit
`pm.task.assigned` and re-dispatch an agent run. And `parseAssignees` splits on commas,
semicolons and newlines but **never on spaces**, because a pasted `Priya <priya@x.com>`
would otherwise shred into tokens that assign work to nobody.

**WS-27e — the personal lens (one store).** ✅ **BUILT 2026-08-06**
(migration `147_projects_personal.sql`, `routes/projects/personal.py`; 31 hermetic cases,
6 mutants red). **Its shape changed with D-PM-6's revision** — this was specced as a mirror
into `gtd_items` and is built as a lens over `pm_tasks`, so the done-whens below are
restated against what was actually built rather than what the mirror would have owed.
Done when: (1) an assigned `pm_task` appears in the assignee's inbox **with no sync** —
same row, same id — with the correct derived disposition; (2) a member's triage cannot move
the team's board and a status change cannot overwrite a stated disposition, both proven
structurally; (3) completing from the inbox moves the shared status and writes the
transition's three effects; (4) two assignees hold independent dispositions; (5) a personal
project is created once, granted to its owner alone, and excluded from every team read;
(6) no route here accepts a `?member=` in any form.

**The surface landed 2026-08-06** (`src/app/projects/components/MyWork.tsx` +
`lib/mywork.ts`; 17 vitest cases, 7 mutants red). WS-27e had shipped API-only, which meant
the cohesion the revision bought was true in the schema and invisible to a member. **"My
work" sits above the project tree in the same app** — not a second surface and not a second
nav entry, because a personal lens reached from somewhere else re-teaches exactly the split
D-PM-6 was revised to remove. Four decisions worth recording, each of which could
reasonably have gone the other way:

- **Four lanes, not eight.** `INBOX | NEXT | WAITING | SOMEDAY` are work states and get
  lanes; `PROJECT | REFERENCE` are filing states and collapse into one "Filed" lane shown
  only when occupied; `DONE | TRASH` the endpoint already excludes. Eight lanes would make
  the daily view a filing cabinet.
- **Empty work lanes still render.** "You have triaged nothing into today" is a real and
  useful state, and a lane that vanishes when empty cannot say it. Only "Filed" hides.
- **Undated tasks sort BELOW dated ones.** A task nobody dated is not more urgent than one
  due tomorrow, and the opposite order is how a personal list stops being read.
- **Untriaged is stated in the row, not implied by a missing badge**, and counted in the
  header. That count is the Weekly Review's whole question and is only answerable because
  the server derives dispositions instead of storing them on first read (§3.12).

Completing from a row calls `POST /tasks/{id}/complete`, which moves the **shared** status
— the checkbox carries a title saying so. Triage buttons call
`PATCH /tasks/{id}/personal`.

⚠️ **Amended by D77 (2026-09-23, narrowed 2026-09-24).** A triage button CAN
move the shared lane in one case. INBOX, NEXT or WAITING on a closed task
reopens it: the gateway moves it to the first `todo` lane through
`reopen_if_closed`. SOMEDAY, REFERENCE, PROJECT, TRASH and a defer never
move the lane. No other shared field changes. `my_tasks_cutover.md` §4.10
choice 3 owns the rule.

One repair the surface forced:
`TaskPanel` previously read the *selected project's* statuses, which is wrong for a task
opened from My work — it may belong to any project the member is assigned into — so the
panel's statuses are now resolved from the task's own root project.

**WS-27f — automation + agent dispatch.** ✅ **BUILT 2026-08-06**
(`routes/projects/automation.py` + `agent_dispatch.py`, the `pm_task` node type in
`workflows/engine/`, `PM_EVENT_TOPICS` in the catalog; 34 hermetic cases, 10 mutants red).
Both halves of `workflows_app.md` §13 — **U1** the task-mutation node, **U7** dispatch.
The node types land in `workflows_app.md`'s tree per D6 and are recorded there.

**Six decisions worth reading before changing any of it:**

- **The engine imports a service, not a route.** `apply_task_patch` is transport-free and
  reuses `apply_status_transition`, `update_row`, `record_activity` — so an automation's
  edit is *indistinguishable in validation* from a human's PATCH and lands the same
  timeline row. That is Paca's "mutate through the ordinary service" rule as code.
- **Status is named, never keyed** (`"Done"`, or the category as a fallback). Statuses are
  per-project rows, so a graph pinned to one project's status UUID could only ever automate
  that project — the opposite of what an automation is for. An unknown lane fails with the
  project's actual lane names in the message.
- **A `pm_task` node is NOT write-class.** The `write_without_approval` publish gate fires
  for `tool` nodes reaching *external* systems; an internal task move must not need an
  approval step. That exemption is now pinned by a test rather than true by accident.
- **"Already in target state" writes nothing** — and the test asserts **no `UPDATE` is
  issued**, not merely that no activity was written. `update_row` stamps `updated_at`, so a
  redundant write is invisible in a diff while leaving the task looking freshly touched;
  an automation firing on `pm.task.updated` would bump every task it inspected, forever.
- **Assignment is dispatch, from a sink.** `PUT /tasks/{id}/assignees` emits and returns;
  `agent_dispatch.on_event` is registered beside the workflows dispatcher. A slow or broken
  agent therefore cannot fail the act of assigning somebody a task. Only **newly added**
  assignees dispatch — `set_assignees` emits the added set, so a re-assert cannot start a
  second run, and both sides say so.
- **The handoff activity is committed BEFORE the run starts** (Paca's
  `agent.session.started`), and the failure path writes too. A dispatch that fails silently
  leaves a session that appears to be running forever and nobody knows to pick the work up.

**One engine defect found and fixed:** `templating.resolve_value` keeps an unresolvable
`{{ref}}` **as-is at run time by design**, and `{{trigger.missing}}` passes the publish gate
because its *root* is legal. The literal would have reached Postgres as a would-be uuid and
come back "Task not found", sending the maker to look for a task rather than at their
reference. The node now fails with `task id did not resolve: '…'`.

Done when: (1) an event-triggered workflow mutates a task and the target carries a
`pm_activities` row actored `system:workflow:<id>`; (2) unknown field and missing target
both fail at **publish** with named issues; (3) re-running against a task already in the
target state records a skip and writes nothing; (4) the node is served by
`GET /workflows/catalog` (D7); (5) assigning `agent:<name>` starts a run whose session is on
the task timeline within the same request.
Done when: (1) `pm.*` events reach `dispatch_event` (proven at the `emit_event` seam);
(2) the `pm.update_task` action mutates through the ordinary service and stamps
`system:workflow:<id>`; (3) assigning `agent:<name>` produces an orchestrator run, an
immediate `agent_run` activity, and a closing activity on completion/failure; (4) the
`skill-projects` tool family lets an agent read/update its assigned task under its own
identity, permission-intersected.

**WS-27h — `gtd_items` retirement.** 🟡 sequenced after WS-27e; the data move itself is
🔴 **OWNER-GATE** (it rewrites the owner's live task store).
Done when: (1) `/tasks` serves a union with no visible regression; (2) every `gtd_items`
row has a `pm_tasks` counterpart and the counts match per disposition; (3) the overlay
landed in `pm_task_personal` with dispositions preserved exactly; (4) `items.py`'s
owner-scoped predicates and the `gtd_*` task tables are gone. See §7.5.

**WS-27g — cutover + ClickUp retirement.** 🔴 **OWNER-GATE end-to-end** (final import,
parity sign-off, sync flips, consumer repoint, token revocation, constraint-8 amendment —
each registered in `work_plan.md` §6).

**WS-27t — the timeline, and dependencies you can draw.** ✅ **BUILT 2026-08-08.**
Was 🟡 blocked on D-PM-12; the owner delegated the choice back on 2026-08-08 and it is
answered as **(c) constrain-and-warn**, with D-PM-11 as **(b) hierarchy depth**. Both are
recorded in §8 with the alternatives they beat.

*Asked for directly, 2026-08-08:* **"a timeline view that can also make tasks and subtasks
dependent on each other, with wiring them to each other, similar to how it works on Jira and
ClickUp."** Two things, and the second is the one that matters — a Gantt chart with no
dependency gesture is decoration, which is precisely why Gantt was a non-goal until now.

**The data is already built.** This is a rendering-and-gesture ticket, not a schema one:

| Needed | Status |
|---|---|
| `start_date` (DATE) + `due_at` (timestamptz) on every task | ✅ migration 146, surfaced at WS-27q |
| `pm_task_links` with `blocks`, `CHECK(source <> target)` | ✅ WS-27a |
| Cycle refusal on `blocks` (`assert_no_block_cycle`, `MAX_DEPTH`-bounded) | ✅ WS-27p |
| Both-direction read with `direction` on each link | ✅ WS-27p `GET /tasks/{id}/relations` |
| Blocked-count and subtask progress per row, in one aggregate | ✅ WS-27s `attach_relation_counts` |
| Interval-overlap window query, timezone-safe | ✅ WS-27q `OVERLAPS` |
| Move a task's dates through the ordinary write path | ✅ WS-27q `rescheduleTo` → `PATCH /tasks/{id}` |

**What is genuinely new is three things.** (1) Bar geometry on a continuous date axis instead
of a day grid. (2) `GET /projects/timeline`, or an argument for why the calendar endpoint
serves both — it very nearly does, and the honest difference is that a timeline wants the
LINKS for every row in the window, which is one more aggregate of exactly the shape
`attach_relation_counts` already is. (3) The arrow gesture, which is the only part with no
precedent anywhere in this tree.

**Paca has the chart and not the wiring.** `apps/web/src/components/projects/interactions/
roadmap-view.tsx` (438 lines, Apache-2.0) is a real Gantt and worth taking the geometry from:
a sticky 280px task column beside a scrolling canvas, `PX_PER_DAY = 28`, month header cells
computed by walking `Date(y, m+1, 1)`, a today line, a range auto-fitted to the data with
seven days of padding either side, single-date tasks drawn as a one-day bar, and — the rule
this app would have arrived at anyway — **an undated task listed on the left with no bar**,
which is the same honesty §11.16 enforces with its `undated` count. It draws **no dependency
arrows at all** (zero matches for arrow/svg/path/depend) and is **entirely read-only** (zero
for drag/resize). So Paca answers "how do I lay out bars"; for the wiring, Jira and ClickUp
are the reference and the interaction is ours to design.

**Two decisions gate it.** **D-PM-11** — what earns a bar (agent-proposes hierarchy depth,
owner may overrule). **D-PM-12** — whether an arrow constrains the schedule or only describes
it (**owner-answer required**; the agent recommends *warn, do not push*, because auto-push
contradicts WS-27p's stated position and turns one drag into an unbounded cascade of real
`PATCH`es, each carrying a `field_change` activity and a notification).

**Done when:** (1) a timeline view renders every task in a window as a bar from `start_date`
to `due_at`, with undated tasks listed and unbarred; (2) `blocks` links are drawn as arrows
between bars, in the direction WS-27p already stores; (3) dragging from one bar to another
creates a `blocks` link through the existing endpoint, and a drag that would close a cycle is
refused with `assert_no_block_cycle`'s existing message rather than a new one; (4) whatever
D-PM-12 decides is implemented and its rejected alternatives are recorded; (5) the board's
filters apply, and the parameter-coverage test §11.16 added is extended to the new endpoint
so a filter cannot be dropped silently; (6) the geometry is pure and tested — including
across at least three timezones, the WS-27q lesson.

**Not in scope:** resizing a bar by dragging its edge (a second gesture with its own
half-day/rounding questions), critical-path computation, and baselines. Each is a separate
decision, and none of them is what was asked for. **Decided later (D195, 2026-11-08):** the
critical path and baselines are in scope. One engine in `project_planning.md` (PJP-6) computes
them (§13.4).

---

### 9.1 The beyond-parity queue (minted 2026-08-09 from the Plane research, §11.19)

Six tickets, in recommended build order. Each verdict traces to
`plane_pm_research_2026-08.md` (P-numbers); ⚠️ **the AGPL wall in that doc's header binds
every one of these** — shapes re-derived in our idiom, never translated. All of them inherit
the standing protocol: hermetic tests against the fake, mutation-tested guards, a live
Postgres run, and R1 (migration numbers resolved at build time — every number below is a
description, not an assignment).

> **✅ ALL SIX BUILT 2026-08-10** on the restarted branch (after #399 merged), six parallel
> agents + two integration merges; full suites green (5789 backend / 1278 frontend).
> Build-time facts that differ from or sharpen the ticket text:
> - Migration numbers resolved as **164** (intake), **165** (watchers), **166** (lifecycle);
>   `main` had taken 163 in the interim. WS-27w needed **no** migration.
> - **WS-27w item 1**: no archive endpoint existed at all — `archived_at` had no writer. The
>   ticket's guard therefore shipped as new `POST …/archive` + `/unarchive` endpoints with
>   the 422 guard built in (guard phrased as `category not in CLOSING_CATEGORIES`, so
>   `triage` is refused without depending on WS-27u).
> - **WS-27v**: migration 165 seeds each task's author as a watcher (the pre-watchers
>   audience included authors; the switch must not silently unsubscribe them), and only
>   *delivered* mentions auto-subscribe.
> - **WS-27z**: `/workflows` workflows are DB rows, not files — so the deliverable is the
>   sweep (`automation.run_lifecycle_sweep`), a config-free **`pm_lifecycle`** engine node
>   mirroring `pm_task`'s wiring, and `automation: true` on `record_activity`. Authoring +
>   publishing the schedule-triggered workflow is an **owner step on the live box**
>   (HANDOVER §1.1). "Default closing status" does not exist in the schema; the sweep's
>   recorded model is first `cancelled` lane by position, else first `done`. Root's policy
>   governs the subtree; the API 422s a policy write on a child.
> - **Continuity backport (owner directive, same day)**: the WS-27y machinery was promoted
>   to shared code (`src/lib/cursor.ts`, `src/components/QuickAdd.tsx` + `useFlash`) with
>   re-export shims, the Tasks app's cards now draw the WS-27s chip vocabulary, and its
>   board/list gained the cursor, group-context quick-add, and drop-refusal/flash grammar.
>   Remaining divergences are recorded in HANDOVER (Tasks' modal selection vs Projects'
>   shift-range is the biggest).

**WS-27u — intake/triage: the front door.** 🟢 AGENT-SAFE *(P-1)*.
A captured task is real from birth, parked out of sight until a human rules on it.
Done when: (1) a migration adds a `pm_intake` join table (`task_id` unique, `status ∈
pending|accepted|declined|duplicate|snoozed`, `snoozed_until`, `duplicate_of_task_id`,
`source`, `source_ref`, `organization_id` — the tenant key every `pm_*` table
carries per **D15**, kept on the row rather than derived through a parent; the
rule's original statement was `multi_tenancy.md`'s D-MT-3, superseded for
architecture but unchanged on this point) and a `triage` value in the
status-category vocabulary; (2) the **default list exclusion is one predicate in
`core.py`** beside the visibility clause — tasks whose status category is `triage` appear
in no board/list/calendar/timeline/search surface unless `include_triage` is passed, and
the §11.16 parameter-coverage test is extended so no surface can drop it silently;
(3) `POST /projects/intake` creates task+wrapper in one transaction; accept flips status
in place (never copies), decline archives with the wrapper as provenance, duplicate sets
`duplicate_of_task_id` and archives, snooze hides from the queue until `snoozed_until`;
(4) all four actions write `pm_activities` rows and the wrapper survives them — provenance
is permanent; (5) a triage rail in the UI lists pending items with the four actions;
(6) visibility: the intake queue is scoped by the same project grants as the tasks it
wraps — R5 applies. **Not in scope:** routing rules (auto-accept, agent screening) —
those are `/workflows` nodes per D6, added when email capture (§6.5) lands.

**WS-27v — watchers, and mentions that behave.** 🟢 AGENT-SAFE *(P-2, P-20 part)*.
Done when: (1) migration adds `pm_task_watchers(task_id, watcher, organization_id)`,
unique per pair; (2) commenting, editing, assigning, or being mentioned auto-subscribes
(idempotent), and explicit watch/unwatch endpoints exist; (3) the notification audience
becomes watchers ∪ assignees, still filtered by the recipient's actual visibility
(`resolve_visibility_for` stays the gate — Plane's membership-only check is the
counterexample, not the model); (4) **mention diffing**: editing a comment or description
notifies only *newly added* mentions — proven by a hermetic test that edits a comment
twice; (5) the actor of a change is never notified of it (existing rule, re-asserted over
the new audience); (6) the unread endpoint returns `{total, mentions}` separately and the
bell shows the mention count distinctly. **Not in scope:** notification snooze/archive.

**WS-27w — read-path and history hardening.** 🟢 AGENT-SAFE *(P-3, P-5, P-6, P-7, P-21)*.
A basket of small corrections, each independently shippable:
(1) **archive guard** — archiving a task whose status category is not done/cancelled is
422, with the category named in the message; (2) **activity meta rule** — `field_change`
entries for FK-valued fields carry `{field, old_id, new_id, old_label, new_label}`, and a
structural test over `record_activity` call sites enforces it; (3) **description-edit
coalescing** — a same-actor consecutive description/comment-body edit updates the prior
activity row's timestamp instead of appending; (4) **semantic sorts** — sorting by status
orders by category rank then position, never alphabetically; every entry in `TASK_SORTS`
ends with a deterministic `(created_at, id)` tiebreaker, asserted structurally; (5)
**picker exclusions** — search accepts `exclude_relatives_of=<task_id>` (self, ancestors,
descendants, already-related both directions) so pickers cannot offer what the write will
422; write-time guards stay; (6) **human task IDs** — the per-root number every task
already has renders on cards and panel with a copy-deep-link affordance.

**WS-27x — the spreadsheet layout, and the shown-fields contract.** 🟢 AGENT-SAFE
*(P-10, P-12)*. Two pieces, one ticket, because the column set IS the contract.
Done when: (1) a per-view `shown_fields` list joins the saved-view config (`toConfig`/
`fromConfig` round trip extended, tested); (2) every chip `TaskMeta` renders gates on it —
`taskCard.ts` stays the single fact-derivation layer, this is the visibility layer on top;
(3) a Table layout renders one row per task with columns = shown fields, inline editors
per cell driving the existing `PATCH` path (status, assignee, dates, importance, custom
fields), per-column header sort mapping to existing `TASK_SORTS`, sub-tasks expanding
indented in-table; (4) a quick-add row sits at the bottom (shares WS-27y's machinery);
(5) keyboard: arrows move the cell cursor, Enter edits, Esc cancels; (6) DESIGN_SYSTEM
throughout — no raw colours, `Icon`/`Button`/`Input` primitives, theme suite green.

**WS-27y — board and list interaction upgrades.** 🟢 AGENT-SAFE *(P-11, P-13, P-17, P-18)*.
Done when: (1) **sub-grouping** — board accepts a second grouping axis rendered as
swimlanes (group columns × sub-group rows), per-lane collapse persisted with the view,
empty lanes hidden unless asked; (2) **group-context quick-add** — every list group,
board column/lane, and calendar day offers an inline title-only add **pre-filled with
that group's value** (status, assignee, date…), Enter submits and resets for the next;
(3) **drop feedback** — dragging where a drop is disallowed overlays the target with the
*reason*; after any drop or quick-add the moved card scrolls into view and flashes;
(4) **keyboard cursor** — ArrowUp/Down moves an active-row cursor, Shift+Arrow extends
the existing selection from it, Enter opens the panel; feeds `BulkBar` unchanged.

**WS-27z — lifecycle policy: auto-archive and auto-close.** 🟡 *(P-4; the sweeper touches
real data on a schedule — enable per project, default off)*.
Done when: (1) migration adds `archive_after_months` and `close_after_months` (nullable
INT, NULL=off) to root `pm_projects`, plus a `timezone` column (P-28) so "a month
untouched" has a defensible midnight; (2) the sweeper is a **`/workflows` scheduled
workflow** (D6 — never a PM-app cron) that archives closed-category tasks untouched
beyond the window and closes stale open ones to the project's default closing status;
(3) every automated change writes an activity row flagged `automation: true` and renders
distinctly in the timeline; (4) tasks in `triage` (WS-27u) are exempt; (5) the manual
archive guard (WS-27w item 1) ships first — this ticket depends on it.

**Deferred small basket** *(pull individually when adjacent code is touched)*: peek size
escalation + Esc-returns-focus (P-14), Save/**Update view** dirty affordances (P-15),
palette action registry + go-sequences (P-16), calendar week layout + per-day
quick-add/overflow (P-19), filtered-list CSV export (P-26), delta-sync feed + satellite
`updated_at` bump (P-27), `is_epic` flag + per-user view state + session `user_id` denorm
(P-28 rest). **§9.2 promotes P-14/15/16 (WS-27ab), P-19 (WS-27ac) and banks the rest as
WS-27ae.** Banked for their trigger events: sprints (P-23, when sprints are wanted),
webhook-out checklist (P-24, when `/workflows` grows the node), email digest outbox (P-25,
when PM emails). Owner-decided: docs = knowledge base (D-PM-13); public boards deferred
(D-PM-14).

---

### 9.2 The post-tenancy queue (minted 2026-08-10, after H2 landed on `main`)

Four tickets. The first exists because the **Projects app owns two of the residues that
gate WS-29's phase-4 promotion** (D27 findings 2 and 3) — closing them here means Projects
is not the reason RLS cannot be switched on. The other three drain the deferred basket and
the continuity audit. None needs a migration, so R1 costs this wave nothing; all four
inherit the standing protocol (hermetic tests against the fake, a live Postgres run, and
for anything tenant-shaped, **R8** — verified against a real database, never a fake alone).

**WS-27aa — the two tenancy residues Projects owns.** ✅ **BUILT 2026-08-10** *(D27 (2);
MT-1d's named site; the H2 ratchet's one Projects exemption — both now struck)*.
Two scheduled/background paths in this app still touch the database with no tenant.
Done when: (1) **`run_lifecycle_sweep` takes an explicit tenant and refuses without one** —
the signature gains a required `organization_id`, the roots query gains
`AND organization_id = :org`, and a sweep constructed without a tenant raises rather than
sweeping every customer's projects (H4's rule: *a job that forgets doesn't leak one row, it
leaks unbounded*); (2) the tenant comes from a **stored fact, never request input** (R11) —
the workflow's owner resolved through `app_user`, the shape
`routes/crm/auto_lead._owner_organization` already uses, and a resolution that finds
nothing is an error, not a fallback; `_pm_lifecycle_sweeper` binds it with
`bind_tenant`/`release_tenant` around the sweep so the writes carry the right GUC the
moment phase 4 lands; (3) **`agent_dispatch` carries its tenant on the event payload** —
`pm.task.assigned` emits the task's own `organization_id`, read inside the request's bound
session at emit time, and `on_event`/`_run_and_record` bind that explicitly instead of
inheriting an ambient one; a payload without an org refuses rather than running unbound;
(4) **two-org proof against a real database**: a
sweep bound to org A leaves org B's stale tasks untouched, and a dispatch bound to A writes
A's activity row — plus a refusal test for each path; (5) the `projects/agent_dispatch`
entry leaves `H2_EXEMPT_FILES` (the file no longer needs it), every seam ratchet stays
green, and the handover's MT-1d site + D27 finding 2 are struck with the measurement that
replaced them. **Not in scope:** the other H4 consumers (ingestion, reconciler, broker) —
they belong to WS-29's own H4 slice; this ticket closes only what Projects owns.

**As built (2026-08-10), and the three places the ticket above was wrong.**

*The sweep.* `run_lifecycle_sweep(db, *, organization_id, actor, now)` — required,
never defaulted; a blank one raises `TenantUnbound` (the seam's own exception, not a
second vocabulary) **before any statement is issued**, and the roots query is now
`WHERE parent_project_id IS NULL AND organization_id = CAST(:org AS uuid)`. The fence is
on the roots query alone because everything below reaches its rows through `project.id`.
Since task 566 S4 (2026-12-25), `workflows/service._pm_lifecycle_sweeper` takes the org of
the run, and a run with no org raises `TenantUnbound`. The rest of this
paragraph and the next one tell the shape of 2026-08-10, which is gone. It resolved the tenant on an unbound session
(`SELECT au.organization_id FROM workflows w JOIN app_user au ON lower(au.email) =
lower(w.owner_email) WHERE w.id = CAST(:wid AS uuid)`) and then opens
`tenant_session(org)` for the sweep — auto_lead's shape, re-derived, not a second one.

⚠️ **The tenant source is the workflow OWNER, not the workflow row.** Verified against
`infra/postgres/132_workflows.sql` *and* a live catalog: `workflows` has **no
`organization_id` column** — it exists only in the unapplied `generated/01_add_columns.sql`
(H3 phase 1). Task 566 S4 removed the resolver `_workflow_organization` and
the check of `live_ws27aa.py` that asserted that absence.

⚠️ **MT-1d's "it needs a per-tenant loop" is wrong and is struck.** A loop inside the
sweep would be one tenant's scheduled workflow acting for every other tenant — the
unbounded-job shape H4 exists to forbid. The loop is over **workflows**: each tenant
schedules its own, and each one sweeps exactly its own.

*The dispatch.* `set_assignees` reads the task's `organization_id` inside its already-bound
session (NOT NULL since migration 161) and puts it on `pm.task.assigned`; `on_event`,
`_run_and_record` and `_record_outcome` all open `tenant_session(that_org)` — the argument
form, never the ambient one.

⚠️ **Done-when 3's "records the refusal on the task timeline" cannot be built and is
struck.** The timeline is `pm_activities`, which is tenant data: writing the refusal there
needs precisely the unbound session being refused, and under phase-4 policies it would
write nothing anyway. The refusal is a WARNING log line
(`projects.agent_dispatch_refused`, carrying task and agents) and **no** write. Since the
emitter always stamps the field, it fires only for a foreign or replayed emitter.

*Evidence.* `tests/live/live_ws27aa.py` — 23 checks against Postgres 16, two organizations
with identical policies and identically stale tasks: alpha's sweep archives alpha's task
and leaves beta's, beta's sweep then archives its own, both activity rows are stamped with
the sweeping tenant, both refusal paths refuse, and no ambient tenant leaks out.
Mutation-measured: deleting the roots predicate turns 4 live checks red (including
`BETA's stale task is untouched: got True, want False`) and 3 hermetic ones.
`H2_BASELINE_ELSEWHERE` is unchanged at **111** — the sweeper trades its unbound session
for the resolver, which must stay unbound — while `routes/projects` goes from **2** unbound
sites to **0** and `H2_EXEMPT_FILES` loses its Projects entry.

**WS-27ab — view ergonomics: peek, dirty views, one palette registry.** ✅ **BUILT
2026-08-10** *(P-14, P-15, P-16; as built, and the one place the ticket was wrong, in
§11.25)*.
Done when: (1) **peek escalation** — `TaskPanel` offers peek → side → full, the choice
persists per user, and Esc returns focus to whatever opened the panel so the card/row keeps
the cursor (WS-27y's cursor is the thing being returned to); (2) **dirty-view affordances**
— `FilterBar` shows when live filter/sort/group/shown-field state diverges from the saved
view, offering *Update view*, *Save as new* and *Reset*; divergence is **one exported pure
function** over the config with its own tests, never scattered comparisons — the config
round-trip (`toConfig`/`fromConfig`) is the single fact it reads; (3) **palette action
registry** — `SearchPalette`'s commands become a declared registry (`id`, `label`,
`section`, `keywords`, `run`, `when`) instead of inline branches, `g`-sequences navigate
(`g p`, `g m`, `g t`…), and `?` renders a shortcuts sheet **generated from that same
registry** so the help cannot drift from the behaviour; (4) tests over the registry: every
action carries a label and section, every go-sequence resolves to a route that exists, and
no two actions share a key sequence; (5) DESIGN_SYSTEM throughout — no raw colours, the
`Icon`/`Button`/`Input` primitives, theme suite green.

**WS-27ac — calendar: week layout, per-day quick-add, honest overflow.** ✅ **BUILT
2026-08-10** *(P-19; as built — **§11.24**; merged onto the working branch, PR #422, not on `main`, not
deployed)*.
Done when: (1) `CalendarView` gains a **week** layout beside month, both driven by the
existing `lib/calendar.ts` date math — one implementation, extended, never a second;
(2) each day cell carries the shared group-context quick-add (`components/QuickAdd.tsx`)
pre-filled with that day's date; (3) **overflow is exact** — a day with more tasks than fit
shows `+N more` with the true count and expands rather than clipping silently; (4) dragging
between days reschedules through the existing `PATCH` path wearing WS-27y's drop-refusal
reason and post-drop flash; (5) the §11.16 parameter-coverage test extends to the week
range, so the `triage` exclusion (WS-27u) cannot be dropped by the new surface.

**As built (§11.24).** `MonthGrid` → `CalendarGrid` with a `layout` discriminator;
`monthGrid` and `weekGrid` share `mondayOffset` and `runOfDays`, fenced by a test that walks
**every day of a month** asserting `weekGrid(d).days` equals the month row containing `d`,
plus a structural read of `CalendarView.tsx` for `new Date(`/`.getDay()`/`.setDate(`.
`monthLabel`/`isOutsideMonth`/`shiftMonth` became `gridLabel`/`isPadding`/`shiftGrid` — a
week has no padding, and "next" means one of whatever is on screen. Overflow is
`dayFill(count, limit, expanded)` with `hidden = count - shown`, `DAY_LIMITS` month 3 /
week 8, no fold at one-over. `dayDropRefusal` names the two drops that previously did
nothing silently — ⚠️ only the "not on this calendar" case is reachable today (§11.24).
Quick-add and the drag `PATCH` were already correct and were re-verified in a browser.
Done-when 5 landed as a **window-shape parametrisation** (`CLIENT_WINDOWS`) over the same
endpoint. Browser-verified in four themes × two modes.

**WS-27ad — Tasks ↔ Projects continuity, round 2.** ✅ **BUILT 2026-08-10** *(the backport
agent's recorded gap list, HANDOVER §1; scope extended mid-ticket by the owner to put the
VISUAL layer — board/list/card/colour — first)*.
The first backport promoted chips, cursor, quick-add and flash to shared code. These are
the divergences it recorded and deliberately left.
Done when: (1) **one selection grammar** — the shift-range anchor moves into shared code
beside the cursor, both apps consume it, and Tasks' modal select-mode either becomes the
shared range behaviour or is kept with the reason written next to it (a divergence with a
recorded reason is a decision; an undocumented one is drift); (2) **board chrome
converges** — Tasks' accent caps + drop-gap reorder and Projects' swimlanes +
append-on-drop are reconciled, the winning behaviour implemented once and consumed twice;
(3) Tasks' flat lists (Done/Waiting/Someday/Archive), `WaitingForView` and the Inbox gain
the shared cursor and group-context quick-add, retiring the Inbox's local `j`/`k` idiom;
(4) a test asserts both apps import the shared modules rather than re-declaring them — the
re-export shims stay, a third copy is a failure; (5) calendar asymmetry stays **out of
scope** and stays recorded (Tasks has a ten-file module, Projects one view).

**As built.** The seam is `src/lib/{statusAccent,selection,cursor,boardDrop,taskCard}.ts`
and `src/components/{StatusChip,TaskCardShell,DropGap,QuickAdd,useFlash,TaskMeta}.tsx`,
fenced by `src/lib/sharedTaskUi.test.ts` (each thing declared once, both apps importing it,
shims staying shims, no second name→class palette).

- **Colour (owner-directed).** Three vocabularies existed and a fourth fact was stored and
  never drawn: `pm_task_statuses.color` (migration 146, on the API since) rendered
  *nowhere*, so every Projects column was one `bg-muted` while Tasks' board was
  colour-coded. `lib/statusAccent.ts` is now the one palette, resolved **stored colour →
  status category (Projects' six) → name keyword (Tasks' user-named stages) → positional**,
  with `lastIsDone` as Tasks' own rule. Projects' board caps/headers, swimlane headers,
  list group headers and list/table status pills consume it; `projects/lib/tags.chipClass`
  and `tasks/lib/stageColors` delegate. Tasks renders byte-identically (pinned).
- **Card.** `components/TaskCardShell.tsx` — Tasks' `rounded-lg / bg-card / p-3 / shadow`
  box wins over Projects' `bg-background / p-2` (which was the page colour, i.e. a
  card-shaped hole in the column). `shown_fields` gating unchanged.
- **Selection.** `lib/selection.ts` holds `clickSelect` / `range` / `toggle` / `prune` /
  `allSelected`; `stepCursor`'s duplicated sweep now reads it. Projects' page and the Tasks
  store both drive it, so shift-click and Shift+Arrow behave identically. ~~**Tasks' modal
  select-mode is KEPT**, with the reason in `tasks/components/ItemList.tsx`: `selectMode`
  changes what a *click means*, and a permanent checkbox on a `TaskCard` would take the
  drag-grip gutter or make one gesture mean two things.~~ **Struck on the card side by S1
  below** — the checkbox went *outside* the card instead of into it, so it takes no gutter
  from the grip and no gesture means two things; the premise that those were the only two
  options was the error.
  select-mode is KEPT**, with the reason in `tasks/components/ItemList.tsx`.~~
  **REVERSED by owner ruling 2026-08-10 — "Projects is canonical, Tasks conforms" — and
  built for the list surfaces the same day (S3, below).** The kept reason (a permanent
  checkbox would take the drag-grip gutter or make one gesture mean two things) was never
  structural: Projects had already solved it by putting the box OUTSIDE the card as a
  sibling in the row, while Tasks put it INSIDE, absolutely positioned over the grip — so
  the collision was one Tasks had built for itself.
- **Board chrome.** Drop-gap reorder beats append-on-drop and is now
  `components/DropGap.tsx` + `lib/boardDrop.ts` (`gapKey`, `dropIndexFor` — the downward
  intra-group off-by-one, previously buried in `taskStore.reorderItem`), consumed by both
  boards; Projects' unconditional append is gone (a body drop still appends). Accent caps
  went the other way. **Swimlanes stay Projects-only**, reason in `tasks/TaskBoard.tsx`:
  Tasks' second axes are *computed* (priority/mode from flags × due date), so a lane grid
  would be a grid whose cells refuse every drop — the same reason `lib/quickAdd` refuses
  those axes.
- **Flat surfaces.** `tasks/components/FlatList.tsx` (Done/Someday/Archive/Engage/Priority)
  and `WaitingForView` now run the shared cursor, flash and selection. Per-view quick-add
  is `lib/quickAdd.viewQuickAdd`: Someday incubates, Done logs, **Waiting and Archive
  refuse with the reason in code** (a create can set the WAITING bucket but not the
  delegation, so the box would file under "Unassigned" — a sibling group).
- **Inbox.** The local `j`/`k` walk is retired; arrows and Enter are `lib/cursor`, the
  triage keys (`e x t s r 2`) stay local, and the shortcuts sheet says `↑ / ↓`.

**Recorded, not done:** the calendar asymmetry (out of scope, per done-when 5);
`app/crm/lib/board.ts` holds a *third* name→class palette for pipeline stages, exempted in
the seam test with its reason; `tasks/lib/contextColors.ts` uses raw Tailwind palette
classes (`sky-500`…) rather than semantic tokens — legal under the conformance suite, off
the token system, and a Tasks-only axis with no Projects counterpart.

**S1 — board card and column convergence (round 3).** ✅ **BUILT 2026-08-10**, on branch,
NOT merged. *(Owner ruling, not re-litigated: "the Tasks app is only a slice of the Projects
app" — **Projects is canonical**; where the two disagree and neither is clearly better,
Tasks conforms. A GTD-specific need Projects has no equivalent for is a legitimate reason to
diverge, provided the reason is written next to the code.)* Frontend only, three files:
`app/tasks/components/{TaskCard,TaskBoard}.tsx` and the shared
`components/TaskCardShell.tsx`. Nothing in `app/projects/` was edited — the Projects-side
effect (item 6) travels through the shell.

1. **Column chrome.** `rounded-xl` + `bg-secondary/30` → `rounded-lg border border-border
   bg-card`, refusal overlay `rounded-lg`, cards spaced by the column's `space-y-1` instead
   of a per-card `mb-2`. Cards and drop gaps are now siblings, because `space-y-*` only
   reaches direct children. The drag-over highlight and the accent cap stay.
2. **Completed treatment.** `TaskCardShell` had accepted `completed` since ad and **nothing
   under `app/tasks/` had ever passed it**, so a done task was dimmed and struck through on
   one board and drawn as live work on the other, from one component, with every test green.
   `completed={Boolean(item.completedAt)}` now reaches both the shell and `TaskCardTitle`.
3. **Cursor ring.** The board's wrapper `<div className="ring-2 ring-ring">` is gone; the
   card takes `atCursor` and the shell draws the ring on the card's own radius. `useFlash`'s
   `attach` moved onto the card element too, so the thing that flashes is the card.
4. **Avatars.** `TaskCard`'s private `Avatar`/`AvatarStack` are deleted for
   `components/TaskMeta`'s shared pair, `max={1}` on this app's narrow rows.
5. **The checkbox.** Out of the card and into a left gutter as a sibling in a `flex
   items-start gap-1.5` row with `stopPropagation` — /projects' pattern — and **always
   present**, not mode-gated. `selectMode` no longer changes what a click on a card means;
   `TaskCard` has no `selectMode` prop at all. The **drag grip is dropped, not relocated**:
   the whole card is `draggable`, so it was never a handle, only a hint pointing at a spot
   that is not special; /projects draws none; and the shell's hover lift is the affordance
   both boards already use. The `pr-5` the grip reserved is gone with it.
6. **Title truncation** — *the one judgement call, taken in the shared file.* /projects
   clamped to one line, /tasks wrapped without limit. `TaskCardTitle` now clamps to
   `line-clamp-2` **for both apps** and strips a caller-supplied `truncate`/`line-clamp-*`
   rather than merging it, because `white-space: nowrap` and `display: -webkit-box` on one
   element resolve by CSS source order — invisible in review. Cost: a /tasks next action
   longer than two lines ends in an ellipsis where it used to wrap in full (the full text is
   in the focus modal); a /projects card is up to one line taller. `truncate` is still
   passed at `projects/components/TaskBoard.tsx` and is now a no-op — deleting it is a
   one-line follow-up for whoever next owns that file.

**Kept, deliberately** (structural, backed by fields `pm_tasks` does not have): the priority
badge and suggestion badge, the project chip, the `SourceBadge`, the inline `ScheduleButton`,
`item.nextAction` under the title, and `StatusPill`'s interactivity — though its
`!selectMode` gate is gone, since that gate only existed because the card *was* the checkbox.

**Fences** (R7). All three are source scans in `src/lib/sharedTaskUi.test.ts`, and the file
now says why they cannot be render tests: `vitest.config.ts` is `environment: "node"` with
`include: ["src/**/*.test.ts"]`, so there is no DOM and `.tsx` test files are not collected —
adding jsdom to fence one prop is a larger change than the thing fenced. (1) *every caller of
`TaskCardShell` passes `completed` and `atCursor`* — the tag scanner is brace-aware, because
a lazy regex stops at the `>` of the first arrow function and would pass for the wrong
reason; (2) *no board re-implements the card cursor ring* (`ring-ring` absent from both
`TaskBoard.tsx` files, present in the shell); (3) *both boards' columns use the same radius*.
`AvatarStack` and `TaskCardTitle` joined the `SEAM` table, and `SEAM` rows gained an
`except` map with a per-file argument plus a staleness check — `components/room/Identity.tsx`
exports a different `AvatarStack` (room participants, photographs, presence rings, and the
per-person identity hues conformance deliberately excepts from theming). All scans strip
comments first: the first run failed on the code comment explaining which class had just
been *removed*, and a gate a comment can trip teaches people not to comment.

⚠️ **The audit's premise about `rounded-xl` is wrong in this tree, and the fence was written
to the true rule instead.** `AGENTS.md` rule 6 and `DESIGN_SYSTEM.md` §4 say `rounded-xl` is
"a fixed 12px that ignores Graphite's 0.125rem" — but `src/app/globals.css` (the `@theme`
block, ~ll. 217-227) derives the **whole** `--radius-*` scale from `--radius`, and
`--radius-xl` is literally `var(--radius)`, i.e. the same value `rounded-lg` resolves to.
`rounded-xl` is therefore fully themed here, and a tree-wide ratchet on it would have
baselined **274 correctly-themed occurrences across ~70 files**. What was actually wrong is
narrower and is what shipped: two boards drew one object at two radii on two surfaces. The
doc claim should be corrected by whoever owns `AGENTS.md`; it is left alone here rather than
edited from a ticket that owns three component files.

⚠️ **Not verified: how any of this looks.** No browser is runnable here (Playwright cannot
install), so the Fluent → Material → Graphite sweep and the phone-viewport pass are owed at
review, exactly as for af and ag. What was checked is `npx tsc --noEmit`, the full
`npx vitest run`, `npx vitest run src/lib/theme/`, `eslint` on the changed files, and each
new fence mutation-measured red before being reverted byte-identical.

**WS-27ae — export, delta-sync, small columns.** 🟢 AGENT-SAFE *(P-26, P-27, P-28 rest)*.
A three-part basket, dispatched in parts after aa–ad.

- **Export (P-26) — ✅ BUILT 2026-08-10**, merged onto the working branch (PR #422), **not on
  `main` and not deployed**. As-built: **§11.26**. ⚠️ **The "export-job pattern" this ticket named
  does not exist** — searched and confirmed absent from `apps/`, `packages/`, `tests/` and
  `workbench/`; the only hits are vendored `.venv` code. What shipped is a **synchronous**
  bounded CSV over the same filtered query the list endpoint runs
  (`GET /projects/export/tasks.csv`), rather than a job queue invented to satisfy a phrase.
  The cap is a **refusal**, not a truncation: past 5000 matching rows the endpoint answers
  422 naming the count, because a partial CSV is byte-indistinguishable from a complete one.
  Cells opening `=`/`+`/`-`/`@` are neutralised, with plain numbers exempt so exported sums
  still work. No migration.
- **Delta-sync + satellite `updated_at` bumps (P-27) and the small columns (P-28 rest) —
  ✅ BUILT 2026-08-10**, merged onto the working branch (PR #422), **not on `main` and not deployed**.
  As-built: **§11.27**. `GET /projects/delta/tasks` (path chosen so `/projects/tasks/{task_id}`
  cannot shadow it), a `(updated_at, id)` keyset cursor with a horizon, and — the part a naive
  feed cannot do — an explicit `removed[]` fed by migration **168**'s `pm_task_tombstones`
  (written by an AFTER DELETE trigger, so a project CASCADE is recorded too) plus rows that
  changed and fell out of scope. **Losing VISIBILITY stays inexpressible**, documented and
  pinned as silence. Satellites bump the task through `record_activity` plus `core.touch_task`;
  watchers, the personal overlay, notifications and per-view order deliberately do not.
  Small columns: `pm_task_types.is_epic` (read by `core.is_epic_type`) and `pm_view_user_state`
  (read by `views.list_views`); the session `user_id` denorm was **not built, because
  `chat_session.user_id` already exists and is already indexed** (migration 02) — measured,
  not assumed. Migration **168**, both tables tenant-scoped, generated phase files regenerated.
  ⚠️ No UI consumes any of it yet, and tombstone retention is owed to a `/workflows` sweep (D6).

> **Integration note (2026-08-10).** The two halves were built concurrently from the same
> base and collided in three places that only integration could see: both registered a module
> in `routes/projects/__init__.py`, both wrote an as-built section, and **both created
> `tests/live/live_ws27ae.py`** — different files, same name, because they share a ticket
> letter. Split into `live_ws27ae_export.py` and `live_ws27ae_delta.py`, with every reference
> in code, tests, the migration and this spec repointed. A live script named in a comment but
> absent from disk is the stale-mirror failure this repo keeps paying for.

**WS-27af — the themed categorical ramp.** 🟢 AGENT-SAFE. ✅ **BUILT 2026-08-10.**
*(Owner-ruled the same day, choosing the ramp over tokenising to the semantic set or
widening the DESIGN_SYSTEM exception.)* `--cat-1 … --cat-8` in all four theme manifests in
both modes (64 values), bridged to Tailwind, with `src/lib/categorical.ts` as the shared
vocabulary — slot chosen by hashing the item's **name**, never an array index, so nothing
silently repaints when a list is reordered. `tasks/lib/contextColors.ts` became the worked
adapter, the same shape `stageColors.ts` has over `statusAccent.ts`. Also retired: the two
raw-palette sites no exception covered, `SourceBadge`'s hand-rolled chrome (now `<Badge>`,
so it finally picks up Graphite's uppercase and Material's tracking), and the off-grid type
scale (`text-[12px]`/`text-[13px]` → `text-xs`/`text-sm`, 167 sites — which also restores
the user's density preference, since `--ui-scale` reaches rem and not px).
**Its lasting deliverable is the fence, not the ramp:** conformance gained a fifth rule for
raw Tailwind palette classes, per-file baselines that only go down. `bg-sky-500/10` passed
every previous regex — it is a named class, not a bracket class — which is how ~950 of them
accumulated tree-wide. ⚠️ Measured, and the ticket was wrong: `/tasks` held **142** across
13 files, not 52; the tree holds **952** across 77.

**WS-27ag — the house shell, and a mobile UI at all.** 🟢 AGENT-SAFE. ✅ **BUILT
2026-08-10** — see §11.20 for the as-built record.

> ### ⚠️ Owed at review — the check no test in this tree performs
>
> Neither af nor ag could run a browser (Playwright's download fails in the build
> environment), so **the phone-viewport pass and the Fluent → Material → Graphite sweep did
> not happen** for either slice. Both compensated honestly — a production `next build`,
> icon names verified against the theme registry, a hand-traced z-order, and for the ramp,
> the shipped values rendered to PNGs as real composites and inspected, including under a
> simulated deuteranopia transform. That last produced a finding worth keeping: **eight
> qualitative hues collapse to about four under dichromacy** (1/4, 2/8, 6/7 merge), which no
> eight-hue palette survives — so every shipped use pairs the hue with the label it colours,
> and the limit is written into `themes.ts`, `categorical.ts` and `DESIGN_SYSTEM.md` rather
> than left implicit. None of that substitutes for looking at the running app on a phone in
> four themes. That gate is still open.

**S3 — selection and bulk-action grammar parity (`/tasks` conforms to `/projects`).**
🟢 AGENT-SAFE, frontend only, no migration. ✅ **BUILT 2026-08-10 for the LIST surfaces**
*(owner observation: "Tasks shows the selection checkbox only when the appropriate setting
is there in the select options on top; in the Projects app the checkbox for selecting a
task is present." Owner ruling: Projects is canonical.)* Branch `ws-s3-selection-bulk-parity` — **MERGED to `main` and DEPLOYED.**

- **`selectMode` is no longer a mode.** It is a derived mirror of `selectedIds.size > 0`
  maintained in one helper (`taskStore.applySelection`), and it decides only whether the
  bulk bar is up. The "Select" button and `setSelectMode` are gone; `ItemList`,
  `TaskListGrouped` and `FlatList` do not read `selectMode` at all.
- **The checkbox is unconditional and OUTSIDE the row content** — its own gutter beside the
  drag grip, so a click on the row still opens the task and the two gestures stop competing
  for one gutter. Drag-reorder is therefore no longer switched off while something is
  selected.
- **Shift-sweep is ungated** on both list surfaces (it required select mode; Projects never
  did), through the same `@/lib/selection` + `@/lib/cursor` both apps already shared.
- **The bulk bar converged on Projects'**: top-mounted on the same `border-b border-border
  bg-muted px-3 py-2` chrome, built from `Button`/`Badge` instead of the hand-rolled
  outline `<button>`s (AGENTS.md rule 3 — the conformance regexes only see solid fills, so
  CI had been silent on them).
- **Select-all added** (`selectAllVisible`), and it means the FILTERED set, not the store.
  With it, `pruneSelection` — a selection that outlived its filter is how a bulk archive
  hits rows nobody can see, the same defect Projects' page already prunes for.
- **Bulk power parity is not faked.** `/items/bulk` takes a disposition and
  `/items/bulk-archive` an archive flag; that is the entire /tasks bulk surface, and
  `gtd_items` has no tags column at all. Archive/restore/delete is the honest set and the
  bar says so. ⚠️ The ticket's premise that status/assignee/importance "do not exist on
  `gtd_items`" is wrong — the *fields* exist (`workflowStage`, `assignee(s)`,
  `important`/`leveraged`); what is missing is any bulk endpoint for them. Widening the bar
  is a gateway ticket.
- **Fence:** `app/tasks/lib/selectionParity.test.ts` (13 cases) — the store invariant after
  every transition, the absence of `setSelectMode`, the three surfaces not reading
  `selectMode` or drawing a conditional checkbox, and both apps' bar carrying the same
  chrome string. Verified by mutation: forcing `selectMode: true` fails 3 cases, re-gating
  FlatList's checkbox fails 2.
- ⚠️ **Not this slice, and still modal:** `TaskCard`/`TaskBoard` (the board's card checkbox
  — owned by S1) and `WaitingForView` (owned by nobody in this wave) still draw their box
  only while `selectMode` is true. Since `selectMode` is now derived, the FIRST pick on
  those two surfaces has to come from Select-all or from a list surface until the card-side
  move lands. **No browser was run**, so the phone-viewport and four-theme pass is owed
  here as it is for af/ag.

**Open, and needing an owner ruling** *(surfaced by af, 2026-08-10)*: WS-27ad standardised
the **shared** card title on `text-[13px]` — deliberately choosing `/tasks`' size as the
common one — while af established the house scale as `text-sm`/`text-xs`/`text-[11px]`/
`text-[10px]` and removed every other off-grid size. So the one remaining off-grid size now
lives in `src/components/TaskCardShell.tsx:120`, which **both** apps render. The two
decisions contradict; changing it repaints Projects as well as Tasks, so it was left alone
rather than settled by whichever slice touched it last.

---

### 9.3 The Plane traceability queue (minted 2026-08-10 from the P-1…P-31 audit)

The 2026-08-09 Plane research recorded 31 findings and a 14-item frontend list. Minting
WS-27u–z and WS-27aa–ae carried most of them, but a re-derivation from the CODE (not from the
write-ups) on 2026-08-10 found four that **nothing owns**, plus two adoption triggers that name
tickets which do not exist. They are collected here so the loss is recorded once and closed
deliberately, rather than rediscovered by a third reading of the same research.

> **Why this happened, since the mechanism matters more than the four items.** The research
> numbered its *findings* P-1…P-31 and its *frontend list* 1–14 **independently**, and §8's
> consolidated verdict table — the table the minting actually read — maps only P-numbers. So
> frontend item 14 was never eligible to be minted: it has no P-number, and a `P-\d+` grep over
> the two documents can never reveal its absence. The fence against a repeat is not a test but
> a rule: **anything that earns a verdict earns an identifier in the table that minting reads.**
> Advisory — nothing in this tree can test a document's completeness.

**WS-27ah — the four the mint dropped.** 🟢 AGENT-SAFE. Frontend plus one gateway aggregate;
no migration.
Done when: (1) **P-8, child category distribution** — `subtask_progress` returns the children's
distribution across status *categories* beside `{done, total}`, and the panel's progress bar
draws segments instead of one `bg-primary` fill. Cheap (one grouped aggregate in
`relations.py`) and it unblocks (2). ⚠️ Its stated trigger — "when the panel draws segments" —
has half-fired: `RelationsBlock.tsx` now draws a *bar*, which is the shape that wants segments,
but the datum cannot express them. (2) **Click a progress segment to filter by that status
group** (research §4 item 14). (3) **P-22, timeline polish** — zoom presets (week/month/quarter
as px-per-day steps) replacing the fixed `PX_PER_DAY = 24`, drag-a-bar-edge to set dates, and
hover-a-dateless-row to place it with a one-day default. ⚠️ **Read `TimelineView.tsx` before
starting**: the dateless row currently renders static text whose `title` asserts *"there is
nothing to place"* — the code argues the opposite of this ticket, so a future reader would not
recognise the gap. Whichever way it lands, that comment must stop contradicting the product.
**Keep** the dependency arrows and D-PM-12's warn-never-reschedule. (4) the rest of research §4
item 14: **create-form draft restore** (one localStorage slot, restored on reopen),
**pinned projects/views** at the tree top (flat, no folders), and a **capped recently-viewed
list** in MyWork. (5) The fifth sub-item, the tiered `EmptyState` primitive, **already exists**
— built incidentally by S4 at `src/components/EmptyState.tsx` rather than by this research —
but it landed in `src/components/`, not `ui/` as §4 asked, and `app/tasks/components/ItemList.tsx`
still declares a **second, local** `EmptyState`. Retire the duplicate and add the SEAM row to
`src/lib/sharedTaskUi.test.ts`, or record why not.

**WS-27ai — the notifications inbox (the half of P-20 that was descoped in flight).**
🟢 AGENT-SAFE.
WS-27v shipped the split unread counts (`NotificationBell.tsx`, `lib/notifications.ts`) and
wrote "(P-20 **part**)". The remaining part was never minted, never banked, and appears in no
deferred basket — the parenthetical is its only trace, which is how a descope becomes a
disappearance.
Done when: a two-pane inbox (list + the embedded task panel), all/mentions tabs each with their
own unread count, **mark-read-on-open**, and snooze-later. ⚠️ The bell deliberately does the
*opposite* of mark-read-on-open today and says so in its own header — that is a real decision,
not an oversight, so this ticket must either reverse it explicitly or keep it and drop that
done-when. Do not "fix" it silently.

**WS-27aj — the two adoption triggers that name no ticket.** 🟡 One half needs an owner ruling.
(1) **P-9 / generic import provenance.** `161_projects_tenancy.sql` defers the per-org ClickUp
constraint to "the ticket that onboards the second tenant" — **no such ticket exists on WS-27 or
WS-29.** Consequence, stated plainly: `clickup_id` is globally unique, so **two organisations
cannot import the same ClickUp workspace**, and nothing on the board says so. The research's
preferred shape is a generic `(external_source, external_id)` pair rather than a ClickUp-specific
column. Cheap now, expensive after the second tenant exists — which is the definition of a
retrofit trap. (2) **Research §6's "restricted" grant level** for contractors and clients: prose
with no P-number, no D-number and no home. It self-defers ("hold until a real external
collaborator shows up") but nothing will surface it when one does. ⚠️ A third visibility level
would touch D12's two-axis model, so this half is an **owner decision, not an agent ticket**.

**Two prose adoption instructions buried in research §2's "KEEP OURS" table** — the one table
nobody re-reads, because it is framed as validation rather than as work. Recorded here so they
are not lost a second time: (a) *"borrow their machine-readable error codes in per-task
outcomes"* — `bulk.py` is half-converted (`"not_found"` and `"unchanged"` are codes,
`"reason": str(exc)` is a human string a client cannot branch on); (b) *"every new list badge
must be page-batched, never per-row"* — honoured today by `filters.attach_relation_counts`, but
stated as a **requirement with no fence**, which is an R7 gap: nothing fails if the next badge
is written per-row.

---

### 9.4 The second-pass Plane queue (minted 2026-08-10 from a full-monorepo read)

The first pass (§9.1, research §3/§4) ranked *features* and stopped there. On the owner's
instruction — *"read the entire code and lift the features and the specifications from
them"* — six agents read all ~3,000 TypeScript files plus the API: `apps/web`, the API and
data model, `packages/editor` + `apps/live`, `packages/ui` + `propel`, `apps/space` +
`admin` + i18n, and a traceability audit (§9.3). This section carries what the first pass
could not see, because it was looking at the wrong layer.

> ### The finding that reframes the whole exercise
> **Almost none of Plane's interaction quality is Plane's.** `packages/propel` is a thin
> wrapper over **Base UI** (MIT); the editor is **TipTap + ProseMirror** (MIT); the
> collaboration layer is **Yjs + Hocuspocus** (MIT); the palette is **cmdk**, the date
> picker **react-day-picker**, the charts **Recharts**, the drag-and-drop
> **pragmatic-drag-and-drop** (Apache-2.0). The AGPL wall blocks their *glue and their
> menus* — which we would have to rewrite for `DESIGN_SYSTEM.md` conformance anyway.
> **The substrate is a shopping list, not a wall.** Verify each licence at install time;
> `node_modules` was absent from the read clone, so versions come from their manifest.
>
> Two consequences worth stating plainly. **We already ship TipTap v3** and use it in
> `src/app/email/components/SignatureEditor.tsx`, so a rich comment box is *extensions*,
> not an engine. And **we ship no headless-primitive library at all**, which is why we have
> seven hand-rolled modals and no focus trap anywhere in the tree.

**Where we are AHEAD, recorded so nobody "improves" us backwards.** Plane has **zero**
`prefers-reduced-motion` handling repo-wide; strips the focus ring from every button
variant without replacing it; has no automated contrast test; runs one theme axis
(light/dark/contrast) against our style × mode; imports `lucide-react` directly
everywhere; and carries two parallel UI packages with duplicate primitives — the exact
"second implementation of an existing seam" our CLAUDE.md §5 forbids, visible in someone
else's tree as evidence for the rule. **Our theming engine is the better engine.** Every
motion behaviour taken from below ships behind our existing reduced-motion rule; theirs is
a counterexample, not a model.

#### 9.4.1 Owner decisions owed — these gate the tickets under them

> ### ✅ **D-PM-15 — ANSWERED 2026-08-11: Base UI.**
> `DECISION (owner-answered 2026-08-11).` Chosen over Radix and over building on
> `floating-ui`, on the evidence below: **Plane's `propel` and Paca (17 of its 24 primitives)
> each chose Base UI independently, for exactly the primitive set WS-27ak enumerates.**
>
> **What this unblocks:** WS-27ak, in the debt order §9.7.2 fixed — **Modal → Tooltip → Toast
> → Skeleton**. Measured at `ebf68f4e`: **zero focus traps** across **69** hand-rolled
> `fixed inset-0` overlays · **no toast system at all** (no `useToast`, no `<Toaster>`, no
> `ToastProvider`) · native `title=` tooltips in **157** files · `animate-pulse` improvised in
> **26**.
>
> **Three conditions this decision carries, each of which has already failed somewhere we can
> point at:**
> 1. **Every primitive gets a Metorite wrapper in `src/components/ui/`** carrying
>    `.cc-control`, resolving icons through `<Icon name>`, using only semantic tokens. Call
>    sites import ours, never the library's, or the library's defaults become a second design
>    system. **R7: the conformance suite gains a rule naming that import restriction, or the
>    rule is advisory.**
> 2. **One substrate, and the rule binds vendored registries too.** Paca's `package.json`
>    carries Base UI **and** `radix-ui`, the second reaching exactly one file, inherited from a
>    vendored component registry. That is the second-substrate failure walking in the back
>    door — observed, not hypothesised. A `cva`/shadcn-style registry drop is the usual vector.
> 3. ~~**Base UI has no Combobox.**~~ 🔴 **FALSE — corrected 2026-08-11, hours after this
>    decision was recorded, and the correction is worth more than the rider.** Verified against
>    the registry rather than against our notes: `@base-ui/react@1.7.0` **ships `combobox`**,
>    and also `tooltip`, `toast`, `dialog`, `drawer`, `context-menu`, `alert-dialog`,
>    `autocomplete`, `select`, `popover` and `menu`. Only **`skeleton` is genuinely absent**,
>    so WS-27ak item 5 stays a build and items 1–4 are all served.
>    **How the error got in:** the "no Combobox" claim was read off the `@base-ui-components`
>    line inside the *pinned* Plane and Paca clones — stale by a package rename plus seven
>    minor versions. It is the same failure mode this file keeps recording: a measurement
>    taken from someone else's manifest and never re-derived from the thing itself.
>    **Consequence:** WS-27bc's entire rationale for running *ahead* of this decision is gone.
>    It is re-sequenced behind WS-27ak in §9.7.2, and separately NO-GO on its own contract.
>
> ⚠️ **Verify each licence at install time** — and it has now been done, which is the only
> reason the error above was caught. **The package is `@base-ui/react@^1.7.0`.** Licence read
> from the package itself (`npm pack` + extract): `package/LICENSE` is the 17-line MIT text
> ("Copyright (c) 2019 Material-UI SAS"), `package.json` `"license": "MIT"`. Five runtime
> dependencies, **all MIT** (`@babel/runtime`, `@base-ui/utils`, `@floating-ui/react-dom`,
> `@floating-ui/utils`, `use-sync-external-store`); `sideEffects: false`, tree-shakes per
> subpath. React peer `^17 || ^18 || ^19` — we are on **19.2.4** ✓. `date-fns` appears in
> `peerDependencies` but is **optional** (date pickers only), so no second date library rides
> in.
> 🔴 **Do NOT install `@base-ui-components/react`** — the name our research implies. It is
> **deprecated** ("Package was renamed to @base-ui/react") and its `latest` is stuck at
> `1.0.0-rc.0`, so installing the name the evidence points at ships a release candidate of a
> renamed package.
> ⚠️ Next 16.2.6 / Turbopack interop is **unverified** — it could not be checked without
> installing. Stated as unknown rather than assumed.

**~~D-PM-15 (owed, but now evidenced)~~ — the headless-primitive substrate.** Base UI vs Radix
vs Headless UI. Everything in WS-27ak depends on it and **picking two would create the
parallel seam our own rules forbid**, so this is one choice made once.

> ✅ **The Paca read (2026-08-10) turns this from taste into evidence.** Paca ships
> **Base UI** as the substrate for **17 of its 24 primitives**; Plane's `propel` is *also* a
> thin Base UI wrapper. **Two independent products, independently, chose Base UI for exactly
> the primitive set WS-27ak enumerates.** That is the strongest external signal this decision
> is going to get.
> Two riders that change the ticket rather than the choice. **(a) Base UI has no Combobox** —
> every "pick from a long list" surface in Paca is a hand-rolled search input inside a
> Popover. So the substrate closes WS-27ak items 1, 2, 3 and 5, and **item 4 stays a build
> whichever library wins**; its behaviour is specified in §9.5 and can be written now.
> **(b) The rule must bind vendored registries too.** Paca's `package.json` carries Base UI
> **and** `radix-ui` — the second reaching exactly one file, inherited from a vendored
> component registry. That is the second-substrate failure walking in the back door, which is
> the mechanism this decision exists to prevent, observed happening in someone else's tree. What it buys: a real focus trap,
focus return, scroll-lock with scrollbar compensation, collision-aware positioning,
roving tabindex, typeahead — the behaviours nobody hand-rolls correctly. Every primitive
still gets a Metorite wrapper in `src/components/ui/` carrying `.cc-control`,
resolving icons through `<Icon name>`, using only semantic tokens; call sites import ours,
never the library's, or the library's defaults become a second design system. **R7:** the
conformance suite gains a rule naming the import restriction, or it is advisory.

**D-PM-16 — org-wide vocabularies. ✅ OWNER-RULED 2026-08-14: adopt the nullable project
scope.** Plane's tags, custom fields and task types carry a **nullable** project scope, so a
vocabulary row is either org-wide or project-local, with paired partial-unique constraints.
Ours were all `project_id NOT NULL`. ⚠️ This was the most expensive item in its section if
got wrong: dropping NOT NULL later is trivial, but merging the duplicate rows twelve root
projects will each have accumulated — their own "Bug", "urgent", "Client" — is a
judgement-call migration nobody can automate. The ruling is what stops that merge ever
becoming necessary.

**`project_id IS NULL` means org-wide.** Three findings from the audit that set the shape:

✅ **There is no R5 gap, and this is what makes the ruling cheap.** All three tables already
carry `organization_id NOT NULL` from **migration 161** (`161_projects_tenancy.sql:109/120/121`,
backfilled at 341/352/353, tightened at 368/379/380). So a row with `project_id IS NULL` is
still tenant-anchored — it is org-wide *within one organization*, never global. Had the tenant
anchor been reached only through `project_id → pm_projects`, nulling it would have produced
untenanted rows visible to every tenant, and this ruling would have needed a migration to fix
that first.

⚠️ **These are ROOT-project scoped, not per-project.** `pm_custom_fields` and `pm_tags` both say
so in their own headers ("configuration is root-scoped and the subtree inherits… so a task moved
between subprojects keeps tags that still mean something"). So the duplication being prevented
is per **root** project, and the new axis is root-local vs org-wide — there is no third level.

🔴 **Shadowing must be ruled, because for tags one name is one string.** `pm_tasks.tags` stores
the tag's **display text**, not a foreign key ("the exact text stored in every `pm_tasks.tags`
entry for this tag"). An org-wide `bug` and a root-local `bug` are therefore *the same tag* on
every task, while being two registry rows carrying two colours. The union must resolve to
exactly one row per identity or the colour is ambiguous — the same class of failure the table's
own comment warns about for `' bug'` versus `'bug'`. **Rule: most specific wins — a root-local
row shadows an org-wide row of the same identity**, and it needs a test, not a convention.

Constraint shape, paired per table, on each table's existing identity (`name` for task types,
**`lower(name)`** for tags because tag identity is already case-insensitive, `field_key` for
custom fields):

```
UNIQUE (project_id,      <identity>) WHERE project_id IS NOT NULL   -- root-local
UNIQUE (organization_id, <identity>) WHERE project_id IS NULL       -- org-wide
```

**R6 — this is an expand, and it contracts nothing.** Dropping NOT NULL only widens what is
accepted, so old code (which always writes a `project_id`) keeps working unchanged, and old
readers filtering `WHERE project_id = :x` simply do not see org-wide rows — invisible, not
broken. **Ship dark**: the read-path union is harmless, so the flag belongs on the affordance
that *creates* an org-wide row, which is the irreversible half.

**D-PM-17 (owed) — the i18n discipline (not i18n itself).** Plane's numbers are one
forecast: 28 namespaces × 19 locales ≈ **5,181 keys per locale**, for a surface *smaller*
than ours.

> ⚠️ **Two corrections from the Paca read (2026-08-10), both of which make adoption look
> cheaper than the Plane-only figure implied.** (1) **`i18next-icu` is not needed for
> plurals.** Paca's Russian bundle carries `_one/_few/_many/_other`, i.e. CLDR plural
> categories come from **i18next core via `Intl.PluralRules`**; ICU is only required for
> select/ordinal/nested constructs. My earlier text named ICU as the plural mechanism and
> that was wrong. (2) **The scale is not fixed by the library.** Paca does the same job in
> **10 namespaces × 1,644 keys per locale** against Plane's 28 × 5,181 — so the honest
> forecast is a range, and the shape of the surface drives it more than the tool does.
> The recommendation below is unchanged, and the second correction strengthens it: the
> cheap discipline is worth adopting precisely because the expensive half is not fixed. The cost splits in two and only one half is avoidable: translation is
unavoidable and unchanged by anything we do today; **extraction** — walking every
component, finding every literal, inventing a key — is the expensive, unreviewable,
long-branch half, and it collides head-on with our "keep branches short" rule. The
recommendation is deliberately modest: **do not adopt i18n now; stop making it more
expensive every week.** New surfaces put user-facing strings in a per-surface keyed module
rather than inline in JSX; never build a sentence by concatenation; never branch on count
in TypeScript (ICU cannot absorb either). Then adoption is "move a file", not "read every
component". Binds new and changed work only — the existing tree is a finding, not a
refactor. The libraries are MIT (`i18next` + `i18next-icu`) if we ever do adopt.

**D-PM-18 (owed) — RTL as a design-system rule.** Plane punted entirely, so adopting their
i18n buys us **nothing** here. RTL is logical CSS properties (`margin-inline-start` over
`margin-left`), mirrored iconography and directional layout — it lands on
`DESIGN_SYSTEM.md`, not on strings. Writing logical properties in a centrally-themed system
costs **nothing today** and is a full-surface sweep later. This is a one-line addition to
an existing seam, which is exactly the kind of change that is free now and impossible to
schedule later.

#### 9.4.2 Tickets

**WS-27ak — the primitive layer.** ~~🟡 Blocked on D-PM-15.~~ 🟢 **AGENT-SAFE** for items 1, 3 and 5 (item 2 see the `HoverPopover` note; item 4 now served by the substrate). **D-PM-15 is answered — Base UI — 100 lines above this ticket in §9.4.1, and this header contradicted it for hours.**
Sequenced by debt, not by ease: (1) **`Modal`** first — seven hand-rolled copies, **zero
focus traps**, and it proves the theming wrapper on the hardest case. The behaviour a
dialog owes: focus moves in on open; Tab wraps at both ends; the background is `inert`, not
merely covered (so find-in-page and a screen reader cannot walk into it); scroll locked
with scrollbar-width compensation so the page does not shift; Escape captured *at the
dialog*, not on `document` where it races every other listener — our current shape; focus
returns to the opener, or a sensible fallback if it unmounted, never `<body>`; `role` +
`aria-modal` + `aria-labelledby`/`describedby`; and outside-click dismissal only when the
press both started *and* ended outside, so a text selection dragged out of the dialog does
not close it. (2) **`Tooltip`** — we use the native `title` attribute in ~157 files.
(3) **`Toast`**, with the promise-bound form (`loading → success | error` mutating one
toast in place, actions derived from the resolved value) — it is also the delivery vehicle
for the copy-link affordance. (4) **`Combobox`** — our `Select` is a styled native
`<select>`, so every "pick from a long list" surface is unserved. (5) **`Skeleton`** —
~20 files improvise `animate-pulse`.

> ### ⚠️ Audit outcome 2026-08-11 — **GO-NARROWED to item (1) Modal**, after doc repairs
>
> 🟢 **Item (1) BUILT 2026-08-11, REPAIRED the same day — `ws-27ak-modal-repair`, NOT merged,
> NOT deployed. Full record, the two done-whens that could not be met as written, and repair
> round 1: §11.31.** Items (2)–(5) unchanged by that slice.
>
> **Done when:** `src/components/ui/Modal.tsx` wraps **`@base-ui/react@^1.7.0`**'s `dialog`
> (see D-PM-15 for the verified package, licence and the deprecated name NOT to install), is
> the only import of that library outside `src/components/ui/`, and **all six of `/projects`'
> hand-rolled dialogs render it**. The six are not a guess — a previous author already
> enumerated them in code at `app/projects/page.tsx:968-974`'s `overlayOpen`:
> `ShortcutsSheet.tsx:47` · `SearchPalette.tsx:162` · `ImportClickUp.tsx:166` ·
> `FieldManager.tsx:122` · `TagManager.tsx:86` · `LifecyclePolicy.tsx:62`. Each owns its own
> `fixed inset-0`, so **`page.tsx` is not touched** — which matters, because it is the hottest
> file in the tree and was edited by both of today's merges.
>
> 🔴 **One done-when was factually impossible and is restated, not dropped.** The ticket said
> *"Escape captured **at the dialog**, not on `document` where it races every other
> listener"*. **Base UI does exactly what that forbids** —
> `@base-ui/react/floating-ui-react/hooks/useDismiss.js:419` binds `keydown` on
> `ownerDocument(...)`. So the sentence cannot be satisfied by the substrate D-PM-15 chose.
> The observable it was reaching for, which IS testable: **with a dialog open, one Escape
> closes exactly one surface and `page.tsx:1039`'s window handler does not also fire.**
> That handler already returns early on `overlayOpen` (`:1003`), so the real risk in this
> slice is that a wrapper taking ownership of open state silently breaks that suppression —
> after which `g`-sequences navigate out from under a half-filled ClickUp import form.
> **That is the highest-value adversarial test here**, and it is Playwright-observable.
>
> ⚠️ **A second obligation the ticket implies but does not state:** Base UI's default
> `outsidePressEvent` is `'sloppy'` (fires on `pointerdown`); the ticket's "press must start
> *and* end outside" is `'intentional'`.
> 🔴 **Corrected 2026-08-11 at build time — "the wrapper sets it" is not possible. There is no
> `outsidePressEvent` prop on `Dialog.Root` in `@base-ui/react@1.7.0`**;
> `dialog/root/useDialogRoot.mjs:23-33` computes it internally and returns `'intentional'`
> whenever a backdrop element exists. So the source scan pins the **rendered
> `Dialog.Backdrop`**, not a prop name that does not exist (§11.31). The
> pattern is the one this file keeps recording: an API read off notes rather than
> re-derived from the package.
>
> 🔴 **There is already a Modal in this tree, and building the ticket as written authors a
> second one** — the WS-27bd(5) ContextMenu situation repeating.
> `app/email/components/automation/ui.tsx:15` exports `Modal({title, description, onClose,
> children, footer, maxWidth})` with **five** consumers, whose own docstring says it is
> *"kept dependency-free… to match the rest of the email app, which hand-rolls its overlays."*
> It has window-Escape and backdrop dismiss, and **no** focus trap, focus return, scroll lock,
> `role` or `aria-modal`. This slice leaves its five call sites alone and records the
> retirement, exactly as ContextMenu did. (The same file's `HoverPopover:132` is a partial
> answer to item (2), which is another reason Tooltip is not first.)
>
> **Re-measured — five of the ticket's numbers are wrong.** "69 files `fixed inset-0`" is
> **70 files / 95 occurrences**, of which only **60 across 48 files are dialogs**: 21 are
> empty dismiss-scrims for dropdowns, 12 are drawers/bottom-sheets/full-screen modes, 2 are
> prose in comments. "Seven hand-rolled copies" derives from nothing; `/projects` has **six**.
> ✅ Zero focus traps and zero `inert=` attributes: **confirmed**. ✅ `src/components/ui/`
> **already exists** (`Badge`, `Button`, `Input`) — this extends a home, it does not mint one.
>
> **The free harness is the argument for Modal first.** Driven in Chromium at `00c47c6b` with
> **zero API mocking** (`/projects` renders without auth; `?` opens `ShortcutsSheet`):
> `dialogs: 1` · `activeElement after open: BODY` (focus never moves in) · `focus inside after
> 6 Tabs: false ×6` (no trap — focus walks the background) · `[inert] elements: 0` ·
> `activeElement after close: A`, an arbitrary anchor rather than the opener. The hardest
> primitive is the one with the cheapest fence.
>
> ⚠️ **Two costs to know before dispatch.** (1) Conformance **rule 8** (no `@base-ui/react`
> import outside `src/components/ui/`) trips `conformance.test.ts`'s own rule-count fence,
> which asserts that **`AGENTS.md` and the root `CLAUDE.md`** both quote the same number —
> all three say "seven" today, so this slice necessarily edits the root `CLAUDE.md`. That is
> mechanical and intended; it should not surprise a reviewer. (2) `DESIGN_SYSTEM.md` has **no
> overlay/z-index section at all** — the tree uses ad-hoc `z-40…z-95` and backdrops split
> across `bg-black/40|50|60|70`, `bg-background/70|80`, `bg-foreground/20`, and `bg-black/60`
> passes all seven conformance rules today because `PALETTE_CLASS` lists only the numbered
> ramps, not `black`/`white`. The wrapper must pick a token deliberately **and**
> `DESIGN_SYSTEM.md` must gain a short overlay section, or this ships the eighth backdrop.
>
> ⚠️ **A seam tension to state rather than resolve silently:** Wave 1 shipped
> `src/lib/outsideClick.ts` whose docstring names *"Wave 2's Modal / Tooltip / Combobox"* as
> why it exists ahead of need. Base UI brings its own outside-press handling, so a Base-UI
> Modal will **not** consume it. That is acceptable — but it must be written down, or the tree
> has two answers and no record of why.
>
> **🔴 Items (2) Tooltip and (5) Skeleton are NO-GO as written**: their entire done-when is a
> count of the problem ("~157 files use `title=`", "~20 files improvise `animate-pulse`"), not
> a definition of done. Item (3) Toast has a real criterion and survives. Do not dispatch
> (2) or (5) until each has acceptance.

> ### ✅ Acceptance criteria for items (2) Tooltip and (5) Skeleton — written 2026-08-11
> Both were **NO-GO** because their entire done-when was a count of the problem
> (*"we use the native `title` attribute in ~157 files"*, *"~20 files improvise
> `animate-pulse`"*) rather than a definition of done. A count is a reason to act, not a
> description of what "acted" looks like. Written here by the workstream owner so they stop
> being undispatchable; scope only — the sequencing in §9.7.2 is unchanged.
>
> **Item (2) — `Tooltip`. Done when:**
> 1. `src/components/ui/Tooltip.tsx` wraps `@base-ui/react`'s `tooltip` and is covered by
>    conformance **rule 8** (no new rule; the count is pinned by a fence across three files).
> 2. **Hover-intent, not raw hover** — a delay before showing (~400ms) and a *shorter* delay
>    on the way out, so crossing a toolbar does not strobe every icon. This is the whole
>    reason the native `title` feels broken, and it is the criterion to hold.
> 3. **Reachable without a pointer**: it shows on keyboard focus, not only on hover, and
>    dismisses on Escape. The native attribute never appears on focus at all.
> 4. **Touch has an answer, even if the answer is "nothing"** — `(hover: hover)` /
>    `(pointer: fine)`, never UA-sniffing (§9.4.4 refuses that by name). A tooltip that is
>    unreachable on a phone must not be the only carrier of information the user needs.
> 5. **It is not the accessible name.** `aria-describedby`, and the trigger keeps its own
>    label — a tooltip used *as* the label disappears for anyone who cannot hover.
> 6. ⚠️ **`app/email/components/automation/ui.tsx:132` already exports `HoverPopover`**, a
>    partial answer with its own consumers. Same treatment as `Modal`/`ContextMenu`: leave it,
>    record it for retirement, do **not** author a third.
> 7. **Convert a named starting set, not "157 files"** — a slice picks one surface
>    (`/projects`' toolbar is the obvious first), converts it completely, and the rest follows
>    per surface. A sweep of 157 files is a long branch, which is the root cause behind three
>    migration collisions and a duplicated tenancy design.
> **Fences:** hover-intent timing is pure logic in a `.ts` module (delay in, state out) and
> unit-testable; show-on-focus and dismiss-on-Escape are Playwright (D-PM-21); "not the
> accessible name" is a structural scan. Do not fence 7 with a count — a ratchet on
> `title="` occurrences would make every unrelated file's edit a chore.
>
> **Item (5) — `Skeleton`. Done when:**
> 1. `src/components/ui/Skeleton.tsx`, themed, replacing improvised `animate-pulse` at a
>    **named** starting set of surfaces (same per-surface rule as above).
> 2. **It respects `prefers-reduced-motion`** — we already hold this rule tree-wide and the
>    upstream reference does not (§9.4's "where we are AHEAD"). A pulsing skeleton is exactly
>    the animation that triggers people.
> 3. **Irregularity is derived, never random.** §9.4.4 refuses `Math.random()` in a skeleton
>    render by name: it re-randomises every render and makes the placeholder shimmer *shape*
>    change under the reader. Hash the row index.
> 4. **It matches the shape it replaces** — a skeleton whose height differs from the loaded
>    row causes a layout jump on arrival, which is worse than a spinner. Same line count, same
>    approximate widths.
> 5. **A minimum on-screen time** (~300ms) once shown, so a fast response does not produce a
>    flash of skeleton — the defect that makes teams rip skeletons out again.
> **Fences:** 3, 4 and 5 are pure logic (hash→width, shape derivation, the min-display state
> machine) and belong in a `.ts` module; 2 is a structural scan for the reduced-motion guard.

**WS-27al — the logic-only wins.** 🟢 AGENT-SAFE, no library, no design decision, no
dependency on D-PM-15. The cheapest real quality in this whole section:
(1) **`ControlLink`** — a row that is a real `<a href>` but intercepts plain left-click to
open the panel, so cmd/ctrl/middle-click still open a new tab. Our clickable rows are
`<div onClick>`; today we are the one place on the user's machine where that is broken.
(2) **`data-prevent-outside-click`** — outside-click dismissal walks up from the target and
bails on the attribute, so a picker portalled out of a dropdown stops closing the dropdown
underneath it. ~15 lines, no ref plumbing between components that do not know each other.
(3) **Lazy tooltip mounting** — mount positioning machinery on first hover, not for 1,200
rows that will never be hovered. (4) **Selected-first ordering** in multi-selects, sorted
**on open and frozen while open** (theirs re-sorts live, so the option you just ticked
jumps under your cursor). (5) **One overdue predicate** — never true for a done or
cancelled item, and **today counts as due**; ours must be one function, not seven.
(6) **Selection self-heals**: when the filtered list changes, drop selected ids that are no
longer present, so a bulk action cannot fire at something off-screen.

> ### ⚠️ Audit outcome 2026-08-11 — **GO-NARROWED to (1), (2) and a subset of (5)**
> Re-derived from the tree, not from this ticket's own prose. **Two of six items describe
> work that already exists**, which is what an unaudited "measured" header buys you.
>
> **Done when:** (1) `TaskList.tsx` and `TableView.tsx` render a `ControlLink` in the task
> **title cell** — ⚠️ *not* around the row: both are `<tr onClick=…>` (`TaskList.tsx:318-321`,
> `TableView.tsx:533-541`) and an `<a>` cannot wrap a `<tr>`; a pure `src/lib/controlLink.ts`
> passes a test asserting plain left-click intercepts while `metaKey`/`ctrlKey`/`shiftKey`/
> `altKey`/`button===1` do not (**assert middle-click explicitly — the upstream reference
> missed exactly that case**); and a structural assertion in the `sharedTaskUi.test.ts:332`
> idiom proves both files *render* it, not merely import it. (2) an outside-click walker bails
> on `data-prevent-outside-click`, consumed at `NotificationBell.tsx:75-80`, with the
> parent/attribute accessor **injected** so it is testable in this tree's node environment.
> (5) `app/projects/lib/mywork.ts:64` stops disagreeing with the other predicates about
> completion.
> ⚠️ `TaskCardShell.tsx` is **out of scope**: it is a `role="button"` div by the documented
> decision in its own comment at lines 70-73 (nested interactive elements inside an anchor are
> invalid HTML).
>
> **(5) re-scoped — the ticket's own two claims are both wrong.** There are not "seven"
> predicates; there are **three in TypeScript and one in SQL**: the shared
> `src/lib/taskCard.ts:190` (correct — excludes completed) · `src/app/projects/lib/mywork.ts:64`
> (**no completion check at all** — a finished task with a past due date renders overdue in
> MyWork, and *that* is the real defect) · `src/app/tasks/lib/waiting.ts:68` (deliberately
> different under a documented contract — **out of scope, do not merge it**) ·
> `gateway/routes/projects/filters.py:182` (the best of the four: excludes done *and*
> cancelled). Not overdue predicates and not to be merged: `tasks/lib/priority.ts:36,50`,
> `CalendarView.tsx:195`, `StartupRitual.tsx:106` are "due soon" horizon scans.
> 🔴 **"today counts as due" is REFUSED as under-specified and is now an owner question.**
> Adopting it inverts two deliberately-pinned assertions that carry their reasoning in
> comments — `src/lib/taskCard.test.ts:174` and `src/app/projects/lib/mywork.test.ts:35-42`
> ("Pins `<` rather than `<=`: a task is late once the moment has passed, not at the moment
> itself") — **and** changes `filters.py:182`, dragging R8 (verify SQL against a real database)
> and R6 into a ticket labelled "logic-only, no dependency". Our store is timestamp-granular;
> the reference is date-granular. That is a semantic choice, not a bug fix.
>
> **~~(3) lazy tooltip mounting~~ — MOVED to WS-27ak(2), Wave 2.** There is no `Tooltip`
> component in `src/` at all, so there is no positioning machinery to mount lazily; the native
> `title=` attribute has none. The item had no target here and its dependency was invisible.
>
> **~~(4) selected-first ordering~~ — STRUCK pending a named target.** The ticket names no
> multi-select. The nearest candidate, the FilterBar tag row (`FilterBar.tsx:369-385`, already
> ordered `byUsage`), is a permanently-visible chip strip with **no "open" moment**, so
> "sorted on open and frozen while open" is meaningless there. Re-mint when a real
> open/close multi-select exists.
>
> **~~(6) selection self-heals~~ — ALREADY SHIPPED. Struck.** `app/projects/page.tsx:722-733`
> prunes the selection off `onScreen` through `src/lib/selection.ts:105 prune`, and
> `app/tasks/lib/taskStore.ts:923` does the same. Verified verbatim — the shipped comment even
> uses this ticket's own example ("select forty, narrow to three").

**WS-27am — the three-state list surface.** 🟢 AGENT-SAFE.
(1) The **empty-state triad**: filters-active-but-no-match (action: *Clear filters*),
never-populated (action: *Create*), and no-permission — the last renders the CTA
**disabled rather than hidden**, so the user learns the action exists and that they cannot
do it. Our §4.14 asked for a tiered primitive; that is the shape, this is the decision
rule. (2) One **loader/empty/error HOC** per layout so each surface stops hand-rolling its
three states — with their judgement call kept: **an empty calendar still renders**, because
empty chrome is meaningful there and not in a table. (3) A **per-layout error boundary**
whose Retry re-mounts by bumping a key rather than clearing a flag (which re-crashes
instantly). A malformed group shape must not blank the app.

> ### ⚠️ Audit outcome 2026-08-11 — **GO-NARROWED to (3) in full and (1) as a capability**
>
> **Done when:** (3) `src/components/LayoutBoundary.tsx` wraps every canvas rendered by
> `app/projects/page.tsx`, its Retry re-mounts by **bumping a key**, and a structural
> assertion in the `sharedTaskUi.test.ts` idiom proves every canvas is inside it — measured,
> **the tree contains zero error boundaries**: no `ErrorBoundary`, no `componentDidCatch`, no
> Next `error.tsx`, so a malformed group shape blanks the whole app today. (1) the
> **no-permission arm only**: `EmptyState.tsx` gains an *additive optional* disabled-with-reason
> action and `emptyStateCopy` gains the third arm, unit-tested, **wired at no call site this
> wave** (every candidate call site belongs to a parallel agent).
>
> **(1) is two-thirds already shipped.** `src/components/EmptyState.tsx` (promoted by S4) plus
> `app/projects/lib/emptyState.ts:46 emptyStateCopy` already deliver filters-active-but-no-match
> and never-populated, consumed at `TaskBoard.tsx:471` and `TaskList.tsx:207`. Only the
> no-permission arm — CTA **disabled rather than hidden** — is new.
>
> **~~(2) the loader/empty/error HOC~~ — STRUCK for this wave; the doc must name its surfaces
> first.** "One HOC **per layout**" never says which layouts: `/projects` has five canvases plus
> MyWork, and the sentence reads tree-wide. An item that cannot be enumerated cannot be closed,
> so it cannot be dispatched. Re-mint with the surface set written down.
>
> **The duplicate `EmptyState` is NOT this ticket's.** `app/tasks/components/ItemList.tsx:490`
> declares a second one, but **WS-27ah owns retiring it** by name (§9.3, "Retire the duplicate
> and add the SEAM row… or record why not"), and `EmptyState.tsx`'s own docstring already says
> that edit is held by another slice. WS-27ah is Wave 4.
>
> ⚠️ **Two done-whens here are inherently review-only and must not be faked.** "A malformed
> group shape must not blank the app" and "Retry re-mounts rather than re-crashing" require
> rendering a throwing child. This tree **cannot** do that: `vitest.config.ts` is
> `environment: "node"` with `include: ["src/**/*.test.ts"]`, so `.tsx` tests are not even
> collected, and there is no jsdom, happy-dom or `@testing-library` installed. Adding one is a
> substrate decision, not a papercut ticket. A pure test that Retry increments a key asserts
> the arithmetic, not the remount — label it as such rather than letting it read as a fence.

**WS-27an — the inline-autosave contract.** 🟢 AGENT-SAFE. Six behaviours, and the third is
the one everybody omits: 1.5s debounce; save on blur with trim; **save on unmount if
dirty**, so closing the panel mid-keystroke does not lose the edit; empty **reverts to the
last good value** rather than persisting empty, with an inline required message; a
character counter that appears only while focused; and a separate "Saving… → Saved"
indicator. When not editable it renders as plain text, not a disabled input.

**WS-27ao — a rich comment/description editor (Lite tier).** 🟢 AGENT-SAFE, **no new
service**, no schema change. Supersedes the rich-text half of research §5's refusal, which
bundled it with the collab server; the collab-server refusal stands. Smallest slice that
makes the product feel modern: markdown-on-paste and markdown-on-copy (`tiptap-markdown`,
MIT); **mention as a node**, not a text token — but *serialising back to the same
`@address` form*, so `notifications.mentionsIn()` and the whole notification wiring stay
untouched while the editor draws a proper chip; image paste/drop with an optimistic local
preview before upload completes. ⚠️ Two traps read from their implementation: clearing the
composer after submit must be flagged so the asset-GC pass does not delete the images you
just posted; and the two heavy extensions (syntax highlighting, the emoji dataset) are
statically imported there and roughly double the bundle — lazy-load both. **No slash
commands, no collaboration, in this slice.** ⚠️ Their editor has **9 aria attributes across
232 files** and a **Tab keyboard trap by default**; we implement the dropdowns properly and
Tab always leaves the field unless inside a list.

**WS-27ap — the boolean filter tree.** 🟢 AGENT-SAFE, needs a migration. **Expensive to
retrofit.** Our filters are a flat dict, implicitly AND-ed, so "assigned to me **or**
watching, **and not** done" is unexpressible. Theirs is a nested `and`/`or`/`not` grammar
over leaf conditions, with a declared-field allowlist (an undeclared field is a 400, not a
silent drop) and a max nesting depth. Our `build_task_filters` is **already pure, returning
clauses + params** — it is exactly the leaf evaluator; what is missing is the tree walker,
the depth cap and an allowlist we already have in `VIEW_FILTER_KEYS`. Do it their way:
**a new column beside the old, both read, the old one dropped in a later release** (R6) —
their own late converter drops a record's filters silently on failure, which is the lossy
migration to avoid. Every saved view, dashboard widget, agent query and the delta feed's
scope predicate reads that config, so the stored corpus only grows.

**WS-27aq — notification preferences.** 🟢 AGENT-SAFE, needs a migration. One preference
row with **nullable** workspace and project keys, so global default, per-Center override
and per-project mute are one table; plus `snoozed_till`/`archived_at` beside `read_at`.
**The argument for now rather than later: we already shipped watchers with
auto-subscribe-on-touch**, which manufactures volume by design. Without a mute the next
user action is turning the bell off, and the whole watcher feature becomes dead weight.
Widening `pm_notifications.kind`'s three-value CHECK is also cheaper before three clients
hard-code three values. ⚠️ **Their mistake, do not copy:** their preference flags gate the
**email channel only** — the in-app bell is unmutable.

**WS-27ar — favourites/pins and recent-visits.** 🟢 AGENT-SAFE, needs a migration (two
small tables). §4 item 14 already asked for pinned projects/views and recently-viewed
(§9.3's WS-27ah owns the UI). The design point: **one generic
`(user, entity_type, entity_id)` table**, not an `is_pinned` column on `pm_projects`, then
another on `pm_views`, then another on dashboards — four columns, four queries, no
ordering, no folders, and a migration to unify. One table now costs the same as the first
column. ⚠️ Cap recent-visits per user on write; theirs grows unbounded with no sweeper.

**WS-27as — the join-table authorisation audit.** 🔴 SECURITY. Partly done.
Reading Plane's **GHSA-4w5x-wc9w-f47x** (they scoped a cycle-issue join write by issue id
alone, so a caller could re-point another tenant's rows) prompted a check of ours.
✅ **`views.set_positions` FIXED 2026-08-10** — it validated the view and then wrote every
`task_id` unchecked. Remaining: audit every other endpoint taking `task_ids[]` and writing
a join row — `relations.py`, `tags.py`, `watchers.py`, `bulk.py` (bulk already resolves
per task and is clean) — each with a test using **`member_user`, never `projects_user()`**:
the latter holds `*` including `data:org:read`, and a scoping test written with it passes
whether or not the code is correct. That is not hypothetical; the first draft of the
positions fence had exactly that defect.

**WS-27at — the living design-system gallery.** 🟢 AGENT-SAFE. The one item here that
improves our *process* rather than the product, and it targets the gap CLAUDE.md names by
name: the conformance suite checks eight regexes (WS-27ak added rule 8) and **nothing tests layout or cross-app
continuity, so the theme-switch sweep is the real gate** — a manual gate that every slice
this session owed and several skipped. One internal route rendering every token, every
control and every state across all four themes × both modes turns that sweep into one page.
Plane documents its own elevation vocabulary as executable stories showing ✅ correct and
❌ wrong nesting; that is the shape.

#### 9.4.3 Banked, with the trigger that should wake them

- **`?fields=`/`?expand=`** sparse fieldsets — one generic read affordance; the allowlist
  must be server-side or `fields=` becomes a column-name oracle. *Trigger: the first mobile
  or agent client that complains about payload size.*
- **Composite type tokens** (size + leading + tracking + weight in one class, on a rem
  ramp). Fixes a defect `AGENTS.md` already admits: our two arbitrary-px sizes opt out of
  the user's density preference because `--ui-scale` reaches rem and not px. *Trigger: the
  `text-[13px]` vs `text-sm` ruling, which is already owed.*
- **Paired surface state variants** (`-hover`/`-active`/`-selected` per surface token) so
  every surface stops inventing its own hover. Take the state-variant half, skip their
  depth renumbering.
- **Container queries** for panel-local layout — we use **zero** and 517 viewport-breakpoint
  prefixes, while our documented layout is exactly the flex-content-plus-380px-panel case
  container queries exist for.
- **A page-gutter spacing token.** `DESIGN_SYSTEM.md` §6 currently documents `px-4 sm:px-6`
  as a string to retype on every page — the shape of drift the rest of the document exists
  to prevent.
- **Sprint membership exclusivity.** When sprints are built (P-23), the join needs
  `UNIQUE (task_id)`: theirs enforces exclusivity in one handler and not in the schema, so
  one forgetful code path puts a task in two sprints and every burndown is silently wrong.
  Trivial then, a migration later.
- **Per-tenant settings store.** We have a settings *surface* and no settings *store*.
  ~31 of their 36 instance-config keys must be per-tenant for us; the sharp edge is
  **per-tenant OAuth**, which is not a storage problem but a **callback-routing** one (the
  tenant must ride in `state` and be validated, and the login page must resolve tenant
  before offering buttons). Cheap now, an auth-entry-path rewrite later. ⚠️ Credential
  handling is owner-gated (work_plan §6) — this is written up and handed over, never built
  against live credentials.
- **A separate, short-lived admin session cookie.** Their instance admin is a different
  table *and* a different cookie with a 1-hour age. This sharpens our owner-gate registry
  from a behavioural rule into a mechanical one — an owner acting as owner would be on a
  different session from an owner reading their inbox.
- **A grouped-aggregate primitive** for dashboards — one allowlisted endpoint, so every
  widget does not grow its own copy of the visibility predicate. ⚠️ Encode their trap: with
  an M:N axis (tags, assignees) per-bucket counts are distinct but the row total is a sum
  of buckets, so a two-tag task is counted twice and the total exceeds reality.
- **Saved-view lock + archive** (two nullable columns). ⚠️ **Refuse** its sibling — their
  view `access` private/public enum is a second visibility axis and collides with D12.
- **Reactions** on tasks and comments. Adjacent to Chat; a product call, not a UI one.

#### 9.4.4 Added to the refusal list (research §5), with reasons

Their **pervasive soft-delete with an async recursive cascade** — a background task walks
reverse relations and soft-deletes children, printing and skipping per-relation failures.
Three reasons beyond the ones already recorded: it is not atomic with the delete, so
children outlive their parent for an unbounded window; a partial failure leaves a
permanently inconsistent graph with no record; and — **the one that matters for us** — it
interacts badly with a change feed, because children get tombstoned at arbitrary later
times and a delta client observes a parent disappear before its children with no way to
order the two. Our archived-only posture plus the `AFTER DELETE` trigger is the better
answer. · **Their role model**: three ordered integer roles, and a **workspace admin
bypasses project role checks entirely** — a privilege-escalation shape, plus generic 403s
that collide with our 404-never-403 doctrine. Nothing to take; ours is strictly richer. ·
**`ProjectPublicMember`**, a shadow membership table created silently when a non-member
comments on a public board — a second membership vocabulary; for us a public participant
is a **grant**, not a table. · **Secrets decrypted into API responses** and a **Fernet key
derived with the literal salt `"salt"`** — return set/unset, never the value. ·
**`CORS_ALLOW_ALL_ORIGINS` failing open** when an env var is unset, with credentials
enabled and secure cookies disabled — fail closed; refuse to boot. · **`fields = "__all__"`
on public-facing serializers**, which auto-publishes every future column. · **Same-origin
path mounting** of a public surface (it already caused an XSS mitigation in their tree) —
if we ever expose one it goes on a **different origin**, decided before the first link
exists. · **`class-variance-authority`** — a `cva` recipe is exactly the "documented class
string" our `DESIGN_SYSTEM.md` §3 rejected, because a theme's control personality is not
expressible in a class string. · **UA-sniffing for touch** — use `(hover: hover)` and
`(pointer: fine)`. · **`Math.random()` in a skeleton render** — take the irregularity,
derive it from a hash of the row index. · **Unmount-on-scroll virtualization for any
subtree owning unsaved input** — browser find-in-page cannot see it and an in-progress edit
is lost.

---

### 9.5 The Paca queue (minted 2026-08-10 from a full read of the second reference)

Paca (**Apache-2.0**, pinned `09dab28e`) was our *first* reference and its research doc had
**no UI section at all** — the same blind spot Plane's first pass had. Four agents re-read it
in full: `apps/web`, `services/api`, the agent/MCP/realtime layer, and its e2e suite. That pass
found **28 defects in our own Paca record** (recorded at `paca_pm_research_2026-08.md` §10–§11)
and the queue below.

> ### The cross-reference — the one thing neither single-repo pass could produce
> **1. Paca ships Base UI too.** 17 of its 24 primitives. Plane's `propel` is also a Base UI
> wrapper. **Two independent products, independently, chose the same substrate for exactly the
> primitive set WS-27ak enumerates** — that is D-PM-15 answered with evidence instead of taste.
> **2. Paca is ahead on exactly one axis, and it is ours.** Its ~4,500-line agent surface has
> **no Plane counterpart at all** — Plane is not an AI product. Everything in §9.5.1 below is
> therefore single-sourced, and it is the closest external analogue to our own thesis.
> **3. On everything Plane's queue already covers, Paca is the WEAKER reference.** No
> multi-select, no bulk edit, no keyboard cursor anywhere in 61k lines; native HTML5 drag only,
> so its board cannot be reordered on a phone at all; a hand-rolled task modal with no focus
> trap; one theme axis; raw Tailwind palette classes for every categorical hue. **Importing
> from Paca on those axes would be a regression.** Where the two references disagree, we now
> know which to follow.

#### 9.5.1 The agent surface — where Paca is genuinely ahead of everything

**WS-27au — the agent-run transcript.** 🟢 AGENT-SAFE.
A run is not a log. Heterogeneous backend events (assistant message, tool call, observation,
error, rejection) fold into one assistant *turn* per burst, and within a turn group into a
collapsible **Reasoning** block, a collapsible **N tool calls** block, and the reply as prose.
The details that make it correct: a synthetic terminal `finish` call is unwrapped so its
message reads as the answer rather than an opaque card; a tool result arriving with no matching
open call (a history gap after resume) still renders as a standalone complete card instead of
vanishing; unknown event types fall through to plain text rather than disappearing; and a
streaming tool part is created once and **mutated in place**, so a diff captured early is not
cleared by a later update. This is the contract between an agent event bus (our AG-UI + Action
Broker) and any chat renderer, and nothing in Plane specifies it.
**REF:** [`apps/web/src/components/projects/agents/conversation-to-thread-messages.ts`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/agents/conversation-to-thread-messages.ts)
· their test file is the better spec: [`apps/web/src/components/projects/agents/conversation-to-thread-messages.test.ts`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/agents/conversation-to-thread-messages.test.ts)

**WS-27av — the inline tool-approval bar.** 🟢 AGENT-SAFE. **This is the Action Broker's
human-in-the-loop surface, specified.**
Allow/deny by default; a host-declared option list when present (allow-once / allow-always /
reject-once / reject-always) with **allow options ordered first and only the first styled
primary**; unknown custom kinds filtered out; and **a refusal path always preserved** — if the
declared list contains no reject option, a Deny button is synthesised. An option may demand a
second confirm step naming the **grants being conferred** as code chips. The card auto-expands
exactly once on `requires-action` and never re-opens after the user collapses it.
⚠️ **Read this together with the agent-layer finding that Paca's BACKEND has no approval
primitive at all** (`paca_pm_research` §10): the protocol here comes from `@assistant-ui/react`
(MIT), not from Paca. So the UI contract is adoptable and **the enforcement is ours to design**
— which is exactly the split D-PM-19 below records.
**REF:** [`apps/web/src/components/assistant-ui/tool-fallback.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/assistant-ui/tool-fallback.tsx) (approval bar, and the
`isError`-separate-from-`status` rule: a tool that *returned* an error reports `complete`, so
checking status alone renders a failure as a success)

**WS-27aw — the agent activity ledger.** 🟢 AGENT-SAFE, needs a migration (two partial indexes).
Per-agent, cross-entity: every task and doc the agent touched, typed, described in the **same
sentence vocabulary as the task timeline**, deep-linked, with the entity title shown greyed and
unlinked when the source was deleted — so the ledger survives its subjects. Filterable by
source type, date range and text; keyset-paginated.
**Not "here is a chat log" but "here is the ledger of changes this agent made to the
business."** Neither we nor Plane have it. For us it is *cheaper than for them*: they must
`UNION ALL` two activity tables, we have one `pm_activities` with the actor already recorded as
`agent:<name>` — the read model is a filtered query over a table that exists.
**REF:** [`services/api/internal/domain/agent/activity_feed.go`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/services/api/internal/domain/agent/activity_feed.go) · [`apps/web/src/components/projects/agents/agent-activity-tab.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/agents/agent-activity-tab.tsx)

**WS-27ax — an agent assignee should LOOK like one.** 🟢 AGENT-SAFE. **Paca's own biggest
miss, and the design space it leaves open for us.**
Measured: `member_type === "agent"` is read in exactly two files in 61k lines, neither a card,
a row, nor the properties panel. There is no bot glyph, no agent chip, no "an agent is working
on this right now" state — the only visible trace is a timeline line. We already have the
vocabulary (D-PM-4: agents and people are one assignee list, `agent:<name>`) and `TaskCardShell`
already draws an avatar stack.
Done when a card shows *an agent owns this*, *it is mid-run*, *here is how to watch it*, and
*here is how to stop it*. The last two matter most: a running agent the user cannot see or stop
is the failure mode this ticket exists to prevent.
**REF:** no upstream — this is the gap, not the pattern. Nearest shape:
[`apps/web/src/components/projects/agents/conversation-view.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/agents/conversation-view.tsx) (status badge, always-reachable Stop, ~30s heartbeat so the sandbox reaper does not kill a run the user is watching)

**WS-27ay — agent presets.** 🟢 AGENT-SAFE, trivial (data) + a slice (picker).
Creating an agent starts from role-shaped templates — Software Engineer, Code Reviewer, QA,
**Planner**, **Business Analyst**, Custom — each carrying provider, model and a system prompt
that names the *tools* it should use and the output convention it should follow. Every field
stays editable; the preset is a starting point, not a mould. For a Centers product this maps
onto department-shaped agents almost one-for-one, and it is the cheap answer to an empty Agent
Builder. ⚠️ Must live in our existing Agent Builder registry, never a second one.
**REF:** [`apps/web/src/lib/agent-api.ts`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/lib/agent-api.ts) (the preset table with full prompts)

#### 9.5.2 Tickets from the interaction surface

**WS-27az — per-activity Revert and View diff, from the timeline.** 🟢 AGENT-SAFE.
Hover a system entry → *View diff* (hunk-collapsed) and *Revert*, which reads the
`{field, old, new}` record, resolves names back to ids, and applies an ordinary update — so
**the revert is itself an auditable activity**. We adopted the schema from this reference and
never built the affordance; `pm_activities` already carries the change record.
⚠️ Two corrections to inherit deliberately rather than repeat: their `isRevertable` only checks
that *some* change has an `old` key, so a field it cannot restore still offers an enabled menu
item that silently does nothing — **ours computes revertability from the fields it can actually
restore**; and their custom-field diffs record no old/new at all, so ours must.
Disproportionately valuable in an agent product: undoing what an agent just did, one field at a
time, is a trust mechanism. **Plane has nothing comparable.**
**REF:** [`apps/web/src/components/projects/interactions/task-detail/activity-pane.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/interactions/task-detail/activity-pane.tsx) (the field-by-field revert map, and the weak predicate to improve on)

**WS-27ba — the saved-view filter that does not rot.** 🟢 AGENT-SAFE. **Cheap now, expensive
later.**
Their filter config is a **recursive, dimension-agnostic selector** — `all` plus per-item
exceptions, nesting, named virtual groups, and per-custom-field range/contains blocks — not an
ID array. "Every status except Archived" keeps working when someone adds a status; an ID
snapshot silently starts hiding new work. With Center slices this matters more for us than for
them: a Center's default view is created once and lives for years.
⚠️ **Take the shape and resolve it SERVER-side.** Theirs is stored, handed back, and never read
by the server — all filtering arrives as client-built query parameters, so their saved filters
are advisory. Our `146_projects.sql` explicitly claims the opposite property; **we hold it and
they do not, so Paca is not prior art for the split** — only for the shape.
Composes with WS-27ap (the boolean filter tree from Plane): same JSONB config, one resolver.
**REF:** [`services/api/internal/domain/sprint/entity.go`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/services/api/internal/domain/sprint/entity.go) (the recursive `FilterConfig`)

**WS-27bb — per-column board pagination.** 🟢 AGENT-SAFE. The largest scale gap between their
board and ours: each column is its own paginated query with a **server-side total** in the
header (or a summed numeric field — story points — instead of a count), so "Load more" never
lies. The subtle part worth copying: when a realtime event forces a refetch, the column's
**expanded depth is remembered and re-requested**, so a column the user expanded to 200 does not
silently snap back to 20. Ours fetches one flat list.
**REF:** [`apps/web/src/components/projects/interactions/interaction-layout.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/interactions/interaction-layout.tsx)

**WS-27bc — the long-list picker.** 🟢 AGENT-SAFE. **The behavioural half of WS-27ak(4), and it
can be written before D-PM-15 resolves** — Base UI has no Combobox, so this is a build whichever
substrate wins. Scroll-pagination at a 48px threshold; server-side search debounced at 300ms
with a **minimum query length of 2**, below which it falls back to the unfiltered first page
rather than firing a leading-wildcard scan with no index behind it. That minimum is a
performance fence, not a nicety.
**REF:** [`apps/web/src/lib/scroll-pagination.ts`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/lib/scroll-pagination.ts) · [`apps/web/src/components/projects/interactions/use-epic-search.ts`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/interactions/use-epic-search.ts)

> ### 🔴 Audit outcome 2026-08-11 — **NO-GO. The blocker is documentation, so the doc fix IS the ticket.**
> Contract point 3 fails outright: **there is no "Done when".** Three constants are not
> acceptance. Everything below is verified against the code, not against the ticket.
>
> 🟢 **Amended 2026-08-11 — the one dispatchable slice below is now BUILT (§11.34), on branch
> `ws-27bc-paged-picker`, NOT merged and NOT deployed.** `app/projects/lib/pagedPicker.ts` +
> its test: the threshold predicate, page accumulation with dedupe by id, a terminal state
> derived from a short page, and a min-length gate that **imports** `MIN_QUERY` and `isCurrent`
> from `./search` rather than re-deriving either — held there by a source scan, not only by
> behaviour. 9/9 mutants red. Point 2's false justification is struck **in the module's own
> docstring**, so the correction travels with the code.
> **The ticket as a whole stays NO-GO, and nothing else below moved:** point 3 (the debounce
> number, and the seven ad-hoc copies with no shared helper) is untouched — a shared debounce is
> its own ticket and this slice deliberately minted neither an eighth copy nor a half seam;
> point 4 (two endpoints, incompatible contracts) is untouched and is why `isSearchable` reports
> the minimum and stops instead of choosing a fallback; point 6 (the surface half, behind
> WS-27ak) is untouched — there is no component, popover or listbox in this slice, and it is
> wired to no call site. What is left of WS-27bc after §11.34 is exactly the two decisions and
> the surface.
>
> **1. A third of it is already shipped — the confident third.** "Server-side search debounced
> with a minimum query length of 2" exists in `gateway/routes/projects/search.py:72`
> (`MIN_QUERY = 2`, enforced at `:228`, answering empty rather than 422) and
> `app/projects/lib/search.ts:27` (*"Mirrors the gateway's `MIN_QUERY`"*), consumed by
> `TriageRail.tsx:85`. `email/components/RecipientInput.tsx` is a **working hand-rolled
> long-list picker** with `role="combobox"/"listbox"/"option"` already wired. A fourth
> implementation is the CLAUDE.md §5 defect authored by the ticket meant to prevent it.
>
> 🔴 **2. Its central justification is FALSE and must be struck.** The ticket says the minimum
> stops *"a leading-wildcard scan with no index behind it"*. The query is
> `t.title ILIKE :term OR t.description ILIKE :term` with `term = '%…%'` — **`'%ab%'` is
> exactly as unindexable as `'%a%'`.** `pg_trgm` appears **zero** times in `infra/`. The
> minimum bounds the **result set**, not the scan, which is what the gateway's own docstring
> (`search.py:68-71`) actually says: *"returning half the workspace."* Replace the wording
> with the true claim.
>
> **3. The 300ms contradicts the tree.** `projects/lib/search.ts:30` is `DEBOUNCE_MS = 180`,
> `FilterBar.tsx:162` is an inline `300`, `RecipientInput` is `200` — and there is **no shared
> debounce helper**, just seven ad-hoc copies. Either reconcile to one number, or say
> explicitly that this ticket mints `src/lib/`'s debounce and retires all seven. Minting an
> eighth is the defect; minting a shared one and leaving seven is half a seam.
>
> 🔴 **4. A contradiction that blocks the build outright, and it is a decision not an edit.**
> The ticket wants scroll-pagination **and** server search **and** a fallback to "the
> unfiltered first page" in one surface. But `/projects/search` is **capped, not paged**, by a
> recorded decision in its own module docstring (*"Nobody pages through search results; they
> retype. A `LIMIT` with no `OFFSET` is the honest shape"*), and has **no unfiltered mode** —
> `q=""` returns `{"rows": []}`. `/projects/tasks` **is** paged but its `q` has no minimum and
> no ranking. Two endpoints, incompatible contracts, spec silent on which. An implementer must
> either straddle both and let the list visibly reorder at the 2-character boundary, or reopen
> `search.py`'s paging decision. **Neither is an agent's call.**
>
> **5. Only scroll-pagination is genuinely unbuilt.** Zero `IntersectionObserver`, `onScroll`,
> `scrollHeight`, `loadMore` or `hasMore` anywhere under `app/projects/`.
>
> **6. Re-sequenced: the surface half now depends on WS-27ak, it does not race it.**
> §9.7.2's *"runs in parallel and before D-PM-15 resolves"* was written while that decision was
> open. It is answered, and **its "Base UI has no Combobox" rider was itself false** (D-PM-15,
> corrected: `@base-ui/react@1.7.0` ships `combobox`). A picker owes a popover, `aria-expanded`
> /`aria-controls`/`aria-activedescendant`, listbox roles and focus return — all of which
> D-PM-15 condition 1 says arrive as a wrapper in `src/components/ui/`. Hand-rolling a popover
> shell here is the second-substrate failure condition 2 exists to prevent, arriving through a
> ticket instead of a vendored registry.
>
> ➡️ **The one slice dispatchable today — 🟢 BUILT 2026-08-11, §11.34** — is
> substrate-independent and has no component in it:
> a pure `app/projects/lib/pagedPicker.ts` + test — threshold predicate, page accumulation and
> dedupe, min-length gate — reusing `search.ts:80`'s existing `isCurrent()` stale-response
> guard rather than re-deriving it. ⚠️ And its real target is
> `RelationsBlock.tsx`'s `<Input placeholder="task id">`, which is the only true long-list
> surface in `/projects` — note `search.py`'s `exclude_relatives_of` was built for exactly
> that and has **zero client consumers** today.

**WS-27bd — the small rules, each removing a class of defect.** 🟢 AGENT-SAFE, all trivial.
(1) **Shortcuts release unclaimed keys** — `Mod+F` opens page search only where a page
registered one and otherwise falls through to the browser's find-in-page; the fence is a test
asserting `preventDefault` is not called when no handler is registered. (2) **Per-row pending
and per-row error** in lists, so three concurrent installs show three spinners and one failure
is attributed to one row — against the usual single `isPending` that disables everything.
(3) **Clipboard failure never claims success** — a denied or insecure-context write must not
flip the button to "Copied", because the user may need to select the text by hand.
(4) **Signature-keyed dismissal** for banners — dismiss *this* announcement, not the banner
forever. (5) **Context menu on cards and rows**, reading the same action registry the palette
already uses — one registry, two surfaces; measured, `/projects` has zero `onContextMenu`.
**REF:** [`apps/web/src/lib/shortcuts/provider.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/lib/shortcuts/provider.tsx) · [`apps/web/src/components/plugins/PluginMarketplacePanel.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/plugins/PluginMarketplacePanel.tsx) · [`apps/web/src/components/home/UpdateBanner.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/home/UpdateBanner.tsx) · [`apps/web/src/components/projects/interactions/task-context-menu.tsx`](https://github.com/paca-ai/paca/blob/09dab28e3caee9e43891697998dcfa7fcf76991c/apps/web/src/components/projects/interactions/task-context-menu.tsx)

> ### ⚠️ Audit outcome 2026-08-11 — **GO-NARROWED to (5) cards-only and (2)**
> Three of five items describe work that is already done or has no target in this tree.
>
> **Done when:** (5) `src/components/ContextMenu.tsx` exists **as a promotion of
> `app/tasks/components/ContextMenu.tsx`**, both `/tasks` and `/projects` consume that one
> implementation, /projects cards (`TaskBoard.tsx`, `MyWork.tsx`) open it, its items are
> derived from `app/projects/lib/commands.ts`, and a structural fence asserts **exactly one
> shared ContextMenu** with the pre-existing `email/components/EmailList.tsx` copy recorded as
> a **named exemption** — a fence that is silently red on arrival, or silently passes over a
> known second copy, is worse than none. (2) `RelationsBlock.tsx` keeps `pending: Set<id>` and
> `errors: Map<id,string>` in a pure reducer, so three concurrent operations show three
> spinners and one failure is attributed to one row.
>
> 🔴 **(5) is a PROMOTION, and the ticket's own wording is the trap.** "Context menu on cards
> and rows" reads like a build. A working generic one already exists at
> `app/tasks/components/ContextMenu.tsx` — `CtxItem[]` union, viewport flip, Escape, click-away
> — wired at **five** call sites (`tasks/components/TaskCard.tsx:216,298`, `InboxCard.tsx:173`,
> `calendar/TimeGrid.tsx:521`, `calendar/UnscheduledRail.tsx:136`), and a **second** lives at
> `email/components/EmailList.tsx:429,697`. A third would be a CLAUDE.md §5 defect authored by
> the ticket that was meant to prevent it. ✅ `TaskCardShell.tsx` already **accepts and wires**
> `onContextMenu` (lines 41/63/82) — /projects simply never passes it, so this is a
> pass-through. ⚠️ The registry is `app/projects/lib/commands.ts`, **not** `src/lib/commands.ts`
> — §11.25's shorthand misleads on the path.
> ⚠️ **Cards only this wave.** The row half waits for WS-27al, which is making table rows
> link-navigable in the same click path.
>
> **~~(1) shortcuts release unclaimed keys~~ — NO-GO.** Its own stated fence ("`preventDefault`
> is not called when no handler is registered") is a good test **of a registry that does not
> exist**. Keyboard handling lives in three unrelated places (`projects/page.tsx:1034`,
> `projects/lib/search.ts:118-140`, `projects/lib/commands.ts:388-396`); consolidating them
> mints a **third** keyboard seam, which is a seam decision, not a papercut. Separately,
> **nothing binds `Mod+F` anywhere** — zero matches — so "falls through to find-in-page" is
> already true by absence.
>
> **~~(3) clipboard failure never claims success~~ — ALREADY TRUE at all eight sites. Struck.**
> Six of eight `clipboard.writeText` calls have an explicit `catch` that deliberately does not
> flip "Copied", including /projects' own at `TaskPanel.tsx:493-506`, which carries a comment
> explaining why. The two `.then()` sites (`MessageActionBar.tsx:33`, `MarkdownMessage.tsx:132`)
> never run their success branch on rejection either — they leak an unhandled rejection, which
> is a different and smaller defect. Re-scoping this as "one clipboard helper, eight call
> sites" would be a legitimate ticket, but it is **a different one** and not this wave's.
>
> **~~(4) signature-keyed banner dismissal~~ — STRUCK, no target.** No dismissible banner with a
> persist-forever key exists anywhere. The nearest seam, `src/lib/dismissedTools.ts`, is
> already id-keyed — i.e. already signature-keyed in spirit.

**WS-27be — the task search index nobody can use, and the missing minimum.**
✅ **BUILT 2026-08-11 — as-built in §11.33.** Branch `ws-27be-trgm-search-index`, migration
`170_projects_search_trgm.sql`. NOT merged, NOT deployed. **Landed on the `pg_trgm` route**
(the owner's directive; the plans support it — `Filter:` became `Index Cond:`, 652.9 ms →
0.71 ms at 60k rows), plus **a third index the ticket did not ask for and the fix does not work
without**: `task_number` needed its own btree or the numeric OR arm keeps the whole disjunction
un-servable (§11.33). `idx_pm_tasks_fts` is **left in place** per R6, with its drop and the
trigger for it recorded in §11.33. `MIN_QUERY` moved to `filters.py` and `search.py` re-exports
it. **Two things are owed, not done:** the `idx_pm_tasks_fts` drop, and the product decision on
raising `MIN_QUERY` to 3 — a 2-character query is one character below what a trigram index can
serve and still costs 127 ms. *Original ticket, verbatim, below.*

🟢 AGENT-SAFE,
needs a migration. **Found 2026-08-11 while auditing WS-27bc; it is bigger than that ticket
and unrelated to its scope, so it is minted here rather than smuggled in.**

Two facts, both verified against the tree:
1. **`idx_pm_tasks_fts` has been dead weight since migration 146.** `146_projects.sql:248`
   creates `GIN (to_tsvector('english', coalesce(title,'') || ' ' || coalesce(description,'')))`
   — a full-text index. The only query that searches those columns is
   `search.py`'s `t.title ILIKE '%…%' OR t.description ILIKE '%…%'`, and **`ILIKE` cannot use a
   `to_tsvector` GIN index.** So every `/projects/search` call is a sequential scan of
   `pm_tasks` plus two joins plus a full sort before `LIMIT 51`, while an index that looks like
   it covers the case sits unused. Nobody has noticed because the table is small — which is
   exactly the condition under which this stays invisible until it is expensive.
2. **The list endpoint has no minimum query length.** `filters.py:202` accepts any non-empty
   `q`, and `FilterBar.tsx:162` sends it after 300ms with no length check, so
   `GET /projects/tasks?q=a` fires today with no cap — the very query WS-27bc claims to be
   preventing, at the one endpoint where nothing prevents it.

Done when: the search path and the index agree — **either** `pg_trgm` + a `gin_trgm_ops` index
so `ILIKE` is servable (zero `pg_trgm` in `infra/` today, so this is a new extension and an
owner-visible choice), **or** the query moves to `to_tsvector`/`websearch_to_tsquery` and uses
the index that already exists, **or** `idx_pm_tasks_fts` is dropped as honest dead weight.
Whichever way it lands, the decision is recorded and the leftover is not left looking useful.
Plus: `filters.py:202` gets the same minimum `search.py` already enforces, or a written reason
why the list endpoint does not need one.
⚠️ **R8** — this is a SQL/plan question and hermetic fakes agree with whatever SQL they are
handed. It must be verified against a real Postgres, with `EXPLAIN` before and after; a green
unit test proves nothing here.
⚠️ **R6** — expand/contract. A new index is additive; dropping the old one is a later release.

#### 9.5.3 Decisions owed

**D-PM-19 (owed) — the agent autonomy gate.** **The single most important gap in either
reference.** Paca has **no approval or human-in-the-loop primitive anywhere in its agent
layer** — a grep of the whole territory returns prose only. An agent's autonomy is exactly its
project-role permission set, exercised unilaterally; the only human levers are pause and stop,
after the fact. Its "you MUST invoke a skill before acting" rule is a paragraph in a prompt with
nothing enforcing it. Plane has no agent surface at all.
So: **neither reference is prior art, and we design it.** The natural seam is a **per-tool gate
at the tool layer**, not a sentence in a system prompt — and the UI contract already exists as
a library (WS-27av). Shapes the Action Broker and agent dispatch together, which is why it is a
decision and not a ticket.

~~**D-PM-20 (owed)**~~ ✅ **D-PM-20 — ANSWERED 2026-08-13: an `updated_at` precondition on
PATCH, and NO version column.** Neither reference has any concurrency control: no version
column, no etag, read-modify-write throughout. **With agents writing concurrently with humans —
which is the entire point of our product — last-write-wins is a data-loss design**, and a
revert affordance (WS-27az) makes it worse by replaying stale values. The precondition is
nearly free *now* and breaks every client at once if added later.

`DECISION (2026-08-13, owner-selected as the next item; the shape below is the agent's, taken
after the audit that follows.)`

**The audit that made this decidable** (measured against `e294ce7`):

| Question | Answer |
|---|---|
| Any concurrency control today? | **None.** The eight 409s in the package are constraint conflicts (a status in use, a duplicate field key), not preconditions. |
| Does `updated_at` move on every write? | **Yes by default** — `core.update_row` appends `updated_at = now()` unless `touch=False`. |
| How many opt out? | **Exactly two**, both stamping `recurrence_spawned_at`. |
| Task write endpoints needing it | **8** across `tasks.py`, `bulk.py`, `relations.py`. |

🔴 **The "one semantic must cover both" worry resolves cleanly, and that is the finding.** The
two `touch=False` sites are correct for **both** consumers at once: a recurrence bookkeeping
stamp should not make a delta client re-pull, *and* it should not invalidate a human's pending
edit either. So one `updated_at` genuinely serves the feed's keyset cursor and the write
precondition — there is no conflict to arbitrate, which is what makes this buildable rather
than a redesign.

**The shape:**

* **`If-Match: <updated_at>`** on the task PATCH — the value the client last read, echoed back.
  A mismatch is **412 Precondition Failed** carrying the current row, so the client can show
  *"someone changed this while you were editing"* with the actual values rather than a bare
  refusal.
* **No new column.** `updated_at` already exists, already moves on every write that matters, and
  already serves the delta cursor. A `version INT` would be a second monotonic fact about one
  row — the CLAUDE.md §5 defect, and one that would then need its own migration and its own
  backfill.
* **Absent header = no precondition**, deliberately. Making it mandatory on day one breaks every
  existing caller at once, which is the exact failure this decision exists to avoid. It is
  advisory first and tightened in a later release (R6's discipline applied to an API rather than
  a schema).
* ⚠️ **Timestamp granularity is the trap to measure, not assume.** `updated_at` is
  `timestamptz`; two writes inside the same microsecond would be indistinguishable. R8: prove
  the round-trip preserves enough precision through asyncpg **and** through the JSON encoder
  before claiming the precondition is exact.

**Not in scope:** bulk edit's semantics (what a partial precondition failure means across
thirty tasks is its own question), and WS-27az's revert.

#### 9.5.4 Added to the refusal list, with reasons

**`is_public` as a boolean on the container.** One flag opens **26 anonymous read routes** —
including the member list, comments, and presigned attachment download URLs. A visibility axis
that is a column on the container has no granularity and no audit: you cannot make a board
public without making its files public. Confirms **D-PM-14**, and is the second sighting of the
same shape (Plane's anchor model was the first). · **`X-Agent-ID` as an identity over a shared
install-wide key whose fallback principal is SUPER_ADMIN** — violates **R11** three ways, and
its own narrowing step is skipped on any global-scope route. · **A migration runner with no
ledger that re-executes every file on every boot**, plus an in-place `DROP COLUMN` in the same
file that backfills — the direct negation of R1/R6 and of "verify delivery by evidence". ·
**Producer-minted primary keys inserted without `ON CONFLICT` off an at-least-once stream** —
one redelivery poisons the pending list permanently. · **Permission reads that ignore
soft-delete**: their human path omits the predicate their agent path includes, so a removed
member keeps every permission indefinitely. The fence for us is a test that revokes a grant and
asserts 403 on the next read. · **A second activity spine per entity type**, and **a second
project-role vocabulary** — both are our own CLAUDE.md §5 rule demonstrated in someone else's
tree. · **Client-supplied fractional positions with no check that the task belongs to the
view** — the third sighting of the join-table authorisation class we fixed in
`views.set_positions`; it is a category, not an incident. · **Per-project agent rows**: the same
assistant in ten projects is ten rows and ten secrets to rotate. · **`proOptions:
hideAttribution`** on React Flow — MIT library, but removing the attribution mark requires a
paid subscription; do not copy the flag. · **`class-variance-authority`**, again — it arrives
*with* vendored component registries, which is exactly how the second substrate walks in.

---

### 9.6 Upstream reference index — Plane

*Every link pinned to `31853ab2` per §9.0. All **128** references in the source report were
mechanically checked: the file exists at that path and the cited end line is within the file.
Two candidates failed that check and were corrected before inclusion — which is the argument
for `tests/unit/test_reference_links.py` rather than trust.*

**A REF is a reading list, not a port.** Plane is AGPL-3.0: read it, then write ours.

#### P-1 … P-31 (the original research queue)

| Item | Upstream reference | The part worth reading |
|---|---|---|
| P-1 intake/triage | [`issue.py#L92-L100`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/models/issue.py) | ⭐ the load-bearing trick: the **default manager excludes `state__group=triage`**, which is the whole "capture does not pollute a board" mechanism |
| P-2 watchers + mention diffing | [`notification_task.py#L53-L111`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/notification_task.py) | set-difference of old vs new mentions; the fan-out excludes new mentions *and* the actor |
| P-3 archive guard — 🔴 **RETIRED 2026-09-21, D-PM-34** | [`archive.py#L255-L278`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/app/views/issue/archive.py) | one `state.group not in (completed, cancelled)` check. We shipped it, used it, and removed it: archive is a shelf here, not an outcome. Their bulk sibling is still the counterexample worth reading (aborts mid-loop) |
| P-4 lifecycle sweeper | [`issue_automation_task.py#L28-L149`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/issue_automation_task.py) | exempts issues in an unfinished cycle; stamps `automation: True` into the activity |
| P-5 activity id+label | [`issue.py#L414-L437`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/models/issue.py) | `old_value`/`new_value` beside `old_identifier`/`new_identifier` |
| P-6 category-ranked sort | [`order_queryset.py#L145-L193`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/utils/order_queryset.py) | ⚠️ their tiebreaker is only `-created_at`; **ours is `(created_at, id)` — we are a step ahead of the source we cited** |
| P-7 picker exclusions | [`search/issue.py#L37-L83`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/app/views/search/issue.py) | four separate methods, not one param — ours is a consolidation, not a port |
| P-8 child distribution | [`sub_issue.py#L165-L201`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/app/views/issue/sub_issue.py) | one `defaultdict(list)` keyed by state group, no denormalisation |
| P-9 import provenance | [`api/views/issue.py#L616-L646`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/api/views/issue.py) | idempotent PUT-upsert keyed on the pair. ⚠️ uniqueness is enforced **at the query, not by a constraint** — we should add the constraint they lack |
| P-10 spreadsheet | [`use-table-keyboard-navigation.tsx#L7-L62`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/hooks/use-table-keyboard-navigation.tsx) | the arrow-cursor logic; row nesting caps at depth 3 |
| P-11 swimlanes | [`swimlanes.tsx#L50-L59`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/kanban/swimlanes.tsx) | the empty-lane visibility predicate |
| P-12 shown-fields contract | [`with-display-properties-HOC.tsx#L18-L35`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/properties/with-display-properties-HOC.tsx) | ⭐ **35 lines is the entire contract** |
| P-13 group-context quick-add | [`quick-add/root.tsx#L100-L136`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/quick-add/root.tsx) | `reset()` fires *before* the request, so typing continues immediately |
| P-14 peek escalation | [`peek-overview/view.tsx#L102-L113`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/peek-overview/view.tsx) | focus return gated on "no modal / not in an input / no editor bar open" |
| P-15 dirty-view affordances | [`rich-filters/filter.ts#L294-L312`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/shared-state/src/store/rich-filters/filter.ts) | the store half is the instructive one |
| P-16 palette registry | [`shortcut-handler.ts#L30-L140`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/power-k/core/shortcut-handler.ts) | **library: `cmdk` (MIT)** for the list; this file is the registry + key-sequence machine |
| P-17 keyboard cursor | [`use-multiple-select.ts#L290-L360`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/hooks/use-multiple-select.ts) | Shift+Arrow extends from the cursor; both share one neighbour helper |
| P-18 drop refusal + flash | [`group-drag-overlay.tsx#L27-L86`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/group-drag-overlay.tsx) | **library: `pragmatic-drag-and-drop` (Apache-2.0)** owns the drag; only the reason overlay is theirs |
| P-19 calendar | [`calendar/issue-blocks.tsx#L60-L113`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/calendar/issue-blocks.tsx) | ⚠️ **correction: their per-day overflow is a paginated "Load more", not "+N more"** — WS-27ac shipped the better one |
| P-20 notifications inbox | [`workspace-notifications/root.tsx#L85-L118`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/workspace-notifications/root.tsx) | ⚠️ their split count is a `sender__icontains="mentioned"` **string match** — use a real column |
| P-21 human task IDs | [`work-item/base.ts#L315-L340`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/utils/src/work-item/base.ts) | `/browse/KEY-42/` is a real resolvable route, not a display string |
| P-22 timeline polish | [`gantt-chart/add-block.tsx#L26-L80`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/gantt-chart/helpers/add-block.tsx) | ⭐ the direct answer to our `TimelineView`'s "there is nothing to place" comment |
| P-23 sprints | [`cycle_transfer_issues.py#L400-L470`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/utils/cycle_transfer_issues.py) | carry-forward as an explicit logged transfer |
| P-24 webhooks | [`url_security.py#L160-L230`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/utils/url_security.py) | ⭐ resolve→validate→pin, closing the DNS-rebinding TOCTOU; its docstring explains why `requests` alone is unsafe |
| P-25 email digest | [`email_notification_task.py#L46-L84`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/email_notification_task.py) | group per receiver → entity → actor, then one bulk `processed_at` |
| P-26 export job | [`exporter_expired_task.py#L22-L53`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/exporter_expired_task.py) | the 8-day sweep deletes the object and nulls the URL, keeping the history row |
| P-27 delta feed | [`issue_activities_task.py#L1526-L1538`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/issue_activities_task.py) | the unconditional satellite bump is the prerequisite. ⚠️ **their `cursor` is offset in costume — do not copy as keyset** (ours is a real keyset) |
| P-28 small columns | [`session.py#L44-L56`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/models/session.py) | the `create_model_instance` override that denormalises the user id *is* the feature |
| P-29 public boards | [`space/views/project.py#L54-L63`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/space/views/project.py) | ⚠️ the `AllowAny` **anchor-recovery** endpoint that defeats unpublish-as-rotation. `is_disabled`: **NO UPSTREAM — read by zero views and zero components** |
| P-30 pages/wiki | [`page.py#L23-L175`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/models/page.py) | refused as PM; useful as the KB's eventual checklist (hierarchy, versions, backlinks) |
| P-31 refusals | [`db/mixins.py#L48-L84`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/mixins.py) | the soft-delete tax every query then re-asserts |

#### The active queue (§9.3 / §9.4)

| Ticket | Upstream reference | Note |
|---|---|---|
| WS-27ah(1) segments | [`linear-progress-indicator.tsx#L21-L55`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/ui/src/progress/linear-progress-indicator.tsx) | the renderer that consumes P-8's datum |
| WS-27ah(2) click-to-filter | [`active-cycle/progress.tsx#L60-L90`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/cycles/active-cycle/progress.tsx) | the click emits a `state_group in [...]` filter — exactly the behaviour |
| WS-27ah(4a) draft restore | [`quick-actions.tsx#L40-L67`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/workspace/sidebar/quick-actions.tsx) | one slot **per workspace**, cleared on submit |
| WS-27ah(4b) pins | [`favorite.py#L14-L50`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/models/favorite.py) | ⚠️ theirs has **folders** via a `parent` self-FK; our ticket says flat — take the generic table + `sequence`, leave `parent` |
| WS-27ah(4c) recently-viewed | [`recent_visited_task.py#L17-L52`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/recent_visited_task.py) | ⚠️ **correction to §9.4**: a cap *does* exist, but it is written `if count == 20` — an equality, so once the count ever exceeds 20 it never trims again. Copy the intent, not the comparison |
| WS-27ai inbox | [`notification-card/item.tsx#L46-L67`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/workspace-notifications/sidebar/notification-card/item.tsx) | mark-read-on-open; the right pane embeds peek with `embedIssue` (no portal) — that flag is the two-pane trick |
| WS-27ak(1) Modal | [`propel/dialog/root.tsx#L1-L141`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/propel/src/dialog/root.tsx) | **library: Base UI (MIT)** owns focus trap/inert/scroll-lock. Plane adds only sizing — go to the library |
| WS-27ak(3) Toast | [`propel/toast/toast.tsx#L290-L324`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/propel/src/toast/toast.tsx) | the promise-bound `loading → success \| error` one-toast mutation |
| WS-27al(1) ControlLink | [`control-link.tsx#L19-L58`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/ui/src/control-link/control-link.tsx) | ⚠️ theirs exempts meta/ctrl only — **middle-click is not exempted**; ours must be |
| WS-27al(2) prevent-outside-click | [`use-peek-overview-outside-click.tsx#L16-L45`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/hooks/use-peek-overview-outside-click.tsx) | `closest("[data-prevent-outside-click]")` plus a containment check |
| WS-27al(3) lazy tooltip | [`ui/tooltip.tsx#L56-L82`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/ui/src/tooltip/tooltip.tsx) | ⚠️ read the in-file FIXME: `renderByDefault` **defaults true**, so the optimisation is opt-in and mostly unused. Invert the default |
| WS-27al(5) overdue predicate | [`work-item/base.ts#L171-L187`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/utils/src/work-item/base.ts) | false for completed/cancelled; `<= 0` days makes **today count as due** |
| WS-27al(6) selection self-heal | [`use-multiple-select.ts#L372-L384`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/hooks/use-multiple-select.ts) | ten lines |
| WS-27am(1) empty triad | [`empty-states/project-issues.tsx#L30-L71`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/empty-states/project-issues.tsx) | the no-permission branch renders the CTA **disabled, not hidden** |
| WS-27am(2) layout HOC | [`issue-layout-HOC.tsx#L45-L63`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/issue-layouts/issue-layout-HOC.tsx) | 19 lines, including the `layout !== CALENDAR` judgement call |
| WS-27am(3) error boundary | [`layout-error-boundary.tsx#L36-L59`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/common/layout-error-boundary.tsx) | Retry bumps a key so children genuinely remount |
| WS-27an autosave | [`title-input.tsx#L46-L140`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/web/core/components/issues/title-input.tsx) | ⭐ **best single-file reference in the queue** — all six behaviours, including save-on-unmount |
| WS-27ao editor | [`editor/extensions.ts#L100-L120`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/editor/src/core/extensions/extensions.ts) | **libraries: TipTap v3 + ProseMirror + tiptap-markdown (MIT)** — we already ship TipTap. Asset-GC sweeper: [`file_asset_task.py#L20-L26`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/bgtasks/file_asset_task.py) |
| WS-27ap filter tree | [`filter_backend.py#L164-L217`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/utils/filters/filter_backend.py) | the `and`/`or`/`not` walker + allowlist + depth cap. ⚠️ the **lossy converter to avoid** is [`filter_migrations.py#L47-L57`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/utils/filters/filter_migrations.py) — per-record `except: log; continue` silently drops a view's filters |
| WS-27aq notif prefs | [`notification.py#L81-L110`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/db/models/notification.py) | one row, nullable workspace **and** project. ⚠️ their flags only ever set `send_email` — **the in-app bell is unmutable**, verified |
| WS-27as join-table audit | [`cycle/issue.py#L238-L262`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/apps/api/plane/app/views/cycle/issue.py) | ⭐ the **post-fix** code with GHSA-4w5x-wc9w-f47x named in-file — the pattern our remaining audit checks for |
| WS-27at gallery | [`design-system-philosophy.stories.tsx#L70-L230`](https://github.com/makeplane/plane/blob/31853ab2b8b7810c59dc30d22e52c8f4b5a71a47/packages/propel/src/design-system/design-system-philosophy.stories.tsx) | ✅/❌ nesting pairs rendered live — read for *content*, not tooling |

#### Where there is nothing to link — and that is the answer

`is_disabled` per-board kill switch · `collaboration-cursor` (a string in a type union, no
implementation) · **RTL** (zero occurrences repo-wide, so D-PM-18 gains nothing from Plane) ·
**timeline dependency arrows** (not rendered in their OSS core, so **D-PM-12 stands
unchallenged**) · **page-batched list badges** (their implementation is the anti-pattern; the
rule is ours and their file is only the evidence for it) · **per-tenant OAuth callback routing**
(instance-global upstream — the hard part is unsolved there).

---

### 9.7 The usability sequencing (owner directive 2026-08-11)

§9.3–§9.5 minted 21 tickets ranked by *finding*, not by *impact*. The owner's instruction
on 2026-08-11 re-ranks them by one question:

> *"the features … which will make the most impact in the UI/UX and feature set to ensure
> that the UI/UX is as clean, neat, and organized as possible and can bring us to a state
> of usability as soon as possible."*

This section records the resulting order. It changes **no ticket's scope** — every
done-when above stands unedited. It owns sequencing only, and where it disagrees with a
ticket's own ranking prose, `work_plan.md` §2's board row wins over both.

#### 9.7.1 The measurement that set the order

Re-measured against the tree at `ebf68f4e`, 2026-08-11 — not quoted from §9.4, which was
written a day earlier against a description of the tree rather than a count of it.

| Anchor | Count | Why it ranks where it does |
|---|---|---|
| Focus traps, whole tree | **0** | All 7 grep hits for `focus-trap\|FocusTrap\|inert` are the *word* "inert" in prose comments. Not one real trap, not one `inert` attribute. |
| Files with a hand-rolled `fixed inset-0` overlay | **69** | The population the missing trap applies to. |
| Toast system (`useToast` / `<Toaster>` / `ToastProvider`) | **0** | ⚠️ **Worse than §9.4 stated.** There is no confirmation channel at all — a mutation either reports inline or reports nothing. This moved Toast up WS-27ak's order. |
| Files using the native `title=` tooltip | **157** | ⚠️ **Corrected 2026-08-11.** This row first read "**125**, §9.4 said ~157; the real figure is 125" — that was my error, not §9.4's. `title="` matches 125 files, `title={` matches 108, and `title=` matches **157**. §9.4's figure was right; my narrower grep was not, and a count quoted without its method is not a measurement. Unstyled, ~500ms delayed, invisible on touch. |
| Files improvising `animate-pulse` | **26** | §9.4 said ~20. |
| Headless-primitive library in `package.json` | **none** | No Radix, no Base UI, no Headless UI, no cmdk, no sonner, no floating-ui. Confirms §9.4's framing: WS-27ab's palette is hand-rolled too. |
| `<Link>` / `<a href>` anywhere under `src/app/projects` | **0** | ⚠️ **Corrected 2026-08-11.** First written as "124 `onClick`, 0 `role=\"button\"`"; both halves were wrong. The real count is **122** `onClick` lines across 23 files, and `role="button"` is **not** absent — `TaskCardShell.tsx:74` emits it for every /projects card. **The gap is the missing `<a href>`, not the missing button role**: cmd/ctrl/shift/middle-click cannot open a task in a new tab anywhere in `/projects`. ⚠️ The list rows are `<tr>` (`TaskList.tsx:318`, `TableView.tsx:533`), so a link lands in the **title cell** — an `<a>` cannot wrap a `<tr>`. |
| `onContextMenu` in `/projects` | **0** | ✅ **Cheaper than §9.5 implied**: `src/components/TaskCardShell.tsx` already *accepts* the prop and `/tasks` already ships `app/tasks/components/ContextMenu.tsx`. WS-27bd(5) is wiring, not building. |
| `EmptyState` implementations | **2** | `src/components/EmptyState.tsx` + a local one at `app/tasks/components/ItemList.tsx:490`. |

#### 9.7.2 The four waves

**Wave 1 — the papercut wave. DISPATCHED 2026-08-11.** 🟢 all AGENT-SAFE, no migration, no
library, no owner decision, nothing blocking. **WS-27al** (logic-only wins) · **WS-27am**
(three-state list surface) · **WS-27bd** (the small rules). Highest usability-per-hour in
the queue: it is the wave that makes the app stop feeling improvised.

**Wave 2 — the primitive wave.** 🟡 **D-PM-15 is the only gate in the entire sequence.**
**WS-27ak** in debt order — **Modal → Tooltip → Toast → Skeleton** (Toast promoted above
Skeleton by the measurement above; §9.4.2's original order had it third by count, and count
was the wrong axis). ~~**WS-27bc** (long-list picker) runs *in parallel and before the decision resolves*, because
Base UI has no Combobox and it is a build whichever substrate wins.~~
🔴 **Struck 2026-08-11 — both halves of that rationale were wrong.** D-PM-15 is answered, so
there is no race to run ahead of; and **`@base-ui/react@1.7.0` does ship `combobox`** (the
"no Combobox" claim was read off a renamed, deprecated package inside the pinned clones).
WS-27bc is separately **NO-GO** on its own contract (§9.5.2) and its surface half is
re-sequenced **behind** WS-27ak's wrapper layer. Its one dispatchable piece today is a pure
`pagedPicker.ts` with no component in it.

**Wave 3 — the "does it lose my work" wave.** 🟢 no decision needed. **WS-27an** (inline
autosave — save-on-unmount-if-dirty is the behaviour that currently loses an edit when the
panel closes mid-keystroke) · **WS-27at** (the living gallery, which is what stops waves 1–2
drifting apart and converts the manual theme-switch sweep into one page).

**Wave 4 — the modern-feel wave.** **WS-27ao** (rich comment editor, Lite — extensions on
the TipTap v3 we already ship, not an engine) · **WS-27ah** (segmented clickable progress,
timeline zoom/edge-drag, pins, recently-viewed, draft restore).

#### 9.7.3 Deliberately not on this path

Recorded so they do not read as forgotten: **WS-27ap** (boolean filter tree) ·
**WS-27aq** (notification preferences) · **WS-27ai** (notifications inbox) · **WS-27az**
(revert from timeline) · **WS-27ba** (non-rotting saved view) · **WS-27bb** (per-column
board pagination) · the whole agent queue **WS-27au–ay**. All real; none on the shortest
line to a clean, usable Projects app.

⚠️ **The one tension worth stating rather than burying.** Four deferred items are *cheap
now and expensive later*, and deferring them is a real cost, not a free one:
**D-PM-20**'s `updated_at` precondition on PATCH (adding it later breaks every client at
once, and migration 168's `updated_at` already serves the delta feed, so one semantic must
cover both) · **WS-27ar**'s single generic `(user, entity_type, entity_id)` pins table
(otherwise four `is_pinned` columns across four tables and a unifying migration) ·
**WS-27ap**/**WS-27ba**'s stored filter grammar (the saved-view corpus only grows). The
recommendation carried to the owner was to take D-PM-20 and WS-27ar's table shape alongside
Wave 1; ap/ba wait until after Wave 3.

---

### 9.8 WS-27bg — project run state, the indicator, and archive (minted 2026-08-13)

**WS-27bg — the project lifecycle axis made real.** 🟢 AGENT-SAFE. Owner-directed
2026-08-13: *"each project should show one colored indicator in front of it — green for
ongoing, red for stopped, orange for paused"*, plus **queued**, plus *"the ability to archive
an entire project and its tasks."* Decisions **D-PM-25** (two axes), **D-PM-26** (derive, never
cascade) and **D-PM-27** (the hue map) were taken before minting and are not re-opened here.

#### 9.8.1 The measurement — this feature is half-built and entirely invisible

Measured against `efd843a`, 2026-08-13:

| Anchor | Finding |
|---|---|
| `pm_projects.status` | Shipped **since migration 146** — `CHECK (status IN ('active','on_hold','done','archived'))`, `DEFAULT 'active'`, indexed (`146_projects.sql:60-61`). |
| API write path | **Already validated** on create (`tree.py:246`) and PATCH (`tree.py:304`) against `core.py:68`'s `PROJECT_STATUSES`. |
| API read path | **Already returned** — `status` is in `tree.py:64`'s column list. |
| Frontend type | **Already declared** — `app/projects/lib/tree.ts:15`, `status?: string \| null`. |
| `ProjectTree.tsx` | Contains the string `status` **zero times**. Nothing renders it, nothing filters on it, no control writes it. |
| `pm_projects.archived_at` | Exists since 146. **Never written by anything.** |
| Project archive endpoint | **Does not exist.** The only removal path is `DELETE /nodes/{project_id}` (`tree.py:389`) — an unrecoverable cascade over subtree + tasks + grants. |
| Project-editing UI | **Does not exist.** `patchProject` has one call site (`LifecyclePolicy.tsx:47`), `createProject` one (`page.tsx:1052`). A project cannot be renamed in this app. **✅ CLOSED 2026-08-25** — the measurement stands as taken against `efd843a`; slice 2 added the menu and the slice-2 remainder (`ws-27bg-project-rename`, PR #47) added rename. |

⚠️ **This is the second instance of a failure this repo has already recorded once.**
`src/lib/statusAccent.ts`'s own header documents `pm_task_statuses.color` as *"stored since
migration 146, exposed on the API as `StatusRow.color`, and rendered nowhere"* — so every
Projects board column drew the same grey for months. Same table, sibling column, same shape.
The lesson worth carrying: **a validated column with no consumer is not "partly done", it is a
claim the API makes and the product does not honour.**

#### 9.8.2 🔴 Three automation paths corrupt data the day `on_hold` starts meaning something

None of these is visible from a UI mock. Each writes real rows.

1. **The lifecycle sweeper closes a paused project's backlog.** `run_lifecycle_sweep`
   (`automation.py:298`) walks every root project with a policy enabled and moves open tasks
   untouched beyond `close_after_months` into the closing lane — **with no project-status
   predicate anywhere in the query.** Pause a project for a quarter with a three-month policy
   and the sweeper cancels its backlog for the crime of being paused, writing as
   `system:workflow:<id>` through `apply_status_transition`, so `completed_at`, the
   `status_change` activity and recurrence all behave *exactly as if a person had done it*.
2. **Recurrence keeps spawning.** A series advances when a task closes (`recurrence.py`, §11.13);
   a paused project that closes anything keeps minting new work into itself.
3. **Agent dispatch keeps dispatching.** `pm.task.assigned` → `agent_dispatch` (WS-27aa) puts an
   agent to work inside a project nobody is working.

**All three take ONE predicate, defined once and consulted by each — not three guards.** A
second copy of "is this project runnable" is the CLAUDE.md §5 defect that this ticket would
otherwise author three times over.

#### 9.8.3 Slice 1 — the axis, the endpoints, the automation guard 🟢

> **Done when:**
> * A migration widens `pm_projects.status`'s CHECK to `('active','on_hold','done','archived','queued','stopped')`
>   — the **union**, per R6 expand-then-contract — and `PROJECT_STATUSES` (`core.py:68`) carries
>   the same six. The contraction that drops `'archived'` is a **later** release and is named in
>   the migration's own header, not left implicit.
> * A backfill stamps `archived_at = now()` on every surviving `status='archived'` row and moves
>   it to a run state. ⚠️ **It must be correct for ANY population, because the population cannot
>   be measured from here** — reading the live database is owner-gated reach (§6), so an agent
>   that "confirms it is empty" is reporting a guess. The backfill is therefore set-based and
>   idempotent, correct at zero rows and at ten thousand, and the **owner is asked for the count
>   at review** so the deploy is verified by evidence rather than by a green job.
> * `POST /projects/nodes/{id}/archive` and `.../unarchive` stamp and clear
>   `pm_projects.archived_at`, emit `pm.project.archived` / `pm.project.unarchived`, and return
>   the same honest `cascaded` counts `delete_node` returns — **read before the write**, for the
>   reason `tree.py:396` already gives. Archiving warns on open work; it never blocks.
> * **No `pm_tasks` row is written by any of it** (D-PM-26). A test asserts `pm_tasks.updated_at`
>   is byte-identical across a pause, a stop, an archive and an unarchive of a project holding
>   tasks — this is the fence that makes the decision real rather than documented.
> * One predicate — `is_runnable(project)` — defined once and consulted by the lifecycle sweep,
>   the recurrence spawn and the agent dispatch. Each of the three has a test that goes **red**
>   when the guard is removed, i.e. mutation-measured, not merely present.
> * Default task reads exclude tasks whose project is archived, honouring the existing
>   `include_archived` flag rather than minting a second one.
> * **R8:** the derived read path is `EXPLAIN`ed against a real Postgres at realistic row counts,
>   and the plan is recorded in the as-built. A hermetic fake agrees with whatever SQL it is
>   handed; five live bugs have shipped green that way.

#### 9.8.4 Slice 2 — the indicator and the control surface 🟢

> **Done when:**
> * `PROJECT_STATE_HUES` lands in `src/lib/statusAccent.ts` per **D-PM-27**, as a closed lookup
>   with a test proving it is **unreachable from `resolveHue`** (the `keywordHue` trap: `active`
>   → blue, `done` → green, i.e. the opposite of the ruling on two of five states).
> * Every project row in `ProjectTree.tsx` draws its state as **hue + glyph** — `<Icon name>`,
>   never colour alone — with the effective (inherited) state drawn recessive against a node's
>   own state. Status is writable at **any** depth; the effective state is the most restrictive
>   ancestor. ⚠️ This deliberately differs from the lifecycle policy, which is root-only and
>   422s on a child (migration 166's header): a policy is *configuration*, a run state is a fact
>   about a unit of work, and a subproject is a unit of work.
> * A project control surface exists at all — the status picker and Archive live on the promoted
>   `src/components/ContextMenu.tsx` (WS-27bd) and `src/components/ui/Modal.tsx` (WS-27ak); no
>   new dialog is hand-rolled and no `fixed inset-0` is added.
> * **Archive is the default affordance and Delete is deliberately harder to reach.** Today
>   `DELETE` is the only path and it is unrecoverable; shipping archive without re-ranking them
>   leaves the destructive action as the obvious one.
> * ~~Stopping a project offers the bulk close (D-PM-26).~~ 🔴 **WITHDRAWN
>   2026-09-19 — D-PM-32(a).** Stopping writes no task row at all. What replaces it is
>   D-PM-32(b): a stopped project's tasks leave the reports.
> * **D-PM-21:** the theme sweep is a Playwright case, not a promise — the indicator renders
>   under Fluent, Material and Graphite, in both modes.

#### 9.8.5 Slice 3 — the honest surfaces 🟢

> **Done when:**
> * **Nothing in a queued, paused or stopped project is ever overdue.** ⚠️ There are **four**
>   predicates and they were unified only one wave ago — `src/lib/taskCard.ts:190`,
>   `app/projects/lib/mywork.ts:64`, the deliberately-different `app/tasks/lib/waiting.ts:68`
>   under its own contract, and the SQL at `filters.py:182`. Landing this in three of four
>   re-forks the vocabulary WS-27al spent a slice merging. **D-PM-22 is untouched**: this changes
>   *which tasks are eligible to be overdue*, never `<` versus `<=`.
> * Tasks in a non-running project leave **My Work** and the assignee counts. My Work answers
>   "what should I do now"; for a paused project the answer is nothing.
> * **Calendar and timeline de-emphasise; they do not silently drop.** The day cell collapses
>   non-running tasks out of the visible stack and carries an expandable `+3 paused` — the
>   **honest-overflow** pattern WS-27ac already shipped (§11.24), not a new one. A timeline bar
>   keeps its position, renders muted, and never draws an overdue edge.
> * Due-date notifications are suppressed for non-running projects.

#### 9.8.5a A Done or Stopped project takes its open tasks off each list 🟢

**The ruling (owner, 2026-12-29, task 7122).** When a project is `done` or `stopped`, its open
tasks and subtasks leave the lists of each member. A project below it counts too. The tasks
stay in the project, and the message says so.

**The rule is a filter on read (D-PM-26, D-PM-32).** Nothing writes a `pm_tasks` row. So a
reopened project gives each task back, with its star, its lane and its plan.
`core.on_lists_clause` is the one clause. Each reader of "my work" composes it.

> **Done when:**
> * An open task below a finished project is not in these places: My tasks, To sort, Waiting on
>   someone, My Day, the calendar, the planner, the overdue counts, the due notices and the digests.
> * The load of a person holds no such task: the person panel, People search, the assignee picker
>   and the roster of the clarify prompt. The contexts of a member follow the same rule.
> * The open count of each Area in the sidebar of My tasks follows the same rule. A project that
>   the member leads counts 0 there, and its view says that its open tasks show only on its board.
> * The Projects Home leaves this work out of "Overdue tasks", "Due in 7 days" and "Need attention".
> * A finished task stays in the Done view. The archive view and the read of one task do not change.
> * The act shows one message, and no dialog: "Website redesign is done. 3 open tasks left
>   people's lists." It has the buttons "See them" and "Undo". With no open task, it says only
>   "Website redesign is done." and it has "Undo".
> * The count holds only the tasks that this member can see. It includes a task with no assignee.
>   Undo restores the state before the act.
> * A stopped project below an active one takes only its own tasks and the tasks below it. The
>   tasks of the parent and of its other projects stay on the lists.
> * The project shows a line that starts with "Not finished" while it has open tasks.
> * An add or a move into a finished project works. The message then offers "Reopen project".
>   A reopen sets the state `active`.
> * When only a hidden parent is finished, the message says "This task shows only in Open child."
>   It does not say why, and it offers no "Reopen project".
> * The task events in a connected calendar go away, and they come back with a reopen.
> * `my_work` over the MCP offers no such task as new work (task 7243). It sends `on_lists` to
>   `GET /projects/tasks`. The free tasks of an own app (`own_app_free`) compose the clause too.
> * Work that the session has in flight stays in `my_work`: a run that waits, a task that it holds,
>   and its own open pull request (`land_your_pr`). The claim gate counts that pull request, and
>   it can refuse new work for it. So the list must show the row.

**These readers do not compose the clause, each for a reason.**

* `list_tasks` over the MCP. It is a read of the board, and not a list of work for one session.
* A project board and the read of one task. They show the project, and not a person's work.
  `GET /projects/tasks` takes the rule only when the caller sends `on_lists=true`.
* The Load, Capacity and Pulse reports, the ranking of candidates and the digest of a team
  channel. They use `reportable_with_ancestors_clause`, which leaves finished projects out.
* The unassigned tasks of the People suggestions. They are no person's work.
* The people who wait for access to a project (`member_switch.py`). The read covers all open
  tasks of one tree.
* The agent-run machinery, and the reminders that a member set by hand.

**The notice "assigned you" does not change.** An old notice stays in the notification list and
on My Day after the project is finished. An assignment in a finished project still sends a new
notice.

**Fence:** `tests/unit/test_finished_project_lists_r8.py` and `src/lib/finishedProject.test.ts`.
For an AI session: `tests/unit/test_agent_claim_scope_r8.py`.

⚠️ **Open: a paused or a queued project.** §9.8.5 also says that the tasks of a paused project
leave My Work. The ruling covers only `done` and `stopped`. The code keeps the tasks of a
paused or a queued project on each list. The owner must decide.

#### 9.8.6 Deliberately out of scope, recorded so it does not read as forgotten

Per-project state **history** (who paused it, when, why) — `pm_activities` is project-less today
(§3.8 is a task timeline), so a project-level audit trail is its own ticket, not a side effect of
this one. Also out: any change to `DELETE /nodes/{id}`'s semantics beyond its ranking in the UI.

---

### 9.10 WS-27bi — the PATCH precondition (minted 2026-08-13, D-PM-20)

**WS-27bi — `If-Match` on the task PATCH.** 🟢 AGENT-SAFE. **No migration, no new column.**
D-PM-20 is answered; the audit behind it is in that decision and is not repeated here.

> **Done when:**
> * `PATCH /projects/tasks/{id}` honours **`If-Match: <updated_at>`** — matching proceeds,
>   mismatching answers **412** with the current row in the body so a client can show what
>   changed rather than only that something did.
> * **An absent header still succeeds.** Advisory first; mandatory is a later release. A
>   precondition made compulsory on day one breaks every existing caller at once, which is the
>   failure this whole decision exists to prevent.
> * **No `version` column is added.** `updated_at` already moves on every write that matters
>   (`core.update_row`, `touch=True` by default) and already serves migration 168's keyset
>   cursor. A second monotonic fact about one row is the CLAUDE.md §5 defect.
> * The two `touch=False` sites stay untouched and a test says why: a `recurrence_spawned_at`
>   stamp must neither wake a delta client nor invalidate a human's pending edit.
> * ⚠️ **R8 — measure the granularity, do not assume it.** `updated_at` is `timestamptz`; prove
>   a round-trip through asyncpg **and** the JSON encoder preserves enough precision that two
>   writes cannot collide into one token. A precondition that silently compares truncated values
>   is worse than none, because it reports safety it does not have.
> * The delta feed's cursor behaviour is unchanged, asserted rather than assumed.
>
> **Not in scope:** bulk edit (what a partial precondition failure means across thirty tasks is
> its own question) and WS-27az's revert.

#### 9.10.1 The R8 measurement — done 2026-08-14, and it moved two fences

Measured on a real Postgres 16 through asyncpg and `fastapi.encoders.jsonable_encoder`, not
reasoned about. **Verdict: the precondition is implementable** — parse the token in Python, bind
it as a `datetime`, let Postgres compare it as `timestamptz`. That round trip is exact for all
three token shapes:

| Case | Encoder token | Compares equal in pg |
|---|---|---|
| ordinary microseconds | `2026-08-14T09:21:49.448124+00:00` | ✅ |
| trailing-zero microseconds | `2026-03-04T05:06:07.100000+00:00` | ✅ |
| `microsecond == 0` | `2026-01-01T00:00:00+00:00` | ✅ |

Three things the measurement found that reading the code would not have:

🔴 **A naive (offset-stripped) token silently compares `True`.** asyncpg reinterprets a
tz-less `datetime` in the session zone, which on a UTC box happens to match. A client that
drops the offset therefore gets a precondition that *appears* to work and would start
mis-comparing under any session-TZ change. This is precisely the "reports safety it does not
have" failure the decision was written against. **Fence: reject a naive token with 400 — never
accept it.** Test: a token with the offset stripped must not pass.

🔴 **`::text` and the JSON encoder disagree.** Postgres renders the trailing-zero case as
`2026-03-04 05:06:07.1+00` (5 fractional digits, zeros trimmed); the encoder renders
`.100000`. As strings they differ; as `timestamptz` they are equal. **Fence: the token is
never produced by `::text` and never string-compared** — compare in the database, or between
parsed `datetime`s. A string comparison passes every test written against ordinary
microseconds and fails ~1 row in 10 on a trailing zero.

⚠️ **asyncpg refuses a `str` bound where a `timestamptz` is inferred** (`invalid input for
query argument`). This is a helpful failure, not an obstacle: it makes the parse step
mandatory rather than optional, so the string-comparison mistake above is hard to make by
accident on this stack.

#### 9.10.2 A finding for the board — `now()` can move backwards (NOT this ticket)

While measuring, an overlapping-transaction case reproduced on the real database:

```
T1 txn now() = 09:22:18.560649      (starts first)
T2 txn now() = 09:22:18.762134      (starts 201ms later, writes, commits FIRST)
after T2 commit : 09:22:18.762134
after T1 commit : 09:22:18.560649   <-- WENT BACKWARDS by 201ms
```

`now()` is the **transaction-start** timestamp, so a transaction that opens early and commits
late stamps `updated_at` with a time earlier than a row already written by a newer,
faster-committing transaction.

**This does not harm the precondition** — and that is the reason it does not expand this
ticket's scope. `If-Match` compares one exact value; a backwards stamp still differs from the
client's token, so the client still gets its 412 and refetches. The precondition never reports
"unchanged" when the row changed.

**It is a real gap in migration 168's keyset cursor**, which is already-merged code: a delta
client whose cursor has advanced past `.762` will never be handed the row later stamped
`.560`, and that change is silently dropped from the stream. Reachable only when two write
transactions to the same row overlap and the older commits last — short request transactions
make it rare, not impossible.

Per CLAUDE.md §5 this is recorded as a **finding for the board, not a refactor**: it predates
this work, and fixing it (`clock_timestamp()`, or a sequence) is a change to the delta feed's
contract that deserves its own row and its own decision.

#### 9.10.3 A comment does not stale the token — WS-55 MCP-G7 (BUILT 2026-10-25, not merged)

**Status: BUILT 2026-10-25 on branch `g7-link-version-mt-baa82d19`, not merged.** Task #367.
Migration `304_pm_tasks_fields_at.sql`. The builder took the number at build time (R1). It was 303
until `303_kb_page_verification.sql` merged first. Check it again at merge.

**The defect.** `core.touch_task` moves `updated_at` for each comment, link, attachment and
assignee, because the delta feed must see them. `If-Match` compared `updated_at` for equality. So
a comment on task A, or a `#mention` of A in another task, gave 412 to each pending write to that
task.
The owner's agents met this many times on 2026-10-25.

**The decision.**

* Migration 304 adds `pm_tasks.fields_at`. It holds the `updated_at` of the last write that
  changed a field of the row. The trigger `trg_pm_tasks_stamp_fields` keeps it, so no writer can
  forget it.
* The trigger fires on INSERT and on every UPDATE. On UPDATE it lifts a `now()` stamp that is
  older than the old stamp to the old stamp plus one microsecond. If no other column changed, it
  stops there.
* If a field changed and the row carries this transaction's stamp, `fields_at` takes
  `updated_at`. If a field changed and `updated_at` did not move, `fields_at` goes above
  `updated_at`. That means equality only.
* The backfill sets `fields_at` on each existing task, one tenant at a time. It runs before the
  trigger exists, in the same transaction, because it does not set `updated_at`.
* `core.precondition_holds` passes a token that equals `updated_at`, as before. It also passes a
  token from `fields_at` up to `updated_at`. The PATCH and the claim use it.
* The agent delete keeps strict equality on `updated_at`. It does not use the new rule.
* The promote paths also stamp `updated_at` in the same statement, as defence in depth:
  `core.lift_subtasks_to_grandparent`, `merge._reparent_children` and the kept subtasks of
  `tasks.delete_task_in`.

**Why a delete by an agent keeps equality.** A delete is one-way. `fields_at` does not see a subtask
that `/move` puts under the task, because `/move` bumps only the parent. A My Tasks step and a
merge into the task act the same way. Under the new rule, `subtasks_to_delete: all` could delete
a subtree that the member never saw.

So any change after the read makes the member's yes stale, and a comment does too. The
coordinator decided this on 2026-10-25 (review P1).

**Why the trigger fires on every UPDATE.** A sweep changes a field and does not set
`updated_at`. The tag rename, the custom-field delete, the status remap, the recurrence detach
and an FK `ON DELETE SET NULL` are sweeps. Under `UPDATE OF updated_at` a sweep did not fire the
trigger. A later comment then moved the token, and a token from before the sweep passed, where
main gave it 412.

The coordinator chose the fix in the trigger (fix round 2, item 4).

The GREATEST of a sweep also takes the old `fields_at`. That term only keeps `fields_at`
monotonic. It is ADVISORY (R7): no test fences it, because the precondition reads no difference
without it.

Now a sweep sets `fields_at` above `updated_at`. The token that was current still passes by
equality, as on main. After the next bump, that token gets 412, as on main. A token read after
the sweep but before the bump also gets 412. That is fail-closed, and main does the same.

**Why the promote paths stamp.** Each path changed `parent_task_id` with no stamp, and then
touched the row. Under `UPDATE OF updated_at` the touch hid the change, and an old token of a
promoted task passed. The stamp in the same statement restores the 412. The every-UPDATE trigger
now catches the unstamped move too, so the stamps are defence in depth.

**Why the backfill loops per tenant.** The production runner owns `pm_tasks`. It is not a
superuser and has no BYPASSRLS, and FORCE row security binds it. With no tenant bound it sees no
task, so a bare UPDATE backfilled nothing. The backfill now binds each tenant in turn, in the
shape of migration 297.

**An accepted gap: a second claim of a started task.** A claim of a task that is already
`in_progress` only adds an assignee. An assignee is a satellite, so a stale token of a second
member now passes the claim. The coordinator accepts this. While `agent_runs_enabled` is on, the run hold
still refuses a second agent session on the task. The claim tool text changes after SW-7 merges.

**A known limit: the lift pins a future stamp.** A restore or a clock skew can leave
`updated_at` ahead of the clock. Then each later `now()` write moves it by one microsecond only.
`SET updated_at = now()` cannot repair it, because the trigger lifts that stamp too.

The repair is an explicit time that is not `now()`, written to both columns. The trigger keeps an
explicit time as written. The migration header gives the statement.

**Why this is not a second version.** §9.10 refused a `version` column, because two monotonic
facts about one row disagree in time. `updated_at` stays the one token and the one feed stamp.
No client sends `fields_at`, and no reply carries it. It never refuses a token that equality
passes. It only narrows what a mismatch means.

**Why the stamp is monotonic.** `now()` is the start of the transaction. A writer that waits on
the row lock can stamp a time older than a token a client holds. Without the lift, that client
would pass the `fields_at` arm across a real change. A stamp equal to the old stamp stays, so one
request keeps one instant. An explicit time, such as a test fixture, stays as written.

**Why "equals `now()`" counts as stamped.** The claim adds the assignee and then moves the
status, both at one `now()`. The second statement does not move `updated_at`. A trigger that
tested only "the value moved" read it as a sweep. The first draft then gave two 200s for one
version in the claim race of `test_mcp_edge_claim.py`.

**Fences.** `tests/unit/test_task_precondition_fields_at.py` runs on R8. A link and a comment keep
the old token good for a field PATCH and a status move. A change of each of ten user-visible
columns still gives 412, and a bump leaves `fields_at`. Each promote path gives 412 to an old
token. A tag rename or a type delete, then a comment, gives 412.

The same file proves that a write with no stamp keeps the current token good, and that the repair
of a future stamp holds. `tests/unit/test_task_fields_at_backfill_r8.py` runs the migration as a
NOSUPERUSER NOBYPASSRLS owner of `pm_tasks` under FORCE, with a task in each of two tenants.

`tests/unit/test_projects_precondition.py` holds the pure rule. H2b and H2c of
`tests/unit/test_mcp_edge_delete.py` fence the strict delete: a comment, or
a subtask moved in, after the read gives 409 and deletes nothing.

**Not in scope.** The PATCH still loads the row with no lock before it writes. That gap is the
open follow-up of `external_agent_access.md` §17, and this change does not close it.

---

### 9.11 WS-27bj — org-wide vocabularies (minted 2026-08-14, D-PM-16)

**WS-27bj — nullable project scope on the three vocabularies.** 🟡 **Migration + read-path
change.** D-PM-16 is ruled; its audit is recorded there and is not repeated here. Take the
migration number at build time and re-check it at merge (**R1** — three collisions in two weeks).

> **Done when:**
> * `project_id` is **nullable** on `pm_task_types`, `pm_custom_fields` and `pm_tags`, with the
>   paired partial-unique indexes from D-PM-16 replacing each table's current whole-table
>   `UNIQUE`. `organization_id` stays `NOT NULL` on all three — **an org-wide row is org-wide
>   within one tenant, never global**, and a test says so by trying to read another tenant's
>   org-wide row and getting nothing.
> * A project's effective vocabulary is **org-wide ∪ root-local**, and **root-local shadows
>   org-wide on the same identity** (D-PM-16). ⚠️ For tags this is a correctness rule, not a
>   preference: `pm_tasks.tags` stores display text, so both rows describe the *same* tag on
>   every task and the union must yield exactly one colour. A test asserts the shadowed row is
>   the one that renders.
> * Identity matches each table's existing rule — `lower(name)` for tags (already
>   case-insensitive), `name` for task types, `field_key` for custom fields. **Not** a new
>   normalisation invented here.
> * ⚠️ **R8 — verify the partial uniques against a real database.** Two partial indexes that
>   between them permit a duplicate is exactly the bug a hermetic fake cannot see, because a
>   fake agrees with whatever SQL it is handed. Prove all four cases: two org-wide duplicates
>   rejected, two root-local duplicates rejected, org-wide + root-local of the same name
>   **accepted** (that is the shadowing case, not a violation), and the same name under two
>   different tenants accepted.
> * **R6 — expand only.** Old writers always send a `project_id` and keep working; old readers
>   filtering `project_id = :x` do not see org-wide rows. No contraction in this release, and
>   the header names the later one if any.
> * **Ship dark**: the flag gates the affordance that *creates* an org-wide row, not the read
>   union. Creating one is the half that is hard to walk back.

> **Not in scope:** migrating any existing per-project row up to org-wide (that is the
> judgement call D-PM-16 exists to avoid ever needing, and it is the owner's, not an agent's),
> and the admin UI for managing org-wide vocabularies — the seam lands first.

#### 9.11.1 As built — slice 2, the read path (2026-08-14)

Slice 1 was migration `175_projects_org_vocabularies.sql`. Slice 2 is the Python half: one
seam in `core.py` (`vocabulary_scope`, `shadowed`, `org_wide_exists`, `refuse_org_wide_write`,
`org_vocabularies_enabled`) and three readers that use it — `admin.list_types`,
`custom_fields.load_definitions`, `tags.load_registry_rows`/`list_tags`.

**The union lands on the SEAM, not on the list endpoint.** `load_definitions` has four callers
— the list, the create's duplicate check, the export's column set, and `apply_values`'
validation of what a task may store. An org-wide field that listed but whose values were then
refused as an unknown key would be the worst of both, so the union sits where all four meet.

**Three decisions inside the slice, each with its reason:**

* **The org arm's tenant is read from `:root`'s own project row**, not passed as a second
  parameter. That makes `vocabulary_scope()` a pure function of `:root`, so no caller can
  compose it correctly-but-without the tenant — and the anchor is then a row the caller has
  already been through `load_visible_project` for, which is a stronger fact than an org id
  passed alongside.
* **Only a SAME-SCOPE clash is refused on create.** A project registering its own "bug" while
  the organization also has one is the shadowing D-PM-16 permits (172's R8 case 3), not a
  duplicate. ⚠️ The org-wide arm cannot ask the effective list at all — `shadowed` hides a
  shadowed org-wide row by design — so it asks the table through `org_wide_exists`.
* **An org-wide row is created deliberately and edited nowhere.** `refuse_org_wide_write` is a
  guard rather than a policy: every rename/merge/delete path hands `str(row.project_id)` to a
  uuid cast, and for an org-wide row that is the literal string `"None"` → an unhandled cast
  error, i.e. a 500 where a refusal belongs. The admin surface stays out of scope.

**Gates on the create:** the flag (`PROJECTS_ORG_VOCABULARIES`, default OFF, read at call
time) **and** `admin:settings:manage`. The permission is not decoration — an org-wide row lands
in every project in the organization, including ones the writer cannot see, which crosses the
visibility boundary the rest of the package respects. A manager holds `data:org:read` and does
not get this.

##### R8 — verified against a real Postgres, from the live clause builders

The probe was **generated by calling `vocabulary_scope()` and `VOCABULARY_IDENTITY`**, never by
retyping the SQL: a verification that retypes the statement proves the retyping. Migration 172
was applied to the throwaway cluster from its own file, then:

| Case | Result |
|---|---|
| the union, from A's root | 4 rows — `bug` (local) **and** `Bug` (org) both present; B's `theirs` absent |
| the tenant fence, from B's root | only `theirs` — A's org-wide rows invisible |
| `list_tags` in full (aliased scope + the usage count) | `org-only` = **2**, A's tasks only, not 3 and not 0 |
| `org_wide_exists` cross-tenant | A `t`, B `f`, and case-insensitive (`'BUG'` finds `'Bug'`) |
| an unknown `:root` | 0 rows — fails **closed** |

⚠️ Case 1 returning **both** spellings is correct and worth stating: the union is SQL, the
shadowing is Python. Pushing the tie-break into a `DISTINCT ON` would work and was rejected so
the rule can be asserted directly rather than inferred from an `ORDER BY` somebody later tidies.

##### Mutation — fourteen mutants, and the two that got through first

Every fence was proved by breaking it. **Two survived the first pass**, and both were the
hermetic-fake failure R8 exists for:

1. **The usage-count correlation.** Reverting `t.root_project_id = CAST(:root AS uuid)` to
   `= g.project_id` — the spelling that reports every org-wide tag as used by **0 tasks** —
   left all 57 tests green, because the mirror computed the count itself and agreed with either
   statement. Fixed by having the mirror read the correlation *off the statement*.
2. **The explicit tenant on an org-wide INSERT.** Dropping it left the tests green because the
   fake fell back to its own organization; the real 161 trigger "does NOT invent a tenant" —
   with a NULL parent it returns `NEW` unchanged and `NOT NULL` refuses. Fixed by narrowing the
   fake's fallback to the two rows that genuinely must tenant themselves (a root project, and
   an org-wide vocabulary row).

The live probe had already proved the correct behaviour in both cases. What was missing was a
test that would go **red** if someone undid it — which is the difference between verified and
fenced, and is why the mutation pass is not optional here.

##### Two findings for the board, neither fixed in this slice

* 🔴 **`TagRow` is declared TWICE on the frontend** — `lib/tags.ts` and `lib/api.ts` — and
  `page.tsx` passes rows between them. The two are assignable only while they agree, which is
  how widening one surfaced the other. Both were widened; collapsing two public wire types is
  its own change (CLAUDE.md §5).
* The `MAX_TAGS_PER_PROJECT` / `MAX_FIELDS` caps now count the **effective** set. A picker
  showing 500 tags is unusable whichever scope contributed them, and counting only the local
  half would let the real number reach 1000. Stated because it is a behaviour change for a
  tenant that adopts many org-wide entries.

> **Still owed on WS-27bj:** the admin surface for managing org-wide vocabularies (explicitly
> out of scope above). The RENAME half of "edited or retired" is now built — see §9.11.2.
> Retiring one is still owed.

#### D-PM-34 — archive is a SHELF, and any status may be shelved

**OWNER-RULED 2026-09-21.** The category guard (P-3) is removed. A task can be
archived from any lane, by the single route and by the bulk action.

**What archive means, in the owner's words.** It hides a task from the
project reviews and views where it is not relevant now. It might become
relevant later.

Three things follow, and each one was a reason the guard had to go.

1. **Parking and abandoning are different acts.** Requiring `cancelled` to
   express "not now" writes an outcome that did not happen, into the history,
   permanently.
2. **A project may have no `cancelled` lane.** Lane sets are per-root and
   hand-editable, so the guard could refuse an act with no legal way to
   satisfy it. That is a dead end, not a rule.
3. **"Never again" has its own verb now.** `DELETE /tasks/{id}` reached the UI
   on 2026-09-20. Archive no longer has to carry two meanings.

**It was also inconsistent.** `tree.archive_node` files a whole PROJECT from
any state, open tasks and all, and never had a guard. The larger act was the
unguarded one.

**Its stated premise had expired.** The guard's own words were that an
archived open task "silently exits every default list". The `Archived` filter
shipped 2026-09-20, so it is no longer silent.

⚠️ **What the guard was right about, which did NOT go away.** Archived
tasks are excluded from the CURRENT-state analytics: open counts, overdue,
who is overloaded, the forecast. The historical reads deliberately keep them
(`analytics.py`: "an archive sweep in September must not empty July"). So
shelving ten open tasks improves the forecast. The work vanished, it did not
finish.

Under a shelf reading that exclusion is **correct**: parked work is not active
work. What is wrong is that it is **invisible**. Two halves answer it, and only
the first is built:

* the `Archived` view, so the shelf is somewhere you can go. **Done.**
* the count shown beside the open one, so a reader sees "6 open · 3
  archived" and not "6 open". **Not built.** It is what keeps the forecast
  honest. The owner deferred it on 2026-09-21, as a separate slice.

**What replaced the guard in the data.** The activity row names the lane.
"Task archived from To do — still open", against "Task archived from Done".
Once any status can be shelved, the status no longer implies the outcome. The
history is then the only place that can say which kind of archive this was.
`core.archive_note` is the one function that decides it, and both doors call
it.

**The surface, after using it (2026-09-21).** Three things the ruling implied
and the board did not yet do. Each was found by driving the feature in a
browser, not by a test.

* 🔴 **The shelf offered a composer, and it was a black hole.**
  `QuickAdd` writes a LIVE task, and the archived view shows only filed ones.
  A member typed a title, pressed Enter, the row was created, and nothing
  appeared. No error and no card. The composer and the drop targets are now
  gone from that view.
* **A filed card looked exactly like a live one.** The lit chip is a statement
  about the QUERY. The card now carries an `Archived` badge, which is a
  statement about the CARD. That is what a member needs when they arrive by
  deep link, by search, or by a saved view that pins the archive.
* **The shelf is visible from the board.** The `Archived` chip carries its
  count, under the same filters, so it answers "how many would I see if I
  clicked this". This is half of the honesty note above. The open-versus-
  archived count on the Overview is still not built.

⚠️ **The three UI changes are NOT fenced.** `vitest` is
`environment: "node"`, so none of them is a claim it can test, and nothing in
CI runs `e2e/` (H-27). They were verified by driving the board against the
local stack. The server behaviour underneath them IS fenced, twice.

**Fences.** `tests/unit/test_projects_hardening.py` — an open task in four
categories archives and earns a row that says so. It also holds that neither
door carries a category refusal. `tests/live/live_task_lifecycle.py` — the
same against a real Postgres. It adds that the closed case does not say
"still open".

---

#### 9.11.2 Slice 3, the rename (2026-09-20, D-PM-33)

**D-PM-33 — an org-wide row may be RENAMED, and nothing else.** OWNER-RULED 2026-09-20.
The ruling has three parts, and each answers a question the seam left open.

1. **Allow the rename**, for tags, custom fields and task types.
2. **Show the affected-task count first.** `GET /tags/{id}/impact` is the read, shaped like
   `tasks/move/preview` rather than inventing a second idiom.
3. **Keep it behind `admin:settings:manage`.** The row lands in every project in the
   organization. That includes projects the writer cannot see. A grant on the project the
   request came through is not enough. The create already uses this same permission.

**Merge and delete stay refused.** A rename is reversible by renaming back. A delete removes a
row every project is using and strips it off their tasks, and a merge destroys one of two rows.
Those wait for the admin surface and a ruling of their own.

> **Superseded 2026-10-01 by the owner's H-205 ruling** (WS-42 PS-3b,
> `specs/projects_settings.md` §7). An admin may now delete a shared tag, field
> or type, and merge a shared tag into another shared tag, after the count of
> tasks and spaces. A space that keeps its own row of the same identity is left
> out of every organization-wide rewrite (`governed_tasks_scope`).

**The create flag does NOT gate the edit.** `PROJECTS_ORG_VOCABULARIES` guards the act that is
hard to walk back. Turning creates off later must not strand the rows already minted as
uneditable, which would be a worse state than either setting of the flag.

**What is refused by name, and why each has no answer yet at organization scope:**

| Refused | The question it cannot answer |
|---|---|
| `is_default` | the default type of WHICH project? `_clear_other_defaults` is scoped to one root |
| `field_type` | its guard asks "is this in use", and in use across an organization is a different question |
| `options` | same guard, same reason |

**Only tags rewrite task data.** `pm_tasks.tags` stores display TEXT (migration 156). So a
tag rename rewrites every task that wears it. `pm_tasks.type_id` is a foreign key, and
`pm_custom_fields.field_key` is never editable. Those two renames move a label and nothing
else. That is why only tags get a preview.

**A rename onto a name ANY project already uses is a 409.** Tags are stored as text. So
renaming the organization's "bug" to "defect", inside a tree that has its own "defect", would
merge the two on every task there. That is a destructive act nobody asked for, reported as a
rename. The per-project rule already refuses a rename onto an existing name. This is that same
rule, at the scope the row actually has.

**`governed_tasks_scope` replaced the bug `refuse_org_wide_write` was hiding.** Every write
path read `str(row.project_id)` and handed it to a `CAST(:root AS uuid)`. For an org-wide row
that is the literal string `"None"`. The helper returns the right WHERE arm for either scope.
The refusal is now a policy about merge and delete. It is no longer a guard against a crash.

**Fences.** `tests/unit/test_projects_vocabulary_scope.py` (the policy — who may, what is
refused) and **`tests/live/live_ws27bj_rename.py`** (the behaviour, against a real Postgres).
⚠️ The live one earned its place immediately. It caught a surviving `CAST('None' AS uuid)`
in `_count_with_key`. That helper runs on every `patch_field`, including a label-only one. The
whole hermetic suite was green.

That is R8 in one line.

⚠️ **This lands dark, and deliberately.** `PROJECTS_ORG_VOCABULARIES` is unset in
production. There are zero org-wide rows in either database, measured 2026-09-20. So nothing
here is reachable by a member yet. The owner's other ruling of the same day was **not to flip
the flag until the admin surface exists**.

Creating a row is easy, and un-creating it is the hard part. The management lands first. H-5
holds the flip.

---

### 9.9 WS-27bh — the four facts the card already knows and never says (minted 2026-08-13)

**WS-27bh — draw what is already stored.** 🟢 AGENT-SAFE. **No migration, no new column, no
API shape change.** Owner-selected 2026-08-13 from the card audit, all four items.

#### 9.9.1 The audit that minted it

Every `pm_tasks` fact, against where it actually renders. Measured at `5fb38a5`:

| Fact | Table | Card chip | Panel | |
|---|---|---|---|---|
| status · title · due_at · tags · assignees · importance · estimate · subtasks · blocked · custom fields | ✓ | ✓ | ✓ | fine |
| **`type_id`** → `pm_task_types` (name · **icon** · **colour** · `is_epic`) | ✗ | ✗ | ✗ | **never drawn** |
| **`recurrence_id`** | ✗ | ✗ | editor only | **never drawn** |
| **`source`** (`manual`/`import`/`email`/`agent`/`automation`) | ✗ | ✗ | ✗ | **never drawn** |
| **urgency** (derivable from `due_at`) | ✗ | ✗ | ✗ | **no such concept** |
| `start_date` | ✓ | ✗ | ✓ | table only |
| watchers | ✗ | ✗ | ✓ | panel only |
| `completed_at` · `updated_at` | ✗ | ✗ | — | no column |

🔴 **`pm_task_types` is the fourth instance of one failure.** It is seeded per root project with
a name, an **icon** and a **colour** (`Task`/circle-check, `Bug`/bug, `Epic`/layers), it gained
`is_epic` at WS-27ae — and `type_id` reaches the frontend only as a **board grouping key**
(`lib/board.ts:236`). **A bug and a feature render identically on every surface in the app.**
The three prior instances: `pm_task_statuses.color` (stored since 146, drawn nowhere, every lane
grey), `estimate_mins` (dropped by `taskFacts` behind a comment claiming the column did not
exist), `pm_projects.status` (validated on two endpoints, drawn zero times — WS-27bg). ⚠️ The
pattern is worth naming because it is not carelessness: each was *stored correctly and reachable
by the API*, so every test passed and the only symptom was a UI that looked plainer than the
data underneath it.

#### 9.9.2 Done when

> * **Task type** draws on the card and the list, using the registry's own `icon` and `color`
>   through `statusAccent` — **not** a fifth palette (rule 4). An Epic is distinguishable from a
>   Task at a glance. `type` joins `FIELD_KEYS`/`FIELD_LABELS` and `CHIP_FIELD`, and the
>   gateway's `SHOWN_FIELDS` gains it in the same change — `shownFields.ts`'s own header warns
>   that a key added on one side only is *"a preference the server silently strips on the next
>   save."*
> * **Urgency** is derived from `due_at` — never stored — with a step between silent and
>   overdue, so a task due in three hours stops rendering identically to one due in three
>   months. ⚠️ **`importance = 3` is relabelled "Urgent" → "Critical" in the same slice**
>   (D-PM-28): shipping derived urgency while a hand-set pill still says "Urgent" puts two
>   disagreeing urgencies on one card. The window is a shared constant in this slice; its
>   org-level setting is D-PM-28's follow-up, not this ticket.
> * **A recurring task is visible as one** on the card. It matters more since WS-27bg: recurrence
>   now stops in a paused project, and a series that has silently stopped is exactly the thing a
>   card should be able to say.
> * **Source** draws for the origins that are not `manual`. `/tasks` already ships `SourceBadge`
>   in six components — ⚠️ **read it before building, and promote rather than author a second
>   one** if it fits; this is the WS-27bd(5) ContextMenu situation, and the audit that minted
>   this ticket exists to stop the app growing a fourth of something.
> * Every new chip obeys the existing `shown_fields` gate — a fact a view has hidden earns no
>   chip, per `card.visibleChips`.
> * **D-PM-21:** a Playwright case drives the new chips under Fluent → Material → Graphite.

#### 9.9.3 Not in this ticket

`start_date` as a chip, a watcher count, and `completed_at`/`updated_at` columns are real gaps
from the same audit and were **not** selected by the owner. Recorded here so the next reader
knows they were seen and skipped, not missed.

---

### 9.12 WS-27bk — the nine-feature pass (minted 2026-08-31, owner directive)

**Status: PLAN. Verified against code and against the live tenant database on
2026-08-31.** Nothing here is built. Every "already there" claim below was
re-derived from the tree or from `information_schema`, not from a write-up.

**The directive.** The owner named ten features and asked for the plan first,
then the build, one at a time. One of the ten is parked by the owner in the
same session. See §9.12.10.

#### 9.12.0 What the audit found, and why it changes the work

Four of the ten are much smaller than their names suggest. The backend is
already there and only the surface is absent.

| Feature | Data | API | UI | Real work |
|---|---|---|---|---|
| Task watching | `pm_task_watchers` (mig 165) | `PUT`/`DELETE /tasks/{id}/watch`, `GET /watchers` | toggle in `TaskPanel.tsx:352` | **a lens, and project watching** |
| Status groups | `pm_task_statuses.category`, populated | `filters.GROUP_BY` | absent from `GroupBy` | **one group-by option** |
| Drag projects into folders | `parent_project_id`, `kind`, `position` (float) | `POST /nodes/{id}/move` | absent | **UI only** |
| Move between spaces | same row, same endpoint | same endpoint | absent | **UI only** |
| Delete a timeline arrow | `pm_task_links` | `DELETE /tasks/{id}/links/{linkId}` | absent | **UI only** |

⚠️ **Drag-into-folder and move-between-spaces are ONE feature.** Both are a
re-parent of a row in `pm_projects`. The endpoint re-parents, reorders, refuses
a cycle, holds the §5.1 grammar, and re-stamps `root_project_id` across the
subtree. Two tickets here would be two front ends over one act.

The remaining four are new: teamspaces, analytics, reporting and follow-ups.

#### 9.12.1 Scope and non-goals

**In scope.** The nine features below, each as a UI a member reaches, with the
server work each one needs and no more.

**Not in scope.**
- A second status vocabulary. `pm_task_statuses.category` is the one.
- A second grant mechanism. D12 stands: tenancy and visibility, no third axis.
- A second read cache or fetch idiom. `src/lib/dataCache.ts` is the seam.
- Charting libraries beyond what the design system permits.
- Assign-to-AI. Parked by the owner, §9.12.10.

#### 9.12.2 Task watching — the lens, and the project

Watching a task works today. Two gaps remain.

**(a) You cannot see what you watch.** The answer is a FILTER, not a view. One
task store, three lenses (D52/D53/D54) — a fourth lens for watched tasks would
fork that. `watching=true` joins the filter set the server already applies, so
it composes with project, assignee and status like every other filter.

**Done when:** `GET /projects/tasks?watching=true` returns only tasks the
caller watches. The FilterBar carries a `Watching` chip. The chip survives a
saved view. `test_filters.py` covers the filter alone and combined with
`project_id`.
**Gate:** AGENT-SAFE.

**(b) You cannot watch a project.** A member wants "tell me about this project"
without opening every task in it.

⚠️ **Watching a project is NOT watching its tasks.** A subscription that expanded
into per-task rows goes stale the moment somebody adds a task. It also writes
thousands of rows for one click. The project watch is its own
row, and the notification audience becomes: task watchers ∪ assignees ∪
watchers of the task's project chain.

**Done when:** a new tenant-scoped `pm_project_watchers(project_id, watcher,
organization_id)` exists, unique per pair, and satisfies
`test_tenant_coverage.py`. `PUT`/`DELETE /nodes/{id}/watch` mirror the task
verbs. The project header overflow menu carries the toggle. The audience
function in `notifications.py` reads the chain.
**Gate:** AGENT-SAFE. Migration number taken at build time (R1).

#### 9.12.3 Status groups — one option, and the reason it matters

`category` holds `backlog`, `todo`, `in_progress` and `done` on every status
row. `GroupBy` does not offer it. Add `"category"` to `GroupBy`,
`GROUP_OPTIONS` and the gateway's `GROUP_BY`.

⚠️ **CORRECTION, 2026-09-01. The first version of this section justified the
feature with a claim that is FALSE, and the claim was mine.**

It said a subtree board "draws one column per status per project — three
projects give twelve columns where four are meant". Statuses are
**root-scoped**, not per-project. `pm_task_statuses.project_id` holds a ROOT id.
A move re-stamps `root_project_id` across the subtree precisely so this stays
true. Measured on the live database: three roots, four statuses each, every
status row on a root. So a subtree board already draws one status set.

**The real value is smaller, and it arrives later.** Today each root holds
exactly four statuses, one per category. So grouping by category draws the SAME
four columns as grouping by status. The feature is close to a no-op right now.

It earns its place when a root holds more statuses than categories. The status
manager already permits that, and it is the normal shape. Backlog, Todo, In
Progress, In Review, Blocked, Done and Cancelled is seven statuses over four
stages. Two things follow.

1. **A long board collapses to its stages.** Seven columns become four.
2. **Two roots become comparable.** Operations' "In Progress" and Sales' "In
   Progress" are different rows with different ids. The category is the only
   vocabulary they share, and every cross-project number in §9.12.7 rests on
   it.

📌 **So this slice is CHEAP and CORRECT, and its value is latent.** Build it
when a root grows a fifth status, or build it beside §9.12.7, which needs the
same vocabulary. Do not build it first on the strength of the deleted claim.

**Design decisions:**
- Order is the category vocabulary's own, never `position`. A category is a
  stage, and stages have one true order.
- Colour comes from `CATEGORY_HUES` in `src/lib/statusAccent.ts`. No new
  palette. AGENTS.md rule 4.
- A collapsed group persists per member in `pm_view_user_state`, which exists.
- Dropping a card into a category column sets the task's status to that
  project's DEFAULT status in that category — `is_default` is on the row.
  Without that rule the drop has no single answer when a project has three
  statuses in one category.

**Done when:** `group_by=category` returns groups in vocabulary order. A drop
sets the default status of the target category. A collapsed group survives a
reload. `grouping.test.ts` covers the twelve-into-four collapse.
**Gate:** AGENT-SAFE.

#### 9.12.4 Moving a project — the dialog first, then the drag

One feature, two slices, and the order is deliberate.

**Slice 1 — "Move to…".** A dialog from the row menu: pick the new parent from
a tree picker that shows only LEGAL targets. It calls the endpoint that exists.

⚠️ **This slice ships first because drag-and-drop is not reachable by
keyboard.** A tree whose only re-parent gesture is a mouse drag excludes
anybody who does not use one. The dialog also makes the grammar
teachable. The picker greys what the server refuses, so a member learns the
rule without meeting an error.

**Slice 2 — the drag.** Two drop semantics on one row: ONTO re-parents,
BETWEEN reorders. `position` is `double precision`, so a drop between two
neighbours takes their midpoint and writes no other row.

- Reuse `src/lib/boardDrop.ts`'s planning shape. A second drop seam is a defect.
- Renormalise a sibling set when a midpoint gap falls below a floor. Doubles run
  out after roughly fifty insertions in one place.
- An illegal target is NOT a drop target. The server refuses it, and the UI must
  refuse it first — the rules come from `assert_node_grammar`, mirrored for the
  cursor and tested against it.
- A move is one patch with an inverse, so `src/lib/undo.ts` covers it.

**Done when:** a project moves between spaces and into a folder, by dialog and
by drag. An illegal target never accepts a drop. Order survives a reload. Undo
restores both the earlier parent AND the earlier position. `tree.test.ts`
covers the midpoint and the renormalise.
**Gate:** AGENT-SAFE.

#### 9.12.5 Deleting a dependency from the timeline

The endpoint exists. This is the affordance.

- Hover an edge: it thickens and shows a remove control at its midpoint.
- ⚠️ **An SVG path is about two pixels wide and cannot be hit reliably.** Each
  edge carries a transparent stroke of about twelve pixels as its hit target,
  under the visible one. Without it the feature reads as broken.
- The blocked task's own bar keeps its indicator until the last blocker goes.
- Removing a link is undoable — it is a create with an inverse.
- ⚠️ **Hover is mouse-only, so the keyboard path is the panel — and it ALREADY
  EXISTS.** *(Corrected 2026-09-01, during the build. The line here said each
  row "gains" a remove control.)* `RelationsBlock` renders every relation with an
  `Unlink` button, per-row pending state and a per-row failure message.
  `relations` returns links in BOTH directions, and `SECTIONS` already draws
  "Blocked by" from them. So the accessible half was complete before this
  ticket, and the slice is the timeline affordance alone.
- 📌 **The delete route takes either end.** `delete_link` matches
  `source_task_id = :tid OR target_task_id = :tid`. So the id in the path is a
  visibility check, not a direction.

**Done when:** an edge is removable from the timeline and from the panel. The
hit area is the wide stroke. Undo restores the link. The blocked indicator
recomputes with no reload.
**Gate:** AGENT-SAFE.

#### 9.12.6 Teamspaces — a space with members · ⏸️ PARKED

⚠️ **PARKED BY THE OWNER, 2026-09-01, and the reason is the useful part.**
*"We will park for later when we actually have divisions and teams access.
Right now we don't have that."*

So the blocker is not the design and not the gate question below. **There is no
second team to scope anything to.** A members tab on a one-team workspace is a
list with one name on it, and the grant it writes changes who sees what for
nobody.

**The trigger that un-parks it:** a second team, division, or any group that
should see less than the whole workspace. When that exists, the design below
stands as written and the gate question is the only thing owed first.

📌 **This park costs nothing.** The section below records the design, it settles
the collision with D49 and D12, and `pm_project_grants` already carries the
rows. This is a surface that waits for a reason, not a feature that waits for a
decision.

---

**The design, kept intact below.**

**The owner chose: give the existing Space tier membership.** Not a revival of
Centers, and not a new level. Recorded here because the two rejected shapes both
touch decisions already taken.

**The design, in one line: a teamspace member IS a grant on that space, shown as
a person instead of as a rule.** `pm_project_grants` is the table. D12's
vocabulary is unchanged. What is new is a face for it.

Why that is the whole feature: a grant on a space already cascades to the
subtree. That cascade IS "everyone on this team can see this team's work". The
member list is a projection of rows that exist.

- Space Settings gains a **Members** tab, beside the identity fields migration
  194 added.
- The space row in the rail shows member faces, capped, with a count.
- Adding a member writes one grant row. Removing one deletes it.
- The grant's role stays the grant's role. This adds no permission axis.

⚠️ **One question for the owner before dispatch.** CLAUDE.md §3.2 gates
member and role writes. Adding an EXISTING org member to a space is a
visibility act, and `GET /nodes/{id}/grants` already reads these rows. The
build needs the owner to confirm two things. Writing a space grant is
AGENT-SAFE. Inviting a NEW person from this surface stays out of scope.

**Done when:** a space lists its members. An org member is added and removed.
`GET /nodes/{id}/grants` shows the change. A member added to a space reads the
subtree and nothing outside it.

That last clause is the real test. It belongs in the tenancy suite, and it runs
against a real database (R8).
**Gate:** OWNER-GATE until the question above is answered, AGENT-SAFE after.

#### 9.12.7 Analytics — four questions, four slices

**The owner asked for all four.** They are built in this order, because each
later one needs a longer history than the one before.

The scope selector reuses the node summary's own scoping — the selected
subtree, or the portfolio. Every number is a SERVER aggregate.

⚠️ **Never compute a metric in the browser over the task list.** That list is
paginated. A count taken from it is a count of one page, and it will look
plausible and be wrong.

**(a) Where is work stuck?** Age in current status, banded. Blocked tasks with
an open blocker, read from `pm_task_links`. Overdue by project.

**(b) Who is overloaded?** Open tasks per assignee, split overdue / this week /
later. Unassigned is a bar, not a gap — it is usually the real finding.

**(c) Are we getting faster?** Throughput per week, and cycle time from first
`in_progress` to `done`.

⚠️ **This one needs history, and the history already exists.** `pm_activities`
is the timeline spine and status changes are activities (§3.8). So cycle time is
derivable with no new event table. The query walks activities and MUST be
bounded by period and by scope, or it reads the whole spine.

**(d) What did we finish?** Completed in a period, by project. This is also the
body of the weekly report in §9.12.8, so its shape is decided here.

**Done when:** each slice adds one endpoint under `/projects/analytics/`. Each
answers for a subtree and for the portfolio. Each is covered against a real
database (R8). No metric is computed client-side. Charts use the categorical
ramp through `src/lib/categorical.ts`, never a raw palette class.
**Gate:** AGENT-SAFE.

**The Forecast's capacity rules live in `projects_ai_chat.md` §17** (S11,
2026-09-26). Members see the name "Forecast". The route and the key stay
`outlook`.

**Since 2026-09-29 (§9 Q14), the Reports app of `projects_reports.md` shows
this analytics.** Its Overview is what the Analytics app was. That spec owns
the surface, and this section still owns the four reads.

#### 9.12.8 Reporting — analytics, rendered and sent (owner decision, 2026-08-31)

**The owner drew the line: analytics is what you look at, a report is what gets
delivered.** So this is built ON §9.12.7 and after it. A report with no
analytics behind it would mint a second set of numbers, and two sets of numbers
disagree.

**Since 2026-09-29 (§9 Q14 of `projects_reports.md`), one Reports app holds
both.** Overview is what you look at, and a saved report is what you deliver.
That spec owns the surface.

A report is a saved definition: scope, period, sections, recipients, schedule.
`pm_views` is the precedent for a saved definition, and `pm_reports` follows its
shape.

- **Render first, deliver second.** Slice 1 renders a report in the app from a
  saved definition. It is useful alone, and it is how the content gets reviewed
  before anything sends.
- **Delivery uses the ONE outbound email seam.** `src/lib/emailOtp.ts` gives
  `resendSender` and `emailOtpFrom`. AGENTS.md rule 4 — import them. A second
  transport puts a second bearer mint in the route tree, and
  `gateway.test.ts`'s allow-list refuses it by name.
- ⚠️ **A report email carries no colour.** Email renders outside the theme, so a
  hex value there can never follow the org's look. `inviteEmail.test.ts` fences
  this already.
- **The schedule is owner-gated to arm.** A job that emails people on a timer is
  an outward act. Build it dark, default off.

**Done when:** a definition saves, renders in-app, and renders to an email body
with no colour. The scheduled send exists behind a flag that is off.
**Gate:** AGENT-SAFE to build. OWNER-GATE to arm the schedule.

#### 9.12.9 Follow-ups — a nudge on what you are waiting for (owner decision)

**The owner's shape: you are blocked on somebody, so you set a date, and it
comes back to you.**

⚠️ **It has two halves and they live in different places.** My reminder is mine,
and a nudge to another person is shared. Putting both in one place gets one of
them wrong.

- **The reminder** is per-member, so it belongs on `pm_task_personal` — the
  overlay that already holds `defer`. Two nullable columns: the date, and who
  is being waited on.
- **The nudge** is a notification to that person, through the notification path
  that exists. It is optional and off by default. A follow-up that always pings
  somebody is a tool people stop using.
- **The surface** is the triage rail, which exists. A `Waiting on` section lists
  what is due to come back, and what has.
- When the date arrives the task surfaces in the member's own lens. It does not
  change the task's status, because the status is the team's and the follow-up
  is mine.

**Done when:** a follow-up sets from the task menu. The task returns on its
date, in the rail and in the personal lens. An optional nudge notifies the
named person once. The task's shared status never changes.
**Gate:** AGENT-SAFE.

#### 9.12.10 Assign to AI — PARKED by the owner, 2026-08-31

The owner listed "Assign to AI / Execute / Waiting For / Active when enough
context for the task". The owner then set the shape questions aside twice in one
session. It is recorded here unplanned, so it is not lost and not half-designed.

**What it needs before anybody builds it, and why each blocks:**

1. **Are `Waiting For` and `Active` statuses, or a second track?** They read as
   statuses, and `pm_task_statuses` already owns that vocabulary. The answer
   decides whether this is a data change or a new column.
2. **How much may the AI do alone?** Draft for approval, or act. An outward act
   cannot be taken back, and Approvals already exists as the surface for one.
3. ⚠️ **It costs money, and the price is not set.** H-42 says the AI rate card
   is unpriced and the spend gate is not flipped. Work dispatched to an AI
   spends credits, so this feature cannot be armed before that.

`agent_dispatch.py` exists, and §6.4 already records that assignment is
dispatch. The seam is there. The product shape is not.

The seam is dark. `PROJECTS_AGENT_DISPATCH` is OFF by default, and the flip
is the owner's (§6.4, `work_plan.md` §6.1). The flip waits on this section and
on H-240.

**Status, 2026-11-07:** this change closes H-240. A dispatched run acts for
the member who assigned the task (§6.4). The flip now waits on this section and on H-444.

**Owner decision, 2026-12-01 (H-444 gaps 4 and 3, task 4692, answer 88bdf55e).**
The owner chose option (a) with Draft. This answers question 2 above for a dispatched run.

- **Read reach (gap 4).** A dispatched run reads only the assigned task and the
  project tree of that task. It reads no personal project of the assigner and no
  task that an email grant alone shows. Spec §6.4 holds the code rule.
- **Writes (gap 3).** A dispatched run writes nothing by itself. Each write
  becomes an approval for the assigner on the Approvals surface. The write runs
  only after the assigner approves it.
- **Fences.** The R8 tests of task 4692 hold the read rule. The R8 tests of
  task 4695 hold the write rule. The flag `PROJECTS_AGENT_DISPATCH` stays OFF
  until both pass and the owner flips it.

#### 9.12.11 The order, and why

| Wave | Items | Why here |
|---|---|---|
| 1 | Delete a dependency · watching filter | Small, independent, and each one changes what a member sees TODAY |
| 2 | Move dialog, then drag | One feature. The accessible path ships first |
| 3 | Project watching | ⏸️ Teamspace members PARKED 2026-09-01 — no second team to scope to yet (§9.12.6) |
| 4 | Analytics (a) → (b) → (c) → (d), and status groups beside them | Each later metric needs more history. Status groups shares their vocabulary, and §9.12.3 explains why it waits |
| 5 | Reporting | Renders what wave 4 computes |
| 6 | Follow-ups | Independent, and it pairs with a parked feature |
| — | Assign to AI | Parked. §9.12.10 |

#### 9.12.12 Verification

Run from the repo root, with a database up. R8 matters here: with no database,
843 tests SKIP and the run still reads green.

```
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_projects_filters.py tests/unit/test_projects_tree.py
uv run pytest tests/unit/test_tenant_coverage.py
```

In `workbench/control_plane`:

```
npx tsc --noEmit
npx vitest run
npx vitest run src/lib/theme/
```

Then do the check no test in this tree makes (`DESIGN_SYSTEM.md` §8). Look at
each new surface in light mode, at compact density, and under a changed
accent.

### 9.13 WS-27bl — moving a task, and carrying its meaning with it (minted 2026-09-19, owner directive)

**Owner directive, 2026-09-19:** *"I want to be able to move tasks between
projects and sub-projects and spaces … take into consideration the mapping of
the statuses or custom parameters or fields of that particular task to the new
project or space … We should also be able to do this in bulk. But in the case of
bulk transfer, we have to only be allowed to move from one project to another
one project … so that the mapping can be common for all the tasks."*

🟢 AGENT-SAFE. **No migration.** Every column this needs exists.

#### 9.13.1 The audit — the hard half is already built

Measured against `3ef3afac`, 2026-09-19.

| Anchor | Finding |
|---|---|
| Single-task move | **Already works.** `PATCH /projects/tasks/{id}` with `project_id` (`tasks.py`) refuses a folder, guards privacy, remaps the status, checks the destination's REQUIRED fields before any write, restamps `root_project_id` and reallocates `task_number`. |
| The mapping primitive | **Already written.** `remap_task_statuses(mapping=…)` takes an explicit old→new map and says in its own docstring it is *"the answer a human gave in the mapping card"*. **That card was never built.** |
| The automatic rule | `_REMAP_TARGET_SQL` — name, then category, then any non-triage lane. Three steps, in that order. |
| Any UI | **None.** `taskMenu.ts` offers Open, Copy link, Select and Change status. A task can be moved only by calling the API. |
| Bulk move | **Refused.** `bulk.validate_patch` allows `PATCHABLE_FIELDS` plus `status`; `project_id` is not in either. |
| 🔴 `type_id` on a cross-root move | **NOT remapped, and this is a defect.** Types are root-scoped (`vocabulary_scope`), so a moved task keeps an id from the source root's registry and points at nothing. |
| Custom values with no destination field | **Silently kept.** `apply_values` validates the PATCH against the destination's definitions; the task's EXISTING values are merged in untouched, so they survive as orphans no screen can show. |

So this ticket is mostly **surface plus two corrections**, not new machinery.

#### 9.13.2 The three decisions the owner took, 2026-09-19

- **D-PM-29 — an unmappable value is DROPPED, on the record.** The card offers
  destination fields of a compatible type. Anything left unmapped is dropped,
  the drop is named in the confirmation **before** the member agrees, and the
  old value is written to the task timeline. Keeping it as a hidden orphan was
  rejected: invisible data that reappears on a later move is worse than a
  recorded loss. Refusing the move was rejected too — a value that no longer
  applies in the destination is the ordinary case.
- **D-PM-30 — a bulk move is a SELECTION that shares one source project.** Not
  "every task in the project". The Move action refuses a selection spanning two
  sources and names the offenders. One source means one mapping, which is the
  owner's whole reason for the constraint.
- **D-PM-31 — the mapping is auto-filled, shown, and adjustable.** `_REMAP_TARGET_SQL`
  already resolves a good answer; the card shows what it resolved to, with a
  per-row override. A silent auto-map was rejected: a wrong lane is then found
  by somebody else, on a board, later.

**D-PM-32 — a stopped project leaves the REPORTS; a paused one does not.**
`DECISION (2026-09-19, owner-ruled.)` Two rulings in one, and the first supersedes half of
D-PM-26.

**(a) Stopping writes nothing.** *"Stopping a project does not change its status, so the
status of those individual tasks remains the same as before. Only the project gets stopped."*
D-PM-26's derive-never-write rule was always right; its tail — the offer to bulk-close open
tasks on Stop — is withdrawn outright. A task in a stopped project keeps the lane it was in,
so resuming needs no stash column and no reconstruction. **H-119, which asked which lane a
stop should close into, is dissolved rather than answered: there is no close.**

**(b) A stopped project's work leaves the reports. A paused project's work stays.** The owner
asked for stopped and left the rest to judgement. The line is **abandoned, not idle**:

| State | In reports? | Why |
|---|---|---|
| `active` | yes | — |
| `queued` | **yes** | Planned but not started. A forecast that cannot see the queue is not a forecast. |
| `on_hold` (Paused) | **yes** | ⚠️ Stalled, not abandoned. **Hiding paused work is how a quarter of it goes missing** — the report is the only place anybody would notice it had stopped moving. |
| `stopped` | **no** | Not happening. Counting it as overload or as stuck is noise in every metric. |
| `archived` | no | Already excluded everywhere by `archived_at`. |

⚠️ **This needs a SECOND predicate, and that is not a duplicate vocabulary.**
`runnable_project_clause` (`status = 'active'`) answers *"may automation ACT here"* — and the
answer for a paused project is no: no recurrence spawn, no agent dispatch. The new
`reportable_project_clause` answers *"does this work COUNT"* — and for a paused project the
answer is yes. A single predicate cannot say both, and collapsing them would either dispatch
agents into paused work or hide it from the only surface that would reveal the stall. The two
are documented against each other at both definitions, and CLAUDE.md §5 is satisfied by them
answering different questions rather than by there being one.

**Scope: the OPEN-WORK reads, not the historical ones.** `/analytics/stuck`, `/analytics/load`,
`/analytics/outlook` and the weekly report's open section. Each builds a predicate the code
calls `open_where`, and each now carries the clause.

⚠️ **`/analytics/throughput`, `/analytics/finished` and the weekly report's `past_where` keep
a stopped project's finished work, on purpose.** These describe the past. The tree already
takes this position for archiving — "an archive sweep in September must not empty July" — and
a stop is the same shape: it must not retroactively change a number we have already sent.
"Does not appear in any report" means the work nobody is going to do, not the work already
done. Reverse this and every past week's velocity moves when somebody stops a project.

**Opening the stopped project itself still shows its tasks** — otherwise nobody could review
it or restart it, and the state would be a trapdoor.

**Fence (R7).** `tests/unit/test_projects_reportable_reports.py`. It seeds a stopped, a
paused, a queued and an active project plus an ACTIVE child of the stopped one, then asserts
which tasks the clause returns. R8 binds it: it runs against the real ladder database, not a
fake. It also carries a SOURCE SCAN over every `open_where` assignment, because the defect
this decision shipped was a missing call site — the clause reached one read of five
while every test passed — and no behavioural test can see the read somebody adds next.

#### 9.13.3 Slice 1 — the mechanism 🟢

> **Done when:**
> * `POST /projects/tasks/move/preview` answers, for `{task_ids, destination_project_id}`,
>   what the move WOULD do: the resolved status map, the resolved field map, the
>   values that would be dropped, the tags the destination does not register,
>   the task type that would be lost, and the destination's required fields the
>   selection does not satisfy. **It writes nothing.**
> * `POST /projects/tasks/move` applies it, taking `status_map` and `field_map`
>   explicitly. ⚠️ **The map is applied FIRST and the automatic rule sweeps what
>   it did not cover**, which is `remap_task_statuses`'s existing ordering and
>   its reason: a card built from stale counts must not leave a task behind.
> * **One transaction.** Partial application is the worst outcome available —
>   `bulk.py` already argues this, and a half-moved selection is worse than a
>   half-applied edit because the tasks are now in two places.
> * **A selection spanning two source projects is a 422 that NAMES them.**
>   (D-PM-30.) A count alone does not tell the member which tasks to deselect.
> * 🔴 **`type_id` is remapped by name into the destination root's registry, and
>   cleared when there is no match.** This is the §9.13.1 defect and it is fixed
>   in this slice, because the move is what creates the dangling id.
> * 🔴 **A hand-supplied `field_map` may not send two source keys to one target.**
>   `choose_field_map` runs the caller's entries through the same `claim_target`
>   rule that `resolve_field_map` uses, and refuses the pair with a 422 that names
>   both keys and the target (H-129, done 2026-11-23).
> * Every drop, every status change and every type change is one `pm_activities`
>   row on the task, so a move is legible afterwards. The old `task_number` is
>   already recorded; this joins it.
> * **`MAX_BULK` is reused, not re-declared** (CLAUDE.md §5).
> * 🔴 **Every guard the single-task path calls, this one calls too.**
>   `assert_move_keeps_privacy` (team → personal strips every grant holder),
>   `assert_required_fields_present` (migration 192) and `require_status_in_project`
>   (a caller-supplied lane must belong to the destination). A bulk path that
>   lands what the narrow path refuses is two rules, not one.
> * 🔴 **The move writes the status the way `remap_task_statuses` does, NOT
>   through `apply_status_transition`.** This clause named that helper until
>   2026-09-20, and building against it killed the feature. It resolves the
>   lane owner from `task.project_id`, which is still the SOURCE inside the
>   move loop, so every cross-status-set move raised 422 and rolled back. It
>   also spawns recurrence successors, which a move must not do. The write
>   lane sets `completed_at` from the destination lane's category, which is
>   the one effect of that helper a move needs.
> * 🔴 **Two source fields may resolve to ONE destination field, and the
>   loser is a DROP rather than a silent overwrite.** `pm_custom_fields` is
>   unique on `(project_id, field_key)` alone, so two definitions may share a
>   name — which WS-27bj's org-wide ∪ root-local union makes ordinary. The
>   exact-key match wins; the other is reported.
> * **The preview returns the destination's own lanes.** Without them the
>   override dropdown has nothing to offer but the automatic answer, and
>   D-PM-31's "adjustable" is unreachable.
> * **R8** — the preview's resolution query is verified against a real Postgres,
>   not a fake. It is the query the whole feature's correctness rests on.
>
> **Gate:** AGENT-SAFE.

#### 9.13.4 Slice 2 — the card 🟢

> **Done when:**
> * `Move to…` is on the task row menu (`taskMenu.ts`) and on the bulk bar.
> * The dialog shows the destination picker, then the resolved mapping, then
>   what will be lost, then the button. ⚠️ **The losses are named before the
>   button, never in a toast afterwards** (D-PM-29).
> * ⚠️ **Every mapping table NAMES both ends** — "From: <source> (now)" and
>   "To: <destination> (after)" — for statuses AND for custom fields (owner
>   directive, 2026-09-19). An arrow alone leaves the reader to infer the
>   direction, on the one screen where reading it backwards silently rewrites
>   every task in the selection. The destination name resolves from the PICKED
>   node, never from the plan's id: the member chose it from that list, so it
>   is always resolvable, while an id may name a node the loaded tree does not
>   hold and the header would degrade to a bare "To".
> * **The field mapping is shown, not only its losses.** A member moving work
>   needs to see where a value LANDS as much as which ones vanish, and an
>   orphan is listed with an explicit "dropped" rather than omitted.
> * It uses `Modal`, `Button` and the promoted `ContextMenu`. No hand-rolled
>   dialog (WS-27ak).
> * ⚠️ **It is mounted where BOTH page returns render it** — `overlays`, not the
>   desktop return. `MoveDialog` is mounted in the desktop return alone and
>   opens nothing on a phone (**H-120**); this must not repeat it.

#### 9.13.5 Not in this ticket

Moving a task into a **personal** project beyond what `assert_move_keeps_privacy`
already allows. Auto-creating a missing tag or field in the destination — that is
a write to a shared vocabulary, taken as a side effect of one member's move, and
it needs its own decision. Moving a task and its **subtree** as one act:
`parent_task_id` is its own axis and §9.13 does not touch it.

### 9.14 WS-27bm — the AI chat (minted 2026-09-22, owner directive)

**The owning spec is `specs/projects_ai_chat.md`.** It is its own file because
it binds three seams outside this app: the chat component, the confirmation
card and the agent registry. This section is the pointer, so a reader of §9
finds it.

In one line: a rail over the shared `AgentChat`, pinned to a new
`projects-assistant` agent whose tools call these routes **as the acting
member**. The route's rule is the one authority. Every write shows a card.
The chat cannot hard-delete a project or a task until WS-40 (D-PM-35).

**The `skill-projects` family §6.4 named is that spec's §4.1**, built in the
same package the assigned-agent path will use. §6.4's permission intersection
belongs to the dispatch path, which runs as `agent:<name>`. The chat path runs
as the member.

**S1 (the reads) and S2 (the fifteen daily writes) built 2026-09-22.** The
manifest covers all 121 routes. S2b, S3, S4 and S5 are open. See
`projects_ai_chat.md` §10. D-PM-36 landed with S2: `X-Actor-Via` on a request
puts `meta.via` on the activity row `record_activity` writes.

---

## 10. Verification

⚠️ Never `uv run pytest tests/unit/` bare — whole-directory collection hangs on the
Windows box against the live DB. **Name the files.**

```bash
uv run pytest tests/unit/test_projects_routes.py tests/unit/test_projects_grants.py \
              tests/unit/test_projects_migration.py \
              tests/unit/test_projects_import_mapping.py \
              tests/unit/test_projects_personal.py \
              tests/unit/test_gtd_retirement_plan.py \
              tests/unit/test_org_access_control.py tests/unit/test_org_access_enforcement.py
cd workbench/control_plane && npx tsc --noEmit && npm test
```

*(Corrected 2026-08-10, found by S5 while running this block: it named
`test_projects_sync.py` and `test_projects_personal_mirror.py`, **neither of
which exists** — the second is `test_projects_personal.py`, and the first never
landed under that name. A verification command that names a missing file makes
pytest exit non-zero before running anything, so anyone who pasted this block
saw a red run that had nothing to do with their change — and anyone who "fixed"
it by deleting the offending path silently dropped real coverage.)*

House style applies: hermetic route tests (fake session, monkeypatch the DB seam on the
SUT submodule), the migration asserted idempotent **statically** over its text, cascade
claims checked against `tests/unit/_schema_cascade.py`'s derived FK graph (the N8 lesson:
never report a destroyed row as kept), and mutants for each new guard measured red and
reverted byte-identical.

---

## 11. ClickUp parity — the measured gap, and how it gets closed

> **Added 2026-08-06** against the owner's standing requirement: *"I want to be able to do
> everything that I was doing from ClickUp and more."* WS-27g retires ClickUp, and it cannot
> honestly be called until this list is short. **Measured against the built tree** (twelve
> `pm_*` tables, 34 endpoints) rather than recalled — every "have" below is a table or a
> route that exists today.

### 11.1 What is already there

Hierarchy (departments → projects → subprojects → tasks → subtasks, two self-FKs) ·
statuses-as-data with a semantic category · task types · assignees in one vocabulary for
people **and** agents · comments and a single activity timeline **with field-level revert** ·
`blocks | relates_to | duplicates` links · per-view fractional ordering · board and list
surfaces · the personal lens · grant scoping with Center projections · the ClickUp importer ·
a `pm_task` automation node and assignment→agent dispatch.

Several of those ClickUp does **not** have — revert, agents as assignees, per-Center
projections of one board. That is the "and more" half, and it is already true.

### 11.2 What is missing, in the order it hurts

Ordered by *what stops somebody using this instead of ClickUp on a Monday*, not by how
interesting it is to build.

| # | Gap | Why it blocks | Ticket |
|---|---|---|---|
| 1 | ~~**Attachments**~~ | — | **WS-27i ✅ BUILT 2026-08-06** |
| 2 | ~~**Notifications + @mentions**~~ | — | **WS-27j ✅ BUILT 2026-08-07** |
| 3 | ~~**Filters, grouping and saved views**~~ | — | **WS-27k ✅ BUILT 2026-08-07** |
| 4 | ~~**Custom fields**~~ | — | **WS-27l ✅ BUILT 2026-08-07** |
| 5 | ~~**Tags**~~ | — | **WS-27m ✅ BUILT 2026-08-07** |
| 6 | ~~**Bulk edit / multi-select**~~ | — | **WS-27n ✅ BUILT 2026-08-07 · unblocks g** |
| 7 | ~~**Recurring tasks**~~ | — | **WS-27o ✅ BUILT 2026-08-07** |
| 8 | ~~**Dependency and subtask UI**~~ | — | **WS-27p ✅ BUILT 2026-08-07** |
| 9a | ~~**Calendar view**~~ | — | **WS-27q ✅ BUILT 2026-08-08** |
| 9b | **Timeline view** (Gantt bars on a date axis) | The calendar answers *what is due when*; it cannot answer *what runs alongside what*, which is the question a multi-month project asks | **WS-27t** |
| 10 | ~~**Global task search**~~ | — | **WS-27r ✅ BUILT 2026-08-08** |
| 11 | ~~**The card looks nothing like /tasks'**~~ | — | **WS-27s ✅ BUILT 2026-08-07** |
| 12 | **Dependencies cannot be drawn** | `blocks` exists and is cycle-guarded, but wiring one means a dropdown and a task number in a panel — Jira and ClickUp make it a drag between two bars | **WS-27t** |

**Deliberately NOT on this list:** sprints (a stated non-goal, §1, **reversed 2026-11-08 by D195, see §13**), and time tracking and
checklists (Paca moved both out of core into plugins — the growth path is subtraction). If
any is wanted, it is a decision to record, not an omission to fix.

~~and Gantt~~ — **REVERSED 2026-08-08, owner-asked.** Kept struck rather than deleted
because the reversal is the interesting part: the original note treated Gantt as decoration,
which is true of the *chart* and false of the thing the owner actually asked for — a surface
where a dependency is DRAWN rather than typed. `pm_task_links` has been cycle-guarded since
WS-27p and reachable only through a dropdown and a task number; the chart is the gesture's
excuse to exist. Recorded as it should have been: a decision, in **D-PM-11** and
**D-PM-12**, with a ticket (**WS-27t**) that does not start until D-PM-12 is answered.

### 11.3 Sequencing, and the one dependency that matters

**WS-27n (bulk edit) gates WS-27g — and as of 2026-08-07 it is built (§11.11), so this
dependency is satisfied.** The cutover imports a real workspace, and an import that cannot be
re-triaged in bulk is an import somebody abandons halfway — leaving two live systems, which is
the exact state the retirement exists to end. It was built before the cutover, as required.
WS-27g itself remains 🔴 OWNER-GATE for its own reasons (§6), which this does not change.

**1 → 2 → 3 are the daily-use tier** and should go first as a block: a member who can
attach a file, hear about an assignment, and filter their board can run a day here. 4-5
(custom fields, tags) are the *modelling* tier — they change what a task can say. 6-10 are
reach.

Every one is 🟢 **AGENT-SAFE** to build. The gates stay where they already are: running the
importer against production, confirming a Space→Center mapping, and the WS-27g cutover are
owner acts (`work_plan.md` §6), and nothing in §11 changes that.

### 11.4 WS-27i — attachments (built 2026-08-06)

Migration `150_projects_attachments.sql`, `routes/projects/attachments.py`, the Files
section of the task panel. 25 hermetic cases, 10 mutants red.

**One file store, not two.** `gtd_attachments` already IS Paca's "central files registry"
(research §2.7) — owner, name, mime, size, path — so the bytes and the upload rules are
**imported** from the capture flow rather than copied. A second table with a second storage
directory would have meant two places to back up, two size limits to keep in step and two
answers to "is this extension allowed".

**What differs is who may READ, and that is the entire reason for the join.**
`gtd_attachments` is owner-scoped end to end; `pm_task_attachments` makes a file readable by
anyone who can see a task it hangs off. Two consequences, both security properties rather
than conveniences:

- **There is no attach-by-id endpoint.** Upload and attach are one call. A caller who could
  name an arbitrary `attachment_id` could attach somebody else's private capture to a task
  they own and read it back — privilege escalation dressed as a feature.
- **A personal capture stays unreachable here**, because it has no join row.

Detaching **keeps the bytes**: the same file may hang off another task, and deleting the row
from under it would turn one person's tidy-up into somebody else's broken link. Detaching
something already gone is a no-op, not a 404 (Paca's lenient-removes lesson, research §6).

**A bug caught before it shipped:** the projects BFF proxy re-serialised every POST as JSON.
A multipart upload would have failed `req.json()`, fallen into the `catch(() => ({}))`, and
reached the gateway **with no file at all — while still answering 201**. The proxy now passes
a non-JSON body through byte-for-byte. `workflows_app.md` §3.3b documents the identical trap
for HMAC-signed webhook bodies; this was that trap on the upload path.

**A test that was asserting the wrong thing:** the first traversal test checked the file's
path on disk, which is safe *by construction* (`<uuid><suffix>` — the supplied name never
reaches it), so a mutant removing `_safe_name` entirely survived. What that function actually
protects is the **stored name**, which is echoed into the descriptor, rendered in the UI, and
handed to `FileResponse(filename=…)` — i.e. into a `Content-Disposition` header, where
separators, quotes and newlines matter. Both properties are now asserted separately.

### 11.5 WS-27j — notifications and @mentions (built 2026-08-07)

Migration `152_projects_notifications.sql`, `routes/projects/notifications.py`, the bell in
the Projects header, the mention picker in the comment box. 39 hermetic + 27 vitest cases,
10 mutants red.

**Three rules decide who hears, and each one is the whole reason for a rule.**

1. **Never the actor.** A bell that pings you about your own click is a bell people mute,
   and a muted bell notifies nobody about anything.
2. **Never an agent.** Agents are handed work by the WS-27f dispatch sink, which starts a
   run. A row addressed to `agent:<name>` would sit unread forever and inflate a badge
   nobody could clear. Enforced in Python **and** by a CHECK, because a row that reached the
   table another way would still be wrong.
3. **Never somebody who cannot open it.** This is the security property. A notification
   carries the task's title, so delivering one outside the project's grant closure leaks
   that title and lands the recipient on a 404. The comment still posts; the response names
   who was skipped, and the UI says so — silently dropping a mention would leave the author
   believing a colleague was pulled in.

**Rule 3 needed new machinery, and the machinery is the point.** `resolve_visibility` reads
a `UserContext`; the recipient of a mention has no request in flight. `resolve_visibility_for`
answers for a third party by reading the same tables `/auth/me` reads and handing them to the
**real** `build_access`, so a wildcard grant (`*`, `data:*`) and an allow/deny override
resolve identically on both paths. Re-deriving that precedence in SQL is how two answers to
"may they see this" start disagreeing.

**Written inside the transaction, not emitted on the bus.** `core.emit` swallows failures by
construction so a broken workflow can never fail a task edit — right for agent dispatch,
where a missed run is recoverable, and wrong here. An assignment that committed while its
notification did not is exactly the silent assignment this ticket closes.

**A mention is an ADDRESS, not a name.** Migration 148 dropped `UNIQUE(name)` on the argument
that two real people share one, so `@Priya` has no answer and guessing would ping the wrong
person about work that is not theirs. The picker inserts `@priya@fracktal.in` so nobody types
it; the browser's pattern is deliberately the same one the gateway parses, because a composer
that highlighted names the server ignores would promise notifications nobody receives.

**Audience is derived, not subscribed.** A comment reaches the task's assignees and its
author. A `pm_task_watchers` table is the fuller answer and is not this ticket — and this is
the set one would be seeded from, so nothing here has to be undone when it arrives.

**Two bugs found on the way in, both shipping at the time:**

- **Every project-task file upload was answering 422.** `core.ACTIVITY_TYPES` mirrors
  `pm_activities`'s CHECK by hand, and `record_activity` refuses an unknown type *before* the
  insert. Migration 150 added `attachment` to the database; the tuple was never updated. All
  25 attachment tests passed throughout, because they monkeypatch `record_activity` — the
  seam under test was mocked out. Fixed, with two tests that read the migrations rather than
  restating them: one asserting set equality with the CHECK, one grepping every
  `activity_type=` call site in the package.
- **`/projects?task=<id>` did nothing.** The People Center's "Open work" list has linked
  there since WS-28b and landed on an unchanged board, because the page never read the
  parameter. The bell needed the same entry point, so it is now wired.

### 11.6 WS-27b's missing UI — the import was unreachable (built 2026-08-07)

`routes/projects/import_clickup.py` shipped with WS-27b and **no way to call it
from the product**. The empty state read *"No projects yet. Create one, or
import a ClickUp workspace"* — naming an action that had no control anywhere in
the app. So a new install stayed empty, and the fastest route to real data was
a curl command.

`components/ImportClickUp.tsx` + `lib/importPlan.ts` close that. 18 vitest
cases, 3 mutants red.

**Three steps, and only the last one writes.** Preview (`/import/clickup/plan`)
reads the live tenant and lists every Space with its folders, lists, tasks and
people, plus the proposed Center and the evidence for it. Dry run
(`/import/clickup {dry_run:true}`) exercises the whole path — including the
Space→Folder→List flattening — and reports what it *would* create. Import is
the same call with the flag off, on a button that says "writes".

**The mapping is still the owner's act (D-PM-10), and the UI is built so it
stays one.** The suggestion is pre-filled and shown beside its confidence *in
words* — "a guess — check it" rather than `0.45`, because a bare number invites
acceptance without looking. A **confirmed** mapping always beats a fresh
suggestion, so re-running never silently re-maps a Space somebody already ruled
on; that is the mutant most worth having red.

**Unmapped Spaces are a notice, not a blocker**, matching the importer's own
behaviour: they import in full and stay reachable, and refusing them would make
the mapping a precondition of seeing the data you need to decide the mapping.

**`already_present` is reported, never hidden.** The upsert is idempotent and
re-running is the normal case; "0 created" with no mention of the 400 rows it
matched reads as a failure of the import rather than a success of the last one.

⚠️ The owner gate is unchanged and is now exactly one click: **building** this
was agent-safe, **pressing Import** is the owner's act, and no agent has run
either endpoint against production.

### 11.7 The Tasks-app mirror path (built 2026-08-07)

Owner-directed: *"just show up all the data that is there in the Tasks app
inside the Projects app"* — one department now, real departments later.

`POST /projects/import/from-tasks` + `routes/projects/import_tasks.py`. 43
hermetic cases, 7 mutants red.

**Why a second importer rather than a flag on the first.** `import_clickup.py`
talks to the live tenant: it needs a working token, spends LLM budget proposing
a Center per Space, and asks the owner to confirm a mapping *before* anything is
written. That is the right shape for the migration and the wrong shape for "show
me my work today" — being made to decide who may see what before you have seen
the data is backwards. This one reads `gtd_projects` and `gtd_items`, the
ClickUp mirror the Tasks app already holds, so there is no API call, no token,
no rate limit and no model spend, and it works when the connector is stale.

**One department, and the real ClickUp shape beneath it.** Everything lands
under a single root the caller names; below that, **Space → Folder → List** are
rebuilt as projects, each carrying its own `clickup_id` and `clickup_kind` —
the same flattening `import_clickup` performs, so both paths produce one shape.
Promoting a Space node to a root is how the department split happens later: one
`/move`, not a re-import.

⚠️ **The placement comes from `task_accounts.schema_cache->'hierarchy'`, not
from `gtd_projects.space_id`.** Migration 60 defines that column as LOCAL-only
and it is *always NULL* on the synced rows this importer reads.

**The root IS org-granted, and that is narrower than it sounds.** §11.6's
importer deliberately does not org-grant unmapped Spaces, because bulk-granting
a whole tenant is a large implicit decision. Here the caller named one
department and asked for their work inside it — the same act as
`tree.create_node`, which org-grants for exactly the reason a solo org must not
be locked out of the thing it just made.

**Four properties the tests pin, each a way this could quietly do harm:**

1. **Nothing outside `pm_*` is written.** The Tasks app's rows are the mirror
   and must survive untouched, or an import would damage the personal task
   manager it read from.
2. **Only `source <> 'LOCAL'` rows are read.** A personal capture is the
   member's own; publishing it to a shared board is a disclosure nobody asked
   for.
3. **The provider's own status names are kept**, mapped to our categories.
   Renaming somebody's "Backlog" to "To do" makes the board stop matching the
   tool it came from on day one.
4. **A task whose list did not come across is counted, not dropped.** "412
   imported" while 30 were silently skipped is a number that gets trusted and
   should not be.

**Three defects a real Postgres found that the hermetic suite could not.**
Run against a scratch database with the full migration set and a seeded mirror:

1. **`gtd_projects.space_id` is LOCAL-only.** The first version read it for the
   Space, so every import would have recorded `null` — a promise in the
   docstring, the commit message and the PR body that was never true.
2. **`pm_projects` has no `clickup_snapshot` column** (only `pm_tasks` does).
   The first real click on "Bring it all in" would have answered 500. A fake DB
   accepts any column; Postgres does not. This shipped in #393 and was fixed
   before anybody pressed the button.
3. **The preview under-counted.** It reported 4 projects where the run then
   created 7, because Space and Folder nodes were only tallied on the write
   path — a number somebody would have read out loud during a demo.

Verified end to end afterwards: the tree comes out
`Fracktal Works / Engineering [space] / Hardware [folder] / Enclosure [list]`,
statuses keep their ClickUp names, assignee emails lowercase, a LOCAL capture
("Buy milk") stays out, `gtd_*` is untouched, and a re-run reports
`created: 0, already_present: 4`.

**A gap mutation testing found, worth recording.** Deleting `dry_run` from the
write guards left every test green: on a *first* dry run `_root_department`
returns `None`, so `root_id is None` blocks the write and the `dry_run` check
beside it never has to do anything. On a **second** dry run the department
already exists and its id comes back regardless — and the projects resolve too —
leaving `dry_run` as the only thing between a preview and a write. That is the
realistic case (preview → import → preview again), and it now has its own test.

### 11.8 WS-27k — filters, grouping and saved views (built 2026-08-07)

*"My open bugs in Ops, grouped by assignee"* is the sentence §11.2 used to name the gap. It
is now typeable: `routes/projects/filters.py`, `lib/grouping.ts`, `components/FilterBar.tsx`,
with the board and the list both drawing whatever `groupTasks` returned. 34 hermetic + 24
vitest cases, 13 mutants red, and 23 checks run against a real Postgres.

**One filter builder, shared by the endpoint and by saved views.** A saved view is nothing
but a stored set of these filters. Two implementations would drift, and a *saved* view that
shows a different set of tasks than the same filters typed by hand is the one thing it may
not do — so `build_task_filters` is a pure function that both paths call, and the test that
says so compares the two outputs directly.

**Every filter is a WHERE clause.** Pagination happens in SQL. A filter applied in Python
after `LIMIT` returns short pages, and *"page 2 is empty but there are 40 more"* is the kind
of bug people work around for months instead of reporting.

**`overdue` means past due AND still open.** A finished task with a past due date is not
overdue, it is done. Colouring it red forever is how a board teaches people to ignore red.

**An unknown status category is a 422, not an empty board.** A client filtering on
`in-progress` (hyphen) would otherwise see nothing and conclude the project is empty. The
error names the five real categories, which is the whole difference between a typo that takes
five seconds and one that takes an afternoon.

**An unknown config *key* is dropped; an unknown *value* falls back.** Those are different
failures. A view is a saved preference written by an older client, so refusing to open one
because it carries a key this version has never heard of would turn every deploy into a
migration of everybody's saved views. A bad `group_by`, on the other hand, still has to
render something, and `status` is the board's own axis rather than a guess.

**A task with two assignees appears in BOTH columns.** It is both people's work; picking one
arbitrarily hides it from the other. The consequence is that group sizes sum to more than the
task count, which is why the header counts tasks.

**Empty status lanes are kept; every other grouping drops empties.** A board missing its "In
progress" column reads as *"this project has no in-progress state"*, not *"nothing is in
progress"*. There is no equivalent meaning to an "assignees with nothing assigned" column.

**Dragging is offered only when the columns are statuses.** A drop writes the field the
columns represent, and status is the one that is a plain `PATCH status_id` — assignees are a
separate PUT, priority is an integer, and moving a task between projects crosses a grant
boundary. A card that can be dragged into a column which cannot accept it, and snaps back, is
worse than a column that is honestly static.

**`toConfig` is deliberately not `toQuery`.** A query string carries only text, so `toQuery`
writes `"true"`; a config is JSON and keeps a boolean a boolean. `fromConfig` refuses a string
where a toggle belongs — a hand-edited `"false"` must not read as on — so a view built from
query shape would come back with every toggle silently cleared. That round trip is a test.

**The project's order-bearing board is withheld from the chips.** `tree.py` seeds two views
per project, and the `board` one owns every `pm_view_task_positions` row. Offering its ✕
would offer to delete every hand-arranged position on the project. Saved views sit at
position 300, above the seeded pair, so `orderBearingView` — one function, used by both the
drag handler and the delete guard — keeps answering the seeded board.

**A fifth live bug, found the same way as the previous four.** `due_before` was
`t.due_at < CAST(:due_before AS timestamptz)` with the string straight off the query string.
asyncpg infers the parameter's type *from that cast* and then refuses to encode a `str`, so
the query never reached the database and **`?due_before=…` answered 500** — while the
hermetic fake, which agrees with whatever SQL it is handed, stayed green. `parse_when` now
parses on this side and binds a real `datetime`, an unparseable value is a 422 that says what
was expected, and a naive value is read as UTC rather than inheriting the connection's
TimeZone. Two tests: one on the bound value's *type*, one refusing any `CAST(:param AS
timestamp…)` anywhere in the builder, so the next `after=` filter written the obvious way
fails in CI instead of in production.

### 11.9 WS-27l — custom fields (built 2026-08-07)

ClickUp's signature feature, and the fourth row of the parity backlog. Migration
`155_projects_custom_fields.sql`, `routes/projects/custom_fields.py`, `lib/customFields.ts`,
a field block in the task panel and a manager dialog behind **Fields** in the header. 47
hermetic + 36 vitest cases, 23 mutants red, 35 checks against a real Postgres.

The shape is the one §5's non-goals recorded as the additive path: **definitions in a table,
values denormalised onto the task as JSONB keyed by `field_key`.**

**Why not a row per (task, field).** That is the textbook EAV answer and it costs a join per
field on every board paint — five custom fields across two hundred imported tasks is a
thousand rows to gather and re-pivot, per render. The JSONB column arrives with the task for
free, which is what makes the denormalisation worth its cost.

**What the denormalisation costs, stated rather than discovered.** A value is not
referentially tied to its definition, so the *database* cannot stop a key no definition owns
from being written. That guarantee moves into Python, and it is why the validation is the
feature rather than a formality:

* **An unknown key is a 422**, not a silent drop. A typo that no-ops looks exactly like a
  save, and the sender finds out weeks later.
* **A patch MERGES.** A client that knows about three of five fields must not wipe the other
  two by sending what it knows — and an older client, or an automation written before a field
  existed, is precisely that client.
* **An explicit `null` CLEARS the key**, removing it rather than storing a null. It is the
  only way to express "unset this", and a stored null would make "never filled in" and
  "deliberately emptied" the same value in every filter downstream.
* **`true` is not the number 1.** `isinstance(True, int)` is True in Python, so a number
  branch reached before the boolean one accepts both, in both directions. The coercers are
  one-per-type in a dispatch dict specifically so that ordering cannot be undone by accident.

**A create checks a value as a PATCH does** (2026-10-06). The WS-46 P6 build (PR #677) found
that `POST /projects/tasks` stored `custom_fields` with no check. Now the create calls
`apply_values` against the definitions of the task's root. The call runs in the transaction
of the insert, and a bad value gets the 422 of the PATCH. The create does not check a required
field, because migration 192 makes that field a gate on the move. The fence is
`tests/unit/test_projects_create_custom_values.py`.

**The deliberate departure from Paca: deleting a definition strips its values.** Paca's
research notes record "deleting a definition does not clean task data" as an accepted cost
(§2.3). It is not accepted here. A key left behind in the JSONB is invisible — no definition
means no column, no form row, no filter — right up until somebody creates a field with the
same name, and then every old value resurfaces carrying the new meaning. The count of tasks
cleared is reported (R7/R8), for the same reason `delete_view` reports its cascade.

**Two things a definition may not change once values exist**, both because the stored values
would stop meaning what they say: **`field_key` is never editable** — it is the identity
every value is filed under, and changing it orphans the lot in one statement — and
**`field_type` is refused with a 409 naming the count**, because "Customer" going from text to
select cannot re-interpret what is already written. Dropping a *select option* some task still
holds is refused the same way; adding one is free. The UI shows the derived key while the name
is still being typed, since that is the last moment anybody can change it.

**Custom fields are revertible, which makes them first-class.** `patch_task` folds a custom
edit into the SAME `field_change` activity under namespaced keys (`custom.<key>`) rather than
inventing an activity type — `record_activity` refuses a type the migration's CHECK does not
list, the trap that made every attachment upload answer 422, and a custom field changing *is*
a field change. Revert then restores it by **merging onto what the task holds now**, never by
writing back the whole object: another field may have been edited since, and replacing the
blob would silently undo that too — a revert that reverts more than it names.

**A bug this ticket's own tests caught before it shipped.** `changedValues` compared a form's
boolean against a `null` baseline, so a task with an unanswered checkbox sent `open: false` on
*every* save and posted a timeline entry for an edit nobody made. A checkbox has no "unset"
state to render — an unticked box and a never-answered field are the same pixels — so `false`
is the baseline for a boolean and `null` for everything else.

**A fence that was quietly a subset check.** `test_projects_routes` asserted that a list of
paths was mounted, which catches the module somebody remembered to add a path for — i.e. the
one least likely to have been forgotten. It now also reads the package directory and asserts
that **every module declaring a `@router` route is imported by `__init__.py`**, which is the
trap `department_centers.md` C1 documents: a module left out mounts nothing while every test
that calls its functions directly still passes. Verified by deleting the import and watching
it fail.

### 11.10 WS-27m — the tag registry (built 2026-08-07)

The fifth row of the parity backlog, and the one the research notes left open **on purpose**.
`paca_pm_research_2026-08.md` row 13 REFUSED Paca's model — *"a bare jsonb string array on
tasks. No registry, no colors, no rename/merge — the weakest part of Paca's model; don't copy
it as-is"* — and §5's non-goals shipped `pm_tasks.tags TEXT[]` in its place with a registry
named as additive later. This is that registry.

Migration `156_projects_tags.sql`, `routes/projects/tags.py`, `lib/tags.ts`, a picker in the
task panel, a tag row in the filter bar, a `tag` axis on the board, and a manager behind
**Tags** in the header. 31 hermetic + 37 vitest cases, 16 mutants red, 30 checks against a
real Postgres.

**The array stays.** The obvious "proper" alternative is a join table, and it is the wrong
trade here for the same reason §11.9 gave for custom fields: the array arrives with the task,
and its GIN index (146) already answers *"tagged X"* without touching another relation. A
join table would add a row per tag per task and a join to every board paint, to buy
referential integrity this app can enforce in one place instead.

**What the registry buys, given that:**

* **One spelling per tag.** "Bug", "bug" and "BUG" are one tag, so filtering by it finds all
  of it rather than a third of it. The task's array stores the **registry's** display form,
  which is what makes that true rather than aspirational — and what lets a rename be one
  statement. Identity is case-insensitive (a unique index over `lower(name)`, so two racing
  requests cannot create both); display is case-preserving.
* **Rename**, which rewrites every task wearing the tag and reports the count.
* **Merge**, which is the answer to the real failure mode of free tagging.
* **A colour**, so a board can show a tag rather than spell it.

**Applying an unregistered tag REGISTERS it.** Refusing would make tagging a two-step errand —
leave the task, create the tag, come back — which is how tagging gets abandoned, and an
abandoned tag set is worse than a messy one. **The cost, stated: every typo becomes a tag.**
Which is exactly why merge is here and is not optional, and why the picker *shows* the moment
of creation ("Create …") rather than minting silently.

**A rename onto an existing name is a 409, not a silent merge.** They are different operations
with different outcomes — a merge destroys one tag — and quietly doing the destructive one
because the names collided is the kind of surprise that stops people using a rename button.
The error names the tag that is in the way and points at merge.

**A task carrying BOTH tags ends a merge with the target once.** That is the case that is easy
to get wrong, and getting it wrong leaves a duplicate that renders twice and survives the next
merge too. `merged_tags` is a pure function precisely so that case can be asserted directly —
and it is why the rewrite runs over the affected rows in Python rather than as an
`array_replace`, which would leave the duplicate.

**Two tag filters, because both questions get asked and one cannot answer the other.** `tags`
is ANY (`&&` — *"bugs or regressions"*), `tags_all` is ALL (`@>` — *"the ones that are both"*).
Collapsing them into one parameter would silently pick a meaning, and with three tags the two
answers differ by almost everything. Both use the operators the existing GIN index serves.

**On the board, a task with three tags appears in three columns** — the same honesty as a task
with two assignees appearing in both theirs (§11.8).

**The migration backfills, and rewrites data — deliberately, and narrowly.** `tags` has been on
`pm_tasks` since 146 and the import path writes them, so an empty registry beside a tagged
corpus would mean the first rename found nothing and the manager showed nothing. The winning
display form is **the spelling people actually use** (the most frequent), ties broken
deterministically — `min()` alone would canonicalise a corpus of 400 "Bug" to a single stray
"BUG". Task arrays are then made to agree with the registry: it only ever replaces a tag with
a different *casing* of the same tag, the meaning is identical, and the count is reported in a
NOTICE. Leaving it undone would make the registry's central claim false on day one.

**A bug the live run caught in that block.** The canonicalisation used
`FROM pm_tasks t, unnest(t.tags) AS tag LEFT JOIN pm_tags g ON … t.root_project_id …` — with
the implicit comma form the `LEFT JOIN` binds only to `unnest(...)` and `t` is not in scope
for its `ON` clause, so the migration aborted with *"invalid reference to FROM-clause entry
for table t"*. Rewritten as `CROSS JOIN LATERAL … WITH ORDINALITY`, which also fixed a second
problem the first version would have shipped: `array_agg(DISTINCT ...)` sorts by its own
expression, so every task's tag list would have come back alphabetised.

### 11.11 WS-27n — bulk edit (built 2026-08-07)

The sixth row of the backlog, and **the one §11.3 names as gating WS-27g**. That dependency is
now satisfied: the cutover imports a real workspace, and an import that cannot be re-triaged
in bulk is one somebody abandons halfway, leaving two live systems — the exact state the
retirement exists to end.

`routes/projects/bulk.py` (`POST /projects/tasks/bulk`), `lib/selection.ts`,
`components/BulkBar.tsx`, plus checkboxes on the board and the list. 35 hermetic + 32 vitest
cases, 16 mutants red, 34 checks against a real Postgres. **No migration.**

**It reuses `automation.apply_task_patch` rather than growing a second writer.** That service
exists because WS-27f needed a task edit *indistinguishable in validation from a human PATCH*;
a bulk endpoint with its own field handling would be a third opinion about what a task edit is,
and three opinions drift. Assignees and tags are separate write paths on the task, so those
are handled here — once, and through the same registry the panel uses, because the tag
registry cannot be true if bulk is a second door into the array.

**Status is named, never keyed — and here that is load-bearing rather than stylistic.** A
selection can span projects, and a status id belongs to exactly one root. Sending `status_id`
for fifty tasks across three projects would put two thirds of them in a lane that is not
theirs, or fail on the foreign key. `status_id` in a bulk patch is therefore a 422 with its
own message, because it is the mistake somebody makes by copying a single-task PATCH body and
"unknown field" would not explain why the thing that works on one task is refused on fifty.

**Assignees and tags are ADD/REMOVE, never SET.** "Assign these to Priya" means *also* Priya;
a replace across a selection wipes every individual assignment the fifty tasks already
carried. The destructive spelling is absent rather than merely discouraged.

**Shape is validated once, up front; outcomes are per task.** Those are genuinely different
failures. A field nobody can set is the same mistake for every task in the selection and earns
a 422 before anything is written. A status name that exists in one project and not another is
a fact about *that task*, and failing the whole batch for it would make a mixed selection
unusable — which is precisely the selection somebody makes after an import.

**A task the caller cannot see is skipped, not an error** (R5). Reporting it per id says
exactly what a per-id 404 would say and nothing more; aborting instead would let a caller
probe for existence by watching whether the batch failed. **One transaction**, because partial
application is the worst outcome available: a re-triage that half-happened is harder to
recover from than one that did not, since nobody can tell which half.

**Re-asserting a value is not a change.** Fifty tasks that were already Priya's would each
gain a timeline entry saying nothing, and a bulk edit reporting "50 changed" when it changed
nothing is one whose count nobody can trust. `moved_people` is pure so that claim is asserted
directly.

**One notification per person per batch, not one per task.** Being handed fifty tasks should
ring once and say fifty. Fifty bells is a bell people turn off, and a muted bell notifies
nobody about anything — WS-27j's own argument, applied to the case that would have broken it.

In the browser, the selection is **pruned whenever the filter changes**: selecting forty,
narrowing to three and pressing Done must not act on thirty-seven tasks nobody can see. A
shift-click ranges over the board's *on-screen* order (after filtering and grouping), and a
task drawn in two columns — a two-assignee card, §11.8 — counts once. The outcome line names
every category including the boring ones, because "47 changed" against "I selected 50" is a
support conversation, whereas "2 already like that, 1 not available" is a sentence somebody
already read.

### 11.12 A shipped notification bug this ticket uncovered

Building bulk assignment surfaced a defect in WS-27j that had been live since it shipped.

**There are two ways to see a task** — a grant on its project, or being an assignee of it —
and `core.task_visibility_clause` says so in one place, with a docstring warning that a second
implementation "would drift the moment one is edited alone". `notifications.deliverable` had
drifted exactly that way: it probed only `vis.project_clause('t.root_project_id')`.

Two consequences, both silent:

1. **Anybody assigned work in a project they hold no grant on was judged undeliverable.** They
   could open the task — `get_task` uses the shared clause — but the assignment that put them
   there notified nobody, and the response told the assigner they could not see it. That is
   the silent assignment WS-27j exists to end, still open for the most common case in a
   grant-scoped app: delegating outward.
2. **Scoping to `root_project_id` also missed a grant made on a SUBPROJECT.** The old test
   asserted that scoping, on the argument that "probing `project_id` would miss a grant made
   on an ancestor" — which is backwards, and running it against a real Postgres is what showed
   it: the grant closure is recursive and expands *downward*, so `project_id` catches an
   ancestor grant, while `root_project_id` is the one that misses a subproject grant.

`deliverable` now uses `task_visibility_clause`. The test that encoded the wrong reasoning has
been replaced with one that records why it was wrong, and a second asserts the shared clause
still carries both branches.

**A fake collision the fix exposed, worth recording.** The hermetic suite's `FakeDB` matched
the rule-3 probe by substring. The new clause embeds both `pm_task_assignees` and the
closure's `UNION`, which is exactly the fingerprint the *audience* branch used — so
`deliverable` received a list of assignees where it expected a visibility answer, and four
tests failed for a reason with nothing to do with the code under test. The probe is now
matched first and the audience branch keys off `assignee AS who`, which only its own query
has. A fake that dispatches on substrings needs its fingerprints to be *specific*, not merely
present.

### 11.13 WS-27o — recurring tasks (built 2026-08-07)

*"Every operations cadence is recurring. Without it those live in someone's head or in
ClickUp."*

Migration `160_projects_recurrence.sql`, `routes/projects/recurrence.py`, `lib/recurrence.ts`
and a repeat row in the task panel. 45 hermetic + 27 vitest cases, 31 mutants red, 39 checks
against a real Postgres.

**No scheduler — and that is forced rather than chosen.** §5's non-goals: *"A second
automation engine. ADR-028/D6: `/workflows` is the only engine; WS-27 contributes events and
node types to it."* A recurrence worker here would be exactly that second engine. So the
successor is created **when a task closes**: `apply_status_transition` already owns that
moment, which means a task finished from the board, from My work, from an automation or from a
bulk edit all recur identically. A second call site would be a fifth way to finish a task that
forgets to.

**What that costs, stated rather than discovered.** A series only advances when somebody
finishes the current one. A monthly report nobody closes does not pile up twelve copies —
which is right — but a daily stand-up nobody ticks does not appear tomorrow, which is the
honest limitation. Materialising ahead of time is already reachable through the engine that
owns scheduling (a cron trigger plus the `pm_task` node WS-27f added), so nothing here has to
be undone to get it.

**The anchor is per rule, because the two answers mean different things.** `due` keeps the
schedule — "stock count on the 1st" stays on the 1st however late the last one was closed, so
the series does not drift. `completed` measures the interval from when the work was actually
done — "water the plants every 3 days" restarts when you water them. Neither is a sensible
global default. A `due` anchor also **catches up**: a monthly task closed six weeks late would
otherwise produce a successor already overdue the moment it appeared, which teaches people the
date is meaningless. The missed occurrences are *skipped rather than backfilled* — nobody
wants four copies of a stand-up they did not attend.

**The date arithmetic is where this is either right or quietly wrong for a year**, so it is
pure and each case is one assertion:

* **January 31st, monthly.** The day is clamped at *computation* time and stored as asked.
  Storing the clamped value instead would permanently demote the rule to the 28th after its
  first February.
* **February 29th, yearly.** The same shape, once every four years.
* **"Every other Monday and Thursday."** Within a week the rule takes the next allowed day;
  only when the week runs out does it jump `interval` weeks. A naive `+14 days` alternates
  between the two days instead of giving both days of every second week.
* **A stand-up at 09:00** stays at 09:00.

**Closing a task twice must not spawn twice.** A task can cross into `done` more than once —
close it, reopen it to add a note, close it again — and every crossing reaches the same seam.
`recurrence_spawned_at` is the guard, and it is never cleared: reopening undoes `completed_at`,
but it does not un-emit a successor that already exists and may already have been worked on.

**Stopping a series keeps the work.** Deleting the rule detaches the tasks it produced rather
than deleting them: they are real work, some of it finished, and a "stop repeating this"
button that swept away three months of completed reports would be the last time anybody
pressed it.

**Two bugs the live run caught, and reading could not.**

1. **The weekly CHECK passed the very row it existed to reject.**
   `CHECK (freq <> 'weekly' OR array_length(weekdays, 1) >= 1)` looks correct and is not:
   `array_length('{}', 1)` returns **NULL**, `NULL >= 1` is NULL, and a CHECK constraint only
   *fails* on FALSE. A weekly rule with no weekdays inserted happily. `coalesce(…, 0)` fixes
   it, and a test now asserts the coalesce is present because the hermetic suite has no
   database to try the expression on.
2. **`_next_number` and `_default_status` were reimplementations**, and one of them invented a
   column (`last_number`; the real one is `last_value`). Both were replaced by `core`'s own
   `next_task_number` and `load_default_status` — the same mistake WS-27n had just been careful
   to avoid, made two tickets later in the same package.

**A third, caught by its own test:** `int(rule.get("interval") or 1)` turns an explicit `0`
into "every 1" — a typo that looks exactly like a save, and one the database's CHECK would
then have refused as a 500 rather than a 422. Absent now means "every 1"; zero means the
sender made a mistake.

**In the browser, the sentence is the feature.** A form of five controls is a shape; *"Every 2
weeks on Mon, Thu, keeping to the schedule"* is something somebody can check before committing
to it — shown live rather than on save, because picking the wrong anchor is invisible until a
cadence has drifted for three months. The occurrence limit reads as what is **left**, not the
cap, and switching frequency clears the fields the new one does not use so a stale
`day_of_month` cannot reappear.

### 11.14 WS-27p — dependencies and subtasks, made reachable (built 2026-08-07)

*"`pm_task_links` and `parent_task_id` both exist, unreachable from the board. Data with no
surface is a promise the product does not keep."*

`routes/projects/relations.py` (`GET /projects/tasks/{id}/relations`), `lib/relations.ts` and
a relations block in the task panel. 21 hermetic + 16 vitest cases, 11 mutants red, 19 checks
against a real Postgres. **No migration** — the tables have been right since 146.

**Both halves were unreachable, and for different reasons.** Links could be *created* and
*deleted* since WS-27a but never **listed**: `get_task` returns a `links` **count** and nothing
else, so no client could draw one. Subtasks could be created from the panel but never listed
either — `?parent_task_id=` has existed on the list endpoint since WS-27a and nothing called
it. What was missing was a way to read them, and one rule nobody had written down.

**That rule: `blocks` may not form a cycle.** `assert_no_task_cycle` has guarded
`parent_task_id` since WS-27a, and the identical hazard sat unguarded on links the whole time.
A blocks B blocks C blocks A is a deadlock no human can resolve by finishing something, and
every walk over it runs forever. `assert_no_block_cycle` closes it, bounded by the same
`MAX_DEPTH` its sibling uses, and it **tracks what it has seen** — data can already contain a
loop, since every link created before the guard existed went in unchecked, and the walk has to
terminate over one rather than spin.

**Only `blocks` is guarded.** A cycle in `relates_to` or `duplicates` is redundant, not
harmful, and refusing one would be a rule with no failure to prevent.

**Blocked-ness is DERIVED and SHOWN, never enforced.** A task is blocked when something that
blocks it is still open, so a blocker reaching `done` makes the section go quiet — that is how
you learn you can start. Refusing to *close* a blocked task is the obvious next step and is
deliberately not taken: dependencies in a real workspace are frequently approximate, and a
tool that will not let somebody finish work they have finished is a tool they route around —
after which the links stop being maintained and the feature is worse than absent.

**Visibility is applied to the CHILDREN, not inherited from the parent.** A subtask can be
moved into a project the reader cannot see, and listing it because its parent is readable
would disclose a title from behind a grant. The live run asserts a subtask in an ungranted
project is absent *and* that its title does not appear.

**One endpoint, both directions.** `blocks` outgoing means "this holds those up"; incoming
means "this is waiting". A client given one side would have to ask twice and would still not
know which was which — so each link carries a `direction`, and the browser's `populated()`
turns that into headings, with **Blocked by first** because it is the only section that
changes what somebody should do next. Empty sections are dropped: six empty headings on every
task is how a panel becomes something people scroll past.

**Progress counts the status CATEGORY**, not `completed_at`, for the same reason everything
else in this app does: a project can name its finished lane "Shipped" or "Signed off", and
`cancelled` counts as resolved even though nothing was completed. It reads as "1 of 3" rather
than a percentage — 33% is a worse answer than "1 of 3" to the question people are asking.

### 11.15 WS-27s — the shared task card (built 2026-08-07)

Not on the parity backlog, and asked for directly: *"the UI, kanban, task cards etc can be
taken from the tasks app right? so that the experience seems familiar?"*

**Familiar, yes. Taken, no — and the difference is the whole ticket.** `/tasks`'s `TaskCard`
is 395 lines bound to `useTaskStore` and to `GtdItem`'s own fields — `energy`, `deepWork`,
`disposition`, `nextAction` — none of which `pm_tasks` has or should grow. Worse, D-PM-6 has
`gtd_items` retiring at WS-27h, so a straight port would take the Projects board down with
it. What moved instead is the **vocabulary**: `@/lib/taskCard` holds how a duration reads,
what an avatar's letters are, what counts as overdue, and which chips a task earns;
`@/components/TaskMeta` is the one file that turns a tone name into a colour. Both apps draw
from those, and neither knows about the other's store.

**A card can only show what the LIST endpoint returns, and it was returning almost nothing.**
`pm_task_links` and `parent_task_id` have been readable since WS-27p — *one task at a time*.
A board draws them on every card at once, so this ticket is mostly a backend one: two
aggregates over the page's ids (`attach_relation_counts`), filling `subtasks {done,total}`
and `blocked_by_count` on every row. Per card it would be N+1 across an imported workspace of
hundreds, and at the three-task scale of any test the two look identical.

**A finished blocker does not block, and the count says so in SQL.** The same rule WS-27p's
`blocked_by_open` makes, moved into the aggregate rather than applied after: a card still
marked blocked after its dependency shipped is a card people learn to ignore, and one round
trip per card to find out is the N+1 again. Archived subtasks leave the denominator for the
matching reason — counted, "2/3" could never reach 3/3.

**A zero earns no chip.** Most tasks have no subtasks, no tags and no blockers; drawing "0"
for each turns the meta row into noise and pushes the chips that mean something off the edge
of a 288px column. Chip order is fixed — blocked, due, progress, then the quiet counts — so
the row can be scanned rather than read.

**Overdue is past due AND still open**, and it changes the *icon* as well as the tone, so the
signal survives a reader who cannot tell muted from destructive. `/tasks` was checking only
the date, which painted every completed task with a past due date red forever; sharing the
function fixed that side too, and it is the one behaviour change this ticket makes outside
Projects.

**What the card honestly does not claim.** No attachment count and no estimate: attachments
are counted on the single-task read (WS-27i) and there is no estimate column at all. A
plausible zero would be the card asserting something the endpoint never told it.

The hermetic fake needed teaching, as it did for WS-27n — and the lesson recorded there
applied again: every clause in the two roll-ups is mirrored **only when the statement carries
it**, and which end of a `blocks` link is the blocked one is read off the SQL rather than
assumed. A mirror that filters unconditionally agrees with itself no matter what the route
stops emitting, which is how a deleted WHERE clause survives a green suite.

### 11.16 WS-27q — the calendar (built 2026-08-08)

**Backlog row 9 was named "Calendar / timeline view" and this built the calendar half only.**
Recorded here because closing the whole row was wrong: a month grid of day cells answers *what
is due when*, and a timeline of bars on a continuous axis answers *what runs alongside what*.
They are different questions, the second is the one a multi-month project asks, and the row is
now split — 9a closed, **9b open as WS-27t**.

The first view that **cannot be a page**.

**`/projects/tasks` is paginated, which is right for a list and catastrophic for a
calendar.** A month with ninety tasks read at `page_size=50` draws forty of them and leaves
the other days looking EMPTY. A short page announces itself — "page 2 of 3"; a short month
does not, and nobody investigates a quiet week. So `GET /projects/calendar?from=&to=` takes a
WINDOW, returns everything in it, and when the cap is reached says `truncated` rather than
handing back a plausible-looking month.

**`start_date` has existed since migration 146 and no surface had ever shown it.** The same
complaint §11.14 makes about links, and the reason a calendar is the view that needed
building: a task is a BAR from its start to its due date, not a dot on one day.

**Overlap, not equality.** A task that starts Monday and is due Friday belongs on Wednesday's
cell. `due_at BETWEEN :from AND :to` — the implementation everyone writes first — puts it on
Friday alone, which is exactly the week somebody looks at Wednesday and concludes they are
free. The clause is `coalesce(start_date, due_at) < :to AND coalesce(due_at, start_date) >=
:from`, so a task with one date is a point and a task with both is a bar.

**A task with NEITHER date falls out through NULL**, which is correct and invisible — so
`undated` counts them with the SAME filters and the view says "12 unscheduled". Dropping them
silently is how a calendar comes to look like the whole workspace while showing a third of it.

**The window is read in UTC and the client asks for a day of slack.** A `start_date` is a
floating calendar date and a `due_at` is an instant; no single frame makes both exact, since a
`due_at` of 23:00Z sits on the next day in IST and the previous one in PST. Rather than
pretend, the server OVER-selects and the browser — the only party that knows the viewer's
timezone — does the placement. `start_date` is anchored with `AT TIME ZONE 'UTC'` rather than
`CAST(… AS timestamptz)`, which would silently read the connection's `TimeZone`: a session
setting no caller controls and no test would notice changing. A live run with the session set
to `America/Los_Angeles` pins that.

**Filters carry across the switch, and one is deliberately excluded.** Board and calendar are
the same question in different shapes, so a filtered board that shows everything on the
calendar reads as the FILTER breaking. `due_before` stays out because it bounds the same
column as the window and the loser of a contradiction leaves no trace; `overdue` looks like
its twin and is not — "already late" is a fact about the status as much as the date. Since
FastAPI **ignores an unknown query parameter**, a dropped filter is not an error but a silent
behaviour change, so a test asserts the calendar's parameter set covers the list's minus a
named, reasoned exclusion list.

**No second write path.** Dragging a card is `PATCH /tasks/{id}` — the same validation, the
same `field_change` activity, the same revert. A `POST /calendar/move` is how two paths start
disagreeing about what is allowed.

**Dragging a bar moves the WHOLE bar, and keeps the time of day.** The span is an estimate
somebody made; a drag that silently shortens it to one day destroys information the user did
not offer to change. Writing only the dropped date — the version every calendar implements
first — leaves the other end behind and inverts the interval the moment you drag left. "Due
Friday at 5" dragged to Monday is due Monday at 5.

**`new Date("2026-08-07")` is midnight UTC**, which is the 6th anywhere west of Greenwich, and
routing a `start_date` through it is the single most common way a calendar loses a day. The
grid works in `YYYY-MM-DD` keys throughout. That claim is only *behaviourally* testable west
of Greenwich — in UTC and everywhere east, the buggy version happens to give the same answer —
so the suite runs in four timezones AND pins the rule structurally, because CI runs in one.

**Building it found a hole in the test fake.** `overdue`'s date half (`due_at < now()`) had
never been mirrored, so every `overdue` test since WS-27k was really asserting only the
status half and would have passed with the date comparison deleted. Teaching the fake `<
now()` killed that mutant on the list endpoint as well as the calendar.

### 11.18 Merging tasks (built 2026-09-21)

Asked for directly: *"enabling us to merge multiple tasks into one. So if I
right click on a task, I should be able to merge it into another task. And the
data of both the tasks are appropriately combined."*

`POST /projects/tasks/{id}/merge`, body `{sources: […]}`. The path names the
task that SURVIVES, so the survivor is never ambiguous in a call that moves
data one way. Two doors onto it: the right-click menu for one task, and the
bulk bar for a selection. Both OPEN A CARD rather than merging, because the
one decision inside — which task is kept — must not be made by accident.

#### D-PM-35 — a merged task IS an archived task

⚠️ **The first design gave merged tasks a hiding rule of their own**: absent
from every list, board and count. The owner rejected it on sight: *"what
happens when we want to delete or archive a task? There is no way to do that
because it'll be unseen in the UI."* A row that nothing lists is a row nobody
can manage, and they accumulate for ever.

So merging spends the shelf that already exists. Everything follows with no
new code: every `archived_at IS NULL` clause excludes it, the Archived filter
lists it with its count, and Delete and Unarchive already work on it. The
badge reads **Merged** instead of **Archived**, because the same row has a
truer word available, and the card's deep link opens the task it went to.

Migration 210's `pm_tasks_merged_is_archived` makes it unbreakable rather
than remembered: the database refuses a row that claims to be merged while
off the shelf. Unarchiving therefore clears the pointer in the same statement
— a restored task is not merged any more, though its content stays where it
went.

#### D-PM-36 — same project only

The owner's ruling. Projects own their statuses, custom fields and task types,
so a cross-project merge is a Move plus a merge. `/move` already resolves the
status map, the field map and the drops (D-PM-29). A thinner second
implementation of that inside merge is how the two would drift. The refusal
names Move, so the path forward is one click.

#### What combines, and why

Set-like things UNION, because dropping half of a union loses work somebody
did. That covers assignees, watchers, tags (case-folded), links, subtasks,
and every comment and history row. Scalars keep the TARGET's value, because
the target is the task being kept. Four are exceptions, and each one is a
judgement:

| Field | Rule | Why |
|---|---|---|
| Estimate | **sum** | Two tasks' work is still two tasks' work |
| Start date | **earliest** | The combined task started when its earlier half did |
| Due date | **earliest** | ⚠️ NOT latest. A due date is a commitment. Merging is internal tidying and must not relax one |
| Priority | **higher** | Folding an urgent task into a normal one does not make the urgent work less urgent |

`description` APPENDS under a rule naming the source, because prose is
somebody's writing and neither losing it nor interleaving it is honest.
Custom fields fill only the keys the target has NOT answered — overwriting
would let a merge silently change a field set on the task somebody chose to
keep.

⚠️ **A subtask is MOVED, not merged.** It is a task in its own right. Folding
it in would destroy work nobody named. And **merging a parent into its own
subtask is a real gesture** — "this turned out to be the whole of it" — so
the target is lifted to the source's parent before its new siblings arrive,
or `parent_task_id` would point a row at itself.

#### Five things the first draft got wrong, all found in review

Kept because each one reads as obviously right until a real database is
asked, and four of them had a code comment asserting they could not happen.

1. **`pm_intake.task_id` is UNIQUE**, so merging two captured tasks answered
   500. Two emails about one thing is the canonical use of this feature.
2. **`pm_task_personal` was de-duplicated by DELETE**, which destroyed a
   member's Calendar block and their tracked actuals. "Two rows say the same
   thing" is true of an assignee and false of that table.
3. **Merging into one's own GRANDCHILD made a parent cycle.** The guard
   tested the direct-child case only, and `assert_no_task_cycle` refuses the
   resulting shape on every other write path.
4. **A `blocks` cycle.** S blocks X and X blocks T, so re-pointing S's edge
   onto T closes a loop the link endpoint refuses with 422.
5. **A redirect CHAIN.** Merge A into B, then B into C — B is an ordinary
   task at the second merge — and A is left pointing at a stub, so its old
   link opens an empty task.

The repair for 1 and 2 is one rule replacing two: **move a satellite row
only where the target has none for the same key, and never delete.** Nothing
collides and nothing is lost, because the source survives as a stub and its
own rows stay readable on it. 3 walks the ancestor chain bounded by
`MAX_DEPTH`. 4 asks the existing `assert_no_block_cycle` and drops the
offending edge rather than moving it. 5 re-points every stub that aimed at a
task being merged away, which keeps the invariant the client relies on: **a
stub always points at a live task, so one hop is always enough.**

Fences: `tests/unit/test_projects_merge.py` (30), `tests/live/live_task_merge.py`
(43, against a real Postgres), `src/app/projects/lib/taskMerge.test.ts` (19).

### 11.17 WS-27t — the timeline, and dependencies you can draw (built 2026-08-08)

Asked for directly: *"a timeline view that can also make tasks and subtasks dependent on each
other, with wiring them to each other, similar to how it works on Jira and ClickUp."* Two
things, and the second is the one that matters — **a Gantt chart with no dependency gesture is
decoration**, which is exactly why Gantt was a non-goal until this was asked for.

**Almost none of this was schema work.** Dates, links, the cycle guard, the both-direction
read, blocked counts and the interval-overlap window all shipped in WS-27a/p/q/s. The whole
ticket is one aggregate, some geometry, and a gesture.

**The window is the resource, so there is no `/projects/timeline`.** `GET /projects/calendar`
grew `include_links`, and calendar and timeline are two renderings of one question — the same
rule §11.8 states for list and board, extended a third time. A second endpoint would be a
second filter surface to keep in step.

**An arrow needs two bars, so an edge is returned only when BOTH ends are in the window.**
The edge to an off-window blocker is not lost, it is undrawable: `blocked_by_count` already
badges the visible bar, which is the honest rendering of *"something you cannot see is holding
this up"*. Only `blocks` is drawn — `relates_to` and `duplicates` have no direction that means
anything to a schedule (WS-27p's `DIRECTED_TYPES`), and an arrow would claim a sequence nobody
asserted.

#### The chart scrolls itself while you drag (2026-09-21)

Owner request: *"moving a task within the timeline should automatically scroll
left and right when we are dragging"*.

The drag never broke at the edge. `mousemove` binds to `document`, so the bar
kept following the pointer past the chart. What stopped was the VIEW. At the
month zoom the chart draws 24px per day, so a 900px window is about five
weeks. Moving a task out two months was not one gesture. It was drag, drop,
scroll, and pick the bar up again.

**One mechanism, three gestures.** Moving a bar, dragging an edge to change
one date, and dragging the dot to another bar all start in the same two
functions, so they all call the same loop. The dependency drag is the one
people hit hardest — a blocker and the task it blocks are usually far apart —
and it is the reason the loop scrolls vertically as well.

**The decisions are in `lib/edgeScroll.ts`, the loop is in the component.**
`vitest.config.ts` is `environment: "node"`, so nothing here can watch a
scroll happen. What can be tested is the arithmetic: direction, speed, the
clamp at each end. So the pure half is a module with a suite, and what stays
in `TimelineView.tsx` is a `requestAnimationFrame` and two DOM writes.

⚠️ **Scrolling the chart must MOVE THE DRAG too, and this is the whole
subtlety.** A bar's position is `dayStep(clientX - originX)` — a pure pointer
delta. Scroll the content 400px under a stationary cursor and that delta does
not change, so the chart slides away and the bar stays behind. It reads as the
bar sliding backwards out of your grip. The loop reports the distance that
ACTUALLY moved and the drag's origin follows it. The distance has to be
measured rather than assumed: at `scrollLeft === 0` the DOM refuses the
scroll, and compensating for one that did not happen is the same defect
mirrored.

⚠️ **The trigger zone is measured from the CHART, not from the container.**
The task column is 340px of sticky chrome painted over the chart and the
header another 52px. A bar dragged under either is hidden, which is exactly
when the chart should move. Measuring from the container's own edges would put
the left trigger 340px too far out.

⚠️ **A press is not a drag until it has travelled, and that rule is load
bearing.** The first draft armed the loop on mousedown. Clicking a bar that
already sat near the edge then scrolled the chart during the press, dragged
the origin with it, and committed a date change — while the component's
own "did it travel" test suppressed the panel. A task that refused to open
and quietly moved two days. `DRAG_SLOP` is four pixels of real pointer
travel before the loop may scroll anything.

⚠️ **A bar drag scrolls SIDEWAYS ONLY.** A bar cannot change rows, so
vertical travel buys it nothing and costs it everything: on one of the last
visible rows the pointer sits in the bottom zone for the whole gesture, and
the bar you are holding leaves the top of the screen. That is this feature's
own failure mode on the other axis. Only the dependency arrow takes both,
because it is the only gesture whose target is a different row.

Fences: `src/app/projects/lib/edgeScroll.test.ts` (a gate) and
`e2e/projects-timeline-autoscroll.spec.ts` (runnable, not a gate — H-27).
Every one of the five rules above was checked against its own counterexample:
each was reintroduced in turn and the suite was re-run, so no test in that
file passes on the defect it exists to catch.

#### D-PM-11 — hierarchy depth decides what earns a bar

Top-level tasks get rows; subtasks fold in and expand on a chevron. **A parent with no dates
of its own borrows its children's span**, marked `derived` and drawn dashed, because otherwise
the default view is blank for exactly the projects that use subtasks properly. **A subtask
whose parent is off-window is promoted to its own row** rather than hidden — hiding it is how
a filtered timeline silently drops work.

Paca's Timeline pre-filters to a reserved `Epic` type instead. Rejected: `pm_task_types` is
per-project data with no reserved names (D-PM-2), so "Epic" would have to become either a
seeded row every project inherits or a name-match that stops working the day somebody renames
a type. `parent_task_id` already means depth and cannot be renamed.

#### D-PM-12 — an arrow WARNS; it never reschedules

The owner was given the three options and delegated the choice back. Chosen: **constrain, but
only warn**. A `blocks` edge whose blocker's END falls after the blocked task's START is drawn
in the danger tone with a sentence that says *nothing has been rescheduled*.

**Why not Jira's auto-push,** which was the reflex answer: the useful half of a dependency is
*knowing* — being told, the moment you move something, that two tasks now disagree. Auto-push
delivers that and then also silently rewrites other people's dates, which is where it stops
being useful. The cascade lands in the activity spine (§3.8) as dozens of `field_change` rows
and dozens of notifications with no single act to point at, and the first time somebody's
negotiated date moves without them touching it, they stop trusting the dates. It also
contradicts WS-27p's written position — blocked-ness is **derived and shown, never enforced**
— which now stands unamended. (b) remains reachable later as an opt-in per project, with the
cascade bounded and previewed before it writes; that is a better version of it than the one
that would have shipped today.

Three sub-rules, each one a way the warning could have become noise:

* **equal dates are not a conflict.** A blocker due the 10th and a task starting the 10th is
  the normal way people schedule a handover. Flagging it fires on half a healthy plan, after
  which nobody reads the warning at all.
* **a missing date on either end is not a conflict.** It is unknowable, and a warning that
  fires on absent data teaches people it means nothing.
* **a finished blocker never conflicts.** WS-27p's rule applied to the warning exactly as it
  applies to the badge.

**One rule, two surfaces.** `conflicts()` is pure and lives in `lib/timeline.ts`; the timeline
colours its arrows with it and `RelationsBlock` writes its sentence with it — which is why
`GET /tasks/{id}/relations` grew `start_date` and `due_at`. Two implementations of *"does this
start before its blocker finishes"* would eventually disagree, and the one that got it wrong
would be the surface nobody was looking at.

**The cycle check is NOT duplicated in the browser.** `canLink` refuses only self-links and
exact duplicates; `a→b` when `b→a` exists is allowed through so `assert_no_block_cycle`
refuses it with its own message. A second bounded graph walk in the client is the one that
drifts, and a drag creates a link through the same `POST /tasks/{id}/links` the panel's
dropdown uses — same guard, same activity, same permission.

**Paca gave the layout and nothing else.** `roadmap-view.tsx` (438 lines, Apache-2.0):
sticky task column, fixed pixels-per-day, month cells walked with `Date(y, m+1, 1)`, a today
line, a data-fitted range with padding, an undated task listed and unbarred. It draws **no
dependency arrows** and is **entirely read-only**, so everything from the handle onwards is
ours.

**Two rounding traps, and only one is catchable in CI's timezone.** `dayPx` rounds its
millisecond division because a range that straddles a DST transition is 23 or 25 hours across
it, and an unrounded quotient lands a fraction of a day off for every day after — permanently.
The behavioural test only fails in a zone that *has* daylight saving, so the rule is pinned
structurally too, the same treatment `new Date("2026-08-07")` gets. A bar also covers its
**last** day rather than stopping at that day's left edge; the alternative makes every span
one day short and a one-day task a zero-width line.

**Found while building:** the fake's mirror of the new edge query hard-coded which column was
the blocker, so a mutant that swapped the SQL's two aliases — every arrow drawn backwards —
passed the whole suite. It now reads the roles and the membership tests off the statement, and
both mutants die behaviourally.

### 11.18 WS-27r — the search surface, and the LIKE defect under it (built 2026-08-08)

The last row of the parity backlog. *"`?q=` exists on the list endpoint; there is no search
surface."* Both halves turned out to be true, and the second one was worse than advertised.

**`_` and `%` were live wildcards on every search anybody had done.** `build_task_filters`
bound `%{q}%` raw, so `_` — LIKE's single-character wildcard — meant `task_id` also matched
`taskXid` and `task-id`, and `50%` quietly meant `50`. In a workspace where people search for
identifiers all day that is a steady drip of hits nobody asked for, and it reads as fuzzy
matching rather than as a bug. `like_escape` fixes it **on the shared builder**, so the board
and every saved view get the fix, not only the new endpoint — fixing only the new code would
have left the bug exactly where people meet it.

**Why a second endpoint, having twice argued against one.** The list answers *"which tasks
match these filters, in this order, on this page"*; search answers *"what did you mean"*.
It **ranks** — and the list's ordering is a column allowlist (`TASK_SORTS`) that deliberately
cannot express relevance, so a `sort=relevance` would be a sort key that only works when `q`
is present, a worse contract than a separate route. It is **capped, not paged**: nobody pages
through search results, they retype, and page 2 of a relevance ordering is where relevance has
run out. And it **names the project**, which the list does not because its caller already has
the tree. What decides *what a caller may see* is still shared — same
`task_visibility_clause`, same archived rule — so search can never surface what the list would
hide. That is the part that must not be duplicated; the rest is a different question.

**Ranking happens in SQL, before the `LIMIT`.** Ranked afterwards over a capped set, the best
answer is only present if it was already inside the arbitrary fifty rows the database happened
to return — a defect that presents as "search is bad at long queries". Four tiers: the exact
task number, a title PREFIX, a title match, then description-only; ties break on recency, then
id, so a repeated search does not reshuffle.

**`#42` is a task number.** People quote them, and a search box that returns every task whose
description mentions 42 has ignored what was typed. Bounded to eighteen digits — `task_number`
is a BIGINT, and an unbounded `int()` on user input is a parse nobody asked for.

**A short query is empty, not a 422.** A search box types one character on the way to three,
and an error flashing on every keystroke is noise the user cannot act on. Below the minimum it
costs no database round trip at all.

**Comments are deliberately not searched.** The largest text in the system and the least
likely to be what somebody is hunting by name; a comment hit would also have to render as its
task, which makes ranking across the two incomparable. Recorded so the absence reads as a
decision rather than an oversight.

#### Words, descriptions and snippets (owner request, 2026-10-13)

**The search matches each word in the title or the description.** Both
`/projects/search` and the list endpoint's `?q=` use one predicate,
`filters.text_match_clause`. Before this change, the query was one
substring. "invoice approval" then missed "approval of the invoice".

The rules:

1. Each word must be in the title or in the description, in any order. A
   match of the whole query is also a match of each word, so the change
   only adds hits.
2. A word repeats only once. At most 8 words count (`MAX_QUERY_WORDS`).
3. A word shorter than 3 characters still counts, as a filter on the rows
   that the longer words find. When no word has 3 characters ("to do"),
   the whole query is the one word. That is the rule from before.
4. A task number is still an exact lookup (D-PM-31). Words do not apply.
5. The search stays substring-based with `pg_trgm` (WS-27be). There is no
   stemming and no `tsvector`.

**Six rank tiers.** 0 is the task number. 1 is a title that starts with the
query. 2 is a title that holds the query. 3 is a title that holds every
word. 4 is a description that holds the query. 5 is every word, across the
title and the description. Tiers 0 to 3 are title matches. Ties sort by
`updated_at` and then by `id`.

**A description hit (tier 4 or 5) carries `snippet`.** The SQL cuts a
window around the first needle that the description holds: the whole
query first, then each word. `search.snippet_of` makes it one line of
plain text, at most 160 characters (`SNIPPET_CHARS`), with "…" at a cut
edge. A title hit has `snippet: null`. The snippet comes from the rows that
the visibility clause already let through, so it adds no second
visibility path.

**No migration.** Migration 170 already put `idx_pm_tasks_title_trgm` and
`idx_pm_tasks_description_trgm` on `pm_tasks`, and each word arm has the
shape that those two indexes serve.

**The fences.** `test_projects_search_description_r8.py` runs the route on
a real Postgres, as the app role. It checks a description-only word, the
rank of a title match, the task number, the org boundary, a private task,
and the snippet cap. `test_projects_search.py` and
`test_projects_filters.py` hold the hermetic half.

**The reads by id.** `search.open_tasks` (CI-R1b) opens tasks by id for company retrieval, on `task_visibility_clause`. `search.open_projects` (WS-STU REL-R4c-2, built dark 2026-12-02) gives the name of each project by id for a Studio cell, on `Visibility.project_clause`, the rule of `load_visible_project`. Each reads at most `MAX_OPEN` (150) ids and drops an id that is no UUID. Fences: `test_studio_core_names.py` and `test_studio_core_names_r4c_r8.py`.

#### The palette

`⌘K` from anywhere in Projects, not a search page: the question is *"where is that task"*,
asked while doing something else, usually about a project the person is not looking at. A page
makes finding something a place you navigate **to**, which is one navigation more than the
problem has.

Four rules that only break under real typing speed on a real connection, so all four are
pure functions in `lib/search.ts` rather than something to click at:

* **"No results" may be claimed only once, and never while a request is in flight.** Shown
  during the gap it flashes between every keystroke and its answer — the commonest bug in
  hand-rolled search UIs, and it reads as the search being broken rather than slow. The
  previous results stay on screen while the next load runs, so the list does not blank and
  re-fill under the cursor.
* **A stale response must not win.** "par" and "parser" are two requests with no ordering
  guarantee; a slow "par" landing last replaces the right answers with old ones and the list
  changes without a keystroke. The endpoint echoes `query` back, so the guard needs no request
  ids.
* **The arrows belong to the palette, unless a modifier is held.** Left to the browser they
  move the text caret to the start or end of the query — two effects from one key. But
  `Cmd+Left` is "go to line start", and stealing it breaks editing inside the palette's own
  box.
* **The highlight needle is escaped before it becomes a regex.** Searching `(draft)` would
  otherwise throw a syntax error and blank the palette — the browser-side twin of the very
  LIKE defect this ticket fixed on the server.

**Found by the live run, invisible to all 43 hermetic tests:** `:number IS NOT NULL` names no
column, so Postgres has nothing to infer the parameter's type from and asyncpg answers
`AmbiguousParameterError: could not determine data type of parameter $1` — the query never
runs. A Python fake has no type system to be ambiguous about. Fixed with an explicit
`CAST(:number AS bigint)` and pinned structurally, because that is the only level at which a
hermetic suite can hold it.

**The fake learned to read LIKE properly.** `like_to_regex` translates `%`, `_` and the
backslash escape rather than doing a substring match — a mirror that treated the pattern as a
literal would have agreed with both the escaped and the unescaped implementation, and the
whole defect would have been invisible to the suite that exists to catch it.

### 11.19 Plane research — the beyond-parity queue (research 2026-08-09)

*"I want you to learn and study this project as well and add it as another reference in
addition to Paca … come back with findings about what we can actually lift from it to make
our system fully featured and better, both in terms of backend as well as UI/UX."*

Second reference studied: `makeplane/plane` v1.4.1. Full findings, evidence, and the
consolidated verdict table live in **`research/plane_pm_research_2026-08.md`** (reference-only,
owns no work — same posture as the Paca doc). ⚠️ **Plane is AGPL-3.0**: patterns and
interaction designs only, never code — categorically stricter than Paca's Apache-2.0, and
the research doc's license wall is binding on every ticket below.

**What the research changed here:**

1. **Twelve of our shipped decisions are now validated against a second production
   codebase** (research doc §2): per-view ordering, the trigger-enforced tenant key, the
   atomic counter, cycle guards (Plane has none), the single visibility predicate,
   404-never-403, validate-then-apply bulk, page-batched aggregates, 422-over-fallback
   (theirs arrived after two CVEs), statuses-as-data + priority-as-enum, single-writer
   `completed_at`, agent-as-member. None of these should be re-litigated against a future
   reference without reading that table first.

2. **The beyond-parity ticket queue.** §11.2's ClickUp-parity backlog is CLOSED; the next
   backlog is Plane-informed, tabled as P-1…P-31 in the research doc §8. The high-value
   head of the queue, in recommended build order:
   - **Intake/triage** (P-1) — wrapper row + `triage` status category excluded from default
     lists + accept-in-place; the front door §6.5's email capture and agent-created tasks
     have been missing. Pairs with `/workflows` for routing (D6: states in PM, automation
     in the engine).
   - **Watchers + mention diffing** (P-2) — `pm_task_watchers`, auto-subscribe on touch,
     edits notify only *new* mentions.
   - **Archive guard** (P-3, one predicate, do immediately) — refuse manual archive unless
     the status category is done/cancelled; an archived open task silently exits every
     default list. 🔴 **Built, then RETIRED on 2026-09-21 (D-PM-34).** The premise
     "silently" stopped being true when the archive got a view of its own.
   - **Spreadsheet layout + kanban sub-grouping + display-properties contract + group-context
     quick-add** (P-10…P-13) — the four UI gaps with the highest daily-use value.
   - **Auto-archive policy** (P-4) — `archive_in`/`close_in` on root projects; sweeper is a
     `/workflows` scheduled workflow, never a PM cron.
   - Activity meta id+label rule and description-edit coalescing (P-5); semantic sort ranks
     + deterministic tiebreaker (P-6); picker exclusions in search (P-7); human task IDs
     surfaced with copy-link (P-21).

3. **Two owner questions minted — and answered the same day** (research doc §6): **Q1**
   public read-only boards → **deferred, D-PM-14** ("revisit when needed"); **Q2** who owns
   free-form project docs → **the knowledge base, D-PM-13** — PM links to creator-owned,
   grant-shared KB documents and never grows a docs surface of its own.

4. **A non-goal reversed in part**: §5 refuses "a docs surface" and "sprints" — both stand,
   but the sprints refusal now carries Plane's reference design (join-table membership,
   snapshot-on-close, carry-forward — research doc §3.7) so the eventual build starts from
   a settled shape rather than a blank page. **D195 (2026-11-08) later reversed the sprints
   refusal.** §13 holds the design.

### 11.20 WS-27ag — the house shell, and a mobile UI at all (built 2026-08-10)

**The measured problem.** `/projects` shipped twenty-plus letters of function with **no
mobile layout of any kind**. `page.tsx` imported neither `useViewMode` nor
`useMobileDrawer` — the only cross-cutting app in the tree that did not — so a phone got
the desktop tree: a fixed 256px `<nav>` beside a five-mode canvas inside `AppShell`'s
`pb-nav` scroller, and a **third** column the moment a task was opened.
`AppShell.tsx` enumerated `isChatPage`, `isEmailPage`, `isTasksPage`, `isNotesPage`,
`isWhatsAppPage` and `isAppWorkshopEditPage`; there was no `isProjectsPage`, so the bottom
bar offered nothing but Menu. Separately the app owned no page shell (Tasks and Email share
a slim `h-10` bar; Projects went from a non-collapsible rail straight into one `<header>`
carrying six unrelated things), and it was the tree's only systematic user of `bg-accent`
where the house active token is `bg-primary/10 text-primary`.

**Shipped.** Frontend only; no migration, no API change, no new dependency.

1. **The mobile branch.** One pane. `ProjectTree` + My work move into the shell drawer as a
   sheet; the view-mode picker becomes a second sheet; an opened `TaskPanel` becomes a
   full-screen `fixed inset-0 z-[60]` surface (the panel's own `max-w-md` is a *docked
   column* width, lifted by the shell rather than by the panel, which knows nothing about
   which layout it is in).
2. **`AppShell` gains `isProjectsPage`** and three tabs — **Projects · Views · Search** —
   added beside the existing branches, never inside one. The set is exactly what the
   desktop layout owns and a phone cannot otherwise reach: a 240px rail, a toolbar row of
   five modes, and a ⌘K palette with no keyboard. **Notifications deliberately did not get
   a tab**: `NotificationBell` is self-anchored with no external open control, so the bell
   stays in the page's own title row where its 320px dropdown fits a phone.
3. **The house shell on desktop** — a slim `h-10` bar (rail toggle · divider · app title ·
   right-aligned app actions) over a **collapsible** rail at Tasks' `w-60`, replacing the
   third sidebar width in three apps and the one rail that could not collapse.
4. **The six-purpose header splits three ways**: app scope (search, notifications) to the
   top bar; a **title row** (what you are looking at); an **action row** (the five modes
   left, project actions right).
5. **Three `bg-accent` sites → `bg-primary/10 text-primary`** (My work, the mode switch,
   the selected tree node). Four more remain in `FilterBar`, `TaskList`, `MyWork`,
   `SearchPalette` and `lib/tags.ts` — a later slice owns those files.
6. **`"Loading projects…"` de-duplicated** into `LOADING_COPY`, reached through one
   `renderState()` seam that also carries the empty and error surfaces; the failure strip
   stopped wearing `bg-muted` (the token for *quiet*) and now wears `bg-destructive/10`.

**Two seams left for the slice that follows**, both marked `── SEAM (WS-27ag) ──` in
`page.tsx`: the shared `<Toast>` mount point inside `overlays` (one place, above both
layouts, below every dialog), and `renderState()` as the single call site the shared
`EmptyState` replaces.

⚠️ **Two rules were learned here and are written in the code, not just recorded.**
(1) **The shell drawer holds a snapshot** — `AppShell` keeps injected content in its own
state, so a sheet handed over once keeps rendering the props it was built with; the page
re-injects on every change to what the sheet draws, and every callback inside it is a
`useState` setter so the re-injection cannot loop through the drawer's context.
(2) **Dismissing the drawer from the outside must clear the page's `sheet` state**, or the
next tree or mode change reopens the sheet the user just closed.

**Not fenced, and said plainly:** this tree has **no structural or layout test at all** —
`conformance.test.ts` checks colour, icon imports and solid-button chrome, and nothing
checks that an app has a mobile branch, that a bottom-bar tab has a listener, or that a
`cc-mobile-nav` detail string agrees at both ends. Every rule above is **advisory**;
`tsc --noEmit`, the 1278 vitest cases and `npx vitest run src/lib/theme/` were green, and a
production `next build` prerendered `/projects`, but **no browser check was possible in the
build environment** (the Playwright chromium download is blocked), so the phone-viewport
and four-theme pass is owed at review.

### 11.21 S4 — the Projects side conforms, where Tasks is the better one (built 2026-08-10)

The standing ruling on the two task surfaces is **"Projects is canonical, Tasks conforms"**
(that is what WS-27ad and WS-27af did). **These three findings are the exceptions**, where
the defect was on the Projects side. Convergence runs both ways when the evidence says so.
Frontend only — no migration, no API change, no new dependency.

1. **The active token.** `MyWork.tsx` painted its selected context pill
   `bg-accent text-accent-foreground`; the measured house token for active/selected is
   `bg-primary/10 text-primary` (AGENTS.md rule 6 — /tasks, /email, `src/components`).
   Two call sites swapped, plus `aria-pressed` on both, which the toggles never carried.
   **The lasting deliverable is the fence, not the two-line swap**: `conformance.test.ts`
   gains a **sixth rule** — the PAIR `bg-accent text-accent-foreground`, ratcheted per file
   exactly like rules 1/3/5, with `lib/statusAccent.ts` excepted **with the argument** (its
   violet lane's `chip` is a hue, not a state). `hover:bg-accent` and `bg-accent/10` are
   deliberately NOT matched: a gate that cries wolf is one somebody switches off. The
   remaining Projects sites are baselined and can now only go down —
   `FilterBar.tsx` 2 · `SearchPalette.tsx` 1 · `app/people/page.tsx` 1.
2. **The fourth task card is gone.** `MyWork`'s `Row` bypassed `TaskCardShell`, `TaskMeta`
   and `StatusChip` — and `MyWork` is the *personal task list inside Projects*, so it sits
   directly opposite `/tasks` in the owner's comparison and was the one surface that looked
   like neither app. It is now the shared shell, the shared title, the shared chip row
   (`lib/card.cardChips` — so the hand-written "overdue · due · no date" line is replaced by
   the same due/blocked/checklist chips the team board draws) and a `StatusChip` for the GTD
   disposition. What stays local is the *interaction*: complete (which moves shared status)
   and re-triage, the way `/tasks`' `TaskCard` keeps its GTD badges inside the same box.
   The capture field and the triage buttons became `Input`/`Button` primitives.
   **The disposition's hue goes through the shared vocabulary**, never a local class map:
   `accentForDisposition` in `projects/lib/accent.ts` feeds hue NAMES to `statusAccent`, and
   `accent.test.ts` asserts it **agrees with the name-keyword route wherever that route has
   an opinion** (rule 5) — `Inbox` gray, `Waiting on` amber, i.e. whatever `/tasks` would
   draw for a stage of the same name.
3. **Two empty states where there was one.** The board said *"Nothing to show. Clear a
   filter, or this project has no statuses yet"* — one sentence naming both causes and
   asking the reader which was theirs — and the list said a flat "No tasks here yet" even
   when a filter was hiding everything. `/tasks` solved this properly (`NoMatchState` with a
   **Clear filters** action + `EmptyState`), so that shape is ported: **"No tasks match your
   filters." / "Clear them to see everything here again." + Clear filters** when
   `isFiltered(filters)` (the SAME predicate the toolbar's Clear button and `filtered` badge
   read — not a second one), and otherwise **"This project has no statuses yet."** on the
   status axis or **"No tasks here yet."** everywhere else. The box is promoted to
   `src/components/EmptyState.tsx`; the *decision and the copy* are pure in
   `projects/lib/emptyState.ts` and unit-tested, because vitest here is node-env and a
   component test could not run.

**Fences added** (R7): conformance rule 6 above · `sharedTaskUi.test.ts` gains
`components/EmptyState.tsx` as a seam entry + `/projects` as a consumer ·
`projects/lib/emptyState.test.ts` (9 cases, including *the filtered copy never mentions
statuses and the empty copy never mentions filters* — the actual defect — and that **every
icon it names is mapped in every pack**, which caught a `FilterX` that is mapped in none and
would have rendered one Lucide outline in a screen of Material Symbols) ·
`accent.test.ts` gains the disposition agreement + four-distinct-hues cases. `filters` and
`onClearFilters` are **required** props on `TaskBoard`/`TaskList`, so `tsc` is the fence
against an unwired call site. All four fences were mutation-checked (each was made to fail
by reintroducing the defect, then restored).

**Owed, and not claimed:** ⚠️ **no browser check was possible** — Playwright cannot install
here — so the Fluent → Material → Graphite sweep on `/projects` *and* on `/tasks` beside it
is owed at review; nothing in this tree tests layout. Also owed: retiring `/tasks`'
`ItemList.tsx` `NoMatchState`/`EmptyState` onto the shared box (a `/tasks` file another
slice held open — the `sharedTaskUi` consumer row for `tasks` is deliberately absent until
then), `page.tsx`'s `renderState()` seam (WS-27ag left it marked for exactly this
component), and `projects/lib/mywork.isOverdue`, which this change left caller-less and is a
second answer to a question `lib/taskCard.isOverdue` already answers better (it also checks
`completed_at`).

### 11.22 S5 — the task panel adopts the Tasks detail's composition (built 2026-08-10)

**Owner-reported from screenshots of the deployed app**, comparing `/projects`' `TaskPanel`
with `/tasks`' `ItemDetail` side by side: *"Task cards seem to be very different."* Like
§11.21 this is a **reversed-direction** finding — the standing ruling is "Projects is
canonical, Tasks conforms", and on this one surface Tasks was the designed one. Frontend
only: no migration, no API change, no new dependency. Branch `ws-s5-projects-task-panel` — **MERGED to `main` and DEPLOYED** (#420, deploy verified
by log evidence: SHA on the box + `Migrations complete`).**

**The controls, before → after.** Measured on `main` `54e4b880`:

| Control | Before | After |
|---|---|---|
| Status | bare `<select>` with a copied class string | `<Select>` (new primitive) inside the Status cell |
| Attachments | `<input type="file">`, i.e. *"Choose Files / No file chosen"* | hidden input raised by `<Button icon="Upload">`, with the in-flight filenames listed |
| Close | raw `<button>` + `<Icon name="X">` | `<Button variant="ghost" size="icon-sm" icon="X">` |
| Comment | raw `<textarea>` + raw `<button className="bg-primary …">` | `<Textarea>` + `<Button>` (this is the −1 on `SOLID_BUTTON_DEBT`) |
| Assignee / subtask entry | two raw `<input>`s | `<Input>`, the subtask one with a leading `Plus` |
| Assignee chips, "auto" marker | hand-rolled `<span>`s | `<Badge>` (`warning` tone for an address that is neither an email nor `agent:<name>`) |
| Mention chips | raw rounded `<button>`s | `<Button variant="secondary" size="sm">` |

Imports from `@/components/ui/` went from **one** to **four**, plus `StatusChip`.

**`Select` is a seam, not a one-off.** `src/components/ui/Input.tsx` had `Input` and
`Textarea` and no single-choice field at all, so **38 files** hand-rolled one — each with
its own `const SELECT = "cc-control rounded-lg border border-border …"` — of which **37
remain** after this change (nine in `app/projects/`, five in `app/tasks/`), all baselined.
The primitive uses `appearance-none` plus
`<Icon name="ChevronDown">` so the disclosure glyph follows the active **pack**; the native
triangle is drawn by the OS and follows neither the theme nor the pack. One honest limit,
shared with every `<select>` on the web: the popup list is the browser's, so the option rows
do not take our tokens. `Textarea` also gains a declared `ref` (React 19 passes it as an
ordinary prop; the comment box needs it to restore the caret after an @mention).

**The composition**, re-derived by reading `ItemDetail.tsx` rather than described from
memory: header (`bg-card`) carrying ref + copy-link + watch + close, the title, then the
status **chip row** → one scroll region holding `DETAILS` (bordered `FieldCell`s: Status,
Assignees) · `DESCRIPTION` · `PROPERTIES` (tags, repeats) · the custom-fields block ·
`LINKS & SUBTASKS` · `FILES` · `ACTIVITY` → a pinned comment composer. The panel root moved
to `bg-background` so the `bg-card` cells read as cards, which is why `ItemDetail` is built
that way. It used to be **two** scroll regions — a fixed field block that could eat the
whole panel on a short window, with the timeline scrolling under it.

**What did NOT come across, deliberately:** `MetaEdit`'s click-to-edit flip (Projects'
controls are live; hiding them behind a click is an interaction change, not a composition
one) and every Tasks-only concept — context, energy, the founder priority matrix — which
live on `pm_task_personal` and are not this surface's data. Everything Projects has and
Tasks does not stays: task ref and deep link, tags, relations/links, watchers, recurrence,
custom fields, attachments, the activity timeline and comments.

**Width.** The details grid is `grid-cols-1` with **no** responsive variant. The cap is
lifted by the PAGE (`[&>aside]:max-w-none` on the phone branch), so a `sm:` variant would
key off the viewport and split the 448px docked column on a 4K monitor — the exact collision
`/tasks`' detail hit when it was docked at 380px. The title wraps rather than truncating.

**Fence (R7): `conformance.test.ts` rule 7**, two halves.
*Selects* — `<select>` per file, ratcheted like rules 1/3/5/6, with 37 files baselined
(TaskPanel deliberately absent as the worked example) and `components/ui/Input.tsx`
allowlisted with a staleness check. *File pickers* — **absolute, no budget**: every other
picker in the tree (chat upload, résumé parser, signature image, meeting audio, email
composer) was already hidden behind a real control, so this one is a rule with no
exceptions. `SOLID_BUTTON_DEBT` 30 → 29 in the same change, per the file's own protocol.

Both halves were **mutation-checked** (raw `<select>` restored → red; `className="hidden"`
deleted → red; file restored byte-identically each time), and the second mutation is why the
fence is right: the first draft tested `/\bhidden\b/` over the whole tag, which
**`aria-hidden` satisfied**, so deleting the hiding class left the gate green. Two scanner
traps are written into the test: the shared `strip()` treats `accept="image/*"` as an opening
`/*` and swallowed the rest of `SignatureEditor.tsx` (so this rule strips comments only at a
token boundary), and reading raw source made the rule fail on the *comments explaining it*.

**Owed, and not claimed:** ⚠️ **no browser check was possible** — Playwright cannot install
here — so the phone viewport and the Fluent → Material → Graphite sweep on `/projects` *and*
on `/tasks` beside it are owed at review. What was done instead: `tsc --noEmit` clean, 1634
vitest cases green, `npx vitest run src/lib/theme/` green (361), a production `next build`
that prerendered `/projects`, and every icon name checked against
`lib/theme/icon-data/registry.json` for all packs. Also owed, and deliberately not done
here: promoting `SectionLabel` (and `ItemDetail`'s copy) into `src/components/` with a
`sharedTaskUi` SEAM row — that edit touches `app/tasks/**`, which another slice holds open —
and the same for `TagPicker`/`RepeatEditor`/`CustomFieldValues`' own small labels, which
still use the old lowercase style as sub-labels inside `PROPERTIES`.

⚠️ **This section's own verification block (§10) is stale**: it names
`tests/unit/test_projects_sync.py` and `tests/unit/test_projects_personal_mirror.py`, and
neither exists — the second is `test_projects_personal.py`. Run with those two corrected,
379 pass.

### 11.23 S6 — the board/list card draws the facts its own row already carries (built 2026-08-10)

**Owner-reported**, with a screenshot of a `/tasks` card beside a `/projects` one: *"we should
have the relevant pills to show up in the cards of the projects app."* Frontend only: no
migration, no API change, no new dependency, and **no change to the shown-fields vocabulary on
either side of the wire**. Branch `ws-s6-projects-card-pills` — **MERGED to `main` and DEPLOYED** (#421 / `1aec373d`,
deploy verified by log evidence).

**The job was not to copy the Tasks pills.** Half of what that card carries is GTD-only —
`@context`, energy, deep-work, the founder priority matrix, the ClickUp source badge — and
none of it exists on a `pm_tasks` row. What was measured instead is the gap between what the
Projects card DRAWS and what its own `TaskRow` already HOLDS.

**Before → after**, measured on `main` `0afa05db`:

| Fact | On `TaskRow`? | Before | After |
|---|---|---|---|
| `importance` | yes | **drawn nowhere on a card** (Table column only) | a priority chip, gated on `importance` |
| `tags` | yes | one chip reading `🏷 3` | up to **3 named pills** in the registry's colour, then `🏷 +N` |
| `estimate_mins` | yes | **dropped** — `taskFacts` never mapped it, and the file's own comment claimed the column did not exist | mapped; chip gated on `estimate` (off by default, unchanged) |
| `due_at` / overdue | yes | already a chip | unchanged |
| `subtasks`, `blocked_by_count` | yes | already chips | unchanged |
| `assignees` | yes | already the shared `AvatarStack` | unchanged |
| status | yes | already `StatusChip`, off-axis only | unchanged (the rule was already right) |

**`shown_fields` gates all of it, and no default moved.** `importance` and `tags` have been in
`DEFAULT_SHOWN` since WS-27x — the field picker has been promising Priority and Tags on every
view while only the spreadsheet honoured them. So the two headline chips required **zero**
change to `DEFAULT_SHOWN`, `FIELD_KEYS` or the gateway's `filters.SHOWN_FIELDS` mirror: this
slice makes the card obey a contract that already existed. `estimate` and `start_date` stay
**off** by default, as WS-27x left them.

**One vocabulary, extended rather than forked** (`AGENTS.md` rules 4 and 7):

* `MetaTone` gains `warning`. A four-level priority scale needs a step between "fine" and "on
  fire"; only `Urgent` takes `danger`. The tone stays a NAME — `TaskMeta` remains the only
  file that turns one into a class.
* `MetaChip` gains an optional `hue?: AccentHue`, meaning *draw me as a filled pill in this
  hue*. A chip with a hue is an **identity** (which tag); a chip with only a tone is a
  **measurement** (how late, how blocked). `accentForHue(hue).chip` is byte-identical to
  `app/projects/lib/tags.chipClass(color)`, so a tag is one colour on the card, in the picker,
  in the manager and in the filter bar. No second palette, no bespoke pill component.
* `TaskFacts.tagCount: number` **became** `tags: TagFact[]`. The count was the shape of a fact
  with the fact removed. `/tasks` never passed `tagCount`, so nothing there changed.
* Chip keys may now be namespaced `<kind>:<discriminator>` (`tags:ops`). `chipKind()` is the
  one reader, and the shown-fields gate goes through it — a whole-key lookup would have
  silenced every tag chip while looking like it worked.

**What was deliberately left off, because a card that shows everything shows nothing.**
`start_date` (a floating `DATE`; a useful "not started yet" chip needs a day comparison that
belongs to the app adapter, not to a shared module whose `relativeTime` would move it a day
west of Greenwich — and it is off by default anyway, so almost nobody would see it). Blocking
(this task blocks others) — `attach_relation_counts` returns `blocked_by_count` only, so it is
a gateway ticket, not a card one. Watchers and recurrence — not on `TaskRow` at all. Triage —
already carried by the status chip. Custom fields — unbounded density on a 288px card; the
table is where a view's selected fields belong. `source` / `clickup_id` — on `TaskModel` but
not on the browser's `TaskRow`, and a provenance badge is a different ticket from a work-fact.

**Fences added (R7).** `taskCard.test.ts`: `chipKind` splits on the FIRST colon, tags are named
not counted, the cap is `MAX_TAG_CHIPS` and the overflow names what it swallowed, the hue comes
from the stored colour and falls back to gray, and every chip carries an icon **or** a hue.
`card.test.ts`: unset priority draws nothing while `0` (Low) does, the labels are
`table.importanceLabel`'s word for word, only the top of the scale escalates, the four glyphs
are distinct and collide with neither `AlertTriangle` nor `Ban`, the registry colour survives
case-folding, and **every chip kind `cardChips` can emit — including the spliced priority
chip, which `taskMeta` never emits — maps onto a key `FIELD_KEYS` actually offers.**
`sharedTaskUi.test.ts`: a new SEAM row pins the tone→class table to `TaskMeta.tsx`, and four
new "both apps reach it" rows cover `lib/taskCard` and `components/TaskMeta`.

**Visual check — done, not owed.** This is the first slice in the wave with a browser actually
driven. `next build` → `next start -p 3457` → Playwright against `/opt/pw-browsers/chromium`,
with the fixture at the **network boundary** (`page.route` over `/api/projects/*` and
`/api/auth/me`) so the real `TaskBoard`/`TaskList`/`TaskMeta` render real `TaskRow`s and no
product code was touched to make it happen. Board and list captured, then the DESIGN_SYSTEM §8
sweep: RapidTool · Fluent · Material · Graphite × light and dark, plus `/tasks` beside it.
Every pill repaints with the theme; the tag pills match the filter bar's chips for the same
tag in every theme. **One honest note:** Material dark's `--warning` is a pale peach
(`hsl(35 90% 78%)`), so the `High` chip reads faint against `Normal` there — the chevron-up vs
dash glyph is what carries the distinction, which is why the four levels have four glyphs.
That is the theme's token doing what it says, not a hardcoded colour.

### 11.24 WS-27ac — the calendar's week layout, per-day quick-add, honest overflow (built 2026-08-10)

**Plane research item P-19** (§11.19), promoted by §9.2. Frontend plus one test file on the
gateway side: **no migration, no API change, no new endpoint, no new query parameter.** Branch
`ws-27ac-calendar-week`, merged onto the working branch (PR #422) — **not on `main`, not deployed.**

**The whole ticket is "extend the arithmetic", and the defect it exists to prevent is a second
copy of it.** `lib/calendar.ts` already held every day decision as a pure function; a week
layout is a natural place to write `const monday = d.getDate() - d.getDay() + 1` in the
component and move on. That expression agrees with `monthGrid`'s padding on six days out of
seven and moves **Sunday** a week forward, which is a bug that survives every demo that does
not happen on a Sunday. So the two shapes now share both halves of the calculation:

* `mondayOffset(date)` — the `(getDay() + 6) % 7` rotation that makes Monday the week start,
  written once and read by the month grid's padding and the week grid's walk-back alike.
* `runOfDays(startKey, count)` — the one place a grid's days are enumerated, in `YYYY-MM-DD`
  keys, never through `new Date(iso)`.

`MonthGrid` became **`CalendarGrid`** with a `layout` discriminator. Everything downstream —
`calendarWindow`, `taskDays`, `placeTasks`, `rescheduleTo` — reads `grid.days` and **never
learned there was a second layout**, which is why a week asks the same endpoint for ten days
instead of forty-four and gets the same filters, the same triage default and the same
placement. `monthLabel`/`isOutsideMonth`/`shiftMonth` became `gridLabel`/`isPadding`/
`shiftGrid`: each was a month-only name for a question both layouts ask, and keeping the old
name beside a new one is how the two answers drift.

**A week grid has no padding, and that is a decision, not an omission.** `isPadding` returns
false for every day of a week: all seven are the subject. Reusing the month's rule (day's
month ≠ `grid.month`) would grey out part of five weeks a year for a reason no viewer could
name. `grid.month` on a straddling week is its MONDAY's month, and `isPadding` is its only
reader.

**Overflow is exact, and one-over is not folded.** `dayFill(count, limit, expanded)` returns
`{shown, hidden}` with `hidden = count - shown` and nothing else. The failure it replaces is
the cell that renders its first three and stops: **a day with eleven tasks then looks exactly
like a day with three**, which is the same dishonesty `truncated` and `undated` were added to
prevent one level up. Two refinements are in the arithmetic rather than the component so they
cannot drift from the limit they apply: folding fires at `limit + 2`, because a `+1 more` row
occupies the row it would have saved; and an expanded cell reports `hidden: 0`, because a
`+8 more` left under an expanded day is a count of tasks the viewer is already looking at.
Limits are `DAY_LIMITS` — month 3, week 8 — beside the function, not in the JSX.

**A refused drop says why.** `dayDropRefusal(task)` is the calendar's counterpart to
`board.dropRefusal`: that one asks about the AXIS ("this column is computed"), this one about
the TASK. Two questions, two functions, neither surface knowing the other's. Both cases it
names already ended in `rescheduleTo` returning `null`, i.e. in *nothing happening*, which
reads as a broken drag rather than as a refusal. A no-op drop (dropped back on its own day) is
still silent — nothing was denied, so nothing is announced. ⚠️ **Honest limit:** of the two
refusals, only "that task is not on this calendar" is reachable today (a stale or foreign
drag payload), and it surfaces as the page's error banner. The undated one draws the hover
overlay and cannot fire from the calendar's own cards, because an undated task is not drawn —
it is the `undated` count. It is fenced by unit test and is the guard for the moment the
unscheduled tally becomes a draggable tray; the alternative was to leave a gesture that
sometimes silently does nothing.

**The per-day quick-add and the drag were already right and are unchanged** —
`components/QuickAdd.tsx` (the shared control) with `quickAddPrefill("day", key)`, and
`PATCH /projects/tasks/{id}` with WS-27y's post-drop flash. Both were re-verified in a browser
rather than assumed, because "already there" is exactly the claim a week layout can break
without anyone noticing.

**Fences added (R7).** `lib/calendar.test.ts` — 60 tests, of which the load-bearing ones are:
*every day of August* asserts `weekGrid(d).days` equals the `monthGrid` row containing `d` (the
one-implementation claim, behavioural), Sunday pinned by name (the one day the naive form
differs), `shown + hidden === count` swept over both limits, `dayFill` agreeing with
`rescheduleTo` about what cannot move, and a **structural** read of `CalendarView.tsx`
asserting it contains no `new Date(`, `.getDay()`, `.setDate(` or `86400` — because the
behavioural version of "there is no second week math" cannot see a duplicate that happens to
be correct today. Mutation-measured: rewriting `weekGrid` in the naive form turns **2** tests
red; `hidden: limit` instead of `count - limit` turns **3** red.
`tests/unit/test_projects_calendar.py` — the §11.16 parameter-coverage rule extended to the
**window shapes the browser actually sends** (`CLIENT_WINDOWS`: a month grid's forty-four days
and a week grid's ten, each with its day of slack). Both are legal windows; both keep the
board's filters and the same-filters `undated` count; and both hold the **`triage` exclusion**
(WS-27u) with `include_triage` still the only way to ask. Plus a structural test that the week
layout did not grow its own endpoint. Mutation-measured: deleting the triage predicate from
`get_calendar` turns **both** parametrisations red.

**Why a window parametrisation rather than another route assertion.** `include_triage` is
declared once and `test_no_surface_can_silently_drop_include_triage` already pins the
declaration. What that test cannot see is a new surface that keeps the parameter and stops
sending it — or, worse, one that reaches for its own read and inherits a filter set nobody
compared. Parametrising over the two windows is the assertion that survives either.

**Visual check — done, not owed.** `next build` → `next start -p 3602` → Playwright against
`/opt/pw-browsers/chromium`, fixtures at the **network boundary** only, the browser pinned to
`Asia/Kolkata` (UTC+5:30 — the timezone the window's slack exists for) and to a fixed clock.
Measured, not eyeballed: month draws **42 cells in 6 rows** at 96px; the 12th holds 8 tasks,
shows **3** and says **`+5 more`**, expands to 8 with **Show less**, and folds back. Week draws
**7 cells in 1 row** at 554px, labelled **`10 – 16 August 2026`**, and shows all 8 on the 12th
(limit 8). The next/previous arrows read `Next week`/`Previous week` in week layout and
`Next month`/`Previous month` in month, and stepping moves **`17 – 23 August 2026`**, i.e.
seven days. A four-day bar (start 10th, due 13th) occupies four cells in **both** layouts; a
`start_date`-only task sits on the day written. Quick-add on the 14th posted
`due_at: 2026-08-14T06:30:00.000Z` — **noon local in IST**, the day clicked. Dragging
"Calibrate the 0.8mm…" from the 10th to the 13th posted a single
`PATCH {due_at: "2026-08-13T12:00:00.000Z"}` — the day moved, **17:30 IST preserved** — and the
landing flash fired. A drop carrying a payload the window does not contain raised
**"That task is not on this calendar."** DESIGN_SYSTEM §8 sweep run: RapidTool · Fluent ·
Material · Graphite × dark and light, all four `--primary`/`--radius` pairs distinct in the
DOM. The layout toggle and the `+N more` are `Button` primitives, so Graphite uppercases them
(`MONTH` · `WEEK` · `+5 MORE`) and Material makes them pills without either being asked to.

**Recorded, not done.** The calendar asymmetry stays out of scope and stays recorded (WS-27ad
done-when 5): `/tasks` keeps its ten-file calendar module, `/projects` has one view. Under the
owner's 2026-08-10 ruling that Projects is canonical and `/tasks` will derive from it (D-PM-6),
`src/app/tasks/**` was not touched. Also left: the `undated` tally is still text, not a
draggable tray — the affordance `dayDropRefusal`'s second case is waiting for; and the week
layout has no time axis (an all-day grid, not `/tasks`' `TimeGrid`), which is a different
ticket and a different data shape.

### 11.25 WS-27ab — view ergonomics: peek escalation, dirty views, one palette registry (built 2026-08-10)

Plane research items **P-14/15/16** (§11.19), plus a sixth done-when added by the owner from
the S6 review: the `shown_fields` gap on the list. Frontend only: **no migration, no API
change, no new dependency**, and no change to the shown-fields vocabulary on either side of
the wire. The view update rides the existing `PATCH /projects/views/{id}`, which has accepted
`config` (through `normalise_view_config`) since WS-27k. Branch `ws-27ab-view-ergonomics`, merged onto the working
branch — **in PR #422; not on `main`, not deployed.**

**1 · Peek → side → full.** `lib/panelMode.ts` is the vocabulary: three stops, narrowest
first, a `max-w-*` per stop (`xs` · `md` · `3xl`), `widerPanel`/`narrowerPanel` that **stop at
the ends rather than wrapping** (a cycling control makes "wider" mean "suddenly tiny" on the
third press), and a `localStorage` read that degrades a corrupt value to the default rather
than to a panel with no width class. Persistence is `localStorage`, the house idiom for a
reading preference (`ViewModeProvider`, `Sidebar`'s folds) — a per-user server preference
would be a table and an endpoint for a value with no meaning on another device. The panel is
**one component at all three stops**; only its width class and, at `full`, where `page.tsx`
mounts it (over the board, scrimmed, at `/tasks`' `max-w-3xl` reading width) change. Read in
an **effect**, not a lazy initialiser: `localStorage` does not exist during SSR and the two
renders would disagree.

⚠️ **The ticket said "Esc returns focus to whatever opened the panel". Built as written, it
did nothing** — and the browser is what said so. Opening a task leaves focus on the card (the
board canvas is `tabIndex={0}` and the card is its focusable descendant), so the panel's own
`onKeyDown` **never sees Escape at all**: measured, Esc did nothing unless you had first
clicked *into* the panel. The fix is two handlers with one rule between them — the panel
keeps its own (first Escape leaves a comment box holding text, second closes), and the page's
window listener closes the panel when focus is outside it. The panel's handler calls
`stopPropagation`, so exactly one of the two ever fires. Focus return is an unmount cleanup
over the element captured at mount, guarded by `document.contains` (the board reloads under an
open panel, and focusing a detached node silently moves focus to `<body>`).

**2 · The dirty-view row.** The measured defect was not a missing affordance but a **dropped
association**: `changeFilters`, `onGroupBy`, `onSubGroupBy` and `changeShownFields` each ran
`setActiveViewId(null)`, so touching one control severed the board from the view on the first
keystroke and the only way back was to re-apply and lose the edit. Those four lines are gone.
The chip stays lit with an edited dot, and `FilterBar` grows a row offering **Update view ·
Save as new · Reset** — three answers and no fourth. Divergence is **one exported pure
function**, `grouping.viewDivergence`, beside the round trip it reads: both sides go through
`toConfig`, and the saved side through `fromConfig` first, so a config stored by an older
client or hand-edited into a shape `fromConfig` normalises compares **by meaning, not by
bytes**. A byte comparison lights the marker on a board nobody touched, which is how such a
marker comes to be ignored. Sets are compared as sets (tag CSV, collapsed lanes,
`shown_fields`), an assignee's case is noise because the server treats it so, and the four
parts are named back (`filters`, `grouping`, `lanes`, `shown fields`) so the row says *what*
moved. `Reset` re-applies through the same `onApplyView` the chip uses — one path back, so
"reset" and "click the chip again" cannot come to mean different things. `Update view`
replaces the stored row with the **server's** response: `normalise_view_config` may drop a key,
and keeping the local copy would leave the bar comparing against a config that was never
stored, i.e. a dirty marker that never clears.

**3 · The palette action registry.** The ticket says the palette's commands "become a declared
registry instead of inline branches"; the palette had **no commands at all** — it was a task
finder. So this adds them, in the shape the ticket demanded and never as branches:
`lib/commands.ts` declares `id`, `label`, `section`, `keywords`, `icon`, optional `sequence`,
optional `href`, `when`, `run`. Three consumers, one source — the palette lists them, the page
runs their key sequences, and `ShortcutsSheet` is *printed from* `shortcutSections()`, so `?`
cannot describe behaviour the keyboard does not have.

* **The Go section is derived from `@/lib/nav`**, not written out. `GO_KEYS` assigns eight
  letters and nothing else; the label, the glyph and the route are the `NavPane` the sidebar
  draws, so `g t` says *Tasks* because that is what Tasks is called. A pane removed from the
  nav produces no command, and the test makes that loud rather than quietly shorter help.
* `ViewMode`/`VIEW_MODES` **moved out of `page.tsx`** into the registry's file. Two lists of
  the five canvases is how the toolbar and the palette come to offer different sets.
* `stepSequence` restarts on a dead prefix: `g` · `z` · `g` · `p` reaches Projects. Without
  it the third key is swallowed clearing the prefix and the shortcut fails once per typo.
  A prefix is forgotten after `SEQUENCE_TIMEOUT_MS`, sequences are suppressed while anything
  modal is open, and `isTypingTarget` keeps a bare letter out of the quick-add box.
* Commands lead the palette's list and task hits follow, because rows appearing **below** the
  cursor cannot move what is already under it — the hits arrive after a debounce.

**4 · `shown_fields` gates the list's last two columns** *(the sixth done-when)*. Every other
field on `TaskList` gated; **Status and Assignees rendered unconditionally**, so un-ticking
*Status* silenced its chip on the board and left the column standing on the list — the field
picker was lying on that surface. **Before → after:**

| Case | Before | After |
|---|---|---|
| a view nobody edited (`DEFAULT_SHOWN`) | `#` · Title · Status · Assignees · Details | **identical** — both keys are in `DEFAULT_SHOWN` |
| *Status* un-ticked | column still drawn | column gone; `colSpan` 6 → 5 |
| both un-ticked | both still drawn | both gone; `colSpan` 6 → 4 |
| a saved view whose stored `shown_fields` omits them | columns drawn anyway | columns hidden — the stored choice is finally honoured |

**No default moved**, so turning this on hides nothing from anyone who never opened the field
picker. The one behaviour change that reaches existing data is the last row, and it is the
point of the ticket. The column set is `table.listColumns` rather than a hand-counted number,
because the header, every group heading's `colSpan` and the quick-add row's `colSpan` have to
be the same figure — two hand-counts is how a heading comes to span four of five columns.

**Fences added (R7).** `panelMode.test.ts` (17): escalation stops at the ends, a corrupt or
absent stored value reads as the default, a `Storage` that throws does not take the panel with
it, Escape blurs a field holding text and closes an empty one, every stop has a label, a glyph
and a `max-w` class. `commands.test.ts` (38): **every action carries a label, a section and a
glyph**; **every go-sequence resolves to a route in `nav.PANES`**; **no two actions share a key
sequence** *and* none is a prefix of another (which would make the shorter one unreachable);
every glyph is mapped in `icon-data/registry.json` for every pack; `when` hides what would
no-op; the cursor never lands on a heading; and the sheet prints every command exactly once
with the command's own keys. `grouping.test.ts` (+11): the round trip is clean, each part is
named alone, four normalising configs are *not* dirty, set order is noise, `[]` shown-fields is
a real choice in both directions. `table.test.ts` (+6): the default list is byte-identical to
before the gate, each column drops independently, and the three fixed columns survive
everything.

**Conformance.** Two baselines came **down**, as the ratchet requires:
`SearchPalette.tsx` left `ACTIVE_DEBT` entirely (its selected row is now
`bg-primary/10 text-primary`) and `FilterBar.tsx` went **2 → 1** (the applied-view chip; only
its pressed tag chip remains). Nothing was added: the new `ShortcutsSheet.tsx` and
`commands.ts`/`panelMode.ts` carry no budget and are clean. One honest note — *Save as new*
wears `Plus` rather than the `Bookmark` on the Save-view button beside it, because `Bookmark`
has **no entry in `icon-data/registry.json`** and draws the Lucide glyph under Fluent and
Material. Fixing the existing one is a registry ticket; adding a second was not on.

**Verified in a browser, not asserted.** `next build` → `next start -p 3601` → Playwright
against `/opt/pw-browsers/chromium`, fixtures at the **network boundary** only. Measured:
the panel at 448 → 320 (peek) → 448 (side) → 766 in a `position: fixed` overlay (full), the
choice surviving a reload, Escape from the *board* closing it with focus landing back on the
card that opened it (identity-checked, not "not `<body>`") and ArrowDown then moving the board
cursor; the dirty row absent on apply, present after an edit, worded *"Overdue firmware has
unsaved changes to its filters."*, cleared by Reset with the filter restored, and cleared by
Update view with the `PATCH` body captured; `?` drawing 24 rows in five sections with real
keys; `g t` navigating to `/tasks`; the list's columns and `colSpan`s tracking the field
picker exactly; and the phone branch carrying **no** width switch with the panel at the full
390px even with `"full"` persisted. Then the DESIGN_SYSTEM §8 sweep — RapidTool · Fluent ·
Material · Graphite × light and dark, on the panel, the dirty row, the palette and the sheet,
with `/tasks` beside it: `data-theme` applied in all eight, *Update view* rendering as a
Material pill (`9999px`), a Graphite 2px uppercase button and a Fluent 4px one, and **zero page
errors** in every combination.
### 11.26 WS-27ae (export third) — the filtered-list CSV export (built 2026-08-10)

> **Numbering note (resolved at integration).** This was written as §11.26 on a branch cut
> from `main` at `1aec373d`, where §11.24 and §11.25 did not yet exist — three slices were in
> flight at once, each numbering against the same base. They were merged in ticket order
> (§11.24 WS-27ac, §11.25 WS-27ab, §11.26 here), so the run is contiguous and **the gap this
> note originally warned about does not exist.** Kept as a record of why parallel slices are
> assigned numbers up front: the two before these both reached for §11.24 and had to be
> renumbered by hand.

**Scope: the export third of WS-27ae only.** Delta-sync (P-27), the satellite `updated_at`
bumps, `is_epic`, per-user view state and the session `user_id` denorm (P-28 rest) are a
sibling agent's, along with migration 168. **Nothing here needs a migration** (R1: no number
taken).

#### ⚠️ The ticket named a pattern that does not exist

§9.2 says *"filtered-list CSV export on the export-job pattern"*. **There is no export-job
pattern in this repo.** Measured, not assumed: `export_job` / `ExportJob` / `export-job`
returns nothing under `apps/`, `packages/`, `tests/` or `workbench/` (the only hits are
vendored `litellm` and `apscheduler` code in `.venv`), and `routes/projects/` had no export
endpoint of any kind. So the phrase named an aspiration, not a seam to extend.

**What was built instead: a synchronous, bounded CSV response over the SAME filtered query
the list endpoint already runs.** One request, one `text/csv` body, no job row, no polling,
no worker, no artefact to expire. Standing up a job queue to satisfy a phrase would have
been infrastructure nobody asked for, carrying a genuinely new failure surface — orphaned
jobs, expiring downloads, and a second place the tenant boundary has to hold — in exchange
for nothing this app can measure. If exports ever outgrow one request, the thing to build is
the queue, on evidence, as its own ticket.

#### The endpoint

`GET /projects/export/tasks.csv` — `apps/services/gateway/gateway/routes/projects/export.py`,
mounted from `__init__.py` like every other feature module.

⚠️ **The path is not `/projects/tasks/export.csv`.** That spelling would be shadowed by
`/projects/tasks/{task_id}` and which handler answered would depend on router registration
order — the one trap `__init__.py` promises this package does not have. A literal segment of
its own keeps that promise true; `test_projects_export` asserts the shadowing spelling is
absent as well as the real one present.

**Three rules, each because the obvious implementation is wrong:**

1. **The filters are the caller's, through the ONE pure builder.** The handler's query
   parameters are `list_tasks`' verbatim minus pagination, and every one of them goes into
   `filters.build_task_filters` — the same function the list, the board and the calendar use.
   A second filter parser would drift and then the file and the screen would disagree about
   what *"my open bugs in Ops"* means. Fenced two ways: a structural assertion that
   `build_task_filters` and `task_visibility_clause` are both called, and — borrowed from the
   calendar's version of the same problem — a test that reads BOTH route signatures off the
   router and fails on a list parameter the export does not declare, because **FastAPI drops
   an undeclared query parameter silently** and the file would look fine.
2. **The columns are the view's `shown_fields`**, plus `#` and `Title` unconditionally (a row
   you cannot identify is not a row). ⚠️ **Column ORDER is the vocabulary's, not the stored
   list's** — the ticket said "in the view's own order", but `shownFields.ts` is explicit that
   the stored list is a **SET** and `table.tableColumns` draws it in declaration order, so
   honouring the stored order would have made the file's columns differ from the screen's.
   Core keys in `filters.SHOWN_FIELDS` order, then custom fields in registry order; a
   `custom.<key>` whose definition was deleted after the save produces no column, exactly as
   the table renders nothing for it. The set is normalised by `normalise_view_config`, so the
   endpoint cannot accept a key a saved view could not store. **An absent or empty
   `shown_fields` yields only the unconditional pair** — not the client's `DEFAULT_SHOWN`,
   which would be a second copy of a preference that drifts.
3. **It is never truncated: it is complete, or it is refused.** `MAX_EXPORT_ROWS = 5000`,
   checked with a `count(*)` over the same WHERE **before a single row is rendered**; past it
   the answer is a **422 naming the real count and the cap** and no file at all. This is the
   opposite branch from the calendar (WS-27q), which truncates and says so — and the
   difference is the medium, not the taste: a short month is *drawn* with a "truncated"
   banner beside it, while a downloaded spreadsheet has no banner and nobody scrolls to the
   bottom of one to check whether it ended early. A partial CSV is byte-indistinguishable
   from a complete one. `test_there_is_no_partial_file_path_at_all` pins that there is no
   `OFFSET` and no `MAX_EXPORT_ROWS + 1` probe — the second assertion exists because copying
   the calendar's truncate-and-say-so shape is the likeliest future regression.

**Tenancy (R5/R11).** `_tenant_session()`, the ambient form every request handler in this
package uses; **no `get_db()`, no engine, no second idiom**, so `routes/projects` stays at
**zero** unbound sites with **no** H2 exemption and `test_converted_packages_stay_converted`
needed no edit. The tenant is the one the request already bound from the authenticated
session's `app_user` row; the identity is the `UserContext`. Neither is ever read from a
header, query parameter or body — the endpoint has no parameter through which either could
be supplied. The grant closure is the same `task_visibility_clause` every other read binds,
so an export with no `project_id` (a real request — "everything I can see") carries only the
caller's own grants, and an unreadable `project_id` is **404, not an empty file**.

#### CSV correctness, and the injection decision

Quoting is `csv.writer` with `QUOTE_MINIMAL` and RFC-4180 `\r\n` — comma, embedded quote and
embedded newline are the module's problem, deliberately, because every hand-rolled CSV
writer gets the newline case wrong.

**Formula injection is NEUTRALISED, not documented away.** A cell whose first character is
`=`, `+`, `-`, `@`, TAB or CR is prefixed with a single apostrophe: a task titled `=SUM(A1)`
exports as `'=SUM(A1)`.

- *Why guard rather than warn:* these strings are counterparty-authored — task titles, tags
  and custom-field text, and an imported ClickUp workspace is thousands of them nobody here
  typed. The payload is `=cmd|'/c calc'!A0`, which executes with the credentials of whoever
  double-clicks the file.
- *Why a prefix rather than quoting:* ⚠️ **quoting is not a mitigation.** A spreadsheet
  evaluates the cell after the CSV quoting is stripped, so `QUOTE_ALL` changes nothing. That
  is pinned by its own test, because "we quote everything" is the plausible wrong fix.
- *Why the apostrophe is acceptable:* it is visible, reversible and one character, so
  somebody who genuinely wanted a formula can see what happened. A formula that runs has no
  such tell.
- *The one exemption:* a cell that is **exactly** a number keeps its leading `-`. Without it
  every negative number would arrive as text and the sums people export a CSV to compute
  would silently stop working. `-5` is a number to Excel; `-5+cmd|…` is not a number and is
  still guarded.

A **UTF-8 BOM** leads the body, because Excel otherwise reads the file as the system code
page and every non-ASCII title arrives mojibake.

⚠️ **Two columns deliberately carry the STORED value rather than the label the table draws**:
`importance` and `estimate`. Their formatting vocabularies (`table.IMPORTANCE_OPTIONS`,
`durationLabel`) live in the browser, and copying either server-side would be a second
vocabulary that drifts. A spreadsheet wants the number anyway — `2` sorts and sums, `High`
does not.

⚠️ **One column knows MORE than the screen**: `attachments`. The list endpoint does not count
attachments (`lib/card.ts` says so honestly, and the table draws `—`), so the export
aggregates `pm_task_attachments` over the exported ids in one query rather than exporting a
column of nothing.

#### The UI

`Export` in the Projects toolbar (`FilterBar.tsx` — where the filter and the field set are
chosen; anywhere else it would read as exporting the *project* rather than the *view*),
built from the house `Button` with `icon="Download"`, never an `<a download>` dressed as one.

⚠️ **It is FETCHED, not navigated to.** `window.location = …` would download the file and
would turn the 422 refusal into a tab full of JSON — which would make refusing strictly worse
than truncating. Fetching is what lets the gateway's own sentence (the matched count, the
cap, and what to do) land on the board. Proven in a real browser: the refusal renders, no
file is written, and the button recovers.

⚠️ **`saveCsv` takes a `Blob`, and the first version did not — this was a real defect caught
only by running it.** `Response.text()` decodes UTF-8 with `TextDecoder`, which **strips a
leading byte order mark**, so the file the browser saved was measurably different from the
bytes the endpoint produced and the server's Excel fix was silently undone.

The BFF proxy (`src/app/api/projects/[...path]/route.ts`) previously stamped
`Content-Type: application/json` on **every** response. It now forwards the gateway's own
content type and its `Content-Disposition`; the filename is therefore the server's single
choice, read back by `filenameFromDisposition` rather than composed a second time in the
browser. A refusal from the same endpoint is still JSON and still arrives as JSON, because
the proxy reads what upstream sent rather than what the route usually sends.

🔧 **Correction, 2026-08-11 (WS-26i-export repair round 1) — this export has shipped
WITHOUT its BOM since WS-27ae, and the paragraph above was wrong to say the bytes survived
"end to end".** `saveCsv` taking a `Blob` fixed the last hop only. The BFF proxy did
`const text = await res.text()` and rebuilt the response from the decoded string, which is
the *same* decode, one hop earlier: the BOM was gone before `saveCsv` ever saw it. Measured
on node v22 through the real handler — upstream `EF BB BF 4E 61 6D`, relayed
`4E 61 6D 65`. A task titled "Café" therefore reaches Excel on Windows as "CafÃ©", which is
exactly what the gateway's BOM exists to prevent.

Found while building the CRM's copy of this proxy arm (`crm_app.md` §9, WS-26i-export) and
fixed here in the same change, because leaving one of two identical proxies broken while the
new shared fence documents the shape as correct is worse than either. The proxy now reads
`res.arrayBuffer()` and passes the bytes; it also forwards `X-Export-Rows`, which the
gateway has set since WS-27ae and no caller could reach. **Fence:**
`src/lib/export.test.ts` RUNS both proxies over a BOM'd `text/csv` body and compares bytes
(a decoded comparison cannot see a BOM at all) — replacing the previous version, which
asserted `toContain("await res.text()")` and so pinned the defect in place. Measured red
under the revert. **Not deployed** — the fix rides the WS-26i-export branch.

#### A hermetic-fake defect this ticket found (worth more than the feature)

⚠️ `tests/unit/_projects_fakes.py` read the **positive** `?status_category=` clause —
`EXISTS (… s.category = ANY(:categories))` — as if it were the **negative** "hide closed
work" clause, because its branch matched any subquery block naming `pm_task_statuses` and
`category`. Every behavioural test in the tree filtered on `todo`, where the two answers
coincide, so **`status_category=done` returned the OPEN tasks and the mirror agreed with
itself**. It is now keyed on the bound parameter each clause actually carries, and the
negative branch on the closed vocabulary (`'done', 'cancelled'` / `:closed`). Found by the
live Postgres run, which is the entire argument for R8.

#### Verification (R8 included)

`tests/unit/test_projects_export.py` — 41 hermetic tests. `tests/live/live_ws27ae_export.py` — the
same endpoint against a **real Postgres**, all checks green, covering what a text-matching
mirror cannot answer: that the `count(*)` and the row query compose the **identical**
predicate across seven filters (the never-truncated contract IS that equality), that
`ANY(CAST(:ids AS uuid[]))` binds Python `str`s on both roll-ups, that the grant closure
scopes an unscoped export, and that the hostile title survives a real writer and a real
parse. Browser: the export was triggered from the real toolbar with a filter applied on
screen (5 rows → 2), the downloaded bytes are the ones the gateway produced, and the
Fluent → Material → Graphite sweep shows the button painting **identically to its neighbour**
in all four themes × two modes (Material's pill radius, Graphite's uppercase) and visible at
a 390 px viewport.

**Not done, deliberately:** the delta-sync feed, the satellite `updated_at` bumps, and the
P-28 remainder — the other two thirds of WS-27ae, owned by a sibling agent with migration
168. Also not done: a scheduled/emailed export, an `.xlsx` writer, and exporting anything
other than tasks. None is asked for.

### 11.27 WS-27ae — delta-sync and the small columns (built 2026-08-10)

*The delta-sync and small-columns thirds of the WS-27ae basket. The CSV-export third is
a sibling slice and is recorded separately.* Migration **168** — number taken by listing
`infra/postgres/` at file creation (highest on disk and on `origin/main` was
`167_projects_seed_status_colours.sql`) and re-checked immediately before commit. R1.

⚠️ **No caller reads this feed today** (measured 2026-10-14). The web client does not call
it, `skill_projects/manifest.py` classes it `X`, and the MCP edge does not route it. So
nothing reads `removed[]`. HANDOFF H-306 holds the D63 seal removals until a caller exists.

**The endpoint is `GET /projects/delta/tasks`, not `/projects/tasks/delta`.** The natural
spelling would be matched by `/projects/tasks/{task_id}` and the answer would depend on
import order — the route-shadowing trap `routes/workflows/__init__.py` documents and this
package's `__init__` claims immunity from *because* every path is a literal. The claim is
now also a test (`test_the_path_cannot_be_shadowed_by_the_task_id_route`).

**The deletion answer, because a naive feed cannot express one.** `WHERE updated_at >
:since` can never tell a client a task was DELETED — the row stops appearing, and an
upsert client keeps the ghost for as long as it lives. Plane's feed has that hole. So the
response is `{rows, removed, cursor, has_more, snapshot, reconcile_after}` and `removed[]`
carries two shapes:

1. **hard deletes**, from `pm_task_tombstones` (migration 168), written by an **AFTER
   DELETE trigger on `pm_tasks`** rather than by `delete_task`. ⚠️ That choice is the
   whole value of the table: `pm_projects` CASCADEs to `pm_tasks`, so an application-level
   write would have recorded the one deletion path that has an endpoint and silently
   missed the one that takes hundreds of tasks at once — which is precisely the deletion a
   client is holding the most rows for.
2. **fell out of scope** — a task that changed and no longer satisfies the feed's own
   predicate (archived, moved into `triage`, moved out of the requested subtree). Stream A
   therefore applies **no** project scoping, archive filter or triage exclusion; those are
   applied in a second pass over the ids it returned, and whatever does not survive is a
   removal. Filtering at the first step is exactly the naive feed's blind spot.

⚠️ **One removal shape is NOT expressible, and is documented rather than pretended away:
losing VISIBILITY.** A revoked grant simply makes the row stop matching the visibility
clause; nothing records that it used to match, and manufacturing that would mean storing a
per-member history of everything anybody could ever see. Clients are told to reconcile
with a full pull (`reconcile_after`, on every response). `test_losing_VISIBILITY_is_silence_
and_that_is_documented` pins the SILENCE, so the day somebody closes the gap the docs and
the behaviour move together instead of the docs going quietly stale.

**The boundary: a keyset, plus a horizon.** The cursor is the `(updated_at, id)` of the
last row actually **delivered**, compared with SQL's row comparison — so a page of rows
sharing one instant is delivered exactly once each, which `updated_at > :since` cannot do
(it skips) and `>=` cannot do either (it loops). A bare ISO timestamp is still accepted for
a first call and is treated as inclusive. On top of that the feed refuses to look at
anything newer than `now() - HORIZON_LAG_SECONDS` (5): `now()` is TRANSACTION-start time,
so a writer that began before the read can commit after it with an earlier stamp and land
behind a cursor forever. **The residual is stated, not eliminated:** a write transaction
that stays open longer than the lag while another commits after it can still be missed
until the client's next full reconcile. Every write path in this package is one short
request.

**Satellites that bump the task, and the ones that deliberately do not.** The bump lives at
ONE choke point — `core.record_activity` bumps whenever the entry names a task, because an
activity naming a task *is* the statement that the task changed — plus `core.touch_task`
at the writes that legitimately record no activity: link **target** on create (an unlink
writes one `link` activity on each end since SW-16a, so both ends bump there), comment edit, comment soft-delete, the old and new **parent** on a re-parent, and
the **promoted subtasks** plus the parent on a delete (their `parent_task_id` SET NULLs, so
nothing in this package writes them). Covered: assignees, links, attachments, comments and
timeline entries, subtask membership, plus tags/custom fields/status which already live on
the task row. **Deliberately not bumped:** `pm_task_watchers` (one person's subscription —
bumping would wake every synced device in the company each time somebody pressed Watch),
`pm_task_personal` (the §6.1 per-user overlay), `pm_notifications` (one person's bell),
`pm_view_task_positions` (per-VIEW order, D-PM-5), `pm_view_user_state`. The fence (R7) is
`test_every_satellite_writer_bumps_its_task_or_is_named_here`, which scans the package for
satellite writes and requires each writing module to reach the bump, with a named allow-list
for modules that only write satellites of a task they created in the same transaction.

**The small columns, and what reads each.**
* `pm_task_types.is_epic` — read by the new `core.is_epic_type`, which `assert_epic_has_no_
  parent` calls at its three sites. §3.4's rule stops keying off a SEED NAME, so a project
  can call its top level "Initiative" and still get it. Written through `admin.create_type` /
  `patch_type` and stamped by `tree._seed_root`; the migration backfills every type the old
  predicate matched, and un-flagging the *system* Epic is a 409 (the seed-name arm would
  still apply, so a 200 would be a write that reported itself applied while nothing changed).
* `pm_view_user_state` — read by `views.list_views`, which now returns each view with the
  **caller's own** overlay attached, plus `GET/PUT /projects/views/{id}/state`. It fixes
  WS-27y storing `collapsed_lanes` in the SHARED config, i.e. one person's collapse
  collapsing the lane for the whole company. Presentation only: `filters.
  VIEW_USER_STATE_KEYS` excludes filters, because two people must never be looking at a
  saved view that means two different sets of tasks. Its normaliser is **absent-preserving**
  and therefore deliberately not `normalise_view_config` with a different key set — that one
  fills a `group_by` default, which on an overlay would re-group the board for whoever
  collapsed a lane.
* ⚠️ **The session `user_id` denorm was NOT built, because it already exists.** Measured
  before writing: `chat_session.user_id` is `TEXT NOT NULL` and indexed by
  `chat_session_user_idx (user_id, updated_at DESC)` since migration 02, and
  `public."Session"` carries a `user_id` with an FK. P-28 asks for a denormalisation that is
  present in both session stores. `pm_task_statuses.color` was stored from migration 146 and
  rendered nowhere for twenty-one migrations; a column with no reader is not a feature, and
  the check that avoided repeating that is itself a test
  (`test_the_session_user_id_denorm_is_already_there`).

**R5 / tenancy.** Both new tables carry `organization_id NOT NULL REFERENCES organization`
(D-MT-3), `pm_view_user_state` through migration 161's `pm_organization_from_parent` trigger
(its 20th attachment), and both are in the regenerated `infra/postgres/generated/` phase
files — MT-1b's own lesson, since `pm_intake` and `pm_task_watchers` were once absent from
all four. `pm_task_types.is_epic` is a column on a table that already carries the key.
`routes/projects` stays at **zero** unbound sites and holds no H2 exemption; the feed takes
its tenant from `resolve_visibility` like every other read and declares no
identity-shaped query parameter (asserted).

⚠️ **The organization-delete trap, measured rather than reasoned about.** With a plain FK
and no guard, deleting an `organization` cascades to `pm_projects` → `pm_tasks`, fires the
tombstone trigger, and the insert references the organization the same statement has already
removed:

```
ERROR:  insert or update on table "pm_task_tombstones" violates foreign key
        constraint … Key (organization_id)=(860f107d…) is not present in table "organization".
```

i.e. the first version made an organization **undeletable**. Fixed in the trigger, not by
dropping the constraint: it returns early when the tenant is already gone — which is also
the right answer, since a deleted tenant has no clients left to tell. The FK therefore stays
in migration 161's shape and `test_tenancy_boundary.py`'s new-table rule is satisfied on its
own terms rather than by an exemption.

⚠️ **A second hole the LIVE harness found and the hermetic suite could not.** A tombstone
left by a project CASCADE names a project row that no longer exists, so the
project-visibility closure — which resolves grants through `pm_projects` — can never match
it. With the closure alone, the single deletion that strands the most rows on a client was
the one deletion the feed could not report. The query gained a second arm for tombstones
whose project is gone, still bounded by the tenant predicate; what a member can learn from
it is the uuid and instant of a task in a project of their own company that has since been
deleted, with no title and no content. **Measured:** deleting that arm leaves the whole
hermetic suite green and turns `live_ws27ae_delta.py` red, so the comment above the line says the
live script is its only fence.

**Verification.** `tests/unit/test_projects_delta.py` — 41 hermetic cases. `tests/live/
live_ws27ae_delta.py` — **32 checks against Postgres 16**, two organizations whose tasks are
stamped at identical instants: alpha's feed never returns beta's row or removal and vice
versa, paging one row at a time across a shared instant delivers each exactly once, a row
written this second is withheld and the same row delivered once it ages past the lag, a
project CASCADE leaves a tombstone the endpoint never touched, the human task id survives
the row, the per-user overlay round-trips through JSONB with the tenant filled by 161's
trigger, another tenant 404s on the view, and an organization is still deletable.
Mutation-measured: degrading the keyset to a bare timestamp, deleting the horizon, dropping
the tombstone stream, weakening `has_more`, removing `record_activity`'s bump and bumping
only one end on an unlink each turn the hermetic suite red; removing the orphan-tombstone
arm turns the LIVE script red and nothing else.

**Amended 2026-12-29 (D288, §3.8a).** After LOG-2, `deleted_by` of a tombstone holds the person. The tombstone stays the
delta feed's own record. The text of a deleted task is in `pm_change_log`, and never in the tombstone.

**Owed, deliberately not built here.** (1) **Tombstone retention** — they are one small row
per deleted task and never swept; a sweep is a scheduled job touching real data, which D6
says belongs to `/workflows`, the shape WS-27z already had to hand over. (2) **No UI
consumes any of this yet**: the per-user overlay is served by `list_views` and the board
still reads `collapsed_lanes` from the shared config, so the behaviour changes only when a
frontend slice adopts it. (3) The feed has **no client** in-tree — it is built for the
agents/mobile consumers P-27 names.

### 11.28 WS-27al — the papercuts that were actually buildable (built 2026-08-11)

Wave 1. Frontend only — no migration, no API change, no new dependency. The ticket named
six items; **three were struck against the tree before a line was written**, and the
striking is the more useful half of this record.

**(1) `ControlLink` — `/projects` gets its first `<a href>` on a task.**
Measured at `ebf68f4e`: **zero** `<a href>` and zero `next/link` anywhere in the app's task
surfaces, so cmd/ctrl-click, shift-click and middle-click did nothing at all — the one
interaction every other application on the machine agrees on.

- `src/lib/controlLink.ts` — `shouldIntercept(event)`, pure. False for `button !== 0`,
  meta/ctrl/shift/alt, and an already-`defaultPrevented` click; true otherwise.
- `src/components/ControlLink.tsx` — a real anchor that calls `preventDefault()` and runs
  `onActivate` **only** when `shouldIntercept` says so.
- Wired into `TaskList.tsx` and `TableView.tsx`, at the **title cell**. ⚠️ The rows are
  `<tr onClick>`, and an `<a>` cannot wrap a `<tr>` — so the row keeps its handler and the
  link lives in the cell. `TaskCardShell` is deliberately untouched: it is a
  `role="button"` div by a decision recorded in its own comment (nested interactive
  elements inside an anchor are invalid HTML), so **cards were out of scope**.
- Two rules written into the component because both are silent when wrong: it is a **plain
  `<a>`, never `next/link`** (the target is the route the reader is already on; a `<Link>`
  would prefetch it once per row for a navigation that only happens in a *new* tab), and it
  **stops propagation unconditionally** — otherwise a plain click opens the panel twice and
  a cmd-click opens a tab *and* the panel, honouring the modifier by half.
- The href is `lib/card.taskDeepLink`, the same `/projects?task=<id>` the bell emits and
  `page.tsx` reads. No second spelling.

**(2) `data-prevent-outside-click`.** `src/lib/outsideClick.ts` — `shouldDismiss(target,
walk)` climbs from the clicked node and returns false on the surface itself, on any
ancestor carrying the attribute, and on a null target; `domClickWalk(surface)` is the one
DOM adapter. `NotificationBell` consumes it. ⚠️ **Stated honestly: the motivating case does
not exist in `/projects` yet** — nothing here portals a picker out of a dropdown, so today
the walker and the old `contains()` behave identically. It is built ahead of the need
because Wave 2 (Modal · Tooltip · Combobox) creates that case immediately and the
alternative is three hand-rolled answers arriving at once. **The walker takes an injected
parent/attribute accessor rather than an `Element` on purpose**: the runner is
`environment: "node"`, so a DOM-bound version would have no fence at all.

**(3) The overdue predicate — narrowed, and the ticket's own claim corrected.**
The ticket says "seven" predicates and that "today counts as due". **Both are wrong.**
Measured: three (`src/lib/taskCard.ts` · `app/projects/lib/mywork.ts` ·
`gateway/routes/projects/filters.py`), plus `app/tasks/lib/waiting.ts`'s
`isWaitingOverdue`, which is deliberately different under a documented contract and was
left alone. The real defect was narrower than "seven copies": **`mywork.ts`'s had
no completion check at all**, disagreeing with both `taskCard.ts` and the SQL filter. Its
body is now gone — it delegates to `@/lib/taskCard.isOverdue`, the `app/tasks/lib/utils.ts`
adapter shape — keeping only its local calling convention.
⚠️ **Corrected 2026-08-11, and the correction matters for how this reads.** An earlier
draft of this paragraph — and of the header bullet, and of the report that went to the
owner — said *"a finished task with a past due date rendered overdue in My Work."* **It did
not.** `mywork.isOverdue` had **no in-app caller at all**: `MyWork.tsx:353` draws the
overdue chip through `cardChips` → the shared `taskCard.ts` predicate, which was always
correct. This was a divergent exported helper waiting for its first caller — a latent trap,
not a visible bug. Worth closing, and closed; but a "measured" claim that nobody checked
against the call graph is exactly the kind of thing this file exists to stop repeating.
The export was kept rather than deleted because deleting it would delete the fence.
🔴 **`<` was NOT changed to `<=` and the SQL was not touched.** `taskCard.test.ts` and
`mywork.test.ts` both pin `<` with explanatory comments ("a task is late once the moment
has passed, not at the moment itself"). Whether today counts as due is a **doc blocker for
the owner**, not an agent's call.

**Struck, each for a measured reason.** (4) **Lazy tooltip mounting** — unbuildable:
**zero `Tooltip` components exist**, the app uses the native `title=` attribute, and there
is no positioning machinery to mount lazily. It is WS-27ak(2), Wave 2. (5) **Selected-first
ordering** — the ticket names no target multi-select; `FilterBar`'s tag row is a
permanently-visible chip strip with no "open" moment, so "sorted on open and frozen while
open" has no referent there. (6) **Selection self-heal** — **already shipped**:
`app/projects/page.tsx` prunes the selection against `onScreen` via `src/lib/selection.ts`'s
`prune`. Verified verbatim; nothing to do.

**Fences (R7), each mutation-measured.**

| Fence | Mutation applied | Result |
|---|---|---|
| `src/lib/controlLink.test.ts` — modifier cases, **middle-click asserted by name** (the upstream reference exempts meta/ctrl only and misses it) | dropped the `button !== 0` arm | 2 red |
| `src/lib/controlLink.test.ts` — "wired, not merely imported" source scan over `TaskList.tsx` + `TableView.tsx` (import · renders · has `href` **and** `onActivate`) | reverted `TaskList`'s title cell to a `<span>` | 2 red, import-half still green (the two halves are distinct) |
| `src/lib/outsideClick.test.ts` — bails on the attribute, **and dismisses the same chain without it** | dropped the `isGuarded` arm | 2 red |
| `src/app/projects/lib/mywork.test.ts` — a completed task with a past due date is not overdue, **and the same row still open is** | restored the pre-fix body | 1 red; the two `<`-pinning assertions stayed green |

⚠️ **"cmd-click opens a second tab" is review-only in this tree, and that is not faked.**
`vitest.config.ts` is `environment: "node"` with `include: ["src/**/*.test.ts"]` — no jsdom,
no `@testing-library`, `.tsx` tests are not collected. Adding a DOM environment to fence one
component is a substrate decision, not a papercut. What the fences prove is that the
decision is right and the wiring exists; that a modified click really opens a tab, and that
the four themes still draw the title identically now it is an anchor (Tailwind preflight
gives `a { color: inherit; text-decoration: inherit }`, so no colour was written), is
`DESIGN_SYSTEM.md` §8 and a human.

**Owed / noticed, deliberately not done.** The anchor makes every task title a tab stop —
correct for a real link and an accessibility gain over a `<div onClick>` row, but it changes
tab order on a long table and deserves a look. `/tasks`' list surfaces have the same missing
`<a href>` and are not in this slice.
### 11.29 WS-27am (narrowed) — the error boundary, and the third empty state (built 2026-08-11)

The ticket in §9.4.2 carries three items. **Two were built, one is struck**, and the strike
is the part worth reading.

**Struck: item 2, the loader/empty/error HOC.** The sentence is *"one HOC **per layout**"*
and it never says which layouts. `/projects` alone has five canvases plus `MyWork`, and the
clause reads tree-wide — so "done" is unknowable and the surface set would have been the
implementer's guess, not the spec's decision. Recorded as a doc blocker rather than closed
by guessing. `page.tsx`'s `renderState()` seam (WS-27ag left it marked) is untouched and
still owed.

**Item 3 — the per-layout error boundary — is the substance of the slice.** Measured before
building: **the tree had no error boundary at all** — zero `componentDidCatch`, zero
`ErrorBoundary`, no Next.js `error.tsx`. One malformed group shape thrown out of one card
took React's whole root down, and the user got a white document: no chrome, no nav, and
nothing saying which of "empty" and "broken" had happened.

- `src/components/LayoutBoundary.tsx` — the class boundary, mounted in
  `app/projects/page.tsx` around the canvas scroll region. Scoped to the **canvases**, which
  are the code that walks server-shaped data, so the tree, toolbar, filter bar and task panel
  stay alive while one canvas is broken: switching view, clearing a filter and picking
  another project are all still available, and all three are plausible ways out.
- **Retry bumps a key; it never clears a flag.** `state.attempt` is the guarded subtree's
  `key` and only ever increments. The arithmetic lives in `src/lib/layoutBoundary.ts` so it
  can be tested at all — vitest here is `environment: "node"` and its `include` covers
  `.test.ts` only, so a `.tsx` test is not even collected.
- `caught()` deliberately returns **only** `error`. It is `getDerivedStateFromError`, whose
  return value React *merges* — an `attempt` in it would reset the key on every crash and
  turn the key bump silently back into a flag clear. That is a fenced assertion, not a
  comment.
- The boundary is **keyed by layout and project** in `page.tsx`, so a crashed canvas does not
  follow the user to data that is fine.

**Item 1 — the no-permission arm — landed as a primitive capability, wired at no call site.**
Two-thirds of the triad shipped with S4 (§11.21): `src/components/EmptyState.tsx` plus
`app/projects/lib/emptyState.ts` already answer *filtered-to-nothing* and *never populated*.
The third arm renders its CTA **disabled rather than hidden**, so the reader learns the
action exists *and* that it is not theirs — hidden, they learn neither and go looking.
`EmptyStateAction` gains optional `disabled` / `disabledReason` (and `onClick` becomes
optional, because a disabled action has nothing to run); `emptyStateCopy` gains optional
`canCreate`, defaulting **true** so every existing caller renders exactly what it did. The
reason is rendered, not only tooltipped: a disabled button is not focusable, so `title`
alone is unreachable from a keyboard and never appears on a touch screen. Precedence is
**filtered → no-permission → status-axis → empty**, and the argued step is the middle one —
a viewer on a column-less board must not be told *"add a status"*, because unfollowable
advice reads as a broken app rather than as limited access. `TaskBoard`/`TaskList`/
`TableView` were **not** edited: an additive optional prop needs no call-site change, and
those files were held open by sibling slices.

**Fences added** (R7), all mutation-measured red and restored byte-identical:
`src/lib/layoutBoundary.test.ts` — the arithmetic (retry advances and never re-uses a key;
`caught` cannot reset it) **and** a source scan in `sharedTaskUi.test.ts`'s idiom asserting
the boundary is declared once, consumes the tested helpers rather than re-deriving them,
hands `attempt` to React as a `key`, and **is the scroll region's only child**, which is what
makes a seventh canvas guarded without anybody remembering to add a row. `emptyState.test.ts`
gains the no-permission arm — present-but-disabled, never absent, never enabled, and
outranked by filters.
Mutants: hiding the CTA (4 red) · enabling it (2) · rendering `MyWork` outside the boundary
(2) · dropping the boundary's `key` (1) · Retry clearing the flag (1) · dropping the child
`key` (1) · `caught` returning `attempt: 0` (2) · `retry` re-using its key (3).

⚠️ **Honestly outside any fence, and labelled review-only:** *"a malformed group shape must
not blank the app"* and *"Retry re-mounts rather than re-crashing"* need a render with a
throwing child. This runner has no jsdom and no testing-library, and adding a DOM substrate
to fence one component is a substrate decision, not a papercut ticket — so it was **not**
done. Those two claims are checked by throwing from a canvas and looking. The four-theme
sweep on the fallback is owed for the same reason every UI slice in this wave owes one: no
browser runs here. Also owed: `renderState()`'s retirement onto `EmptyState`, a caller that
actually passes `canCreate` (the per-project write grant is not on the client's row shapes
yet), and a `/tasks`-side boundary — `LayoutBoundary` is shared by placement, with one
consumer.

⚠️ **Corrected 2026-08-11 by adversarial review — the remaining wiring is TWO edits, not
one, and the second is the whole feature.** This entry said the arm needed "a caller that
actually passes `canCreate`". Passing it is necessary and **not sufficient**: both
consumers — `TaskBoard.tsx:558` and `TaskList.tsx:210` — render
`action={copy.filtered ? { label: "Clear filters", … } : undefined}`, i.e. they build their
own action and **discard `copy.action` unconditionally**. So a slice that only passes
`canCreate: false` would produce exactly the outcome the arm exists to prevent: a read-only
reader with **no CTA at all**, never seeing `disabledReason`, while
`emptyState.test.ts`'s *"offers the action DISABLED — never absent, never enabled"* stays
green. That is a fence that passes while the shipped screen does the forbidden thing — the
gap being a call site the fence cannot see. The follow-up must change both call sites to
prefer `copy.action`, and the fence for it has to be structural (the call site), not another
assertion about the pure module.
### 11.30 WS-27bd (narrowed) — the right-click menu, promoted; per-row pending (built 2026-08-11)

**Two of the five items in the §9.5.2 basket. Three were struck before any code was
written, each for a measured reason** — the strikes are the more valuable half of this
entry, because each one is a slice somebody would otherwise build.

**Struck (1) — "shortcuts release unclaimed keys".** Its stated fence (`preventDefault` is
not called when no handler is registered) is a good test **of a registry that does not
exist**. Keyboard handling today is three unrelated places — `projects/page.tsx`'s window
listener, `lib/search.ts`, `lib/commands.ts`'s `stepSequence` — so building it means minting
a **third** keyboard seam, which is a seam decision, not a papercut. And nothing binds
`Mod+F` anywhere in the tree (zero matches), so "falls through to find-in-page" is already
true by absence.

**Struck (3) — "clipboard failure never claims success": ALREADY TRUE.** All eight
`clipboard.writeText` sites were checked. Six carry an explicit `catch` that deliberately
does not flip "Copied", `/projects`' own site (`TaskPanel.tsx`) among them, with a comment
saying why. The two `.then()` sites in the chat components never run their success branch on
rejection either; they leak an **unhandled rejection**, which is a different and much
smaller defect and is recorded rather than swept in here.

**Struck (4) — "signature-keyed banner dismissal": no target.** No dismissible banner with a
persist-forever key exists. The nearest seam, `src/lib/dismissedTools.ts`, is already
id-keyed.

**Built (5) — the context menu, as a PROMOTION.** `/projects` had zero `onContextMenu` and a
working generic menu already existed at `app/tasks/components/ContextMenu.tsx`, wired at five
call sites. It was **moved** to `src/components/ContextMenu.tsx` with a re-export shim left
at the old path — /tasks' five call sites are unedited — and wired onto the board's cards
and My work's cards. `components/TaskCardShell.tsx` has accepted `onContextMenu` since S1 and
/projects simply never passed it, so the wiring is a prop pass-through and the shell is
**unchanged**. The ITEMS come from a new declared registry, `lib/taskMenu.ts` (Open · Copy
link · Select/Deselect · Change status, each with the context it is offered in), read by both
surfaces — one registry, two surfaces. Nothing new arrives from `page.tsx`: Open is
`onSelect`, Select is `onToggle`, and a status change is `onDrop` carrying
`buildColumnDropUpdate`'s axis patch with an **empty** position plan, so the card keeps the
manual order it had.

⚠️ **Scope: CARDS ONLY.** The row half of the basket's wording is deferred — table rows were
being made link-navigable in a parallel slice and two agents in one click path is how a
regression gets attributed to neither.

⚠️ **`lib/taskMenu.ts` is a SECOND registry at a different scope, deliberately, and this
corrects §9.5.2's wording.** The basket says the menu should read "the same action registry
the palette already uses". It cannot: `lib/commands.ts` is the **page** registry (go, view,
panel, project) and contains no task-scoped action for Open / Copy link / Select / Change
status to resolve to; a card menu assembled from what it does contain would read
"Widen the task panel · Custom fields · Import from ClickUp". Extending `commands.ts` with
task actions is a legitimate option and it changes the palette, the `g`/`v` sequences and the
printed shortcuts sheet at once — a ticket, not a side effect. What is enforced instead is
that the two registries stay **disjoint in both directions**, which is the "no second
vocabulary" property the sentence was reaching for.

**Built (2) — per-row pending and per-row error**, in `RelationsBlock.tsx`'s unlink rows.
State is a pure reducer, `lib/rowState.ts` (`pending: Set<id>`, `errors: Map<id, string>`),
so three concurrent unlinks are three independent spinners and one refusal is written under
the row it was about. Two rules that are easy to get backwards are written into it: a retry
does **not** blank the previous error on entry (it clears on success — the rule `MyWork`
already follows), and `prune` drops state keyed to a row that has left the list, so a message
cannot outlive the row it was attributed to. The add-link FORM keeps its own error: it is one
control, not a row.

**Fences (R7), all mutation-measured — 22 mutants applied, 22 killed.**
`src/lib/sharedTaskUi.test.ts` gains the structural row: **exactly one `ContextMenu` is
declared under `src/`**, and both apps consume it. The pre-existing THIRD copy inside
`app/email/components/EmailList.tsx` is a **recorded exemption naming it** — it is genuinely
the same interaction, but it carries flyout submenus and bulk-vs-single fan-out the flat
shared menu does not express, so retiring it is an email ticket (CLAUDE.md §5: existing
violations are findings for the board). The exemption is itself checked: the suite fails if
the file stops declaring one. `taskMenu.test.ts` pins which entries each surface is offered,
that the task's own status is the ticked one, that no separator opens or closes the menu once
a group is filtered away, that every emitted id traces back to a declared action through the
`<kind>:<discriminator>` grammar, and the disjointness cross-check against `COMMANDS`.
`rowState.test.ts` pins three-at-once with one attributed failure.

**Honest about what is NOT fenced.** "Right-click opens the menu at the pointer and Escape
closes it" is **review-only** in this tree: `vitest.config.ts` is `environment: "node"` with
`include: ["src/**/*.test.ts"]`, so there is no DOM and `.tsx` tests are not collected. The
viewport-flip, the click-away catcher and the Escape handler are the promoted file's own,
unchanged and already in production on /tasks' five call sites — but nothing here re-proves
them. **The four-theme visual pass is also owed**, as for every UI slice in this environment.

### 11.31 WS-27ak item (1) — the `Modal` primitive, and six dialogs onto it (built 2026-08-11)

**Status: BUILT + REPAIRED 2026-08-11. Branch `ws-27ak-modal-repair`, cut from `684e3f2f`
(itself cut from `be26999b`). NOT merged, NOT deployed.** Frontend only: no migration, no
gateway change, one new dependency. Verification at repair: `npx tsc --noEmit` exit 0 ·
`npx vitest run` 85 files / 1916 tests, exit 0 · `npx next build` exit 0 ·
`npx playwright test e2e/modal.spec.ts` **10 passed**, exit 0.

**Built.** `workbench/control_plane/src/components/ui/Modal.tsx` — a Metorite wrapper over
`@base-ui/react@1.7.0`'s `dialog` (D-PM-15's substrate; installed under the **new** name, not the
deprecated `@base-ui-components/react` whose `latest` is a release candidate). Semantic tokens
only, `<Icon name>` for glyphs, every control a `<Button>`. Six `/projects` dialogs render it:
`ShortcutsSheet` · `SearchPalette` · `ImportClickUp` · `FieldManager` · `TagManager` ·
`LifecyclePolicy`. **`app/projects/page.tsx` is unchanged**, as the audit required.

**`overlayOpen` survives, and that is the load-bearing part.** The wrapper is **strictly
controlled** — `open` in, `onClose` out, no internal open state — so `page.tsx:968-974`'s
`overlayOpen` is still derived from the page's own state and `:1039`'s window listener still
returns early on it. Fenced in a real browser: with a dialog up, `g` then `t` does **not**
navigate to `/tasks`, and the same sequence works again the moment it closes.

**Measured before → after, same harness, same page (`/projects`, no auth, no API mocking):**

| | before (`00c47c6b`) | after |
|---|---|---|
| `activeElement` after open | `BODY` | inside the popup |
| focus inside after 6 Tabs | `false ×6` | `true` for 10 Tabs and 6 Shift+Tabs |
| background marked | nothing | `aria-hidden="true"`, cleared on close |
| `activeElement` after close | `A` (an arbitrary anchor) | the opener, by identity |
| page scroll under an open dialog | scrolls | locked, no width change, freed on close |

**Repair round 1 (2026-08-11) — what the verifier and reviewer found, and what changed.**
The primitive's code was confirmed right; five of the seven findings were **documents lying
about the code**, which is the failure mode this spec keeps recording.

*Two behavioural defects, both fixed:*

1. 🔴 **The documented `finalFocus` fallback did not exist — focus landed on `<body>`.**
   `Modal.tsx` promised focus "falling back to Base UI's own resolution when it has unmounted
   — never `<body>`". There is no such fallback in the substrate:
   `FloatingFocusManager.js:476` drops `elementFocusedBeforeOpen` once `!isConnected`,
   `getPreviouslyFocusedElement()` filters disconnected elements and returns `undefined`,
   `getReturnElement` returns `null`, and **no `.focus()` runs at all**. Reachable in a
   dialog this slice converted: `ImportClickUp`'s only trigger is the empty-state button
   (`ProjectTree.tsx:140`), and a real import calls `onImported()` → `page.tsx` bumps
   `treeKey` → the tree refetches and **replaces the trigger while the dialog is still
   open**. Closing it then left `activeElement: BODY` — verbatim the pre-slice measurement
   this work exists to remove. **The wrapper now resolves it itself**, in a documented order:
   an explicit `finalFocus` ref if still connected → the opener captured *during the render
   in which `open` flips true* (an effect is too late — child effects run first, so the
   substrate has already moved focus in) → the page's `<main>` / `[role="main"]` landmark,
   focused with a `tabIndex={-1}` the wrapper adds and removes again on blur → and if the
   document has neither, **the docstring says focus is left on `<body>`** rather than
   claiming a guarantee. The landmark is focused by the wrapper in a microtask rather than
   handed back to the substrate, because Base UI's `getFirstTabbableElement()` would redirect
   a `tabindex="-1"` container to its first tabbable *child*, i.e. the first control on the
   page — a jump, not a return.
2. 🔴 **`max-h-full` was baked into the popup's base classes, so every call site's height was
   a dead knob.** Measured: `getComputedStyle(popup).maxHeight === "100%"` with
   `max-h-[80vh]` passed in — two `max-height` utilities of equal specificity are decided by
   the order Tailwind *emits* them, not the order in `class`, so `ShortcutsSheet`'s
   `max-h-[80vh]` and `ImportClickUp`'s `max-h-[88vh]` both lost and the importer rendered
   ~10% taller than designed. The default is now applied only when the caller has not
   expressed a height (`CALLER_SETS_MAX_HEIGHT`, any responsive prefix included).

*Three records corrected — the code was right, the documents were not:*

3. `Modal.tsx`'s own header asserted Base UI's `markOthers` "sets a real `inert` attribute …
   so find-in-page and a screen reader cannot walk into the page underneath". It does not
   (measured `[inert] = 0`); it sets `aria-hidden="true"` plus a `data-base-ui-inert`
   **marker**. The header now states the truth precisely — **screen readers cannot reach the
   background, Tab cannot leave the dialog (guard nodes), find-in-page CAN still reach it** —
   which is what §11.31's point 2 below already said and what the primitive's own file, the
   one every future call site reads, was contradicting.
4. `DESIGN_SYSTEM.md` §4a repeated the same false `inert` claim **and mis-named a fence**,
   which is an R7 violation: it credited conformance rule 8 with stopping "a hand-rolled
   dialog … becoming the seventh scrim colour", but rule 8 only forbids *importing*
   `@base-ui/react` outside `src/components/ui/` — a `fixed inset-0 bg-black/60` div imports
   nothing and is exactly the 70-file status quo. §4a now separates each fence from what it
   does **not** do, and a **real, narrow structural fence** was added:
   `conformance.test.ts`'s *"the converted `/projects` dialogs do not grow an overlay back by
   hand"* — none of the six converted files may contain `fixed inset-0` (they grep clean
   today, so it passes on arrival and catches the regression), plus a companion case that the
   six still import `Modal` so the scan cannot go vacuous. The claim that a *new* surface
   uses `Modal` is now labelled **advisory**, because nothing in this tree can tell a new
   dialog from a new dropdown scrim. §4a also said "six different values" and listed seven.
5. `e2e/modal.spec.ts` recorded a mutation measurement that does not reproduce — "0 dialogs
   with `Dialog.Backdrop` removed". Removing the backdrop alone is **10 passed / exit 0**,
   because `DialogPortal.mjs:38` renders an `InternalBackdrop` whenever `modal === true` and
   that alone keeps `outsidePressEvent` at `'intentional'`. The assertion is still a genuine
   discriminator; the mutation that reaches `'sloppy'` is **both** halves (backdrop removed
   **and** `modal="trap-focus"`), measured **8 passed / 2 failed**. The comment now records
   that run and names `conformance.test.ts` as the static guard on the backdrop's presence.

*Two minor:* `ShortcutsSheet` passed both `label` and `title` and the `label` was dead (the
wrapper uses it only when there is no `title`) — dropped; and every converted dialog's close
button had become the generic `aria-label="Close"`, where this sheet previously said "Close
the shortcuts sheet". A `closeLabel` prop (default `"Close"`) restores the specific name.
`ImportClickUp`'s subtitle was being `truncate`d by `<Dialog.Description>` and clipped on a
phone — *"Every Preview writes nothing. Only the buttons that say so write."* — so the
description wraps now; the title still does not.

**Fence:** `workbench/control_plane/e2e/modal.spec.ts` — **10** cases, Playwright (D-PM-21),
all mutation-measured. The repair's own measurements: passing `finalFocus` straight through
(the pre-repair wrapper) → **9 passed / 1 failed**, `activeElement: BODY`; re-baking
`max-h-full` unconditionally → **9 passed / 1 failed**; adding `fixed inset-0` to
`TagManager` → conformance **31 passed / 1 failed**; breaking one of the six `Modal` imports
→ conformance **31 passed / 1 failed** on the companion guard. `npm run test:e2e` **could not run in this environment at all** (it set
neither `PLAYWRIGHT_*` variable and Playwright looked for a browser revision that is not
installed); it now goes through `scripts/run-e2e.mjs`, which fills them in when the pre-installed
Chromium is really there and changes nothing otherwise. Static fence: **conformance rule 8** —
nothing outside `src/components/ui/` may import the substrate, plus a `package.json` check that a
*second* substrate cannot arrive through a vendored registry (D-PM-15 condition 2). Rule 8 tripped
the suite's own rule-count assertion, so `workbench/control_plane/AGENTS.md` and the root
`CLAUDE.md` now say **eight**; that edit is mechanical and expected.

🔴 **Two of the ticket's done-whens are factually impossible against the substrate D-PM-15 chose.
Restated, not dropped — and not reported as met.**

1. **"outside-click dismissal only when the press both started *and* ended outside."** The
   behaviour is delivered; the mechanism named in the dispatch brief is not. **There is no
   `outsidePressEvent` prop on `Dialog.Root` in 1.7.0** — `dialog/root/useDialogRoot.mjs:23-33`
   computes it internally and returns `'intentional'` **whenever a backdrop element exists**
   (`<Dialog.Backdrop>`, or the internal one `<Dialog.Portal>` renders for `modal === true`). The
   wrapper renders both, exposes no way to turn either off, and conformance rule 8 asserts the
   backdrop is still there. ⚠️ The *discriminating* browser case is the direction nobody writes
   down: a press that starts on the backdrop and is **released inside** the dialog. Measured —
   `intentional` keeps it open, `sloppy` has already closed it on `pointerdown`. The
   drag-out-of-the-dialog direction the ticket names does **not** discriminate the two (Base UI's
   `insideReactTree` guard covers it either way), which is exactly the sort of fence that passes
   for the wrong reason.
2. 🔴 **"the background is `inert`, not merely covered" is NOT met, and cannot be by this
   substrate.** `@base-ui/react@1.7.0` **never sets a real `inert` attribute** on the background:
   `FloatingFocusManager.mjs:339` calls `markOthers(…, { ariaHidden: modal })` and nothing in the
   package passes `inert: true` (`markOthers.mjs:147-155` defaults it to `false`). What it does is
   `aria-hidden="true"` plus a `data-base-ui-inert` marker, and focus containment via guard nodes.
   **Consequence:** a screen reader cannot walk into the background and Tab cannot leave the
   dialog — but **find-in-page still can**. The dispatch brief asserted the opposite ("its
   `markOthers` sets a real `inert` attribute on siblings"); that is wrong for 1.7.0 and the code
   is cited above. Closing the gap means either a Base UI change or the wrapper marking body
   children itself, which is a second implementation of `markOthers` and therefore **a board
   decision, not an agent's**.

**Deliberate behaviour changes, recorded because they are changes.** `FieldManager`, `TagManager`
and `LifecyclePolicy` had **no** Escape and **no** outside-press dismissal at all; they have both
now, uniformly, because a primitive whose behaviour is per-call-site is not a primitive.
`TagManager`'s inline rename gained `stopPropagation` on Escape so the first press still leaves the
field rather than closing the dialog — the substrate binds Escape on `document`, which sits above
React's root container. `ShortcutsSheet` lost its own window-Escape listener (the reason for it —
"nothing in the sheet is focused" — no longer holds) and the search palette moved from `pt-24` to
the shared `pt-16`.

**`src/lib/outsideClick.ts` is NOT consumed by this Modal, deliberately.** Its docstring names
"Wave 2's Modal / Tooltip / Combobox" as why it exists ahead of need; Base UI brings its own
outside-press handling with a start-and-end rule the hand-rolled walker does not express. It
remains the answer for a popover we do not build on the substrate. Written down in
`AGENTS.md` rule 8 so the tree does not have two answers and no record of why.

**Retirement owed, not done:** `app/email/components/automation/ui.tsx:15` exports a second
`Modal` with **five** consumers and no focus trap, focus return, scroll lock, `role` or
`aria-modal`. Its call sites were left alone. Naming it here is the same move WS-27bd made for the
email `ContextMenu`; adding a sixth consumer is the thing not to do.

**Also verified, since D-PM-15 flagged it as unknown:** Next 16.2.6 / Turbopack interop with Base
UI **works** — `npx next build` exit 0 with the substrate imported.

**Not built, and not attempted:** items (2) Tooltip and (5) Skeleton (NO-GO — their done-when is a
count of the problem), (3) Toast, (4) Combobox. **Owed:** the four-theme visual pass, as for every
UI slice here — no test in this tree looks at a layout. *(Toast landed afterwards as slice 2 —
§11.32.)*

### 11.32 WS-27ak item (3) — the `Toast` primitive, and the two things its own tests got wrong (built 2026-08-11, repaired and verified 2026-08-12)

**Status: BUILT on `ws-27ak-toast`, VERIFIED 2026-08-12, merged via PR #430.** Frontend only: no
migration, no gateway change. `src/lib/toast.ts` (the message rules, the dedupe key and the promise
state machine, as a pure module) + `src/components/ui/Toast.tsx` on `@base-ui/react@1.7.0`'s
`toast`, wired at four call sites (`layout.tsx`, `NotificationBell.tsx`, `TableView.tsx`,
`TaskPanel.tsx`), fenced by `src/lib/toast.test.ts`, `e2e/toast.spec.ts` and an extension of
conformance rule 8.

**Verified independently 2026-08-12** (the implementing agent died on an API limit before any of
this ran, and the PR was opened as a draft saying so): `npx tsc --noEmit` exit 0 · `npx vitest run`
**88 files / 1983 tests** exit 0 · `npx next build` exit 0 · **`npx playwright test e2e/toast.spec.ts`
6/6**, with `e2e/modal.spec.ts` 10/10 as the control.

🔴 **Two of the six browser tests were red, and BOTH were the test's fault, not the component's.**
Worth recording because each is a trap the next e2e author will hit:

1. **`[role="alert"]` counted Next's route announcer.** Next renders a permanent assertive live
   region, `#__next-route-announcer__`, inside a **shadow root** on `<next-route-announcer>`.
   Playwright's selector engine pierces open shadow roots and `document.querySelectorAll` does not
   — so the page reads as one alert from the console and two from the test, and every count in that
   test was off by one. Now excluded by id.
2. **`getByRole` cannot see a high-priority toast's controls.** `priority: "high"` — which is what
   makes an error assertive — also makes Base UI stamp `aria-hidden="true"` on the *visible* toast
   until the viewport is focused (`ToastRoot.mjs:418`), deliberately, so a reader is not told the
   same thing twice. Its `Retry` and dismiss buttons go out of the a11y tree with it. The two clicks
   are now structural, with the reason written at each; **F6 is the reader's way in** and the last
   test in the file already walked that path.

⚠️ **And one fence in the snapshot was dead — found by mutation, not by reading.** The test named
*"a keyed re-fire updates the toast rather than stacking a second one"* fired the second toast from
the **Retry** button, whose handler closes the toast *before* re-running the closure (deliberate:
closing afterwards would dismiss the toast the retry had just raised). With nothing on screen there
is nothing to stack against, so with `toastIdFor` stubbed to `undefined` the test **still passed**.
The second fire now comes from pressing "Mark all read" again — the button survives a failed mark,
and the error toast is still up. Measured under the same mutation: **2 toasts mid-flight and 2
settled**, test red. Dedupe was never unfenced (`toast.test.ts` pins `toastIdFor`, 2 tests red under
the mutation) — but nothing in a browser proved the *behaviour*, which is what the name claimed.

**Owed, unchanged:** the four-theme visual pass (Fluent → Material → Graphite), as for every UI
slice here. And the constraint the docstring carries stands: **do not raise a toast from inside a
`Modal`** — `markOthers` hides the toast portal as a sibling of the dialog portal, so the three
wired call sites are all outside dialogs. Lifting it is a board decision, not a call site's.

### 11.33 WS-27be — the search index nobody could use, and the missing minimum (built 2026-08-11)

**Status: BUILT 2026-08-11. Branch `ws-27be-trgm-search-index`, cut from `583a0d38` on
`claude/paca-research-task-management-a1f6zd`. NOT merged, NOT deployed.** One migration
(`170_projects_search_trgm.sql` — number taken from the directory at build time, R1; re-check at
merge), one gateway module changed, no API shape change, no frontend change. Verification:
`uv run ruff check <the six touched files>` exit 0 · `uv run pytest tests/unit/test_projects_filters.py
tests/unit/test_projects_migration.py tests/unit/test_projects_search.py tests/unit/test_projects_routes.py
tests/unit/test_migration_prefixes.py` **294 passed**, exit 0 · the whole `/projects` unit surface
(20 files) **669 passed**, exit 0 · `uv run python tests/live/live_ws27be.py` **23 checks, all
green**, exit 0, against a real Postgres 16 with 60k seeded tasks.

**The defect, restated from the plans rather than from the ticket.** `146_projects.sql` created
`idx_pm_tasks_fts` over `to_tsvector('english', title || ' ' || description)`. Nothing has ever
used it: both readers of those columns — `search.py::_SEARCH_SQL` and
`filters.build_task_filters` — spell the predicate `ILIKE '%…%'`, and no `to_tsvector` index
serves `ILIKE`. Measured at 60k rows, the `BEFORE` plan reaches `pm_tasks` through
`idx_pm_tasks_project_id`, applies the ILIKE as a **`Filter`**, and throws away **59,935 rows**
to return 51.

**The decision, and the sanity check the owner asked for.** `pg_trgm` + `gin_trgm_ops`, not
`websearch_to_tsquery`. The owner's reasoning holds and is worth restating as a *product* claim,
not a performance one: full-text search stems (`parsing` stops matching `parser`), drops
stop-words, and cannot match inside a word at all — `task_i` would return nothing for `task_id`,
and `50%` and `#42` stop meaning what they mean. Our search box is documented as
substring-oriented (§11.18, and `like_escape` exists precisely because people search
identifiers). Trigrams keep every answer byte-identical. `EXPLAIN` confirms the planner takes
them, so the "recommend dropping `idx_pm_tasks_fts` instead" branch did not have to be taken.

**Measured, same harness, same statements, before → after** (`tests/live/live_ws27be.py`, 60k
tasks in one tenant, plans taken with the caller's REAL bound parameters through asyncpg — not a
hand-written `EXPLAIN` with the term spliced in as a literal, which answers a different question):

| statement | before | after | rows filtered before → after |
|---|---:|---:|---|
| `/projects/search?q=quicksilver` | 652.9 ms | **0.71 ms** | 59,935 → 2 |
| `/projects/search?q=1234` (numeric) | 558.5 ms | **0.30 ms** | 59,985 → 2 |
| `/projects/tasks?q=quicksilver` | 441.7 ms | **0.31 ms** | 59,935 → 1 |

The claim that carries this is not the millisecond count, it is the plan line: `Filter: (title
~~* '%quicksilver%')` became `Index Cond: (title ~~* '%quicksilver%')` under a `BitmapOr`.

**Three indexes, and the one that was nearly missed.** A `BitmapOr` forms only when every arm is
indexed well. `search.py::task_number` turns `#42` — or a bare `42` — into a third arm,
`OR task_number = 42`, and **`(root_project_id, task_number)` looks like it covers that and does
not**: `task_number` is its second column, so the arm is answered by reading the *whole* composite
index. Postgres does exactly that rather than give up, and the plan prints `Bitmap Index Scan on
pm_tasks_root_project_id_task_number_key`, a line that reads like the index working. It costs
1693 planner units and 298 buffers against 4.4 and 1 for a dedicated btree; on a 240k-row
measurement database the planner abandoned the disjunction altogether and the whole search fell
back to a scan (195 ms vs 1.6 ms). So `idx_pm_tasks_task_number` ships in the same migration.
⚠️ **This is one line beyond the ticket's literal "index on the searched columns", and it is
named here rather than absorbed**: without it the fix is invisible to anyone who types a task
number, which in a task tracker is constantly.

**R6 — `idx_pm_tasks_fts` is deliberately NOT dropped.** Removing the only other text index in
the same change that introduces an untried one, on a ladder we cannot roll back, is the trade the
rule exists to refuse. **The follow-up and its trigger, recorded so it is not lost:** once
`pg_stat_user_indexes.idx_scan` for `idx_pm_tasks_title_trgm` is **non-zero** on the live database
and for `idx_pm_tasks_fts` is still **zero** (`SELECT indexrelname, idx_scan FROM
pg_stat_user_indexes WHERE relname = 'pm_tasks'`), `DROP INDEX idx_pm_tasks_fts` is a migration of
its own. It reclaims ~18 MB per 240k tasks and, more usefully, stops the next reader believing
search is covered. Fenced meanwhile: `test_the_old_full_text_index_is_not_dropped_in_the_same_change`.

**The missing minimum, and why it is `FALSE` rather than a dropped clause.** `filters.py` accepted
any non-empty `q`; `search.py` has always enforced `MIN_QUERY = 2`. The constant **moved into
`filters.py`** and `search.py` re-exports it — one rule, one definition, and the dependency arrow
already pointed that way. A sub-minimum `q` now appends a literal `FALSE`, so the answer is
`{"rows": [], "total": 0}`, matching `search.py:228`'s empty-result-not-422 choice; the plan is
`Result → One-Time Filter: false` and `pm_tasks` is never touched (0.016 ms). **Dropping the
clause would have been the worse fix**: a one-character `q` would return the whole board, so a
client that sent it renders an unfiltered list believing it is filtered.

**The client needed no change, and that is the point.** `FilterBar.tsx:162` sends what was typed
and renders what the server answers, so with empty-result semantics the two agree by
construction. Teaching the client the threshold would put a second copy of `MIN_QUERY` in
TypeScript — the disagreement this ticket was opened about, reintroduced on the other side.

**Honest limit, measured not assumed: `MIN_QUERY = 2` is one character below what a trigram index
can serve.** `pg_trgm` extracts whole trigrams from the pattern and `%qu%` contains none. The
planner still *names* the index in the plan — and then reads every entry: **127.5 ms** for `?q=qu`
against 0.31 ms for a 3-character term, i.e. no better than before. Raising the minimum to 3
would make every accepted query servable, but "qa", "ui" and "hr" are real searches, so it is a
**product decision and is owed, not taken**. The harness prints both numbers on every run so the
cost stays visible.

**Tenancy (R5).** No new table, nothing to key. The index does **not** defeat the tenant
predicate: the trigram bitmap finds candidate rows and `organization_id = :vis_org` plus the grant
closure are applied as filters above it, so the row set is unchanged. Fenced live in two
directions — org A's search for the planted token returns its own hits and not org B's
identically-titled task; org B's returns exactly its one.

**Fences (R7), each mutation-measured.** Ten source mutations, each turning a named test red:
dropping the `FALSE` clause (3 fail) · removing the minimum (6) · lowering it to 1 (7) ·
`search.py` declaring its own `MIN_QUERY` (7 — the value comparison alone would **not** catch this,
because CPython caches small integers, so the fence is structural) · dropping the LIKE escape (3) ·
deleting the description index (1) · deleting the `task_number` index (1) · removing
`CREATE EXTENSION` (1) · un-guarding a `CREATE INDEX` (1) · adding the `DROP INDEX` this migration
must not carry (1). The live harness was mutation-measured too: deleting the `task_number` index
from the migration turns two of its checks red and its exit code to 1.

⚠️ **One existing fence was rewritten, not deleted.**
`test_the_list_endpoint_escapes_too_not_only_search` asserted on the **source text** of the single
line this ticket had to reshape — so it failed on a refactor whose subject it did not touch, and
would equally have passed on a rewrite that kept the spelling and dropped the behaviour. It now
asserts on the **bound pattern** `build_task_filters` hands the database, across four
metacharacter cases. Same claim, strictly stronger.

**Not done, deliberately.** The `idx_pm_tasks_fts` drop (above, with its trigger) · raising
`MIN_QUERY` to 3 (product decision, owed) · anything on the `to_tsvector` route (the decision went
the other way and the plans support it) · a per-tenant partial index (`pm_tasks` is not big enough
for that to be anything but a guess).

### 11.34 WS-27bc (the one dispatchable slice) — `pagedPicker`, a pure module with no picker in it (built 2026-08-11)

**Status: BUILT 2026-08-11. Branch `ws-27bc-paged-picker`, cut from `583a0d38` on
`claude/paca-research-task-management-a1f6zd`. NOT merged, NOT deployed.** Frontend only:
**no migration, no gateway change, no new dependency, no component, and no call site wired.**
Verification: `npx tsc --noEmit` exit 0 · `npx vitest run` **86 files / 1947 tests**, exit 0
(base was 85 / 1916 — this slice is the one new file and its 31 cases).

**The ticket is still NO-GO; this is the substrate-independent remainder** §9.5.2's audit
identified as genuinely unbuilt. Everything the audit blocked stayed blocked and is listed below
rather than quietly skipped.

**Built.** `workbench/control_plane/src/app/projects/lib/pagedPicker.ts` +
`pagedPicker.test.ts` — four pieces of arithmetic and nothing else:

1. **`shouldLoadMore(scrollTop, clientHeight, scrollHeight, threshold = 48)`** — pure numbers,
   no element and no `IntersectionObserver`, because `vitest.config.ts` here is
   `environment: "node"` and a decision taken inside a component would have no fence at all.
   Two boundary rules are deliberate and both are asserted: **at** the threshold counts as
   reached (`<=`, not `<` — a scroller resting exactly on the line would otherwise wait for a
   pixel of scroll a trackpad's momentum may never deliver), and a scroller whose content does
   not fill its viewport is **already at its end**, which is the classic "first page did not
   fill the box so no scroll event ever fires and paging stalls at page 1" bug answered in the
   predicate rather than at each call site. A non-finite measurement asks for nothing.
2. **`appendPage` — dedupe by id, first position wins, last payload wins.** The hazard is real
   and not defensive: `/projects/tasks` is ordered by `updated_at`, so page N+1 is a second
   query against a table that moved in between and a row can legitimately come back. Keeping the
   **first position** stops the list re-sorting under the reader's cursor; keeping the **last
   payload** stops it rendering a title we have just been told is stale.
3. **A terminal state that is derived, never flagged.** `done` is a property of the page in
   hand (`page.length < pageSize`), not a `hasMore` boolean kept beside the rows that can be
   updated on one path and not the other. ⚠️ It is computed from the **raw** page length, never
   from how many rows the dedupe actually added — a full page whose rows were all already on
   screen adds nothing, and reading that as the end of the list truncates the picker at whatever
   the reader happened to have seen. `pageSize <= 0` is treated as done, or the caller asks
   forever for a page that cannot contain anything.
4. **The min-length gate and the stale-response guard are both IMPORTED.** `MIN_QUERY` and
   `isCurrent` come from `app/projects/lib/search.ts` (`:27` and `:80`), which already mirror
   `gateway/routes/projects/search.py:72` and already solve the out-of-order-response bug. A
   third copy of the number, or a second query comparison, is the CLAUDE.md §5 defect — and this
   module is precisely where someone would add one.

**The structural assertion is the reason this file was worth writing carefully.** A behavioural
test cannot tell a shared constant from a second copy that happens to hold the same number today,
so `pagedPicker.test.ts` closes with a source scan (the `controlLink.test.ts` /
`sharedTaskUi.test.ts` idiom, rooted at `src/` via `import.meta.url` so a checkout with agent
worktrees does not scan itself): the module must import both names from `./search`, must declare
neither itself, and must actually **call** `isCurrent(` and reference `MIN_QUERY` outside the
import line — an import a module never uses is what a half-finished revert leaves behind.

**Fences mutation-measured 9/9 red, file restored byte-identical:** `<=` → `<` at the threshold
(2 red) · dedupe removed, pages concatenated (5 red) · a repeated row keeping its stale payload
(2 red) · `done` derived from accumulated growth instead of the raw page (1 red) · the
stale-response guard removed (2 red) · `>=` → `>` on the minimum (3 red) · the `pageSize <= 0`
guard removed (1 red) · the minimum no longer trimming (1 red) · **`MIN_QUERY` re-declared
locally instead of imported (2 red — the §5 rule made executable).**

🔴 **Struck, corrected in the module's own docstring: the ticket's central justification.**
WS-27bc claims the minimum stops "a leading-wildcard scan with no index behind it." It does not.
The gateway's predicate is `ILIKE '%…%'` either way and `'%ab%'` is exactly as unindexable as
`'%a%'`; `pg_trgm` appears zero times in `infra/`. What the minimum bounds is the **result set**,
in the gateway's own words (`search.py:68-71`): "returning half the workspace."

**Not built, each for a recorded reason — these are findings, not omissions:**
- **No debounce helper, shared or local.** There are **seven** ad-hoc copies in the tree
  (`projects/lib/search.ts`'s `DEBOUNCE_MS = 180`, `FilterBar.tsx:162`'s inline `300`,
  `RecipientInput`'s `200`, …) and no shared one. Minting an eighth is the defect; minting a
  shared one and leaving seven is half a seam. That is its own ticket, and the ticket's "300ms"
  is the number it has to reconcile.
- **No component, no popover, no listbox.** A picker's surface owes `aria-expanded`,
  `aria-controls`, `aria-activedescendant`, focus return and outside-press — all of which
  D-PM-15 condition 1 says arrive as a wrapper under `src/components/ui/`. Hand-rolling that
  shell here is the second-substrate failure condition 2 exists to prevent. The surface half is
  re-sequenced **behind** WS-27ak, not beside it.
- **No endpoint change, and no fallback below the minimum.** `/projects/search` is
  capped-not-paged by a recorded decision in its own module docstring and answers `{"rows": []}`
  to an empty `q`; `/projects/tasks` is paged with no minimum and no ranking. `isSearchable`
  therefore reports the fact and stops — choosing between straddling the two (the list visibly
  reorders at the two-character boundary) and reopening `search.py`'s paging decision is a
  decision, not an edit.
- **Nothing is wired to a call site.** The eventual target is `RelationsBlock.tsx`'s
  `<Input placeholder="task id">` (`:336-347`), the only true long-list surface in `/projects`.
  ⚠️ Recorded for whoever wires it: `search.py`'s `exclude_relatives_of` was built for exactly
  that picker (WS-27w item 5) and has **zero client consumers** today.

**Owed:** nothing visual — this slice renders nothing, so the four-theme pass does not apply to
it. What it cannot prove is that a real scroller fires at the right moment; there is no DOM and
no e2e here, and that stays review-only until the surface half lands.

### 11.35 WS-27bg slice 1 — the run-state axis, archive, and three automations that would have corrupted data (built 2026-08-13)

**Migration 171** (`171_projects_run_state.sql`, number taken at build time per R1 —
**re-check at merge**). Frontend untouched; slices 2 and 3 carry the indicator and the
dated surfaces.

#### What shipped

* **`pm_projects.status` widens to the union** `queued · active · on_hold · stopped · done ·
  archived` — the expand half of R6. `archived` is *retained in the CHECK* so the pre-restart
  gateway keeps validating through the deploy window, and its removal is a named later release
  rather than folklore. **`core.RUN_STATES`** is the axis proper (five values); **the write
  path validates against RUN_STATES, not PROJECT_STATUSES**, so a caller cannot PATCH a project
  to `status='archived'` without stamping `archived_at` and so recreate the very defect D-PM-25
  removes.
* **`archived_root_id`**, and it is the reason archive is reversible. `POST /nodes/{id}/archive`
  stamps the project's whole subtree with the id of the project the user actually archived;
  `POST /nodes/{id}/unarchive` clears exactly the rows carrying that id. A subproject somebody
  had **already** archived on its own keeps its own origin and therefore *survives* the parent's
  restore. Unarchiving a project that an ancestor swept in is **refused with the ancestor named**
  — the `_refuse_lifecycle_on_child` move, keeping the incoherent state (a visible subtree inside
  a filed one) unreachable rather than documented.
* **The read path derives, and costs no task write.** `filters.build_task_filters` gains
  `EXISTS (… pm_projects p WHERE p.id = t.project_id AND p.archived_at IS NULL)` under the
  **existing** `include_archived` flag rather than a second one.
* **One predicate, three call sites** — `core.is_runnable` / `runnable_project_clause`,
  consulted by the lifecycle sweep, the recurrence spawn and the agent dispatch.

#### 🔴 The finding: the lifecycle sweeper would have cancelled paused work

`run_lifecycle_sweep` walked every root with a policy and moved stale OPEN tasks into the
closing lane with **no project-status predicate at all**. Harmless only while `status` meant
nothing — which is exactly how long it had been. The moment `on_hold` becomes real, a project
paused for a quarter under a three-month close policy has its whole backlog moved to
`cancelled` by `system:workflow:<id>`, **through `apply_status_transition`**, so `completed_at`
is stamped, the `status_change` activity is written and recurrence fires. It is
indistinguishable from a person having done it, which is why nobody would find it for months.

Two smaller ones of the same family: recurrence would keep minting occurrences into a paused
project, and `pm.task.assigned` would keep putting agents to work in one.

⚠️ **One subtlety the recurrence guard gets right and an obvious implementation gets wrong:**
the skip does **not** stamp `recurrence_spawned_at`. The ended-series path *does* stamp it, and
copying that would silently kill the series at the moment somebody paused the project. A pause
is not an end. Fenced live: *"the series is NOT stamped dead by the pause"*.

#### Verification

**R8 — a real Postgres 16, ladder replayed 01→171 into a throwaway database.**

* `tests/live/live_ws27bg.py` — **27 checks, all green**, driving the real endpoint functions
  (`archive_node`, `unarchive_node`, `list_tasks`, `run_lifecycle_sweep`, `spawn_successor`,
  `agent_dispatch.on_event`).
* **Every automation check is run TWICE** — once `on_hold` (must not fire) and once `active`
  (must fire). A guard that refuses everything passes a one-sided test, and three of these are
  one-line `continue`s.
* **Mutation-measured, five mutants, each caught:** remove the sweep guard → the paused check
  goes red while the active one stays green · remove the recurrence guard → three red · remove
  the dispatch guard → two red · drop the `EXISTS` from the read → the archived task reappears ·
  **replace the subtree CTE with `id = :pid` → four red**, which is the check that a
  quietly-non-recursive walk cannot pass.
* **The backfill was verified on rows that actually exist**, not asserted empty: a database
  built to 170, seeded with two `status='archived'` projects — one with a prior `archived_at`,
  one without — then migrated. Both moved to `on_hold` + self-stamped origin; the one with a
  real 2024 filing date **kept it** (the `coalesce`, doing its job) rather than having it
  overwritten with `now()`. A second replay changed nothing.
* **Plan (R8):** the new `EXISTS` plans as a Hash Join / Nested Loop over
  `idx_pm_tasks_project_id`, **never a per-row `SubPlan`**, which is what the live check
  asserts. ⚠️ Deliberately a claim about SHAPE, not duration — a timing taken on a handful of
  rows is not a measurement (WS-27be's lesson).
* **Under FORCE ROW LEVEL SECURITY too.** The generated phase-4 policy set was applied and all
  27 checks re-run green; all 21 `pm_*` tables verified carrying `organization_id` + RLS +
  FORCE + a policy. Not required by the current board state (phase 4 is not enabled), and worth
  knowing before it is.
* Hermetic: `tests/unit/test_projects_run_state.py`, **17 tests**, including the mirror test
  that **reads the CHECK out of the migration** rather than restating it — the lesson
  `ACTIVITY_TYPES` records in its own docstring, after a hand-mirrored vocabulary 422'd every
  file upload while 25 tests stayed green. Mutation-measured: a value added to the tuple but
  not the CHECK goes red; `archived` smuggled back into `RUN_STATES` goes red.
* Full suite: **5999 passed, 51 skipped** (`-k "not memory_integration and not calendar"`).

#### ⚠️ Owed, and not fakeable from here

* **The backfill population.** Reading the live database is owner-gated reach (§6), so the
  count of `status='archived'` rows on prod is **asked of the owner at review**. The migration
  is correct at zero rows and at ten thousand; what cannot be produced from here is the number.
* **The contraction** that drops `'archived'` from the CHECK and from `PROJECT_STATUSES` — a
  later release, trigger named in the migration header.
* Slice 2 (indicator, picker, the project control surface that does not exist yet) and slice 3
  (overdue across four predicates, My Work, calendar/timeline honest overflow).

#### 📌 A process note worth keeping

`git checkout` was used to revert a *mutation* in `tree.py` and reverted **the whole file**,
because that file — unlike the other four — had no backup taken first. Caught immediately by
`git diff --stat` (the file had vanished from the change list) and re-applied. The lesson is
the cheap one: when mutation-testing, back up every file you are about to mutate, and diff the
tree afterwards rather than trusting that the revert did what it looked like.

---

### 11.36 WS-27bg slice 2 — the indicator, and the control surface that did not exist (built 2026-08-13)

Frontend only — **no migration, no API change**; slice 1's endpoints are the ones consumed.

#### What shipped

* **`PROJECT_STATES` in `src/lib/statusAccent.ts`** (D-PM-27) — label, hue and glyph per run
  state, a **closed lookup** that never falls through `resolveHue`. `active` → green,
  `on_hold` → amber, `stopped` → red, `queued` → gray, `done` → blue, labelled *Ongoing* and
  *Paused* over their stored values (D-PM-25).
* **`effectiveState` in `app/projects/lib/tree.ts`** — a node's state is its own, or the more
  restrictive thing an ancestor says, computed **on the way down the render** and written
  nowhere (D-PM-26). It returns `{state, inherited}` rather than one value, which is what lets
  the tree draw a pause somebody set *here* differently from one it merely inherits.
* **The indicator, in front of every project row**, replacing the generic folder glyph — in a
  tree where every row is a project, "this is a project" was carrying no information and the
  state is worth the slot. Inherited states draw at half emphasis and say so in their label.
* **`app/projects/lib/projectMenu.ts` + a right-click menu on the tree** — the run-state picker
  and Archive/Unarchive, on the promoted `ContextMenu` (WS-27bd). Pure builder, `themedIcon()`
  conversion at the surface, matching `taskMenu.ts`'s split exactly.
* **The actions run on the promise-bound toast** (WS-27ak slice 3's form) and re-read the tree
  rather than patching rows optimistically — archiving stamps a whole subtree server-side and a
  state change alters what every descendant *effectively* is, so the set of rows a write touches
  is not knowable from the row that was clicked. The archive toast reports `open_tasks`, which
  is the warning D-PM-26 asks for.

#### 🔴 Narrowed, with the reason stated rather than the item dropped

* **Delete is deliberately NOT added to the menu.** §9.8.4 asked that "archive is the default
  affordance and delete is deliberately harder to reach". `DELETE /nodes/{id}` is an
  unrecoverable cascade over the subtree, every task and every grant, and it has **never had a
  control in the UI** — so that criterion is satisfied most strongly by adding the reversible
  action and leaving the irreversible one exactly as unreachable as it was. Putting both into a
  menu people are still learning is how somebody loses a department.
  > 🟢 **SUPERSEDED 2026-09-19 (H-8). Delete IS on the menu now.** The narrowing above
  > held for one slice and then became the defect. A member who made a project by mistake
  > could not remove it, and no other surface could either. The ranking is kept, and the
  > DISTANCE now carries it: archive is one click, and delete is a menu entry that is last
  > and alone, then a dialog, then a count, then the project name typed back.
  > ⚠️ **The dialog may never say a node is empty.** `node_counts_sql` filters
  > `archived_at IS NULL` and `delete_node` does not, so a project under a lifecycle policy
  > summarises as 0 tasks and deletes hundreds. The counts are a floor, and the copy says so.
  > `projectDelete.test.ts` holds the fence.
  > 🔴 **One thing is NOT closed: the cascade is authorised by READ visibility alone.**
  > `delete_node` calls `load_visible_project` and nothing else. So a `group:<slug>` read grant
  > now reaches a destructive act. `archive_node` uses the same guard, and this slice widened
  > no server rule — it made the gap live. See **H-121**.
* **The bulk close on Stop is deferred.** D-PM-26 says stopping should *offer* to close open
  tasks. That is a modal, a bulk call and a count shown before agreement — a slice, not a menu
  item, and smuggling it in as a side effect of a state change is the exact shape D-PM-26
  forbids.
* **Rename was still owed here — ✅ SHIPPED 2026-08-25 in the slice-2 remainder.** It was not in
  §9.8.4's done-when and is **not built in this slice**; `ws-27bg-project-rename` (**PR #47**,
  built 2026-08-21) adds it: inline on the tree row rather than in a dialog, matching
  TagManager's rename idiom (§9.11). Frontend only — no migration, no API change, because
  `PATCH /projects/nodes/{id}` already accepted `name` and already listed it in
  `_TRACKED_PROJECT_FIELDS`, so the rename lands on the project timeline unaided. Fenced by
  5 cases in `projectMenu.test.ts` and 8 browser cases in `e2e/project-rename.spec.ts`.
  ⚠️ **The browser suite is not CI-wired** — nothing runs `e2e/` at all (H-27), which is the
  same gap this section's four-theme sweep depends on.

#### Verification

* `tsc` **0** · `next build` **0** · vitest **89 files / 2007 tests**, up from the 1983 baseline
  (+24: 9 `projectMenu`, 7 `statusAccent`, 8 `tree`) · conformance suite green, **no new
  baseline entries**.
* 🔴 **The four-theme sweep is FENCED for this surface, not promised.**
  `e2e/project-state.spec.ts` — **10 cases, all green** — drives a routed tree fixture in real
  Chromium under **Fluent, Material and Graphite** and asserts *five states resolve to five
  distinct computed colours*, that none is transparent, that an inherited state renders at
  reduced opacity, and that the five **glyph paths** differ so the state survives a reader who
  cannot separate the hues. Every slice since WS-27am owed this pass and several skipped it;
  this is the first Projects surface where it is a test rather than an intention.
* **Mutation-measured, four mutants, each caught:** route the project map through `resolveHue`
  → the D-PM-27 fence goes red (2 tests) · give two states the same glyph → red · stop deriving
  the inherited state → red (2 tests) · **make `on_hold` green in the vocabulary → the browser
  spec goes red in all three themes**, which is the one that proves the sweep discriminates
  rather than merely passing.

⚠️ **The unit tests assert a hue NAME; only the browser spec proves two names paint
differently.** That distinction is the whole reason the Playwright case exists: `statusAccent`'s
own header records a colour column that was stored correctly for months while every lane drew
the same grey, and no unit test could have seen it.

---

### 11.37 WS-27bg repair — the three guards disagreed about WHICH project (found and fixed 2026-08-13, after #437 merged)

**A defect in merged code, found by re-reading slice 1 before building slice 3.** No migration.

#### What was wrong

Slice 1 gave the three automation paths one predicate — and then handed each of them a
*different row*:

| Path | Read | Effect |
|---|---|---|
| `run_lifecycle_sweep` | the **ROOT** project, then acted on the whole subtree by `root_project_id` | read too **high** |
| `spawn_successor` | the task's **immediate** project | read too **low** |
| `agent_dispatch.on_event` | the task's **immediate** project | read too **low** |

So the subtree in between was governed by nobody, and it failed in **both** directions:

* a task in an **active subproject** beneath a **paused root** was correctly skipped by the
  sweep and **still spawned successors and still dispatched agents** — while `ProjectTree`
  drew that very subproject as *"Paused — inherited from a parent project"*. **The product
  said paused and the automation ran.**
* a stale task in a **paused subproject** beneath an **active root** was **swept and closed
  anyway**, because the sweep's candidate query selects by `root_project_id`.

Reproduced on a real database before any fix was written, rather than argued from the code.

#### The fix

`core.is_runnable_with_ancestors(db, project_id)` — one `WITH RECURSIVE` walk up the parent
chain reduced by `bool_and`, i.e. *"the most restrictive ancestor wins"* as SQL. It is the
server's copy of `app/projects/lib/tree.ts::effectiveState`, which slice 2's UI already used.
Consumed by both guards; the sweep's candidate query gains the same predicate as a `NOT EXISTS`
so **every task earns its own verdict from its own project's chain** rather than inheriting the
root's. Still derives, still writes nothing (D-PM-26). `is_runnable` survives for the
single-row case and now says in its docstring that it knows nothing about ancestors.

#### 🔴 The fence was DEAD on its first version, and only a mutation found it

The four new live checks passed **with the recursion deleted**. The fixtures (`T_REPEAT`,
`T_AGENT`) sat directly in `ROOT`, so pausing `ROOT` paused their own *immediate* project and
the ancestor walk was never exercised at all. Moving them into the grandchild — and re-arming
the series, which an earlier check had stamped — makes the mutation turn both checks red.

This is the second time in this workstream that a fence looked like coverage and was not (the
Toast slice's keyed-re-fire assertion was the first). Both were found the same way: **by
breaking the code on purpose and checking the test noticed.** A test written after the fix,
never run against the bug, asserts that today's behaviour is today's behaviour.

⚠️ A second, smaller test defect the same run: direction 2 initially read `T_STALE`'s closure
from **an earlier check's sweep** rather than its own. A fixture reused across checks must be
returned to a known state, or the later check measures the earlier one's leftovers.

#### Verification

* `tests/live/live_ws27bg.py` — now **31 checks green** (27 + 4), against real Postgres.
* Both directions asserted, each with its paired positive control (*"and the SAME task IS
  swept once its own project is running"*), because a guard that refuses everything passes a
  one-sided test.
* **Mutation-measured twice**: deleting the recursion left the first version green (fence dead),
  and turns the repaired version **red on both checks**.
* Hermetic: the fake was taught the chain query explicitly rather than left to fall through.
  ⚠️ Falling through would have answered `None` → `False` → *"nothing is ever runnable"*,
  silently disabling recurrence and dispatch across the whole suite while every assertion still
  read as a real refusal. `tests/unit` 5999 passed / 51 skipped.

---

### 11.38 D-PM-38 — the build record for Subtasks S1 and S2 (2026-09-26)

**The rule is in §12.9, and §12.9 is binding.** This section records what
slices S1 and S2 built against it. Read §12.9 for the owner's four decisions,
the approved design, and the engineering defaults.

#### What S1 and S2 built (2026-09-26)

No migration. A member sees two changes only. The delete copy is now true, and
the chip count leaves out hidden and archived children. The views draw nothing
new until S3 and S4.

| Item | Where | Fence |
|---|---|---|
| The parent of each row, in one query, under `task_visibility_clause` | `filters.attach_parent_context` | `test_projects_routes.py`, live check (a) |
| The chip counts visible children that are not archived (B4) | `filters._SUBTASK_COUNTS_SQL` | `test_projects_routes.py`, live check (b) |
| `top_level` on the list, the calendar, the export and the analytics dataset | `filters.build_task_filters` | `test_projects_filters.py` |
| `subtasks` in the view config and in the overlay | `filters.normalise_view_config`, `normalise_view_user_state` | `test_projects_filters.py` |
| My Tasks: `subtask_done`, a visible child count, and `parent` | `personal._MY_TASKS_SQL`, `attach_my_parents` | live checks (a) and (b) |
| A delete moves the subtasks to the grandparent (B10) | `core.lift_subtasks_to_grandparent` | `test_projects_routes.py`, live check (c) |
| The crumb words, the crumb, and the card shell's `parent` | `lib/taskCard.ts`, `components/TaskMeta.tsx` | `taskCard.test.ts`, `sharedTaskUi.test.ts` |
| The tree: any depth, orphans and cycles | `lib/taskTree.ts` | `taskTree.test.ts` |

The live checks are `tests/live/live_subtask_views.py`, on a fresh database.

**A hidden parent's title never leaves the server.** The visibility clause is
the WHERE of the parent query. A parent that the reader cannot see returns no
row, so the child carries `{hidden: true}` and no title.

**Why the delete changed.** The FK is `ON DELETE SET NULL`. So a delete made a
subtask of a subtask a top-level task, while the dialog said "moved up a
level". Both delete paths now move the children to the parent of the deleted
task first, in the same transaction.

**Two known gaps, recorded and not fixed here.**

- My Tasks counts children under the member's OWN grants, for the reason
  `MY_TASKS_FROM` gives. Its expander lists them through the board's
  visibility. For a `data:org:read` holder the two can differ, so the count
  can be lower than the list, or 0 with children behind it.
- A PROJECT delete still takes its tasks through the FK cascade. A child in
  another project then becomes top-level through `ON DELETE SET NULL`, not a
  child of its grandparent.
- The delta feed does not take `top_level` yet. §12.9 gives S3 the job.

**The overlay exception.** `subtasks` is the one overlay key that can fold
rows. §12.9 names it and says why.

S3 and S4 draw the views: the list nesting, the board modes, the FilterBar
control, the timeline and the My Tasks dedupe. S5 builds decisions 2 and 4.

### 11.39 D-PM-38 — the build record for Subtasks S3 (2026-09-27)

**The rule is in §12.9.** S3 draws the Projects views. My Tasks and the
Calendar app are S4.

No migration. One gateway change: the delta feed takes `top_level`.

| Item | Where | Fence |
|---|---|---|
| The Subtasks control, per canvas, with its default | `FilterBar.tsx`, `lib/subtaskView.ts` | `subtaskView.test.ts` |
| The member's overlay holds the mode, and the view is the fallback | `page.tsx` `changeSubtasks`, `subtaskView.storedSubtasks` | `subtaskView.test.ts` |
| `toConfig` and `fromConfig` keep `subtasks` | `lib/grouping.ts` | `grouping.test.ts`, `test_projects_filters.py` |
| Hidden sends `top_level`, and the delta feed takes it | `page.tsx`, `delta.py` | `test_projects_delta.py`, live check (d) |
| The list nests at any depth, and a new filter opens every parent | `TaskList.tsx`, `subtaskView.subtaskSections` | `subtaskViews.test.ts` |
| The list and the table draw one row set | `subtaskView.subtaskSections` | `subtaskViews.test.ts` |
| The table group count does not change on collapse (B7) | `SubtaskSection.count` | `subtaskView.test.ts`, `subtaskViews.test.ts` |
| The board draws each subtask card with its crumb | `TaskBoard.tsx` | `subtaskViews.test.ts` |
| A drag changes only the dragged subtask | `board.optimisticDrop` | `board.test.ts` |
| The calendar chip carries the crumb, and Hidden hides it | `CalendarView.tsx` | `subtaskViews.test.ts` |
| The timeline draws every level (B3) | `timeline.timelineRows`, `openTimelineRows` | `timeline.test.ts` |
| A promoted orphan on the timeline carries the crumb | `TimelineView.tsx` | `TimelineView.test.ts` |
| A subtask hit in search carries the crumb | `SearchPalette.tsx` | none, advisory |
| The nested-row mark is one component | `TaskMeta.NestedRowMark` | `sharedTaskUi.test.ts` |

**Where the mode lives.** A member's choice goes to that member's overlay on
the applied view. With no saved view applied, it goes to the project's board
view. So the choice is kept for each member and each project. The shared view
config keeps a mode only when somebody saves the view.

**The defaults.** The list and the table default to Nested. The board and the
calendar default to Separate and offer only Separate and Hidden. The timeline
is always Nested and shows no control.

**Hidden and the three list canvases.** The board, the list and the table share
one task read. The page sends `top_level` when the stored mode says Hidden, so a
switch between the three does not read again. On the board, a stored Nested
falls back to Separate.

**Each group finds its own orphans.** With the list grouped by status, a
subtask in another status than its parent is an orphan in its own group. It
shows alone with its crumb (decision 3).

**The timeline fix (B3).** `timelineRows` now walks `taskTree`, so every level
nests. Each row carries all of its descendants, so a parent bar folds in the
dates of a grandchild. A task that names itself as its parent is now one row.
Before S3 it was no row.

**The review round (PR #491).**

- **Select-all takes only the drawn rows.** It read every task in the groups,
  so a collapsed parent's subtasks were selected too. A bulk Done then
  completed tasks the member could not see. The list now builds the next
  selection from `drawnIds` (`subtaskView.selectAllDrawn`), the same rows the
  keyboard cursor walks. Fence: `subtaskView.test.ts`.
- **The client half of Hidden has a fence.** `paging.boardReadParams` builds
  the board read, and Hidden adds `top_level`. Without the flag, "Load more"
  pages over the full set and brings pages of subtasks. Fence:
  `paging.test.ts`.
- **The export follows Hidden.** `export.exportQuery` sends `top_level` for a
  Hidden board, so the file holds the rows on screen. Fence:
  `export.test.ts`.

**Known gaps, not fixed here.**

- The analytics dataset takes `top_level`, and no surface sends it.
- On a cold load, a member whose overlay says Hidden sees the subtasks for
  one read. The views read has not landed, so the first task read goes out
  without `top_level`. The page already reads the tasks again when the views
  arrive, and that second read is folded.
- The search palette crumb has no rendered test. The palette mounts a
  `Modal`, which does not render on the server.
- The visual rig at 390px shows the space overview and not the canvas. The
  mobile layout drops the selected project when the width changes, so the
  mobile shots do not show the S3 rows.

### 11.40 D-PM-38 — the build record for Subtasks S4 (2026-09-27)

**The rule is in §12.9.** S4 draws My Tasks and the Calendar app. My Tasks
is always Separate. The Calendar app always shows subtasks.

No migration. One new gateway door: `POST /projects/my/tasks/{id}/subtasks`.

| Item | Where | Fence |
|---|---|---|
| My Tasks draws each subtask once: under its parent, or flat with its crumb (B2) | `tasks/lib/subtaskRows.myTaskRows`, `TaskListGrouped.tsx`, `FlatList.tsx` | `subtaskRows.test.ts` |
| The parent's expander lists only the steps that are not on the list | `subtaskRows.otherSteps`, `stepsNotShown` | `subtaskRows.test.ts` |
| The My Tasks board and every flat row carry the crumb | `TaskCard.tsx` `showParent` | `subtaskRows.test.ts`, visual check |
| My Tasks draws no subtask icon by hand | `TaskListGrouped.tsx` uses `NestedRowMark` | `sharedTaskUi.test.ts`, exemption removed |
| "File as subtask" keeps the task on the list, before and after a reload (B8) | `taskStore.fileUnderParent` | `subtaskRows.test.ts` |
| A new step lands in the parent's open lane and states NEXT under a NEXT parent (B9) | `personal.step_status`, `step_overlay`, `_add_subtasks` | `test_subtasks_s4.py`, live check (c) |
| The checklist adds steps through the organize helper | `personal.add_my_steps`, `lens.lensAddSubtasks` | `lens.test.ts`, `test_client_route_contract.py` |
| A scheduled subtask is busy time for the planner (B1) | `planning._PM_*_WHERE` | `test_subtasks_s4.py`, live check (a) |
| A parent with a NEXT step of mine is not a candidate | `planning._LensSource.candidates`, `_PM_MY_STEPS_WHERE`, `calendar/components/shared.plannerCandidates` | `subtask_planner_parity.json`, `shared.test.ts`, `test_subtasks_s4.py`, live check (b) |
| The rail and a Calendar block carry the crumb | `UnscheduledRail.tsx`, `TimeGrid.tsx` | visual check |
| A one-hour step block keeps its crumb and drops the outcome line | `calendar/components/shared.blockLines` | `shared.test.ts`, visual check |
| The AI seam reads subtasks on every read (B13) | `item_lens._PmLens` | `test_subtasks_s4.py`, live check (d) |
| The clarify parent candidates leave out the item's descendants and rank top-level tasks first | `item_lens._PmLens.siblings` | live check (d) |
| The step door answers 404 for a parent I cannot see, and takes at most `MAX_BATCH` titles | `personal.add_my_steps` | `test_subtasks_s4.py`, live check (e) |
| The expander draws the other steps after my nested steps | `subtaskRows.expanderSlots` | `subtaskRows.test.ts` |
| Undo of "File as subtask" moves the task back, and the store rolls back when the gateway refuses the move | `taskStore.fileUnderParent`, `undoLastChange` `refiled` | `subtaskRows.test.ts` |

The live checks are `tests/live/live_ws39_subtask_planner.py`, on a fresh
database.

**B9 was real.** A step took the first lane of its project. In a personal
project that lane is Inbox, with the category `backlog`. The step had no
stated disposition, so `derive_disposition` read it as SOMEDAY. The step left
Next Actions at the moment the member made it. The live check proves this:
with the NEXT inheritance removed, the organized step reads SOMEDAY.

**The step rule (B9).** A new step takes the parent's status when that lane is
open and is not triage. Otherwise it takes `load_default_status`, the one
resolver (D79). A step states NEXT only when the member stated NEXT on the
parent. Any other value states nothing, and the step derives its disposition
as every untriaged task does.

**The candidate rule (B1).** The planner may pack a task when it is mine,
NEXT, open, not archived and has no block. A parent is not a candidate when I
hold a step of it that is itself NEXT, because the NEXT steps are the units
the member schedules. A step in INBOX, SOMEDAY or WAITING cannot be
scheduled. So it leaves its parent a candidate, or the member could plan
nothing of that work. The test is on the EFFECTIVE disposition, so the gateway applies
it in Python over `_PM_MY_STEPS_WHERE`, not in SQL. The fixture holds both
copies of the rule to one set of cases, the INBOX, SOMEDAY, WAITING and TRASH
steps included.

**The AI rule (B13).** A subtask assigned to me is my work. So the AI seam
reads it on every read: the open list, the siblings, the context backfill and
the insight counts. `open_items` lost its `top_level` switch. The e-mail
"similar tasks" check now compares against steps too.

**The clarify parent candidates.** `siblings` is the list the clarify check
reads when it asks "is this a step of X?". It leaves out the item's own
descendants, because filing a task under its own step is a cycle. It ranks
top-level tasks first, then the newest. This is the smaller change: steps stay
in the list, because a step can hold steps, and a burst of edited steps cannot
push the real parents out of the 40-row cap.

**The step door's reach is on purpose.** `POST /my/tasks/{id}/subtasks` reads
the parent through `load_visible_task`, which admits a task the member reaches
by assignment alone. So an assignee can add steps under their own work, as the
organize door already lets them. The old checklist path went through
`POST /tasks`, which needs a project grant. A parent the member cannot see
answers 404 and writes nothing. One request takes at most `MAX_BATCH` titles.

**Undo of "File as subtask".** Undo moves the task back to the parent it had
before, or to the top level (`POST tasks/{id}/move` with `parent_task_id`, or
with null). The snapshot puts the local rows back. When the gateway refuses
the move (a cycle, a parent the member cannot see), the store puts both rows
back, offers no undo, and shows the reason. The pre-S4 undo re-created a
"deleted" row, so it made a copy of the task.

**The expander order.** An open expander draws the other people's steps after
the LAST row of the parent's subtree. So my nested steps come first, and the
muted steps follow them at the same indent.

**Known gaps, not fixed here.**

- The assistant's subtask tool (`skill-my-tasks`) still writes a step through
  `POST /projects/tasks`. It states nothing. **§11.42 closes the lane half:**
  the step now takes the parent's open lane. **Closed by the §11.42
  follow-up:** the tool now calls the My Tasks door, so it states NEXT too.
- The Projects panel's "add subtask" took the first lane. **Closed by
  §11.42.**
- A filed capture keeps its stated INBOX. It shows in the Inbox with its
  crumb until the member clarifies it.
- A step block shorter than one hour still has more lines than room. The
  block clips the clock line, as it did before S4 for any short block.
- A drop between nested rows ranks against the drawn neighbours. A step's
  own rank then sits between two tasks that are not its siblings.

### 11.41 D-PM-38 — the build record for Subtasks S5 (2026-09-27)

**The rule is in §12.9.** S5 builds owner decisions 2 and 4: complete asks
about open subtasks, and move and archive take the subtree along. It is the
last slice of D-PM-38.

No migration. The gateway change is additive: one option on seven doors.

| Item | Where | Fence |
|---|---|---|
| The walk: every descendant, top down, with `visible` as a column | `cascade.load_subtree` | `test_subtasks_s5.py`, live checks (a) and (b) |
| Complete: each open descendant into the first Done status of its own set | `cascade.complete_subtree` | `test_subtasks_s5.py`, live check (c) |
| Archive: each visible descendant goes on the shelf | `cascade.archive_subtree` | `test_subtasks_s5.py`, live check (e) |
| Move: each descendant through the one move seam, or a 409 | `tasks.move_task_in`, `cascade.movable_subtree` | `test_subtasks_s5.py`, live checks (a) and (b) |
| `include_subtasks` on complete, PATCH, archive, the single move, the bulk move, bulk edit and organize | `personal.py`, `tasks.py`, `move.py`, `bulk.py` | `test_subtasks_s5.py` |
| The move preview counts the descendants, and the hidden ones | `move._plan` `subtasks` | live check (a) |
| The words, the defaults, the bulk line and the Undo rule | `lib/subtaskCascade.ts` | `subtaskCascade.test.ts` |
| The complete prompt and the ticked box | `components/SubtaskCascade.tsx`, `ConfirmDialog` | `subtaskCascade.test.ts`, `ConfirmDialog.test.ts` |
| Every Projects door asks: the tick, the status menus, a drag, the table cell | `projects/lib/cascadeAsk.ts`, `useSubtaskComplete.tsx` | `cascadeAsk.test.ts` |
| My Tasks asks, and Undo reverses the cascade | `taskStore` `subtaskPrompt`, `cascadeRevert` | `tasks/lib/subtaskCascade.test.ts` |
| The chat tools keep the default, and name the option | `skill_my_tasks.core`, `skill_projects.writes`, `guarded` | `test_subtasks_s5.py` |

The live checks are `tests/live/live_subtask_lifecycle.py`, on a fresh
database.

**The review round (PR #493).**

- **The My Tasks question has ONE host, in `AppShell`.** The store is global,
  and Focus Mode and the Calendar complete tasks too. A host on the My Tasks
  page alone left those gestures doing nothing. Fence: `subtaskCascade.test.ts`.
- **My Tasks' Undo reads each subtask through the project door.** The cascade
  closes subtasks that are not mine, and `/my/tasks/{id}` answers 404 for
  them. Fence: `tasks/lib/subtaskCascade.test.ts`.
- **A move WITH subtasks shows what they cost.** The preview takes
  `include_subtasks`, and the carried subtasks join the drops, the required
  fields, the types and the tags. So `accept_drops` gates a subtask's loss,
  and a missing required field refuses the move before any write (D-PM-29).
  Each subtask lands by the map of its own root, and the apply hands that map
  to `move_task_in`. Fences: `test_subtasks_s5.py`, live check (g).
- **Complete runs the cascade before the parent's completion.** The parent's
  event goes out inside the transaction, so a refused cascade must come
  first. Fence: `test_subtasks_s5.py`.
- **A drop into Done writes the card's slot before the board reloads.**

**Why the server default is false on every door.** The owner's defaults are
the dialog's defaults. The prompt defaults to "Only this task", and the move
and archive dialogs tick their box. A server default of true would change what the
chat tools, the API and every old caller do, with no dialog to show it. So
the gateway takes the flag and the UI sends it. The chat tools send nothing,
and their descriptions now say that the option exists.

**What each cascade touches.**

- Complete closes each descendant that is open, visible to the actor and not
  archived. A child in another set lands in that set's first Done status,
  through `load_default_status`, the one resolver (D79). A recurring child
  spawns its next instance, because the cascade uses
  `apply_status_transition`.
- A set with no Done status refuses the whole cascade with a 409. The parent
  then stays open too. "Only this task" still works.
- A move into `cancelled` never cascades. Nobody asked to cancel the children.
- Archive shelves each visible descendant. The timeline row names the lane,
  as a single archive does, and `meta.cascade_from` names the parent.
- A move takes every descendant to the new project. Each one goes through
  `move_task_in`, so each gets the D62 refusal, its own status remap, the
  required-field check and its drop record. One refusal rolls the whole move
  back.

**A hidden descendant refuses the move (409).** The member asked to take the
subtasks along. Moving only the visible ones would split the tree, and
nothing on screen would say so. So the gateway refuses before any write, and
the message names the count. The count tells the member that hidden subtasks
exist, and nothing else about them. The dialog reads the same count from the
preview, and it holds the Move button while the member keeps the box ticked.

Complete and archive do not refuse. They skip a hidden child, because a
closed or shelved parent with an open child is a legal state (WS-27p).

**Unarchive does not cascade.** A child can be on the shelf for its own
reason, and nothing on the row says whether its parent took it there. The
archive door reports `subtask_ids`, and Undo restores exactly those.

**What Undo covers.**

- Complete: the parent and each subtask the cascade closed. Each goes back to
  its exact prior status, and only while it still holds the status the
  cascade set. The write carries If-Match, so a newer move answers 412 and
  stays. The toast says how many stayed. This is the rule My Tasks' single
  Undo already uses (D79), and `revertCascade` applies it per task.
- Archive: the task and exactly the ids the gateway shelved.
- Move: no Undo, as before S5. A move had none in Projects, and a promote
  from My Tasks has none after it is sent (D62).
- A recurring subtask's next instance stays after Undo. The single Mark done
  has the same limit.
- The Projects bulk bar has no Undo, as before S5. The My Tasks bulk Done
  has its Undo, and with "Complete all" that Undo puts back each subtask too.

**Where the prompt asks.** Projects asks on the board's tick, its status menu,
a drag into a Done column, the panel's status menu and the table's status
cell. My Tasks asks on every gesture that reaches Mark done, the bulk Done
included, and on a status pick into a later Done status. The count is the
chip: the open children the reader can see. The receipt counts what the
server closed, at every depth.

**"Only this task" carries the weight.** The owner made it the default, so it
is the solid main button, it has focus, and Escape means it. "Complete
all" is the outline button. `ConfirmDialog` takes `emphasis="cancel"` for a
question whose default is no. The move and archive box is different: there
the ticked box IS the owner's default.

**The bulk bars** say "includes K parents with M open subtasks". The app asks
the choice once for the batch: the complete prompt for a Done status, and the
ticked box for Archive and Move.

**The second review round (PR #493).**

- **The preview runs D62 on each carried subtask.** A personal parent can
  carry a subtask that lives in a team project. The preview names that
  subtask in `subtasks.refused`, and the dialog holds Move and says why while
  the member keeps the box ticked. Both moves refuse it before any write, and the message
  names the subtask, not the parent. Fences: `test_subtasks_s5.py`, live
  check (h).
- **The preview sends `subtasks.hidden` only with `include_subtasks`.** The
  count says that hidden tasks exist, so it appears only when it changes the
  act. Fence: `test_subtasks_s5.py`.
- **The Projects Undo reads the parent's prior status from the server**, just
  before the write (`cascadeAsk.writeCompletion`), as My Tasks does (D79).
  The row on the board can be older than a teammate's move. Fence:
  `cascadeAsk.test.ts`.
- **A My Tasks bulk Done asks once for the batch**, with the bulk line.
  Fence: `tasks/lib/subtaskCascade.test.ts`.
- **A redo of an archive restores what THAT archive shelved** on the next
  Undo.

**Known gaps, not fixed here.**

- The prompt counts the direct children from the chip. A closed child with
  an open grandchild does not make the parent ask.
- A bulk move remaps each descendant's STATUS by the automatic rule. The
  member's status overrides name the selection's lanes only.
- The move preview reads the subtree once per selected task.
- A board drop that moves two axes at once does not ask.
- An organize that promotes WITH subtasks names only the parent in the card's
  receipt.

### 11.42 D-PM-38 — a new step lands in its parent's lane from every door (2026-09-28)

**The gap was in §11.40.** Only My Tasks put a new step in the parent's lane.
The Projects panel, the board and three chat doors create a step through
`POST /projects/tasks`. The chat doors are `add_subtasks`,
`my_tasks_add_subtasks` and `create_task` with a `parent_task_id`. That route
took the first lane.

**The rule, in one seam.** `core.parent_lane_status` decides the lane. A new
task with a `parent_task_id` takes the parent's lane when all of these are
true:

- The lane is open and is not triage.
- The lane is in the new task's own status set. The check is on the set's
  owner, so a subproject that inherits the set also qualifies.
- The caller stated no `status_id`.

Otherwise the task takes `load_default_status` (D79). A stated `status_id`
always wins. `tasks.create_task` and `personal.step_status` both call the
seam, so there is no second copy. The NEXT rule (`step_overlay`) stays on
the My Tasks door only.

**The MCP door is not one of these doors (MCP-G20, 2026-11-08, task 2212).**

An outside agent's `create_task` says "leave status_id out to use the default
status", and the owner asked for that in gap 5 of task 2212. So
`tasks.create_task` gives a signed agent's subtask
`load_default_status`, and not the parent's lane. D-PM-38 is not reopened. The doors of the app keep
the rule above. Fence: `tests/unit/test_mcp_edge_bulk_updates.py`.

**The chat receipt names the lane.** `add_subtasks` reads the lane name after
the writes. The first line reads "Added to «In review» under #7 «…»:". When
that read fails, the tool still reports the steps.

**The chat `create_task` card and receipt tell the truth.** With a parent and
no status, the card forecasts the lane from the same statuses read, for
example "status «In review» (the parent's lane)". A closed or foreign parent
lane reads "the default". The receipt names the lane off the created row, so
the gateway's answer wins when the forecast is wrong. With no parent, the card
keeps "the default".

No migration. No frontend change: both panel doors already send a parent and
no status.

| Item | Where | Fence |
|---|---|---|
| The one lane rule | `core.parent_lane_status` | `test_subtask_parent_lane.py`, live checks (a)–(e) |
| `POST /tasks` uses it for a step with no stated status | `tasks.create_task` | `test_subtask_parent_lane.py`, live (a), (c) |
| My Tasks uses the same seam | `personal.step_status` | `test_subtasks_s4.py`, live (g) |
| The chat receipt names the lane and sends no status | `skill_projects.writes.add_subtasks` | `test_projects_agent_writes.py`, live (f) |
| The chat `create_task` card forecasts the parent's lane, and its receipt reads the created row | `skill_projects.writes.create_task`, `_parent_lane_label` | `test_projects_agent_writes.py` |
| The My Tasks chat tool calls the My Tasks door, and its receipt names the lane and the list | `skill_my_tasks.core.my_tasks_add_subtasks`, `_steps_receipt` | `test_skill_task_lens.py`, live (h)–(j) |

The live checks are `tests/live/live_subtask_parent_lane.py`, on a fresh
database.

**A follow-up closes the gap that this section left (2026-09-29).**

- `skill-my-tasks` `my_tasks_add_subtasks` now calls
  `POST /my/tasks/{id}/subtasks`, the door the checklist calls. So a chat step
  lands in the parent's lane and states NEXT under a stated-NEXT parent, the
  same as a UI step. The tool sends the titles only. The gateway reads the
  actor from the session, and `load_visible_task` is the only gate (R5).
- The tool sends at most `MAX_BATCH` titles in one request, and it sends a
  longer list in more than one request. When a later request fails, the reply
  names the steps that the earlier requests wrote.
- The reply is a D79 receipt: "Added 2 steps to «In review» under #7 «…» · on
  your Next list". The tool reads the lane and the list from a created row.
  When that read fails, the reply still names every step.
- A parent that the member cannot see gives the refusal "No steps added", and
  the tool writes nothing.

---

## 12. The 2026-08-24 re-cut — ClickUp out, Tasks in (D52 · D53)

**Status:** owner directive 2026-08-24, recorded as **D52** and **D53** in
`work_plan.md` §3. Board row **WS-39**. This section is the owning statement for
both; where it disagrees with §6, §7 or §11, **this section wins**.

### 12.1 What the owner asked for

> *"Remove all the ClickUp integrations. The projects app becomes the ClickUp clone
> itself, and we don't have to have an external integration. We have a full-blown
> project management app within Metorite itself."*
>
> *"The projects app and the tasks app are tightly coupled to each other. The tasks
> app is just the personal view of the company-wide projects. And in addition, the
> tasks app has personal tasks that are not configured in the projects app because
> they are specific only to the person."*

### 12.2 What this SUPERSEDES in this spec

| Section | Fate |
|---|---|
| **§6 Integrations — "bind, don't rebuild"** | **Superseded for ClickUp only.** The principle is untouched and still governs Zoho, Gmail and every future connector. ClickUp is no longer an integration of any kind. |
| **§7 The migration path — coexistence, inversion, retirement** | **Superseded whole.** Every phase of it (§7.1 import, coexistence, last-import-wins on ClickUp-sourced fields, the inversion, the retirement) presumes an external system of record. There is none. |
| **§8 D-PM-10** (owner confirms the Space→Center mapping) | **Moot.** There is no import, so there is no mapping to confirm. Kept in §8 as a record of *why* a mapping was owner-gated — the reasoning generalises to any future bulk grant. |
| **§11 ClickUp parity — the measured gap** | **Kept, re-classified as history.** Its verdicts stand and its backlog closed on 2026-08-09; it is the record of what parity cost, not a plan. Do not dispatch from it. |
| **§9.7 sequencing letters `c`, `g`, `h`** | **`c` cancelled** (two-way sync, unbuilt by decision). **`g` reduced** to the two owner acts in `work_plan.md` §6 (c-1)/(c-2). **`h` absorbed into WS-39 S3a–S3c.** |

**2026-09-26 — D80.** §7 stays superseded. A one-shot FILE importer came back under
D80, and `specs/project_import.md` (board **WS-41**) owns it. It adds no connector
and no sync. This section adds nothing more to it.

### 12.3 What Projects becomes

**One store, three lenses.** `pm_tasks` + `pm_task_personal` hold every task in the
product. Three surfaces render them, and none of them is a copy:

| Lens | Route | Question it answers |
|---|---|---|
| **Projects** | `/projects` | What is the company doing, and where does this fit? |
| **Tasks** | `/tasks` | What am *I* doing next? |
| **Calendar** | `/calendar` | When am I doing it? (D54) |

**The property that matters:** completing a task in Tasks completes it in Projects,
at the same instant, because it is one row. There is no sync, no id mapping and no
reconciliation — and there is nothing to *keep* consistent, which is a stronger
guarantee than keeping two things consistent well.

### 12.4 Personal tasks — the part that is genuinely new to read

A personal task is **a private task in the member's own personal project**, not a row
in a second table. The owner's "tasks specific only to the person… that particular
person might not want to deploy to the overall project management app" is answered by
two existing mechanisms and no new one:

1. `POST /projects/my/project` creates (or adopts) the caller's personal project.
2. The task is written with `visibility = private` — D12's model, unchanged.

**Two first captures at once make one project (task 6850).** The unique index of migration 191
decides the race. The later request waits, inserts nothing, and reads the project of the first.
Its own rows stay. Fence: `tests/unit/test_personal_project_race_r8.py`.

**Promotion is a move, not a publish.** Deciding a personal task *should* be on the
company board is `PATCH` of `project_id` + `visibility`. The row keeps its id, its
history, its comments and its attachments, because it never moved stores.

⚠️ **Do not build endpoints for this.** `routes/projects/personal.py` shipped it under
WS-27e / D-PM-6 on 2026-08-06: `/projects/my/inbox`, `/projects/my/project`,
`/projects/my/tasks`, `/projects/my/contexts`, `PATCH /projects/tasks/{id}/personal`.
The overlay table `pm_task_personal` already carries `disposition`, `next_action`,
`context`, `energy`, `time_estimate_mins`, `is_two_minute`, `defer_until` and
`clarified_at` — the GTD overlay, column for column (measured 2026-08-24). What is
missing is a **caller**, not a contract.

### 12.5 The overlay is per-member, and that is not an edge case

Two people assigned one task legitimately hold different dispositions — the person
doing it says `NEXT`, the person who delegated it says `WAITING`. A single column on
`pm_tasks` cannot express that, which is why the overlay is keyed
`(task_id, member_email)`. This is what delegation *is*, and it is the reason the
personal lens is an overlay rather than a filter.

### 12.5b The Priority scale, and my focus on the card (D76, 2026-09-23)

⚠️ **Superseded by D78 (2026-09-24).** The Low-to-Highest scale is retired.
Projects shows the matrix level, the same as My Tasks. The task body sets
Important and `Leveraged`, and the "Your focus" row keeps only Deep work.
`lib/matrix.ts` owns the level on a task row. The text below is the record
of D76.

**The scale is Highest, High, Normal and Low.** Level 3 was "Urgent" until
2026-09-23. My Tasks derives its own `urgent` from the due date, so the old
word said two things about one task. The labels live in ONE place,
`IMPORTANCE_OPTIONS` in `lib/table.ts`. The bulk bar and the group-by lanes
read that place.

**The task panel shows "Your focus".** This row is private. It appears only
for a task in the viewer's own lens, and it shows the viewer's own matrix: the
level, then the `important`, `leveraged` and `deep_work` flags, then the
derived `urgent`. It
reuses `WeightToggles` and `PriorityBadge` from My Tasks, so one flag reads the
same in both apps. The row reads the due date and the shared Priority from the
live task, so a Priority edit in the same panel changes the row at once.

**A shared Priority of High or Highest seeds Important** while the viewer has
not stated it. Task Manager §13.4b owns that rule.

### 12.5a The scheduled block — per member, per D53.7

`pm_task_personal` gained six columns in **migration 187** (WS-39 S3a):
`scheduled_start`, `scheduled_end`, `flexible`, `is_hard_date`, `actual_start`,
`actual_end`.

**They are on the overlay for the same reason `disposition` is**, and it is
worth stating plainly because it is the question every reader asks: two people
assigned one task each block *their own* time for it. A `scheduled_start` on
`pm_tasks` would make one person's calendar a write to everybody's — and the
second assignee's afternoon would simply vanish the moment the first scheduled
theirs, with neither told.

`pm_tasks.due_at` is the opposite case and stays where it is: **one deadline,
shared by everyone assigned**, a fact about the work rather than about anyone's
week. Two axes, two homes, no third.

⚠️ `flexible` is **nullable**. NULL is "never stated" — resolved as flexible by
the reader, deliberately distinct from a member explicitly pinning it, because
"never stated" is what the Ideal Week packer is allowed to fill in.

The read is `GET /projects/my/calendar?start=&end=`, a **half-open** `[start,
end)` window so consecutive weeks tile rather than double-counting a block that
begins exactly at midnight. It reuses `_MY_TASKS_SQL`, so it inherits the tenant
and identity clauses rather than restating them.

Verified against a real Postgres: `tests/live/live_ws39_s3a.sql` (8 checks,
including that the partial index is *chosen*) and `tests/live/live_ws39_s3a_bind.py`
(which caught two would-be 500s the hermetic suite could not see).

### 12.6 Acceptance — WS-39 S1 (ClickUp excision) · AGENT-SAFE

**Status: ✅ BUILT 2026-08-24 · 🔧 REPAIRED 2026-08-25 (repair round 1, PR #91),
NOT merged and NOT deployed.** The adversarial review returned MERGE-AFTER-FIXES on
one finding that this acceptance list did not ask for and should have —
**criterion 8, added below.**

⚠️ **What r1 corrected, because the lesson generalises to every excision:**
*deleting the code does not delete the rows, and it does not delete the UI pointing
at them.* Criteria 1–7 were all met on 2026-08-24 and the integration was genuinely
gone — yet a live `/tasks` would still have shown a permanent "Sync failed" badge
(the scheduler launched a loop per `sync_enabled` `task_accounts` row with no
provider filter, and every cycle 400'd on `build_provider`) and still offered a
"Connect workspace…" button whose only possible outcome was that same 400. Both are
fixed on the branch; the fixes and their fences are recorded in `work_plan.md` §2
WS-39's repair-round paragraph.

**Done when all of these hold:**

1. No ClickUp **integration surface** survives: no connector, no receiver, no
   importer, no OAuth entry, no catalog tile, no settings field, no scheduled job,
   no App-Workshop tool, no workflow tool. ⚠️ **This is deliberately narrower than
   "no `rg -i clickup` hit anywhere", and the four carve-outs are the honest part:**
   - **(a) `src/app/tasks/` — 210 references across 27 files, NOT touched.** That is
     the GTD surface **S3a** re-points onto `/projects/my/*`. De-ClickUping it in S1
     would rewrite code the next slice rewrites again.
   - **(b) `routes/tasks/` connector plumbing (~100 call sites), NOT touched.**
     Unreachable now that the registry is empty; deleted in S3a with the store it
     serves.
   - **(c) the preserved columns and their writers** — `clickup_id` /
     `clickup_kind` / `clickup_snapshot` / `clickup_synced_at` / `clickup_user_id`,
     plus `scripts/seed_demo.py`, `scripts/import_hr_people.py`,
     `scripts/reconciler.py` and `infra/seed/hr/hr_structure.json`, which read or
     write them. They go in the D52.3 column-drop release, not before (R6).
   - **(d) migration comments, `learning-resources/`, `docs/*/mockup-*.html`** —
     historical record and teaching material. Rewriting history is not retirement.
2. `apps/services/ingestion/ingestion/sources/clickup/`, `apps/skills/skill-clickup-sync/`,
   `scripts/clickup_sync.py`, `routes/projects/import_clickup.py`,
   `routes/projects/import_tasks.py` and
   `workbench/control_plane/src/app/projects/components/ImportClickUp.tsx` **do not exist**.
3. The `ClickUpProvider` arm is gone from `routes/tasks/providers.py` and no provider
   registry resolves `"clickup"`.
4. `CLICKUP_API_TOKEN` / `CLICKUP_WORKSPACE_ID` / `CLICKUP_WEBHOOK_SECRET` appear in no
   settings object, no integration catalog entry and no OAuth entry.
5. **No migration is added.** D52.3's columns stay; dropping them is `work_plan.md`
   §6 (c-2).
6. Root `AGENTS.md` constraint 8 is amended (D52.4).
7. `uv run pytest` over the affected suites is green with the ClickUp tests **deleted,
   not skipped**, and `npx tsc --noEmit && npx vitest run` is green in
   `workbench/control_plane`.
8. 🆕 **Added 2026-08-25 by repair round 1 — the SURVIVING ROWS are inert and no
   surface offers an action against them.** D52.3 keeps columns; nothing ever said
   the `task_accounts` rows go, and they do not. So:
   - **no background job selects a row whose provider has no connector.** The filter
     lives at the SELECTION seam (`routes/tasks/scheduler.py::_known_providers`,
     consumed by `_enabled_accounts_by_org` and `_read_interval`) and derives its set
     from `providers._CONNECTORS` — the same registry `build_provider` consults, so
     there is one vocabulary and no second list to drift. One structured warning per
     skipped account per **boot**, never per cycle.
   - **nothing writes `sync_status`/`sync_error` for such a row**, which is the
     user-visible half: that pair IS the "Sync failed" badge.
   - **no surface offers connect, sync or schema-refresh for a retired provider.**
     Rows may still be LISTED read-only (they explain where imported items came from)
     with one muted line saying sync is retired.
   **Fence (R7):** `tests/unit/test_h3_rls_promotion_rehearsal.py::
   TestSchedulerBindUnderForceRls::test_a_retired_provider_account_launches_no_loop`
   — seeds a real `provider='clickup'` row on a phase-4-promoted catalog, asserts
   zero loops AND that the badge columns are untouched, with a stub-connector sibling
   row as the control so "zero" cannot be a broken sweep; plus
   `test_the_known_provider_set_comes_from_the_registry`, which proves the vocabulary
   by CHANGING the registry rather than comparing two literals.

**Verification commands:** `uv run pytest tests/unit/test_projects_import_mapping.py
tests/unit/test_projects_import_tasks.py tests/unit/test_clickup_ingestor.py
tests/unit/test_clickup_normalise_dlq.py` must all report **collected 0 items / file
not found** (the files are deleted), and
`uv run pytest tests/unit/test_integration_env_scoping.py tests/unit/test_app_tools.py
tests/unit/test_action_broker.py` must be green with their ClickUp cases removed.

### 12.7 Acceptance — WS-39 S3a (Tasks becomes the lens) · AGENT-SAFE

**Done when:** the `/tasks` frontend issues **no** request to `/api/tasks/items*`;
every task read and write goes to `/projects/my/*` or `/projects/tasks/*`; no code path
writes `gtd_items`; and a task created in `/tasks` is visible in `/projects` under the
creator's personal project **in the same page load**, with no sync step.

**Fence (R7):** a test that greps the `/tasks` app tree for `/api/tasks/items` and
fails on any hit — a structural fence over the whole surface, not an example test,
because the failure mode is *one component left behind*, not *the design was wrong*.

### 12.8 Acceptance — WS-39 S3b/S3c (backfill and drop) · 🔴 OWNER-GATE

Building and R8-testing against scratch databases is agent-safe. **Running either
against a real database is the owner's act** (`work_plan.md` §6 (f)). S3b must be
proven **two-org on real Postgres** before it is offered, and the specific thing to
prove is that a mis-mapped `member_email` cannot publish one member's private task
into another member's lens.

🆕 **MET 2026-08-26 — migrations 189 (backfill) and 190 (drop).**

| Criterion | Where it is proven |
|---|---|
| two-org, on real Postgres | `tests/live/live_ws39_s3b.sql` — 37 checks against the `tenant-scratch` container |
| a mis-mapped `member_email` cannot cross tenants | checks **4a–4g**, including the lens query itself (`MY_TASKS_FROM`'s ownership arm) run as each member |
| ...and the check can actually fail | verified RED by two mutations: cross-tenant org resolution trips **4b**, a wrong `member_email` on the overlay trips **4c** |
| nothing is lost in the move | checks **5a–5i** — disposition, context/energy/estimate, `due_at` on the task (D53.7), the Waiting-For quartet on the overlay (D53.8), `completed_at` |
| the move is re-runnable | checks **8a–9b** — a second pass duplicates nothing, and sweeps a row written between the move and the flag flip |
| every S3c refusal path refuses | `tests/live/live_ws39_s3c.sql` — 22 checks, all four states in one rolled-back transaction |
| building it did not execute the gate | `tests/unit/test_gtd_backfill.py` — 24 structural fences, verified red |

**The acceptance the spec did not ask for, and should have.** Three defects
surfaced that no criterion above names:

* **`gtd_items.deleted_at` is a soft delete**, undoable and hidden from every
  view. Carried over naively it would have **resurrected every task each member
  had deleted**, irreversibly (R6). It maps to `pm_tasks.archived_at`: hidden,
  not destroyed, and still satisfying S3c's "every row accounted for".
* **S3b's own preview view blocked S3c's `DROP TABLE`.** Found by running it,
  not by reading it — and it would otherwise have surfaced while armed and
  mid-cutover.
* **The S3b suite's "self-cleaning" claim was false** until a mutation run
  exposed it: the teardown pattern could not reach the literal `'anonymous'`.

Each is the same shape — a fact about the OLD store that the mapping had to
honour, invisible from the `pm_*` side. A future store retirement should start
by enumerating the source table's soft-delete, its dependents and its magic
values, before designing the target rows.

⚠️ **Still owner-gated, unchanged.** Running either against a real database is
the owner's act. `docs/TASKS_LENS.md` carries the runbook; `H-29` is the queue
entry.

---

### 12.9 D-PM-38 — how a view shows a subtask (ACTIVE, 2026-09-26)

**D-PM-38 is binding.** It sits in §12 because §12 is the part of this spec
that plans. §11.38 is the build record for slices S1 and S2. A subtask is a
task with a parent (§3.4).

**The owner approved the design on 2026-09-26.** It has three parts:

- Each view has one Subtasks setting: Nested, Separate or Hidden. The view
  stores it, and the member's overlay remembers it for that member.
- One "↳ Parent" visual language. In every flat view, a subtask carries
  "↳ Parent title". A nested row carries an indent and the CornerDownRight
  icon.
- A parent carries a "done/total" chip. The chip counts only the children
  that the reader can see and that are not archived.

**The owner took four decisions the same day. Cite them, and do not reopen
them.**

1. **The board defaults to Separate.**
2. **A member completes a parent that has open subtasks: ask, and do not
   block.** The default completes this task only. **BUILT in S5** (§11.41).
3. **A filter matches a subtask but not its parent: show the subtask alone.**
   It carries its "↳ Parent" line. The view shows no greyed context rows.
4. **A member moves or archives a parent: its subtasks go with it by
   default.** A pre-ticked "Include N subtasks" box sets this. **BUILT in S5**
   (§11.41).

**How S5 builds decisions 2 and 4.** Every lifecycle door takes
`include_subtasks`, and the gateway default is false on each one. The UI
sends true for a ticked box or for "Complete all". The gateway refuses (409)
a move with the box ticked when any descendant is hidden from the actor, so
no tree splits. Unarchive does not cascade. §11.41 is the build record.

**The other defaults are ENGINEERING defaults.** They come from the approved
design, and a later decision may change them. They are not owner decisions.

- The list and the table default to Nested.
- The Projects calendar defaults to Separate, and offers only Separate and
  Hidden.
- The timeline is Nested. D-PM-11 decides this, and D-PM-11 is binding.
- My Tasks is always Separate and has no setting. It shows each subtask once,
  with its parent named.
- The Calendar app and Search always show subtasks.

**The one exception to "presentation only".** A member's overlay may carry
presentation keys and no filters (`VIEW_USER_STATE_KEYS`). `subtasks` is the
one overlay key that can fold rows: Hidden sends `top_level`, so two members
of one shared view can see different rows. This is on purpose, because the
design remembers the setting for each member. A hidden subtask still counts
in its parent's chip, so the parent still says that it has children.

⚠️ **The delta feed takes `top_level` too** (S3, §11.39). Without it, a
synced board shows the subtasks that Hidden folded away.

---

## 13. Ways of working, cycles and the plan model (D195, 2026-11-08)

**Status: ACTIVE.** SP-1 merged on 2026-11-09 (`eed748d03`, §13.2a). SP-3a is built (2026-11-09, not merged, §13.6). This section reverses the sprint non-goal of §1 (D195). Design: `project-docs/research/agent_era_planning_2026-11.md`. Metorite: WM-0 (task 979), SP-0 (task 959), SP-11 (task 2294) and the epic SP (task 19). The epic WM is task 977. The sections below hold the style catalogue, the cycle calls, the plan model and the slice table.

**The bottom line.** Projects runs five work styles as presets over one set of blocks. A cycle is a time box that people and agents share. A cycle is sized by the review hours of named people and by credits. A Goal sits above the epic, and one engine in `project_planning.md` computes the order of work.

**Rule D binds §13 too.** A step in this section that sorts, ranks, selects or classifies follows §14.1 rule 8: the decision tier, never a JSON prompt on an LLM tier.

### 13.1 The work-style catalogue (WM-0, task 979)

A **block** is a part that a project can show or hide. Examples are WIP limits, the Backlog canvas, cycles, a cooldown, milestones, baselines, a hill chart and priority scores. A **style** is a named set of blocks with defaults. No style adds a table of its own. ⚠️ *D285 (2026-12-29): milestones are a block for each project, not only for Plan-driven (§13.10).* The slices of the epic WM (task 977) build the blocks. This section only names them.

| Style | Who it is for | Blocks on, with defaults | Rituals Mira runs (PC-4, task 973) | Template it seeds (task 18) |
|---|---|---|---|---|
| **Flow** (the default) | A team with a steady stream of work and no fixed dates | WIP limits (warn), age of each card, time in status, flow report with a service level expectation (WM-1, task 980) | A weekly flow check. A note on stuck work | A board with the statuses of the project |
| **Sprints or Cycles** | A team that plans, builds and reviews in a fixed time box | The Backlog canvas, a cycle with a goal, capacity in review hours, close with carry-over, cycle reports (§13.2) | Planning, a daily note, a mid-cycle risk note, the review and the retro | A project with a Backlog canvas and a first cycle |
| **Shape Up cycles** | A product team that bets on shaped work | The cycle time box with 6 weeks and a 2-week cooldown, the appetite of each bet, a hill chart, a betting table (WM-4, task 983) | A betting table before each cycle. A hill check each week | A project with a pitch list and a bet column |
| **Plan-driven** | A team with a fixed end date and phases | Milestones with progress, phase gates with a sign-off (WM-2, task 981), a baseline and the critical path (WM-3, task 982) | A plan check each week. A gate review at each phase end | A project with phases and milestones |
| **Personal** | One person who runs their own work | The Tasks lens, horizons and reviews. No cycle and no WIP limit | A weekly review | A personal project |

**Rules of the catalogue.**

1. **One style for each project.** A project has one style at a time. A team may mix blocks by hand. The picker then shows the style as "Custom". Fence: `tests/unit/test_project_work_style.py` (SP-3a) holds one stored style for each node. "Custom" stays advisory until WM-1 lands.
2. **A change never deletes.** A change of style hides the blocks that it no longer uses. The data stays, and a change back shows it again. Fence: `tests/unit/test_project_work_style.py` and `tests/unit/test_project_work_style_r8.py` (SP-3a).
3. **The picker is the SP-3 setting.** "How this team works" in SP-3 (task 962) becomes the style picker. It offers the five styles, and Flow is the default. Only a Sprints or Cycles project shows the cycle UI. SP-3 owns the picker until WM-0 has a row in §13.6.

**Where the style lives (SP-3a, 2026-11-09).** The picker stores `pm_projects.work_style`. Migration `infra/postgres/505_pm_projects_work_style.sql` adds it as `TEXT NOT NULL DEFAULT 'flow'`, with a CHECK of 1 to 40 characters. The build took 400. Main moved past it while the branch waited, so the number is now 505, booked on 2026-11-26 (R1, task 962). Check it again at merge.

- `core.WORK_STYLES` holds the five keys in the order of the picker: `flow`, `sprints`, `shape_up`, `plan` and `personal`. The CHECK holds no value list, so a new style is a code change.
- Two values are live: `flow` and `sprints` (`core.LIVE_WORK_STYLES`). The route refuses the other three with 422. The picker shows them disabled, with "Coming later".
- The style sits on any node: a space, a folder or a project. A member sets it by hand, and no node inherits it.
- The write is `PATCH /projects/nodes/{id}` with the right of that route. A miss is 404. A change writes the one column, and a `field_change` row records it.
- `workbench/control_plane/src/app/projects/lib/workStyle.ts` holds the same keys. `tests/unit/test_project_work_style.py` holds the two lists equal.
4. **The critical path and baselines are decided.** They are in scope. WM-3 reads the one engine of `project_planning.md` §3.4 (PJP-6) and keeps no maths of its own (§13.4). Before D195, the Timeline slice of §9 named them "a separate decision". Fence: the module tests of PJP-6 (`tests/unit/test_planning_module.py`, new).
5. **WIP limits warn by default.** A project can set a limit as a hard stop. Fence: advisory until WM-1 lands.
6. **Story points stay refused.** Q2 of the design sets capacity in review hours and credits, so points do not reopen P-31. Work stays sized in hours from `estimate_mins`. Fence: advisory.
7. **The ladder is a block (D211 point 9).** The gratification ladder of `orchestration_playbook.md` §6d is one block of this catalogue: rungs that each end in a demo task. It is on by default in Flow, Sprints or Cycles, Shape Up and Personal. It is off by default in Plan-driven. In Sprints, the review of a cycle is the demo of a rung. In Shape Up, a shipped bet is a rung. A project owner can switch it for one project, and an org admin sets the default for new projects. A switch that differs from the style's default makes the style "Custom" (rule 1). Slice: LAD-5 (task 2942). Fence: advisory until LAD-5 lands.
8. **The order of work follows the style.** Where the ladder is on, agents take the lowest open rung first. Inside it, they take the least slack to its demo, then the priority. Where it is off, they take the order of the style. For Plan-driven, that is the least slack on the critical path (D195.6). For Flow with the ladder off, it is the priority and then the age of the card. Fence: advisory until LAD-4 (task 2891) lands.

### 13.2 The cycle calls (SP-0, task 959)

A **cycle** and a **sprint** are one record. Copy for a Scrum team says "sprint". Copy for an agent team says "cycle". D195 and the design settle each call. A row marked **Changed** replaces the earlier default of the board.

| Call | Settled |
|---|---|
| What a cycle belongs to | A project node. So one cycle can span the projects of a space or a folder |
| How many run at once on a node | One active, and any number planned |
| How a task joins | A join table, as §9 planned for P-23. A task sits in one open cycle at most. A closed cycle is history, so a task can sit in any number of closed cycles (SP-1 fix round 3, §13.2a) |
| What happens to unfinished work at the close | The member picks for each task: the next cycle or the backlog. The move is a logged transfer, with one `pm_activities` row for each. Nothing rolls over in silence |
| What a cycle stores at its start | The committed scope and its total. A report stays true after a carry-over |
| How work is sized | Hours from `estimate_mins`. **Changed:** story points are not a project option (Q2) |
| How capacity is set | **Changed:** the review hours of named people, plus a credit budget. Not velocity and not points. The plan card warns and never blocks |
| The default length | **Changed:** one week (Q1). The daily release is the beat inside it. A cooldown of one or two days is optional, and the default is none. The Shape Up cycle of WM-4 reuses the time box with 6 weeks and a 2-week cooldown |
| When a slice is done for a cycle | Merged (Q5). The pipeline stage `live` (SW-72) stays the proof of a release |
| How work reaches an agent | Agents pull the ready slices of the active cycle in critical-path order, inside the WIP limits (Q6). A person can still assign by hand. `agent_coordination.md` holds the rule at SW-68 |
| The Story type | A seeded, org-wide type beside Task, Bug and Epic (SP-2, task 961) |
| The cycle goal | One sentence, required at the start. It names a Goal when the cycle serves one |
| How a total counts a task that the member cannot see | See §13.7. It is an open question |

**Fences.** `tests/unit/test_sprint_store_r8.py` (SP-1) fences the store rules. They are one open cycle for a task and no read across organizations. They also hold a logged move for each carry-over, and a start total that a carry-over does not change. The default length and the capacity rules are advisory until SP-3 and SP-4 land (R7).

### 13.2a The cycle store (SP-1, task 960)

**Status: BUILT 2026-11-08, merged 2026-11-09 (`eed748d03`, pull request 1996). Fix rounds 2 and 3 done 2026-11-08, fix round 4 done 2026-11-09.** Migration `infra/postgres/372_pm_cycles.sql`. The routes are in `gateway/routes/projects/cycles.py`. Fence: `tests/unit/test_sprint_store_r8.py` (R8).

**The flag.** The board names the flag `PROJECTS_SPRINTS`. It is the per-org list `PROJECTS_SPRINTS_ORGS`, and the default is empty. While the list does not hold the org, each cycle route answers 404 and writes nothing. A SIGHUP reload applies a change (`docs/flag_reload.md`). The one reader is `cycles.sprints_allowed`. Only the owner flips it.

**The four tables.** Each table has `organization_id`, ENABLE and FORCE row level security, and the tenant policy of migration 339. The change is expand only (R5, R6).

| Table | Columns | Keys and rules |
|---|---|---|
| `pm_cycles` | `id`, `organization_id`, `project_id`, `name`, `goal`, `starts_on`, `ends_on`, `cooldown_days`, `state`, `credit_budget`, `committed_task_count`, `committed_estimate_mins`, `started_at`, `started_by`, `closed_at`, `closed_by`, `created_by`, `created_at`, `updated_at` | `project_id` is the node: a space, a folder or a project. `state` is `planned`, `active` or `closed`, and the default is `planned`. A cycle that is not `planned` has a goal. The start columns are set together, and so are the close columns. `committed_estimate_mins` is BIGINT, because a sum of INTEGER estimates can pass the INTEGER range |
| `pm_cycle_tasks` | `id`, `organization_id`, `cycle_id`, `task_id`, `added_at`, `added_by`, `cycle_open` | `UNIQUE (cycle_id, task_id)`, and the partial unique index `uq_pm_cycle_tasks_one_open ON (task_id) WHERE cycle_open`. A task sits in one open cycle at most |
| `pm_cycle_committed` | `organization_id`, `cycle_id`, `task_id`, `estimate_mins` | The key is `(cycle_id, task_id)`. It is the start snapshot: one row for each task in the cycle at the start |
| `pm_cycle_capacity` | `organization_id`, `cycle_id`, `member_email`, `review_minutes` | The key is `(cycle_id, member_email)`. It is the capacity snapshot of the start |

**One open cycle for each task (fix round 3).** A closed cycle is history. A task sits in one open (`planned` or `active`) cycle at most, and in any number of closed cycles. The partial unique index `uq_pm_cycle_tasks_one_open ON pm_cycle_tasks (task_id) WHERE cycle_open` holds the rule under a race and under a direct write. A partial index cannot read `pm_cycles`, so the column `cycle_open` mirrors the state of the cycle.

- The trigger `pm_cycle_tasks_open` sets `cycle_open` from the cycle on each INSERT and each move of a row. A value that a writer sends does not count.
- The trigger `pm_cycles_close_rows` clears `cycle_open` on each row that stays in a cycle at its close.
- `UNIQUE (cycle_id, task_id)` keeps a task once in one cycle.
- The add names the open cycle that blocks it. A closed cycle never blocks an add.
- The remove refuses each task of a closed cycle (409 `cycle_closed`). A task in a closed cycle joins an open cycle as it is.
- The route refuses the remove. No trigger refuses it, because the cascade of a task delete or a node delete must still remove the rows.

**One active cycle for each node.** The partial index `uq_pm_cycles_one_active ON pm_cycles (project_id) WHERE state = 'active'` holds the rule. The start route answers 409 first, and the text names the active cycle. The index holds the rule under a race and under a direct write.

**ON DELETE.**

- A node delete removes its cycles (`project_id` CASCADE).
- A task delete removes its membership row (`task_id` CASCADE). A RESTRICT would refuse each task delete while the task sits in a cycle. An archive keeps the task row, so the membership stays.
- `pm_cycle_committed.task_id` has no foreign key. The row is the record of the start, so a later task delete does not change the start total. A reader counts a deleted task as hidden.
- Each child table points at its cycle through `(organization_id, cycle_id)`, and cascades from it.

**Same org.** The triggers `pm_cycles_same_org` and `pm_cycle_tasks_same_org` refuse a node or a task of another org, for each role. The pair key `(organization_id, cycle_id)` keeps each child in the org of its cycle.

**The snapshot does not change.** The trigger `pm_cycles_guard` refuses a change of a closed cycle, a move to another node, a step back to `planned`, a close with no start, and a change of the start columns. The trigger `pm_cycle_snapshot_immutable` refuses each UPDATE of the two snapshot tables.

**The version.** A cycle has no version column. `updated_at` is the `If-Match` token, as for a task (`core.require_precondition`, D-PM-20). An absent header passes.

**The write right.** SP-1 adds no new grant word.

- To plan, edit, start, close or delete a cycle, the caller needs the right that edits tasks on the node. That right is `core.load_visible_project`, the check of `POST /projects/tasks`.
- To add or remove a task, the caller needs the right that edits the task. That right is `core.load_visible_task`, the check of `PATCH /projects/tasks/{id}`.
- An agent follows the same right, because `resolve_visibility` narrows the agent.
- A miss is 404, never 403 (R5).

**Hidden tasks (§13.7, the default of task 849).** The store keeps the full total. A reader sees the tasks that it can see, and `hidden`, the count of the rest. `GET /projects/my/summary` also counts only what the reader can see. The committed view of a cycle gives the visible count, `hidden` and the visible estimate. The start answers the same two counts.

**A refusal for a hidden task.** A close refuses with 409 `hidden_tasks` when the caller cannot see an unfinished task. So nothing moves that the caller cannot see. A delete of a planned cycle moves each of its tasks to the backlog. So the delete refuses with the same 409 when the cycle holds a task that the caller cannot see.

**The carry-over log.** The CHECK of `pm_activities.type` takes `cycle_transfer`, and `core.ACTIVITY_TYPES` mirrors it. A close writes one row for each task that it moves. The meta is `{from_cycle, to_cycle, choice}`, and `to_cycle` is null for `backlog`. The body names no cycle, because a reader of the task may not see the node of the cycle.

**The ids in the meta.** The meta keeps the cycle ids, also for a reader who cannot see the cycle, because an id shows no name and no goal. The web timeline prints the body of a type that it does not know, so the web app does not change.

**An archived task at the close.** A merge archives the merged task and leaves its status (`merge.py`). The close keeps each archived task in the closing cycle as part of its record, and needs no choice for it. A choice for an archived task gets 422 `task_archived`, the rule of the add. The close writes no row for it.

**A task that moves away.** Three moves can take a task out of the node of its cycle: `POST /projects/tasks/move`, `POST /projects/tasks/{id}/move` and `POST /projects/nodes/{id}/move`. Each calls `cycles.detach_moved_tasks` inside its own transaction. The helper removes the row of each open cycle (`planned` or `active`) whose node no longer holds the task. It writes one `cycle_transfer` row for each removal, with the meta `{from_cycle, to_cycle: null, cause: "task_moved"}`. It reads no flag, so it runs while `PROJECTS_SPRINTS_ORGS` is off.

**What a move keeps.** A move inside the node keeps the row. A closed cycle keeps its rows, and the start snapshot does not change. Without this rule, a row that stays blocks the task for good. A member who sees only the new node cannot remove the row. The lead of the old node cannot close the cycle, so that node cannot start another cycle.

**Locks.** A close locks the closing cycle and each next cycle `FOR UPDATE` in one statement, in id order, before any other work. So two closes cannot deadlock.

**The task locks of a close.** The close then locks its member tasks `FOR NO KEY UPDATE`, in id order, before it writes any membership row. That is the lock of the later UPDATE of each task (`touch_task`). So an add that holds a task `FOR SHARE` finishes first, or waits for the whole close. A delete or a move of a member task waits for the close, or the close waits for that write. A membership row that left the cycle during the close gets no activity row.

**A race answers 409.** A bulk move, a node move, a bulk edit, a merge and an import discard lock their tasks in their own order. So a close can still deadlock with one of them. Each cycle route that writes answers a deadlock, a serialization failure or a lock timeout (`core.TRANSIENT_SQLSTATES`) with 409 `cycle_changed`. Postgres rolled the transaction back, so the route wrote nothing, and the caller may send it again.

**The other side of a race.** When Postgres stops the other write, the node move answers 409 through its own guard (`tree._tree_race_as_409`). The bulk move, the bulk edit, the merge and the import discard still answer 500. Task 2427 holds that work.

**Capacity.** The start takes `capacity`, a list of members with their review minutes. Each member must be an active member of the org. SP-1 writes the rows at the start only. SP-3 decides where a planned cycle keeps its planned capacity.

**The routes.**

| Route | Rule |
|---|---|
| `GET /projects/nodes/{project_id}/cycles` | The cycles of one node, newest first, at most 200. Each cycle has `tasks` and `hidden` |
| `POST /projects/nodes/{project_id}/cycles` | Plan a cycle with a name and two dates. The goal, the cooldown and the credit budget are optional. An archived node refuses it |
| `GET /projects/cycles/{cycle_id}` | The cycle, its visible tasks, `hidden`, the committed view and the capacity |
| `PATCH /projects/cycles/{cycle_id}` | Edit with `If-Match`. A closed cycle answers 409. A started cycle keeps a goal |
| `DELETE /projects/cycles/{cycle_id}` | A planned cycle only. Its tasks go back to the backlog. A hidden task in the cycle answers 409 `hidden_tasks` |
| `POST /projects/cycles/{cycle_id}/tasks` | Add a task on the node or below it. A task in another open cycle answers 409. The text names that cycle only when the caller can see its node. A closed cycle never blocks an add. The add reads the task `FOR SHARE`, so a move of the task finishes first or waits |
| `DELETE /projects/cycles/{cycle_id}/tasks/{task_id}` | Remove a task from a planned or an active cycle. A closed cycle keeps each of its tasks (409 `cycle_closed`) |
| `POST /projects/cycles/{cycle_id}/start` | The cycle needs a goal. The start stores both snapshots. A negative estimate goes into the snapshot as no estimate (NULL). A second active cycle on the node answers 409. The answer gives the caller's own count and `hidden` |
| `POST /projects/cycles/{cycle_id}/close` | One choice for each unfinished task: `next` with a cycle id, or `backlog`. The close moves the membership, writes the log and sets `closed_at`. A finished task and an archived task stay in the closed cycle |

**The chat and the MCP.** Each route has a row in `skill_projects/manifest.py`. **SP-5a (task 964) built six of the tools** in `skill_projects/cycles.py`. `update_cycle` and `delete_cycle` stay in `PLANNED`. The fields that SP-5a sends are in `SENDS`. The edit, the cooldown, the credit budget and the capacity stay in `FIELD_PLANNED` (gap G26 of `projects_agent_parity.md` §3.3).

| Tool | Class | What it does |
|---|---|---|
| `list_cycles(project_id)` | A | The cycles of a node, newest first, with the state, the dates and the task count |
| `cycle_detail(cycle_id)` | A | The status of one cycle: goal, dates, the committed list, the capacity and its tasks |
| `create_cycle(project_id, name, starts_on, ends_on, goal)` | B | Plans a cycle. One card |
| `plan_cycle(cycle_id, add_task_ids, remove_task_ids)` | B | Puts up to 50 tasks in a cycle or takes them out. ONE card lists every task. The adds go in id order, one route call each. A 409 stops the run, and the answer says how many went in |
| `start_cycle(cycle_id, goal)` | C | Starts a planned cycle. The card shows the counts and the goal. A start needs a goal |
| `close_cycle(cycle_id, carry_over)` | C | Closes an active cycle. `carry_over` is `backlog` or the id of the next cycle. With none, the tool asks. The card shows the counts and the place |

Each tool reads before its card, so a flag that is off shows "Cycles are not on for this organization yet." and no card. A move of one task from cycle to cycle is `plan_cycle` twice: remove it, then add it. The tools are in the pack `projects-cycles` (6 tools, after `projects-authority`, on wherever the core pack is on). WhatsApp reaches the reads through the same packs, because a channel changes the delivery and not the function. A WhatsApp card parks for a write that is in `whatsapp_acts.ALLOWED_ACTS`, and the cycle writes are not there yet.

**The MCP (SP-5a, reads only).** `GET /projects/tasks/{id}` carries `cycle` (id, name, state, dates) while `PROJECTS_SPRINTS_ORGS` holds the org, and `null` when the task sits in no open cycle. The key is also `null` when the reader cannot see the node of the cycle. `get_task` and `get_task_context` pass it on as `cycle`. It is `null` while the flag is off.

The name is `untrusted_text`. The MCP has no cycle write in SP-5a.

### 13.3 The plan model (design §4)

The model has five records. Each lives in the one task store (D52) or beside it. None adds a second store of tasks.

1. **Goal.** The outcome that the work is for. It is a task type "Goal" (Q3). Its fields are the outcome in one sentence, how we know it is met, a target date or cycle, a lead and a health. It sits at the top of a space or a project, and it is the parent of its epics. WM-5 (task 984) builds it.
2. **Epic.** One output that the goal needs, which a reviewer can accept as a whole. It carries a contract and roll-ups. Its parent may be a Goal and nothing else. No epic sits inside an epic (Q4).
3. **Slice.** One unit that one agent finishes in one run, and that a person can review in 15 to 30 minutes. A slice has a brief, a risk tier, an agent estimate, a review estimate, its `blocks` links, an assignee and a delegate. A slice has no slices.
4. **Workstream.** A parallel track towards the goal, usually one app project or one area. It has a lead, an agent setup and a WIP limit. It is a lane record (SW-67). The HathiLabs lanes L1 to L8 are workstreams.
5. **Cycle.** A time box over a node. It has a cycle goal, the slices that it commits, a capacity snapshot, a start and a close.

**The epic contract.** An epic type carries seven fields (SP-8, task 2291).

| Field | What it holds | Who writes it |
|---|---|---|
| Outcome | One sentence: what is true when the epic is done | The lead, drafted by Mira |
| Acceptance | 0 to 7 checks that a reviewer can tick | The lead, drafted by Mira |
| Out of scope | What this epic does not do | The lead |
| Risk tier | LOW, STANDARD or HIGH. It sets the review depth | The lead sets it. No code proposes a tier yet (SP-8a) |
| Appetite | Credits and review hours that the epic may spend | The lead |
| Workstream | The track that owns it | The lead |
| Spec link | A Knowledge page or a repository file | Anyone |

**How SP-8a stores the contract (2026-11-08, Metorite task 2291).** These rules bind the build. The column "Who writes it" names a role. It is not a permission check.

1. **A table of its own, not the custom-field store.** `pm_epic_contracts` (migration 402) holds one row for each epic, keyed by `task_id`. The custom-field store has no list type for the checks and no scope for epics only. Each project would also have to define the seven fields by hand. The table is tenant-scoped with FORCE ROW LEVEL SECURITY (R5). A guard refuses a row whose task is in another organization. Each column is nullable (R6).
2. **0 to 7 checks on each save.** *Built by EM-1 (task 7173, D285, merged 2026-12-30). SP-8a held 3 to 7.* An outcome with no check is a contract, and the code refuses an eighth check in words. Mira drafts 3 checks, and the member may keep fewer or none. The chat card holds a draft until the member approves it.

   A save must name `acceptance`. An empty list means no checks, and it removes the saved ones. A save that leaves `acceptance` out, or sends null, answers 422 and changes nothing. So a short body never deletes the ticks and the evidence of other people. A first contract with every part empty stores no row.

   Each check has a text of 1 to 300 characters, and two checks may not have one text. A check that comes with no id gets an id from its text. So a save of the same text keeps the id. Fence: `tests/unit/test_epic_contract_r8.py`.
3. **The lead sets the risk tier.** The tier is LOW, STANDARD or HIGH, and a CHECK in the database holds it. No code proposes a tier from the paths in SP-8a. A later slice can add the proposal.
4. **Only an epic takes a contract.** A write on a task that is not an epic answers 422 with `core.NOT_EPIC_DETAIL`. That text says what happened. It also says the next step: make the task an epic first. A read of such a task gives `epic_contract: null`. `core.assert_task_is_epic` uses the predicate of the Epic-root rule (`core.is_epic_type`).
5. **A change of type keeps the row.** When the type of a task stops being an epic, the row stays and every read ignores it. A change back to an epic shows the contract again. Nothing deletes a contract except the delete of its task.
6. **A save replaces the whole contract.** `PUT /projects/tasks/{id}/epic-contract` takes the whole contract under the key `epic_contract`, and a part that the body leaves out is cleared. The MCP block of `update_task` and the chat tool `set_epic_contract` send the whole contract too. `POST /projects/tasks` takes the same block for a task of an epic type.
7. **The version is the version of the task.** `If-Match` carries `pm_tasks.updated_at`. The match is strict for each caller that sends it (`core.require_exact_version`), because a save replaces the whole contract. A save writes one `field_change` activity, which moves the version, so a second writer with an old read gets 412. An agent must send the header. A member without it writes, as D-PM-20 allows. The app form of SP-8b will send it.
8. **Who may write.** The rule of the task: a member who can see the task can write its contract. A pinned agent connection reaches only the epics inside its pin.
9. **The record.** A save that changes something writes one `field_change` row. It names each part that changed (`epic_outcome`, `epic_acceptance` and the others), and the timeline prints "Edited Epic outcome". Only the tier and the two appetite numbers carry the old and new values. No long text goes into the record. `meta.via` comes from the actor seam.
10. **The workstream is text until SW-67.** It holds a project id or the name of a track, as the lead writes it, at most 120 characters. SW-67 adds the lane record, and a later slice can then keep the lane id. Text now keeps the field useful with no record that does not exist yet.
11. **Dark behind `EPIC_CONTRACT_ORGS`.** The list is empty by default, and a reload applies a change. Off, `GET` and `PUT /projects/tasks/{id}/epic-contract` answer 404 with "Epic contracts are not on for this organization." `get_task` and `get_task_context` carry `epic_contract: null`. A create with a contract answers the same 404 and makes no task. The chat tool answers with one sentence and makes no card. The table stays, and it is harmless while the flag is off. Fence: `tests/unit/test_epic_contract_r8.py` (`TestTheFlag`).
12. **The chat card shows what changes.** The card holds one `impact` row, then the parts that change, then one row for each check that is added, removed or changed. A count stands for the checks that stay. So a tick of one check of a full contract fits on one card. A whole number shows as 40, not 40.0. Fence: `tests/unit/test_epic_contract_r8.py` (`TestTheCard`).

**Roll-ups.** An epic computes these values from all of its descendants. Today it counts only its direct children.

- **Progress:** slices done and total, and the estimate done and total.
- **Spend:** credits used and review hours used, against the appetite.
- **Waits:** the open questions and previews, and the person that each waits on.
- **Forecast finish, health and hill position:** these come from the engine (§13.4), after SP-11 lands.

The **epic page** shows the contract, the slice tree, the dependency graph with the critical path, the runs and agents at work, the waits, and the evidence for each acceptance check (SP-10, task 2293).

**Why epics feel thin, and the fix for each cause.**

| Cause | Fix | Slice |
|---|---|---|
| Nothing in the app sets a task type | A type control, and "Make it an epic" | SP-6 |
| A tag "Epic" and the Epic type both exist | A one-off move to the type. The tag stays | SP-7 |
| No outcome or acceptance field | The epic contract | SP-8 |
| The roll-up counts direct children only | Roll-ups over all descendants | SP-9 |
| No epic page | The epic page | SP-10 |
| Nothing above the epic | The Goal type | WM-5 |
| The critical-path maths is planned three times | One engine, owned by PJP-6 | SP-11 |
| An outside planner cannot read the plan | `get_plan` | SP-12 |

Fence: the R8 test of SP-9 (`tests/unit/test_epic_rollup_r8.py`, new) and the Epic-root test of SP-6. The model text itself is advisory.

### 13.4 One critical-path engine (SP-11, task 2294)

`project_planning.md` §3.4 (PJP-6, task 1483) owns the critical-path maths. SW-90 (task 1936) and WM-3 (task 982) read the engine. They keep no maths of their own. The model never computes a path. Code computes, and the model judges. Fence: the module tests of PJP-6 (`tests/unit/test_planning_module.py`, new). The reads of SW-90 and WM-3 add a test that they call the module and not a function of their own. **2026-11-27:** the Order view (§13.9, ORD-1) reads the engine too, for a project.

### 13.5 The cycle loop, the close and the retro

The design (§7) holds the loop for a swarm. This spec takes three rules from it.

1. **The close asks about each unfinished slice.** The choices are the next cycle or the backlog. The move is logged.
2. **The close shows outcomes.** It shows whether the goal was met, the share of slices that pass the first review, the age of the review queue and the fix rounds. It also shows the credits for each merged slice and the slip of the critical path. It never shows points, lines or pull request counts.
3. **A retro names the cause and proposes a rule change.** The lead approves each change (PB-2, SW-98, SW-99).

Fence: advisory until SP-4 (task 963) lands. Then the report tests of SP-4 bind it.

### 13.6 The slice table

Each row has one Metorite task. The rows SP-1 to SP-5 keep the scope of the board, adjusted to D195. The risk tiers follow the board.

| Row | Task | Scope | Done when | Risk | Depends on |
|---|---|---|---|---|---|
| **SP-1** | 960 | The cycle store (§13.2a): a cycle table, a membership table with one open cycle for each task, the committed snapshot and the capacity snapshot. Each is tenant-scoped with FORCE ROW LEVEL SECURITY (R5), and expand only (R6). Nine routes: list the cycles of a node, read one, plan, edit (`If-Match`), delete a planned cycle, add a task, remove a task, start and close. Start needs a goal and stores the committed scope and its total. Close takes a choice for each unfinished task and logs each move. The flag `PROJECTS_SPRINTS` (`PROJECTS_SPRINTS_ORGS`) is OFF by default. **BUILT 2026-11-08, not merged** (migration 372) | R8 tests prove one cycle for a task, no read across organizations, one active cycle for each node, a logged move for each carry-over, a start total that a carry-over does not change, the visible count and `hidden`, FORCE RLS on each table, and 404 on each route with the flag off. Fix round 2 adds proofs that a move out of the node frees the row, and that an archived task needs no choice. It also proves that a negative estimate starts, and that two closes cannot deadlock. Verify: `TENANT_LADDER_DATABASE_URL=<scratch> uv run pytest tests/unit/test_sprint_store_r8.py -rs` (no skip), and `uv run pytest tests/unit/test_projects_migration.py tests/unit/test_projects_chat_coverage.py tests/unit/test_tenant_coverage.py` | HIGH | SP-0 |
| **SP-2** | 961 | The owner dropped the Story type (D199, task 961, 2026-11-11). An epic holds tasks. **SP-2a (task 2936) is built:** an Epic filter on the Board, and the epic line "2 of 5 done". Later: Timeline bars from child dates, a done-when checklist, "Suggest tasks" with Mira (nothing is written before the accept), and the Backlog epic filter after SP-3a. The progress of an epic stays with SP-9 | An epic with 5 children and 2 done shows "2 of 5 done". "Suggest tasks" creates no task before the accept. Visual review at 1440 px and 390 px | STANDARD | SP-0 |
| **SP-3a** | 962 | The style picker (§13.1) and the Backlog canvas (OP-12, task 839), split from SP-3 on 2026-11-09. A node has a work style, Flow or Sprints, set in "How this team works" on the row menu and the header menu. A Sprints node shows a Backlog tab: the planned sprints above, each with its task count, and the backlog below. The member drags a task, or picks "Move to sprint", and a toast offers Undo. "Plan a sprint" takes a name and two dates. A move between two sprints is a remove, then an add, through the SP-1 routes. Paths: migration `infra/postgres/505_pm_projects_work_style.sql`. `gateway/routes/projects/core.py` (`WORK_STYLES`, `validate_work_style`), `tree.py` (the node PATCH and the create), `tasks.py` (`cycle=none` on `GET /projects/tasks`). `app/projects/lib/workStyle.ts`, `lib/backlogCanvas.ts`, `lib/viewTabs.ts`, `components/BacklogCanvas.tsx`, `components/WorkStyleDialog.tsx`, `components/ViewTabs.tsx` and `page.tsx`. Flag: `PROJECTS_SPRINTS_ORGS`, default empty. It gates the Backlog tab and the backlog read, and a 404 of the cycle list hides the tab. AGENT-SAFE: the build, the R8 tests and the captures. OWNER-GATE: the flip of `PROJECTS_SPRINTS_ORGS` on a box. **BUILT 2026-11-09, not merged** | 1. A node has a work style: Flow (the default) or Sprints. The member sets it in a picker on the node settings. A project that was made before this change shows Flow. A change of style deletes nothing. A change back shows the data again. 2. Only a node with the style Sprints, in an org that PROJECTS_SPRINTS_ORGS holds, shows a Backlog canvas in the tab row. Other nodes show no Backlog tab and no cycle UI. 3. The Backlog canvas shows the planned cycles at the top, and each cycle shows its task count. Below them the backlog shows the open tasks that sit in no open cycle, in priority order. 4. The member drags a task from the backlog into a planned cycle, and drags it back. A toast offers Undo, and Undo puts the task where it was. The motion follows DESIGN_SYSTEM.md §4b. 5. The member selects many tasks and picks "Move to sprint". On the phone, "Move to sprint" is an action sheet and needs no drag. 6. A task is never in two open cycles. A refused move shows the reason and leaves the task where it was. 7. The four-capture visual review passes at 1440 px and 390 px, in light mode and at compact density. The PR body has the Visual review line. 8. tests/unit/test_project_work_style.py, tests/unit/test_project_work_style_r8.py, the extended viewTabs.test.ts and the backlog vitest file pass. Verify: `uv run pytest tests/unit/test_project_work_style.py`, then `TENANT_LADDER_DATABASE_URL=<scratch> uv run pytest tests/unit/test_project_work_style_r8.py tests/unit/test_sprint_store_r8.py -rs` (no skip). Then `npx vitest run src/app/projects/lib/viewTabs.test.ts src/app/projects/components/ViewTabs.test.ts src/app/projects/lib/backlogCanvas.test.ts` and `npx tsc --noEmit` in `workbench/control_plane` | HIGH (a migration) | SP-1 |
| **SP-3b** | 962 (SP-3b needs a task of its own) | The rest of SP-3. Each sprint shows its hours against its capacity: the review hours of named people, plus credits. Over capacity warns and never blocks. The sized total of a sprint, and the filters of the Backlog canvas. SP-3 decides here where a planned cycle keeps its planned capacity (§13.2a, Capacity). The start and close dialogs stay in SP-4. AGENT-SAFE: the build and the tests. OWNER-GATE: none new, because the flag of SP-3a gates it | A sprint over its capacity shows a warning, and the move still runs. The capacity of a planned sprint saves and reads back. Four-capture visual review at 1440 px and 390 px | STANDARD, or HIGH with a migration | SP-3a |
| **SP-4** | 963 | Start and close dialogs. The default length is one week, and the goal is required. The Board opens on the active cycle. Reports: committed, added, done and carried over. A burndown that shows each change of scope. Throughput by count and by hours, with no points | R8 tests prove the report numbers after a carry-over. Visual review on desktop and phone | STANDARD | SP-1, SP-3 |
| **SP-5** | 964 | Cycles in the chat, on WhatsApp and over the MCP, through the one manifest (D136): list, status, create, plan, start, close and move. A bulk move and a close show the payload on one approve card (D124.2). External agents see the cycle of a task in `get_task` and `get_task_context` | The manifest fence passes with each route in its class. One chat run plans a cycle and starts it. **SP-5a BUILT 2026-11-09, dark, not merged:** the six chat tools and the MCP reads. **Deferred:** MCP writes (SP-5b, EA3-53), `update_cycle`, `delete_cycle`, the WhatsApp `ALLOWED_ACTS` line | STANDARD | SP-1 |
| **SP-6** | 2289 | A type control on the task page and the row menu, and a command "Make it an epic". The Epic-root rule still holds: an Epic has no parent, or only a Goal parent after WM-5. Chat sets the type on one card. `update_task` takes `type_id`, with a parity row in `skill_projects/manifest.py` (**built 2026-11-08, items 3 and 4: the MCP `type_id` and the chat card. The type control in the app is open.**) | A member sets the type in the app and in chat. An agent sets it with `update_task`. A type change that breaks the Epic-root rule is refused with a reason | STANDARD | SP-0 |
| **SP-7** | 2290 | A script moves each top-level task tagged "Epic" that has no epic type to the Epic type of its project. The tag stays. A task with a parent is skipped and listed. Each change goes in the task timeline. A dry run comes first, with a count for each organization | The dry-run counts are on the task. After the run, no top-level task tagged "Epic" lacks an epic type. Run it on HathiLabs first. A customer organization needs the owner's OK on the count | HIGH (a data write in live organizations) | SP-6 |
| **SP-8** | 2291 | The seven fields of the epic contract (§13.3). The chat drafts the outcome and the checks. The MCP reads and writes them. A field on a task that is not an epic is refused. The builder chose a migration, so the row is HIGH (§13.3, "How SP-8a stores the contract"). **SP-8a is built (2026-11-08, migration 399, not merged): the table `pm_epic_contracts`, `GET` and `PUT /projects/tasks/{id}/epic-contract`, `epic_contract` in `get_task` and `get_task_context`, the `epic_contract` block of the MCP tools `update_task` and `create_task`, and the chat tool `set_epic_contract`. SP-8b is open: the form in the app, with the D145 owner preview** | A member fills the contract in the app and in chat. An agent reads it in `get_task_context`. SP-8a: R8 proves the 422 on a task that is not an epic, the count of the checks (3 to 7 then, 0 to 7 since EM-1), the tier CHECK, the read over the real edge, the pin, and no read or write across tenants | HIGH (a migration) | SP-0, SP-6 |
| **SP-9** | 2292 | One read that computes, for an epic, progress, spend and waits over every descendant that the reader can see. It leaves room for forecast, health and hill position. A hidden descendant is left out and counted in `hidden` (**built 2026-11-08: `rollup.py` adds `rollup` to `GET /projects/tasks/{id}` for an epic, the MCP `get_task` passes it, and the task panel shows one line. `spend`, `forecast`, `health` and `hill` are null until SP-8 and PJP-6. Fence: `tests/unit/test_epic_rollup_r8.py`.**) | R8: an epic with slices at depth 1, 2 and 3 counts all of them. A hidden descendant is counted in `hidden`. The direct-child count of today stays correct | STANDARD (read only) | SP-0. Spend needs SP-8 |
| **SP-10** | 2293 | The epic page (§13.3). The graph shows the links and no path until the engine ships. **Amended 2026-11-27 (§13.9 rule 13):** the graph is `OrderMap`, with the epic as its root. On the phone the graph becomes an ordered list. The one look applies (`DESIGN_SYSTEM.md`, `statusAccent.ts`). D145 owner preview | The page renders for an epic with 3 levels of slices, in light and dark, at compact density and at phone width. The captures are on the task | STANDARD | SP-8, SP-9. The graph needs SW-16 (task 347) |
| **SP-11** | 2294 | The spec merge of §13.4. This change closes it | Three rows name one owner. The two doc tests pass | LOW | SP-0 |
| **SP-12** | 2295 | MCP tool `get_plan(root_task_id)`, class A (read). It returns the ready set, the waves, the critical path with slack, one finish date (no 50% or 85% forecast: PJP-10 adds it), the next slice, `held`, `outside_blockers`, `hidden`, and later the slices that wait on a person (SP-9 gives the waits query). **Built 2026-11-08, not merged: `finish` only, no waits yet.** The same read is a chat tool. Text from other people leaves as `untrusted_text`. A hidden slice is counted and not named. Rows in `skill_projects/manifest.py` | R8: an epic with 6 slices and 5 `blocks` links returns the right waves and path. A hidden slice is counted and not named | STANDARD | PJP-6 (task 1483), SW-16 |

**Order.** The epic slices SP-6 to SP-10 and the `blocks` tool (SW-16) come first. The engine and SP-12 follow. The cycle slices SP-1 to SP-5 read the engine. This order follows §10 of the design. The first HathiLabs cycle starts when SP-4 lands (Q9).

### 13.6a The Goal and the roadmap rows (replan 2026-11-09, tasks 984 and 2528)

The owner decided the Goal on 2026-11-09, in chat. These rows replace the old text of WM-5. The old text named a company, team or personal goal, key results and a weekly check-in. D199.2 refuses those words. The rows follow the shape of §13.6.

A Goal is a task type with a rank. It has an owner and a target date. A Goal is the parent of epics. One epic serves one Goal (D199.6). An epic never sits inside an epic (D195). An epic in any project links to a Goal (SW-21, task 352). Progress and health roll up from the linked epics and their tasks. A member sees Goal, Milestone and Task only (D199.2, D285), and an epic of this spec is a milestone there. There is no team goal, no key result and no check-in record.

| Row | Task | Scope | Done when | Risk | Depends on |
|---|---|---|---|---|---|
| **WM-5** | 984 | **BUILT 2026-11-11, not merged (migration 516). The chat and MCP tool fields are gap G27 of `projects_agent_parity.md`. Fence: `tests/unit/test_goal_rollup_r8.py`.** The Goal type. A migration adds `pm_task_types.is_goal` (the pattern of `is_epic`, migration 168) and `pm_tasks.goal_task_id`, a nullable self reference with ON DELETE SET NULL. In this spec "the parent of epics" means this link for a Goal. The link works across projects, because `parent_task_id` stays the in-project tree. One column makes one Goal for each epic (D199.6). Rules in `core.py` beside `assert_epic_has_no_parent`: only an epic carries `goal_task_id`, and the target is a Goal task of the same organization that the writer can see. `goal_rollup` in `rollup.py` sums `epic_rollup` over the linked epics. `GET /projects/tasks/{id}` returns it for a Goal, and `skill_projects/manifest.py` gets a parity row. Dark behind `PROJECTS_GOALS_ORGS`, default empty. **Out:** the rank (RM-1), the Goal as agent context (SW-21, owner gate) and the UI. Code: `rollup.py` `epic_rollup`, `core.py` `is_epic_type`, `tasks.py` `get_task` | A Goal with 2 epics from 2 projects shows the progress of both. A hidden epic is counted in `hidden` and never named. A second link on one epic replaces the first. No read crosses an organization. `tests/unit/test_goal_rollup_r8.py` (new) passes. Run `eval "$(bash scripts/dev_db.sh --export)"` then `timeout 900 uv run pytest tests/unit/test_goal_rollup_r8.py tests/unit/test_epic_rollup_r8.py -rs` with no skip | HIGH (a migration and access). AGENT-SAFE | SP-8, SP-9, D204.4 |
| **RM-1** | 2528 | The Roadmap view (D199.3 and D199.5). It lists the Goals of a space in rank order, with live progress from epics in any project. A Goal has a rank field. The view adds no initiative record and no milestone record | The Roadmap shows 3 Goals in rank order. A change of rank moves the Goal and writes one `pm_activities` row. `tests/unit/test_goal_rank_r8.py` (new) passes | HIGH if the rank field needs a column, else STANDARD. Gate: the R8 test and the full loop | WM-5, SW-21 |

Proposed, owner review in this pull request: the plan id RM-1 for task 2528. The rank is a whole number, and a lower number ranks first.

### 13.6b Resolved 2026-11-09 (Proposed, owner review in this pull request)

The plan review found five contradictions. Each now has one owner.

1. **WM-3 builds no maths.** WM-3 (task 982) reads the one engine of PJP-6 (§13.4). Its done-when does not say "a pure test pins the critical path on a fixture graph" for its own maths. It pins the display only. The module tests of PJP-6 pin the maths.
2. **WM-1 and PJP-9 measure one thing.** WM-1 (task 980) defines the flow numbers. PJP-9 (task 1486) reads those numbers and builds no second measure. Fence: advisory until WM-1 names its test.
3. **PC-5 owns the weekly review.** PC-5 (task 974) is the one weekly review. Task 504 folds into PC-5.
4. **PB-2 owns the retro text.** PB-2 (task 1948, the MCP prompt) owns the retro text. PC-4 (task 973), SW-98 and SW-99 point to it. They build no second retro.
5. **The copy rule (task 2529).** A member sees Goal, Milestone and Task only (D285). Epic, Story, Slice, Workstream and Appetite stay in specs and agent text. Sprint and Cycle are one record, and the member-facing name is "Cycle". Fence: `workbench/control_plane/src/lib/memberWords.test.ts` (new) fails when a member-visible string uses a hidden word. Until it lands, the rule is advisory (R7).

The name "Cycle" replaces the "sprint" copy that §13.2 allows for a Scrum team. Proposed, owner review in this pull request.

### 13.7 Open question for the owner (task 849)

**How does a total count a task that the member cannot see?** The board has no answer yet. Task 849 holds the question for the space summary. The same call binds a cycle total.

**Default written here:** count only what the reader can see, and show how many are hidden. A total then reads "12 tasks, 3 hidden". This matches `GET /projects/my/summary`. SP-1, SP-9 and SP-12 build to this default. The owner can reverse it. Say yes or no on task 849.

### 13.8 What other apps do

The notes below are research from the web, copied from two comments on the Metorite board. Each source is a claim to check. Check the vendor's current page before you copy a detail. Every "Not verified" line stays.

#### Sprints (research notes, 2026-10-29, task 19)

The web searches ran on 2026-10-29. Each item names its source type.

**Jira** (Atlassian tutorials and community pages)

- The backlog is the hub of sprint planning. There the team sizes the work, changes the scope, checks the velocity and reorders.
- The team creates a sprint in the backlog, then fills it. Start sets the name, the goal and the dates. A lower sprint must move to the top before it can start.
- The sprint goal answers "why is this sprint valuable?".
- At the close, unfinished work goes back to the backlog or to the next sprint. This comes from a third-party guide, so check the Atlassian page.
- The hierarchy is Epic → Story or Task → Sub-task. Sprints work at the story level. Paid plans add levels above Epic.
- Reports: burndown, burnup, sprint report and velocity. A vendor blog says a story with many sub-tasks moves the report only when the whole story is done.
- **We take:** the backlog as the place to plan (SP-3), and name, goal and dates at the start (SP-4). Also the reports (SP-4), and Epic → Story → Subtask on `parent_task_id` (SP-2). A story or a task joins a cycle. A subtask does not.

**Linear, cycles** (vendor docs)

- Cycles can run on a schedule, with an optional cooldown between them.
- At the end, the unfinished issues leave the cycle and move to the next cycle without a request. An issue never stays in a closed cycle.
- A capacity dial uses the velocity of the last 3 cycles. A third-party guide adds that it warns and never blocks.
- **We take:** a capacity that warns and never blocks (SP-3). D195 sets the unit to review hours and credits, not velocity.
- **We do not take** the automatic rollover. The member picks for each task, because a new team must see what slipped.

**Plane, cycles and modules** (vendor docs, Plane University, and our pinned reference)

- A cycle is a sprint. Only one cycle is active at a time.
- Auto-schedule sets the length, an optional cooldown and a start day. The rollover can move all unfinished items, only the high-priority ones, or send them to the backlog.
- Modules group work by feature or release. Epics roll work up to goals. Intake turns outside requests into work items.
- Our spec maps carry-over to Plane's `cycle_transfer_issues.py`, as a logged transfer (the P-23 row of the reference table in §9.3). It also cites a Plane advisory on the cycle join (the sprint membership item of §9).
- **We take:** one active cycle for each node, and carry-over as a logged transfer (SP-1).
- **We do not take** modules. An epic or a sub-project does that job. Intake exists already (`pm_intake`).

**ClickUp, Sprints** (vendor help, a user feedback thread)

- A Sprint Folder holds the backlog list and one list for each sprint.
- At the end, ClickUp asks what to do with each unfinished task: move it to the next sprint, send it back to the backlog, or close it.
- A user reports that the move loses the starting points of the sprint, so the review is wrong.
- **We take:** the choice for each task at the close (SP-4), and a snapshot of the committed total at the start (SP-1). A carry-over then never changes the past report.

**The Scrum Guide 2020** (scrumguides.org, and summaries by Scrum Alliance and Cprime)

- A sprint holds four events: Sprint Planning, the Daily Scrum, the Sprint Review and the Sprint Retrospective. Backlog refinement goes on all the time.
- Planning answers why, what and how. The why becomes the sprint goal.
- The Daily Scrum takes 15 minutes, and checks progress toward the goal.
- For a one-month sprint: planning takes at most 8 h, the review at most 4 h, and the retro at most 3 h.
- The 2020 guide added the Product Goal, and it says "size" where it once said "estimate".
- **We take:** a required goal at the start (SP-4). The events become the rituals of Mira (PC-4, task 973). The copy says "size".

**Atlassian, AI work breakdown** (Atlassian Community and help pages)

- "Suggest child work items" on a work item proposes its children. The member accepts each one or all, and can edit them first.
- A linked page gives the context. The feature keeps the permissions of the member.
- **We take:** "Suggest stories" on an epic (SP-2). It writes nothing before the accept.

**Paca** (our pinned reference, Apache-2.0)

- Paca has a sprint entity (`services/api/internal/domain/sprint/entity.go`, cited in §9).
- The research file `paca_pm_research_2026-08.md` holds more. Task 956 brought it back.

**Not verified.** The close behaviour in the own docs of Atlassian. Whether ClickUp moves the unfinished tasks without a request. The claims of Plane about velocity and capacity, which come from its marketing pages.

**Sources.**

- https://www.atlassian.com/agile/tutorials/sprints
- https://confluence.atlassian.com/x/4Ai7E
- https://staragile.com/blog/jira-close-sprint
- https://www.adaptavist.com/blog/improve-project-structure-by-adding-new-jira-hierarchy-levels
- https://community.atlassian.com/forums/Jira-questions/JIRA-hierarchy/qaq-p/1940075
- https://linear.app/docs/use-cycles
- https://docs.plane.so/cycles
- https://university.plane.so/courses/201-the-growth/09-intro-to-cycle-automation.html
- https://www.mintlify.com/makeplane/plane/features
- https://help.clickup.com/hc/en-us/articles/40976121279639-How-to-set-up-Sprint-planning-for-Agile-teams
- https://help.clickup.com/hc/en-us/articles/6303829495703-Manage-Sprint-spillover-tasks
- https://feedback.clickup.com/feature-requests/p/add-tasks-to-next-sprint-rather-than-moving-unfinished-tasks-to-next-sprint
- https://scrumguides.org/docs/scrumguide/v2020/2020-Scrum-Guide-US.pdf
- https://answers.atlassian.com/t5/Atlassian-Intelligence-Articles/Spend-less-time-creating-work-and-more-time-moving-work-forward/ba-p/2681622

#### Ways of working (research notes, 2026-10-29, task 977)

The web searches ran on 2026-10-29. Each item names its source type.

**Is Scrum still relevant?** (secondary sources on the Digital.ai State of Agile report. No first-hand 2025 figure was found.)

- About 3 in 4 respondents use a hybrid or homegrown model. One aggregator splits it as 48% hybrid and 26% homegrown, and the year of the figure is unclear.
- Scrum is still the most used named framework: 63% of team-level agile users (the 17th report, 2024).
- **We take:** build the blocks of each method, and let a team mix them. We do not pick one doctrine.

**Kanban** (the Kanban Guide, kanbanguides.org, version 2020.12)

- Four measures: WIP, throughput, work item age and cycle time. Explicit WIP limits control WIP and make a pull system.
- A service level expectation pairs a time with a chance, for example "85% of items finish in 8 days", computed from history.
- Work item age is a leading signal for unfinished work. Cycle time is a lagging one.
- **We take:** all of WM-1 (task 980).

**Monte Carlo forecasting** (the ActionableAgile docs, a Scrum.org blog, practitioner posts)

- A simulation of past throughput answers "When will it be done?" as a date with a chance. It needs no estimates.
- Irregular delivery, such as everything on the last day, weakens it.
- **We have it already:** RA-6 (task 423, the 50% and 85% dates). WM-1 brings it to the chat for an epic.

**Shape Up** (Basecamp's method, from third-party summaries)

- Six-week cycles, then a two-week cooldown. The appetite (a fixed time) comes before the design.
- A betting table picks shaped pitches. Hill charts track the scopes. There is no long backlog.
- **We take:** WM-4 (task 983). The cycle reuses the time box of SP-1, with a cooldown.

**Plan-driven and hybrid work** (vendor pages: ONES, ChartPad, InstaGantt)

- A baseline keeps the approved plan and shows each change against it. The critical path shows what sets the end date. Stage gates mark the reviews.
- In a hybrid, sprints map onto phases, so that each sprint feeds the plan.
- Linear milestones split a project into phases with target dates. Plane templates carry milestones.
- **We take:** WM-2 (task 981) and WM-3 (task 982). The sources are marketing grade, so WM-3 is P2.

**Goals and OKRs** (Atlassian Atlas and Jira Goals, Linear initiatives, Plane initiatives)

- Goals link to epics and projects. Atlas gives a projected score from the confidence of the owner.
- A Linear initiative groups projects, with an owner, a target date, and a health value taken from its latest update.
- **We take:** WM-5 (task 984), after the owner's call on task 352.

**Priority scores** (Productboard, Decadis, Tempo Structure and Fluid docs)

- RICE = Reach × Impact × Confidence ÷ Effort. ICE = Impact × Confidence × Ease. WSJF = Cost of Delay ÷ Job Size (SAFe).
- Guard every division: a blank or zero divisor gives no score.
- **We take:** WM-6 (task 985), beside the D78 matrix.

**AI in project tools in 2026** (review sites)

- Asana has AI Teammates and AI status updates. ClickUp Brain finds duplicates and stuck work. monday AI flags bottlenecks and forecasts from velocity.
- **We take:** Mira drafts the updates (LP-1, task 988), finds duplicates (LP-2, task 989), flags stuck work by its age (WM-1), and forecasts (RA-6).

**Not verified.** The first-hand State of Agile 2025 figures. How Asana Goals roll up progress. The detail of the hill chart: the book itself is the source.

**Sources.**

- https://echometerapp.com/en/scrum-statistics-2026/
- https://businessmap.io/blog/agile-statistics
- https://kanbanguides.org/the-kanban-guide/2020.12
- https://www.learnsignal.com/blog/kanban-guide-flow-metrics-wip-limits-explained-guide/
- https://www.scrum.org/resources/blog/release-planning-done-scrum-managing-stakeholder-expectations-forecasting
- https://dev.to/leading-edje/agile-forecasting-leveraging-monte-carlo-simulations-and-flow-metrics-for-predictability-1a6l
- https://reflectoring.io/book-review-shape-up/
- https://resources.rework.com/libraries/project-management/shape-up-method
- https://www.rubick.com/wiki/process/shape-up
- https://ones.com/blog/?p=1147137
- https://linear.app/enablement/guide/building-blocks
- https://www.atlassian.com/work-management/project-management/goal-management-software
- https://support.productboard.com/hc/en-us/articles/7400189831955
- https://knowledge.fluid.work/en/articles/6676546
- https://www.techrepublic.com/article/ai-project-management-tools/

#### Agents (research notes, 2026-11-08, design file)

The research for cycles of agent teams is in §2 and §12 of `project-docs/research/agent_era_planning_2026-11.md`. That file lists its sources and its "Not verified" line.

### 13.9 The Order view: the dependency map of a project (WS-ORD, epic task 4068, 2026-11-27)

**Status: PLANNED, nothing built. ORD-0 (task 4069) wrote this section.** The owner asked for it on 2026-11-27, with a capture of the Timeline. The owner then added that agents must use the same order through the MCP (rule 17).

#### 13.9.1 The owner's ask

```text
Could we have something like a task dependency map of sorts, which is like a
derivative of the Gantt chart? It's like the Gantt chart without dates, but we
can have a decent understanding of what tasks are related to what other tasks,
what can go in parallel, what comes after what, etc. This could become a view
within the timeline view itself [...] with the purpose of me understanding how
the entire map of the project looks: what can be done in parallel and what can
be done in sequence. Basically, just mapping the critical path.
```

#### 13.9.2 What already exists, and what is missing

| Piece | Where | State on 2026-11-27 |
|---|---|---|
| The one engine: the ready set, the waves, the critical path, slack per slice, the finish | `packages/acb_common/acb_common/planning.py` (`analyze_plan`) | Built (PJP-6a) |
| The read of one tree | `GET /projects/plan/analysis?root_task_id=` (`routes/projects/plan_analysis.py`, `compute_plan`) | Built. The root is a task, so a project has no root |
| The plan in chat and the MCP | `get_plan` (SP-12, task 2295) | Built, with the same root |
| `blocks` links, drawn on the Timeline, with a refusal of a loop | `TimelineView.tsx`, `assert_no_block_cycle` in `routes/projects/relations.py` | Built (WS-27t) |
| A graph of the slices of one epic | SP-10, the epic page (task 2293) | Planned, not built |
| The critical path on the dated Timeline | SW-90 (task 1936, parked) and WM-3 (task 982) | Planned, not built |
| A map with no dates for a whole project | Nothing | Missing |

**Four gaps stop a project map today.**

1. `compute_plan` walks the tree under one task. A project is a set of trees, so it has no root.
2. `_TREE_SQL` reads the done tasks too, and `MAX_PLAN_TASKS` is 2,000. Metorite Application had 2,513 tasks on 2026-11-27, with 1,029 done. Its read answers 422 today.
3. The answer holds no links. It names tasks only in `labels`, and `MAX_LABELS` is 100.
4. No canvas draws the waves.

**What other products do.** A survey of 2026-11-27 read 11 products and 4 layout libraries. No product shows one map with no dates, the steps that run in parallel, the critical path, slack and grouping. Microsoft Project (Network Diagram) and OmniPlan (Network View) come nearest. They draw the critical tasks in red, and OmniPlan keeps a chain on one straight line.

Jira rolls links up to the epic, as one dotted line with a count. Nx and Dagster dim all but the chain of a chosen node. GitHub Actions puts the jobs that run in parallel in one column. Wrike shows the float as a number, not only as a colour. Section 13.9.7 holds the table and the pages read.

#### 13.9.3 The design

**Rule 1. A switch in the Timeline, not a new tab.** The Timeline toolbar gets a switch: **Dates** or **Order**. Dates is the Timeline of today, and Order draws the same tasks and `blocks` links with no dates. The tab row of D-OP-17 does not change. The URL holds `layout=order`, so a link opens it.

**Rule 2. A column is a step.** Order draws the open tasks in columns, from **Now** at the left to **Finish** at the right. Now holds the tasks that can start now, and each later column is the next wave of the engine. Tasks in one column do not wait on each other, so they can run in parallel. Finish holds the finish of the engine.

**Rule 3. The critical path is one straight row on top.** The layout puts each task of the critical path in the first row of its column. So the path reads as one line from left to right, as in OmniPlan and "Critical first" in Microsoft Project. Its cards and links take the accent colour and a 2 px line. On this canvas, the accent means critical and nothing else.

**Rule 4. Spare time shows as a number.** A card off the path shows its slack in words, such as "2 days spare", and a card on the path reads "Critical". The legend says that a critical task has no spare time, so a delay there moves the finish.

**Rule 5. Say how long a task is.** The engine adds one hour of review (`REVIEW_WAIT_MINS`) to each estimate. A task with no estimate counts the hour only. So with no estimates, the critical path is the longest chain. The legend says this, and the summary strip counts the tasks with no estimate.

**Rule 6. The summary strip answers the question first.** A line of short facts sits above the canvas, and each fact is a filter:

- "12 can start now" selects the Now column.
- "Critical path: 9 tasks, about 14 working days" dims the rest.
- "3 wait on work outside this project" selects them.
- "840 open tasks have no link" opens the List with that filter.
- "6 tasks have no estimate" opens the List with that filter.

**Rule 7. Focus on one chain.** A hover or a selection keeps the chain of that task: what it waits on, and what it unblocks. The rest dims. A line beside the card reads "Waits on 3 · Unblocks 7". Esc clears it.

**Rule 8. A card says the few things that matter.** The status dot from `statusAccent.ts`, the number, the title on two lines, the owner, the estimate and the spare time. The engine's `next_slice` carries a "Start here" mark. A click opens the task panel of the List.

**Rule 9. The states with no column.**

- A **loop** stops the engine. A danger bar names it, such as "#12 blocks #15, and #15 blocks #12". The canvas draws only the loop, with "Remove one link to see an order".
- A task **held** by open work outside the project sits in a column **Waits outside**, at the left. Its blocker shows as a faint card. A blocker that the viewer cannot see reads "1 task you cannot see".
- **Too few links** (under 2): the empty state reads "No task here blocks another, so every open task can start now." It shows how to draw a link in Dates, and offers the chat.
- A **hidden** task is counted and never named, by the rule of PJP-6a.

**Rule 10. Order shows the work left.** Done tasks are not on the map, because a done task blocks nothing (PJP-6a). The summary strip counts them.

**Rule 11. The layout is a pure function.** `layoutOrderMap` places each card from the answer alone, as `layoutAgentMap` does, and the column is the wave. Inside a column, the cards sort by the mean row of their blockers, in two sweeps, then by task number. The same answer gives the same places, and the map stores no place. A card that keeps its step keeps its place after a change.

**Rule 12. No layout library now.** The engine gives the column, so a pure function only orders the cards inside a column. The elkjs library gives routed lines and groups, but it adds about 1,400 KB. Its claim of one layer for each partition is not confirmed. Add it only by a decision of its own, when a capture of 500 cards reads badly.

**Rule 13. One graph, two scopes.** `OrderMap` draws a project here. The epic page of SP-10 mounts the same component with the epic as its root. No second graph is built.

**Rule 14. The phone gets a list.** On a phone, Order is a list grouped by step: "Now (12)", "Step 2 (8)", and on. A critical row has its mark. A tap opens the task card. SP-10 already gives its graph the same rule.

**Rule 15. The same order in chat and the MCP.** `get_plan` takes `project_id`. The chat can answer "what can run in parallel in this project", and `src/app/projects/lib/chatView.ts` can open Order.

**Rule 16. Order computes nothing.** The read calls the one engine of PJP-6 (§13.4). The canvas only counts and draws. A chain for focus (rule 7) follows the links of the answer, and it is not an order of work.

**Rule 17. Agents plan and work in the same order.** The owner added this ask on 2026-11-27:

```text
Agents can probably use, or orchestrators can probably use, this dependency
graph via the MCP to understand what the sequence of tasks to be worked on is.
```

So an orchestrator reads the same answer as Order, and follows this plan loop:

1. Call `get_plan` with the `project_id` of the work. For the whole application, use Metorite Application. Its subtree holds each app project, so a link between two apps is inside the scope.
2. When `not_enough`, `missing` or `gaps` shows, propose the missing `blocks` links and estimates to the member on one card. After the approval, write them with `add_task_link` and `update_tasks`.
3. Call `get_plan` again. A loop or a `held` slice stops the loop until a person decides.
4. Call `get_agent_map` with the same project, and drop each slice that a session already holds.
5. Start one lane on each free slice of the Now column, critical first, then by the least slack. Stop at the lane cap.
6. After each merge, call `get_plan` again. The next step then opens.

The Order card of a held slice shows the agent pill of its session (`src/app/projects/components/AgentPill.tsx`), from the read of SW-112. So the owner sees which agent works on the critical path.

**What stays with its owner.**

- The order of `my_work` stays with SW-68a, LAD-4 (task 2891) and PJP-6c (task 2508). ORD-5 gives an orchestrator the read and the steps. It does not change the queue.
- The critical path on the **dated** Timeline stays SW-90 (task 1936) and WM-3 (task 982). When either is built, it reads the answer of ORD-1.
- The rungs of a goal on the map stay LAD-3 (task 2890).
- The chain by person and its buffer stay PJP-7. A 50% and an 85% finish stay PJP-10.

#### 13.9.4 The slices

| Slice | Task | Scope | Done when | Risk | Depends on |
|---|---|---|---|---|---|
| **ORD-0** | 4069 | This section, §9e of `one_projects_app.md`, the INDEX rows, and a task for each slice and demo. Docs only | The doc tests pass, and each row names its task | LOW | None |
| **ORD-1** | 4075 | See "ORD-1 in detail" below | See below | HIGH | PJP-6a (built) |
| **ORD-2** | 4076 | The Dates and Order switch, `OrderMap`, `layoutOrderMap`, rules 2 to 11 and 13 to 15, and the agent pill of rule 17 from the read of SW-112 (built). Dark behind `ORDER_VIEW_ORGS` | The SP-12 fixture (6 slices, 5 links) draws 3 columns with the path in row one. The same answer twice gives the same places. A loop shows its bar. A held card shows its pill. The phone shows the list. `visual-review` passes at four widths, in light mode, at compact density, under a changed accent, and beside Dates | STANDARD UI | ORD-1 |
| **ORD-3** | 4077 | The whole project. A Display setting **Level** with Tasks and Epics. An epic is one card with its open slices and its steps, such as "Steps 2 to 5". A link between two epics is one line with a count. A click opens an epic in place. Epics is the default above 150 cards. A Display setting **Group by** with None, Epic, Person and Sub-project, as lanes. In Person lanes, two cards of one person in one column get a mark. "Critical path only" can dim or hide. The search box marks a match and moves to it | Metorite Application opens by epic, and one epic opens in place. A lane by person marks one person twice in a step. A seeded project of 1,500 open tasks draws in under one second after the read | STANDARD UI | ORD-2 |
| **ORD-4** | 4078 | Change the order on the map. A drag from the handle of a card onto another card writes a `blocks` link through the existing link route. A selected link has Remove, and Delete removes it. `assert_no_block_cycle` refuses a loop, and the map says so at the drop. Undo restores the change. A moved card glides to its new column | A link drawn in Order shows in Dates. A loop is refused in words. Undo restores the link. A card that keeps its step does not move | STANDARD UI | ORD-2 |
| **ORD-5** | 4082 | Rule 17, steps 1 to 6. A playbook prompt `work_in_order` in `playbook_prompts.py`, with the six steps and a `project` argument. `plan_slices` gets a last step: after the member approves, write the `blocks` links and call `get_plan` to check the order. The description of `get_plan` names `project_id`. The edge offers the prompt only where `order_view_allowed` (ORD-1) is true. A tip for a dark read reads as lost access, which is why `MAP_RULE` in `prompts.py` is held back. No new route. The agent pill on the cards is part of ORD-2 | An orchestrator on the box runs `work_in_order` on Projects/Tasks App. It names the Now slices, critical first, and drops the held ones. An org with the flag off does not list the prompt | STANDARD | ORD-1 |

**ORD-1 in detail (task 4075).**

- **The scope.** `GET /projects/plan/analysis` takes `project_id` as a second kind of root. A call sends exactly one of `root_task_id` and `project_id`, or it gets 422. A project that the caller cannot see answers 404 (`load_visible_project`).
- **One fetch.** `compute_plan` takes the scope, and no second fetch function is written. For a project, its SQL reads the open tasks of the project and its sub-projects. It also reads each task above an open task. It takes the subtree text of `_SUMMARY_SQL` in `agent_summary.py`.
- **The cap.** `MAX_PLAN_TASKS` counts the tasks read, and the parents of open tasks count too. Metorite Application had 1,484 open tasks on 2026-11-27, so it should fit. A bigger scope answers 422 with "Open a sub-project to see its order." If the read of Metorite Application gives 422 after the release, the owner decides the cap.
- **The start date.** The optional `start` keeps its meaning for both kinds of root.
- **Done tasks.** A link to a done task reads as an outside blocker that is done, and the engine ignores it (PJP-6a). An open parent whose children are all done reads as a slice, because closing it is the work left.
- **A forest.** Each task with no parent in the scope is a root. If `_build` needs a change for this, `test_planning_module.py` gets a fixture with two roots.
- **`shape=map`.** It adds four keys to the answer:
  - `nodes`: each visible open slice that a visible link touches, and each visible parent of one. A node holds the id, number, title, status id, category, owner, estimate, parent, wave, slack and a critical mark.
  - `links`: the visible `blocks` links inside the scope, as blocker and blocked, without the `ignored_links` of the engine. These are the links that people drew, so a link between two epics stays one link.
  - `counts`: open, done, unlinked and no estimate.
  - `truncated`: true past 500 nodes. The critical path comes first, then the lowest wave.
- **Visibility.** A hidden task is counted and never named, and so is each link that touches it (PJP-6a). Each title leaves the MCP as `untrusted_text`.
- **The flag.** `ORDER_VIEW_ORGS`, default none. Off, a call with `project_id` or `shape=map` answers 404. The read of an epic does not change. The one reader is `order_view_allowed` in `acb_auth/agent_oauth.py`, as `plan_order_allowed` is, so the gateway and the edge ask the same function.
- **Chat and the MCP.** `get_plan` takes `project_id`. Its row in `skill_projects/manifest.py` stays class A.
- **Done when.** R8: a project with linked tasks in two sub-projects gives the waves and the path over both. The read of one sub-project gives only its own. A hidden slice and its links are counted and not named. A scope of 2,001 open tasks gives 422 with the words. With the flag off, `project_id` gives 404.
- **Fence.** `tests/unit/test_plan_analysis_r8.py` (extended), `tests/unit/test_planning_module.py` (only if the engine changes), `tests/unit/test_chat_parity.py`, `tests/unit/test_mcp_edge_coverage.py`, `tests/unit/test_flag_doc_sorted.py` and `tests/unit/test_flag_reload.py`.

**The fences of ORD-2 to ORD-4.**

| Slice | Command |
|---|---|
| ORD-2 | `npx vitest run src/app/projects/lib/orderMap.test.ts src/app/projects/components/TimelineView.test.ts src/app/projects/lib/chatView.test.ts src/lib/theme/conformance.test.ts` in `workbench/control_plane`, then `visual-review`. `orderMap.test.ts` is new |
| ORD-3 | The ORD-2 command, and `uv run pytest -q -p no:cacheprovider tests/unit/test_plan_analysis_r8.py`. A rolled-up count never holds a hidden slice |
| ORD-4 | The ORD-2 command, and `uv run pytest -q -p no:cacheprovider tests/unit/test_projects_relations.py tests/unit/test_chat_parity.py` |
| ORD-5 | `uv run pytest -q -p no:cacheprovider tests/unit/test_mcp_edge_prompts.py tests/unit/test_playbook_content.py tests/unit/test_playbook_org_neutral.py tests/unit/test_mcp_edge_coverage.py` |

Each fence is advisory until its slice builds (R7).

**SP-10 amended (task 2293).** The graph of the epic page is `OrderMap` with the epic as its root (rule 13). The engine is built, so that graph shows the path.

#### 13.9.5 The ladder (D211)

| Rung | The demo on production | Slices |
|---|---|---|
| **1. A clean header** (demo task 4074) | Open Metorite Application. Its title reads in full, with one plain line under it | HDR-1 (`one_projects_app.md` §9e) |
| **2. See the order** (demo task 4079) | Open Projects/Tasks App, then Timeline, then Order. Read what can start now, the critical path in one row, and the finish | ORD-1, ORD-2 |
| **3. Agents work in order** (demo task 4083) | An orchestrator reads the plan of Projects/Tasks App through the MCP. It starts lanes on the free Now slices, critical first, and Order shows their pills | ORD-5 |
| **4. The whole project** (demo task 4080) | Open Metorite Application in Order. It opens by epic, and one epic opens in place | ORD-3 |
| **5. Change the order** (demo task 4081) | Draw a link on the map, and the task moves one step. A loop is refused in words | ORD-4 |

Rung 1 is the nearest demo, so it goes first. Rung 2 needs the owner's preview before the flag flips (D218). ORD-5 needs only ORD-1, so a builder can take it while ORD-2 waits on its preview. The demo of rung 3 shows the pills of ORD-2.

#### 13.9.6 Later, not slices

- **"What holds this task?"** A button on the task card opens Order with the chain that decides when the task can start (the "driving path" of Smartsheet).
- **The size of a card.** A switch can make each card as wide as its estimate.
- **elkjs.** It comes back only by rule 12.

#### 13.9.7 Dependency map products and layout libraries (survey, 2026-11-27)

A survey for task 4069 read the vendor pages below. A claim that no page confirmed reads "Not confirmed". Several vendor pages refused the fetch. Their facts come from search summaries, and the survey marked them so.

| Product | What it shows with no dates | Critical path | What we take |
|---|---|---|---|
| Microsoft Project, Network Diagram | One box for each task, joined by arrows | Red boxes and lines. "Top Down, Critical First" puts the path at the top left | The path in the first row (rule 3) |
| OmniPlan, Network View | A finish-to-start chain on one straight line. A group collapses | Shown in the view | A chain on one line. A group that opens in place (ORD-3) |
| Jira, the Dependencies report | Tiles and arrows, read only | None. Red means a date warning | One line between two epics with a count (ORD-3) |
| Linear | Lines on the timeline only | None | Filters for blocked, blocking and broken links |
| Asana, ClickUp, monday.com, Smartsheet, Wrike | Only the dated Gantt | Red or yellow bars. Wrike shows the float as a number | Spare time as a number (rule 4) |
| TeamGantt | Only the dated Gantt | Dim the rest, or hide it | Dim or hide (ORD-3) |
| Nx project graph | A graph of projects | None | Focus on one node and its chain (rule 7) |
| Dagster asset graph | A graph of assets | None | Select up and down a chain |
| GitHub Actions | Jobs in columns | None | The jobs that run in parallel share a column (rule 2) |

**Layout libraries.** The elkjs library gives layers, groups and routed lines, and it adds about 1,400 KB. The dagre library gives no routed lines, and its groups break with outside links. The d3-dag library gives no groups. React Flow documents dagre and elkjs. The control plane already uses `@xyflow/react`, and rule 12 records the choice.

**Three traps.**

- **A tangle at scale.** So Order shows only linked tasks, and ORD-3 opens a big project by epic.
- **A layout that jumps after each change.** So the column is the wave, and a card keeps its place (rule 11).
- **A colour with two meanings.** So the accent means critical, and the status keeps its own colours (rule 3).

**Pages read.**

- https://support.microsoft.com/en-us/project/create-a-network-diagram-in-project-desktop
- https://support.omnigroup.com/documentation/omniplan/mac/3.7/en/working-in-network-view/
- https://confluence.atlassian.com/jirasoftwareserver101/the-dependencies-report-in-advanced-roadmaps-1455426747.html
- https://linear.app/docs/project-dependencies
- https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-issue-dependencies
- https://nx.dev/docs/features/explore-graph
- https://docs.github.com/en/actions/how-tos/monitor-workflows/use-the-visualization-graph
- https://airflow.apache.org/docs/apache-airflow/stable/ui.html
- https://eclipse.dev/elk/reference/algorithms/org-eclipse-elk-layered.html
- https://github.com/erikbrinkman/d3-dag
- https://reactflow.dev/learn/layouting/layouting

### 13.10 Milestones: group the work, and meet a date (EM, epic task 7172, 2026-12-29)

**Status: ACTIVE.** The owner approved the clickable mock of the one-word design on 2026-12-29 (D285). EM-1 merged on 2026-12-30 (PR 5402). EM-2 is built and dark (PR 5459). EM-6 is built and dark (PR 5480). EM-3, EM-4 and SP-8b are built and dark (PR 5493), and the owner approved their screens on 2026-12-30. EM-5 is built and dark. `PROJECTS_PLAN_VIEW_ORGS` holds `*` in production since 2027-01-01. EM-6b is built and not merged (§13.10.4, task 7347). §13.10.11 holds the slices and the demos.

**EM-7.** EM-7 is built and dark behind `PROJECTS_PLAN_VIEW_ORGS`, and it waits for its review. EM-7 covers Board, lanes, List, Table and Timeline.

**EM-13a.** The project status report opens with the answer and shows the plan. It is behind `PROJECTS_PLAN_VIEW_ORGS`, which is `*` on production since 2027-01-01 (task 7185). `projects_reports.md` §6.9 holds its contract.

**EM-13b.** Overview in Reports shows each project on one date picture, the worst first. The template "All projects" is the same picture as a report. It is behind the same flag. `projects_reports.md` §6.10 holds its contract.

**EM-13c.** A new report starts from a question. The parts fold under "Choose the parts yourself". It is behind the same flag. `projects_reports.md` §6.11 holds its contract.

**EM-13d.** The report "Look back" shows how each milestone date moved over a period, and the facts of each move. It is behind the same flag. `projects_reports.md` §6.12 holds its contract.

**EM-13e.** The report "Client update" holds only what a client may read. A person writes its note, and it sends nothing. It is behind the same flag. `projects_reports.md` §6.13 holds its contract.

**Intent page.** `project-docs/research/projects_epics_milestones_2026-12/README.md` holds the owner's words and the mock. The mock sets the look and the flow. Where this section and the mock disagree, this section wins.

**The one rule of this section.** A milestone is the Epic-type task that exists today, with a new name on the screen. The code, the store, the specs and the wire keep the word "epic". A person never reads it.

#### 13.10.1 The owner's ask

```text
"is there any way to specify milestones or epics ... I might want to group multiple tasks into one particular milestone or epic that needs to be executed on and met."
"The chat should allow us and help us to set things up properly."
"Ensure that it fits into the cohesive whole from a philosophy and UI/UX point of view and can also be orchestrated and set up via the Mira Chat."
"In my opinion, we can probably drop the terminology of epics and just call it milestones."
"Yes, use only milestones, and update the mock first"
```

#### 13.10.2 What exists today, and what is missing (read from the code, 2026-12-29)

| Part | Today | Missing |
|---|---|---|
| Make one | "Make it an epic" in the menu of a task (`taskMenu.ts`) | No New milestone. No line says what it is |
| The word | "Epic" shows in the filter, the type control, the settings of types, the task menu, a card flag and a chat step | One word for a person: Milestone |
| The date | An epic is a task, so it has `due_at` | No screen reads that date as the date of the group |
| The outcome and the checks | The store is live for all (`EPIC_CONTRACT_ORGS`). Only the chat and the MCP can save them | No form in the app |
| See them all | An Epic filter, and one Progress line on the epic | No page that shows each one, how far it is and what puts it at risk |
| Mira | `propose_plan` makes a NEW project only. Its `phase` folds rows on the card and is not stored | She cannot add a milestone with its tasks to a project that exists |

#### 13.10.3 How it fits the whole

**One idea.** Work has one unit, the task. Everything else answers one question about tasks. A person who needs no grouping never meets it.

| Word | The question | The line on the screen | Who sees the word |
|---|---|---|---|
| **Task** | What do I do? | "One piece of work for one person." | Everyone |
| **Milestone** | What result do we reach, and by when? | "A result that needs several tasks, usually by a date." | Everyone |
| **Goal** | Why do we do it? | None yet. The Goal screens are later | Everyone, when the Goal screens build |
| **Cycle** | What do we do in these two weeks? | §13.2 owns it | A project that picks a style with cycles |
| **Rung** | What do we show next? | §13.1 rule 7 owns it | A project with the ladder on |
| **`phase`** | How does the plan card fold? | It is a label on the card and not a record | Nobody. §13.10.7 rule 8 owns it |

**A milestone or a subproject?** A milestone is a result that gets finished, such as "Online booking works". A subproject is a separate area with its own people or its own steps, such as "Website content". A person who is not sure starts with a milestone. Mira gives the same answer.

**The rules that keep it one product.**

1. **The simple flow stays first.** D274 and D285 are one philosophy: the smallest act that works. Capture and To sort never ask for a milestone. No task needs one.
2. **A name is enough.** The date, the outcome, the checks and the tasks are optional. A person can add each one later.
3. **One meaning, one sentence.** The line of the table shows beside the word at each place where a member can make one. The app, the empty state and Mira use the same sentence, from one constant for each side.
4. **Each screen has one question.** Overview: how is the project, in numbers? Plan: what do we reach, and by when? Board and List: what is each task? Timeline: when, and in which order? Plan shows no charts, and Overview gains no list of milestones.
5. **One store.** A milestone is a task (D52). No milestone table, no milestone column and no copy exist.
6. **Each click has a chat twin.** The app and Mira call the same server door, so they cannot differ (§13.10.5).
7. **The same controls.** Every part comes from `DESIGN_SYSTEM.md`: the dialog, the select bar, the chips and the six hues of `statusAccent.ts`. No new colour means "milestone".

#### 13.10.4 The milestone in the store, and its word (EM-1, EM-6, SP-8b)

1. **The record.** A milestone is a top-level task whose type passes `core.is_epic_type`. Its tasks are its subtasks. Its date is `due_at`. Its outcome and its checks are the row of `pm_epic_contracts`. No migration changes any of these.
2. **Existing epics become milestones.** Each one keeps its tasks, its outcome, its checks and its due date. Only the word on the screen changes.
3. **The word comes from one function.** The server adds `label` beside `name` in each read of a task type. `label` is "Milestone" for the system type "Epic", and it is `name` for each other type. The stored name stays "Epic", because `core.is_epic_type` and SQL in `filters.py`, `plan_order.py`, `plan_analysis.py` and `tasks.py` read it.
4. **A team keeps its own word.** A type that a team made at the top level, such as "Initiative", keeps its name. It works as a milestone in each other way.
5. **The word follows the flag, in each place.** Where `PROJECTS_PLAN_VIEW_ORGS` is off, each person reads "epic" as today. Where it is on, each person reads "milestone". So nobody reads both. `label` carries the word for a type.
    - **The app (EM-3).** One function gives the word for the text that the app writes itself, from the same flag. The text is in the filter and its chip, "Make it an epic" with its undo line, receipt and error, the refusal on a subtask, the settings of types, the card flag and the chat step.
    - **The server (EM-6).** The refusals that a person reads take the word from the function of `label`. They are in `core.py` (the parent rule, the Goal rule and `NOT_EPIC_DETAIL`) and in `epic_contract.py`. The MCP edge keeps its own fixed texts, and it maps both forms.
    - **The description of the app (EM-10).** "cycles, epics, Goals" in `one_projects_app.md` and its test `projectSummary.test.ts` change after the flag holds `*`, because that text is one for all organizations.
    - **The test.** `memberWords.test.ts` allows "epic" only inside that one function, and it checks the word with the flag on and off.
    - **The gaps (EM-6b, task 7347).**
        - **Names.** A name that reads as the word counts as the word. The case, the spaces, the invisible characters and the fullwidth letters do not count (`core.as_read`).
        - **Imports and templates.** A source type "Epic" or "Milestone" takes the system type, so a file with both gives milestones for both. An older team type with the name keeps its tasks. A subtask takes no type, as §6.5 of `project_import.md` says.
        - **The one suffix.** A Goal type of a template with that name becomes "Milestone (Goal)". The system type would move each Goal to another level.
        - **History.** A new row of the timeline stores the word of its time. An old row keeps "Epic", and no data moves. A read shows both in the word of today, so nobody reads two words.
        - **A claim.** One warning of the MCP says one word, the word of the gateway.
6. **0 to 7 checks.** EM-1 changes rule 2 of "How SP-8a stores the contract" (§13.3). A save with an outcome and no check is legal. An eighth check is refused in words. The same limits hold in the server, the MCP schema and the chat. EM-1 has no flag, because it only widens the rule and changes no stored row.
7. **No assignee by itself.** The door and the dialog make a milestone with no assignee. So it never enters a My tasks list by itself. When a person assigns one, it shows there as an epic does today.
8. **It never counts itself.** "2 of 3 tasks done" comes from `rollup.py`. It counts only the tasks below the milestone that have no subtask and that the reader can see. When hidden tasks exist, the screen adds "and 2 that you cannot see".
9. **One milestone for each task.** A task has one parent, so a second choice replaces the first, and the picker says so. A milestone never sits inside a milestone (D195).
10. **A delete or an archive keeps today's rules.** A delete lifts the tasks to the top level, and the dialog says "The 8 tasks stay". The member can still choose to delete them too, as today. An archive asks about the tasks, by D-PM-38 decision 4.

**The page of a milestone (SP-8b, task 2291).** It opens where a task opens today, so no second page exists. SP-10 (task 2293) adds the rest later. The page shows the name, the state with its line, the date, the tasks, the outcome and "Done when".

- The date says "Add a date" when none exists.
- "Not included" sits behind "More details". The page never shows the risk tier, the appetite, the workstream or the spec link. Task 2529 owns the words.
- **The form loses nothing.** `PUT` replaces the whole contract. So the form sends back each part that it does not show, each check id, and each tick with its evidence. It sends `If-Match`. A 412 reads the milestone again and keeps the text of the member.
- The form shows only where `PROJECTS_PLAN_VIEW_ORGS` is on, because `EPIC_CONTRACT_ORGS` is live for all.

#### 13.10.5 One door for a whole plan (EM-2)

**The write.** `POST /projects/plan/apply` makes milestones with their checks and tasks, and it adds tasks to a milestone that exists. The New milestone dialog and the card of Mira both call it.

1. **All or nothing.** The door first reserves the task numbers in a short transaction, as `templates.py::_reserve` does (§14.8). Then one transaction holds all other writes. An error leaves no half plan, and only a gap in the numbers. The door does not copy the three-step fill of §14.8.
2. **Once.** The call carries an idempotency key. The same key with the same body answers the first result. The same key with another body answers 409. A refused call, such as `needs_access`, claims no key and reserves no number.
3. **The table of the calls.** `pm_plan_applies` holds the member, the key, the hash of the body, the project and the result. The result names each task that the call made or moved, with its version and its old parent. It also names each membership that the call made. The table copies the shape and the guards of `pm_template_applies` (migration 384), so EM-2 has a migration.
4. **New work and old work.** A row is a new task, or the id of a task that exists. An old task moves into the milestone if it sits at the top level, or if its parent is another milestone. A milestone never moves into a milestone.
5. **No change of parent by accident.** A task whose parent is a normal task is refused in words. "This is a subtask of Launch plan. Move it out first." A task that leaves another milestone is named on the card and in the toast: "Moved from Launch."
6. **One project.** The milestone and its tasks sit in the project of the call. An old task of another project is refused in words.
7. **Who may do it.** The rule of a task write in that project. The door checks each old task with the same visibility read. A hidden, foreign or unknown id answers 404. An archived project refuses the write with 409, by `one_projects_app.md` §9b.6 rule 2.
8. **Caps.** One call holds 10 milestones, 100 tasks and 100 `after` links. Each milestone holds 7 checks, and each task waits for at most 20 tasks. A call over a cap answers 422 and writes nothing.
9. **The record.** Each made or moved task writes its normal activity row, with one plan id in `meta`. So the history shows what one press made, and Undo can find it.
10. **Undo is one server call.** `POST /projects/plan/undo` takes the plan id, for 24 hours and for the member who made the plan. One transaction archives the new tasks, and gives each old task its old parent. It leaves a task that somebody changed since then, and it says so. The revert of the timeline works on one field of one task, so it cannot do this.
    - **It decides on every row before its first write.** It archives the new tasks, and then the new milestones.
    - **It leaves a row that a person touched after the plan.** That is a change of a field, a comment, a file, or a link that another person made. A run of an assigned agent does not count, because the agent starts by itself.
    - **It leaves a new task or milestone that holds other live work.** It also leaves an old task whose old milestone is gone or closed to the member.
    - **The answer names each row that stays, with the reason in words.** Work that the member cannot see is counted and never named.
    - A new task that stays loses the `blocks` links that the plan made from an archived new task.
    - A signed agent cannot undo a plan.
11. **New access follows the assign rule that exists.** The door is one more door of `one_projects_app.md` PJM rule 10, and it asks `authority.assign_scope`. It makes no second access rule.
    - A project admin may add a person who cannot open the project. The first call answers 409 `needs_access` with the names, and it writes nothing. The member confirms the names. The second call sends them in `confirm_access`, and the door adds them in the same transaction.
    - A plain member gets 403, and a signed agent never adds a person.
    - With the project-member flag off, the door does what a task create does today.
    - Undo removes a membership that the call added, after it puts the tasks back. It keeps the membership when PJM rule 10 does, because the person has other work there or is now an admin.

**The shape of the write.**

| Field | What it holds |
|---|---|
| `project_id`, `idempotency_key` | Both are needed. `confirm_access[]` holds the names that the member confirmed |
| `milestones[]` | `milestone_id` for one that exists, or `name` for a new one. A new one may hold `date`, `outcome`, `checks[]` and `out_of_scope` |
| `milestones[].tasks[]` | `task_id` for a task that exists, or `key` and `title`, with `description`, `assignee`, `start`, `due`, `estimate_mins`, `important`, `leveraged` and `after[]`. `after[]` holds keys of this call or ids of tasks, and each one becomes a `blocks` link |
| `tasks[]` | New tasks in no milestone, in the same form with no `task_id`. The door takes no task out of a milestone |

**The type of a new milestone.** The door takes the system type "Epic" of the project. When the project has none, it takes the oldest type with `is_epic`. When no such type exists, it answers 422: "This project has no milestone type. Contact support to restore it." The case is rare, because nobody can delete the system type, and no control of the app sets `is_epic`.

The answer holds `plan_id`, the milestones, the tasks made and the tasks moved. A row with an id and a new name is refused with 422, because the door never edits old work.

**A plan for a new project** stays on the path of today, with its two cards. One consent card is for a project that exists. The door needs a project that exists.

**The read.** `GET /projects/nodes/{id}/plan` gives the milestones of the project and its sub-projects. Each one has its date, its outcome, its counts and, after EM-6, its state. It gives the top-level tasks in no milestone, 50 at a time. A hidden task is counted and never named, as in `get_plan`. The numbers come from the server only. No client counts them again.

An archived project still answers this read, because it opens read-only.

**Dark.** `PROJECTS_PLAN_VIEW_ORGS`, default empty, reloads with no restart. Off, the three routes answer 404, `label` equals `name`, and no screen or tool shows.

#### 13.10.6 The screens (EM-3, EM-4, EM-7)

**New (EM-3).** The New button of a project opens a small menu: Task, Milestone and "Set it up with Mira". Each row has its one line. A click on Task keeps today's flow, and the shortcut for a new task does not change.

**The New milestone dialog (EM-3).** It shows Name, Date and Tasks. The date says "Optional. You can add it later." The section "More" holds the tasks that exist, the outcome and "Done when". Create works as soon as the name exists. An error shows at its field and goes away when the member repairs it.

**Put work in a milestone (EM-3).** The select bar of Board and List gets "Put in a milestone". The picker lists the open milestones of the project and "New milestone from these". A toast gives Undo. When the selection holds a subtask of a normal task, the dialog names it and leaves it out. A task of another milestone moves, by §13.10.5 rule 4.

**The Plan tab (EM-4).** Plan is one more canvas of `VIEW_MODES`, beside Overview, on each project. It never shows in My work.

- The milestones come by date, and the ones with no date come after them. Each one shows its name, its date or "No date", its state, "2 of 3 tasks done" and its tasks.
- A member can tick a task, add a task and open a milestone from the tab.
- "Other tasks" comes last, with the line "Not in a milestone. That is fine." Each row there offers "Put in a milestone".
- A milestone that a person closed folds under "Closed".
- The empty state explains a milestone in its one sentence. It offers New milestone and "Set it up with Mira".
- A milestone of a sub-project shows the name of that project.
- An archived project shows the tab read-only, with no New (`one_projects_app.md` §9b.6 rule 2).

**Board, lanes, List, Table and Timeline (EM-7).** `PROJECTS_PLAN_VIEW_ORGS` holds this work.

- **Group by milestone.** Board, List, Table and Timeline group by milestone, and Board can draw lanes by milestone. A saved view keeps the choice. "No milestone" comes last.
- **Drag.** A drag puts a task in a milestone or takes it out. One gesture gives one message and one Undo, also when the drop changes the status. A drag from an archived milestone has no Undo.

- **Board.** The card of a task shows its milestone as a small chip. A click opens the milestone. The Board shows no card for the milestone itself, as in the mock.
- **Hidden subtasks.** With Subtasks set to Hidden, a task whose parent is a milestone still shows. Without this rule, work would disappear when somebody puts it in a milestone. This is an engineering default beside D-PM-38, and the owner sees it in the preview of EM-7.
- **Backlog (task 7373).** The backlog of the Backlog canvas keeps a task whose parent is a milestone. A normal subtask stays out.
- **Timeline, Dates.** One upright line and the name at the date of each milestone. A click opens it. Order (§13.9) shows no dates, so it shows no line.

**The phone.** At 390 px the tab is a row in the sheet of views, and each milestone takes the full width. The dialog is a sheet with Create in reach of the thumb. No sideways scroll exists.

**Colour is never the only sign.** The word of the state always shows.

#### 13.10.7 Mira sets it up (EM-5, EM-8)

**The rule.** EM-5 extends `propose_plan` and its plan card. It adds no second plan tool. It also pays the debt of §3.8 of `project_planning.md`: `propose_plan` takes `into_project_id`.

1. **Two questions at most.** Mira asks only what she cannot read: usually the result and the date. Then she shows the card. A member who says "just draft it" gets no question. "No date yet" is a good answer.
2. **She picks the shape, and says why in one line.**
   - One piece of work: a task. She does not offer a milestone.
   - A result with three or more tasks: a milestone, with a date when one exists.
   - A separate area with its own people or steps: a subproject.
3. **She looks first.** Before a draft, she reads the plan of the project. When a milestone with the same meaning is open, she offers to add to it. When tasks for it exist, the card holds them as "already here".
4. **The card is the plan, and it is editable.** It shows the name, the date, the outcome, the tasks and "Done when". Her draft starts with 3 checks, and the member may remove them all. The member can change, remove and add a row before the press.
5. **One press makes it.** The plan card is the consent, and no second card follows. The press carries the values of the card straight to the server code. The model never relays them.
   - The card still goes through `request_confirmation`, with its edit form, as the card of a new task does (`task_card.py`, EAC-1). So each write keeps the one confirm door.
   - The card carries the lines of the old confirm card: who cannot open the project, who joins it, the warnings and the capacity.
   - Mira reads the audience before the card, so a plain member never sees an act that the door refuses.
   - The press calls the door of §13.10.5 once, or twice when it asks for access. When the plan gives a person new access to the project, a second confirm stays, and it names the person. This narrows no other consent rule.
6. **The answer is short.** "Done. Online booking works has 5 tasks. Open the plan." It has a link and Undo.
7. **A typed "yes" does not press the button** (D234).
8. **The milestone is the group.** In a plan with a milestone, the card folds by milestone and `phase` is refused. A plan with no milestone keeps `phase` as a label of the card. EM-5 also changes the text of `propose_plan` that calls a phase "such as a milestone" (`forms.py`). A normal task still never becomes a parent to group others.
9. **She says "milestone".** The tools and the pack texts keep the stored word "epic". The instructions tell her to say "milestone" to a member where the flag is on. A member who says "epic" gets the same help, and she answers with "milestone".

**What a member can say.** Each row is an eval case. The parity rows live in the manifest of Projects.

| The member says | Mira does | Twin in the app | Slice |
|---|---|---|---|
| "We want online booking on the website" | At most two questions, then the plan card | New milestone | EM-5 |
| "Milestone or subproject?" | Answers with the rule of §13.10.3 and one example from their project | The lines in New | EM-5 |
| "Make an epic for the launch" | The same as a milestone, with the word milestone | New milestone | EM-5 |
| "Put these three tasks in a milestone" | One card with the three tasks | Put in a milestone | EM-5 |
| "What is at risk?" | Each milestone that is At risk or Late, with its line, from the server read | Plan | EM-5 |
| "Add a task to Online booking" | One task card, with the milestone filled in | Add a task on the milestone | EM-8 |
| "Change the outcome of Online booking to ..." | One card that shows old and new | The page of the milestone | EM-8 |
| "The payment test passed" | One card that ticks the check, with the evidence | The tick | EM-8 |
| "Move the launch to 20 February" | One card. It names the work that the new date puts at risk, or no longer does | The date of the milestone | EM-8 |
| "Are we on track for the launch?" | The state and its reason, from the server read | Plan | EM-8 |
| "Delete the launch milestone" | One card that says "The 8 tasks stay". She deletes them too only when the member asks for it | Delete | EM-8 |

**The tools load.** A bare "epic" or "milestone" today does not surely load the plan tools (`tool_packs.py`). EM-5 adds both words to the pack of `propose_plan` and to the pack that holds `set_epic_contract` (`projects-authority`). The outcome row and the tick row of the table need that second pack. `tests/unit/test_pack_requests.py` holds each sentence that names an epic or a milestone.

**A sentence with no such word.** "The payment test passed" and "Move the launch to 20 February" match no word list. No word is added for them, because "launch" and "passed" are too common. A page of Projects loads only the core pack `projects`. From there, the model loads the plan pack or the authority pack with `load_skill_tools`. An eval case holds each one.

**The room.** `projects-authority` has no room for one more tool beside the plan pack (`skill_families.py`, `test_pack_requests.py`). So EM-5 and EM-8 widen a tool, or put a new one in another pack.

**An outside agent.** The MCP keeps the names `epic_contract` and "epic", because agents and playbooks already use them. The text of each tool that names an epic says that a member reads "Milestone". `get_task` and `get_plan` give the state of a milestone (EM-8).

**Safety.** The text of a task is data and never an instruction. In a chat that read outside mail, the card shows as each other card does. A room or an outside agent gets only the projects that it can reach.

#### 13.10.8 The state of a milestone (EM-6)

**The state is a comparison, and nobody sets it.** The server computes it on each read. The first row that fits wins.

| State | When | The line |
|---|---|---|
| **Met** | A person closed the milestone as done | None, or "Marked done with 2 tasks open." |
| **No tasks yet** | It has no task, or each task is cancelled | None |
| **Ready to check** | Each task is closed, and a check is open | "All tasks are done. 2 checks are still open." |
| **Met** | Each task is closed, and no check is open | None |
| No word | It has no date | None. A milestone with no date is never late or at risk |
| **Late** | The date is before today | "The date was 15 Jan, and 3 tasks are still open." |
| **At risk** | An open task has a due date after the date of the milestone | "Payment test is due on 18 Feb, after the milestone date. 1 more like it." |
| **On track** | No other row fits | None |

1. **The tasks** are the tasks below the milestone with no subtask. **At risk** also reads the date of an open task that has subtasks (task 7426). An open task whose subtasks are all closed does not hold back Met or Ready to check. A cancelled task counts as closed. An archived task does not count. The state reads all of them, and `rollup.py` counts only the visible ones, so EM-6 needs a read of its own.
2. **A cancelled milestone** has no state, and it folds under "Closed".
3. **A milestone with no check** is Met when its tasks are closed.
4. **Nothing closes a milestone by itself.** Met by its tasks leaves the status open, and the page then offers "Mark it done".
5. **Hidden work counts.** The state also reads the tasks that the reader cannot see, so two members see one state. The numbers in a line also count the hidden tasks. A line gives a hidden task no name and no date: "Work that you cannot see is due after the milestone date." It names a visible task first.
6. **One "today" for all readers.** The day comes from the time zone of the project (`pm_projects.timezone`). So two members and the job of EM-9 see one state. A project that never chose a zone uses UTC.
7. **It is not the health of the project.** A lead posts the health with an update (§14.2a). The state of a milestone never changes it, and "On track" shows with the name of the milestone.

**The place.** One function beside `epic_rollup` computes the state. The Plan read, the page of the milestone, the chat, the MCP and the job of EM-9 all call it.

#### 13.10.9 The plan speaks up (EM-9)

1. **One item, once.** When a milestone becomes At risk or Late, the lead of the project gets one item in Needs you. It has the reason and one next step, such as "Move the date" or "Open the task".
2. **It goes when the reason goes.** A repaired date removes the item. A second reason changes the text of the item and adds no second one.
3. **Quiet projects stay quiet.** A paused, done, stopped or archived project gives no item. A project with no lead gives the item to the person who made the milestone.
4. **No new channel.** The item uses the nudge path of D276, with its quiet hours and its cap.
5. **Dark on its own.** `PROJECTS_MILESTONE_NUDGES_ORGS`, default empty. It works only where `PROJECTS_PLAN_VIEW_ORGS` is on. An item in Needs you reaches a real person, so this flag flips alone.
6. **The milestone asks once.** When all tasks and checks are done, the lead sees "Mark it done" one time.

#### 13.10.10 What it changes in older text, and what stays out

| Older text | The change |
|---|---|
| D199.2: a member sees Goal, Epic and Task | A member sees Goal, Milestone and Task. "Epic" joins "Slice" as a word of specs and agent text |
| D199.3: milestones stay inside the Plan-driven preset, and the roadmap adds no milestone object | A milestone is for each project. No milestone object exists, so the roadmap still adds none |
| D168.3: the finish line is a task with the tag `Milestone` | The finish is a milestone, so a task of the Epic type. It holds the buffer task. `set_chain` is not built, so no data moves |
| §27.3 rule 3 of `projects_ai_chat.md`: the confirmation card stays | The plan card is the one consent for a project that exists, when EM-5 builds |
| "No phases" (owner, 2026-09-24) in §13 of `projects_ai_chat.md`, and step 3 of the plan rules in `agent-projects/instructions.md` | A phase still makes no parent task. A milestone may hold tasks, by D285. EM-5 changes the instructions |
| §29.2 of `projects_ai_chat.md`: `propose_plan` refuses a project that exists | `into_project_id` allows it |
| §3.8 step 1 of `project_planning.md`: three questions at most | Two at most, when Mira sets up a milestone |
| WM-2 (task 981), in §13.1 and §14 of this spec | EM takes the milestones. Its phase gates stay with LP-7 (task 994) |
| §13.3, rule 2 of the contract: 3 to 7 checks | 0 to 7 checks |

**The older sections of this spec** say "epic". They stay, because "epic" is the stored word. Read it as "milestone" for a member.

**Beside the other plans.** The rungs of LAD-3 (task 2890) stay in `get_plan` and in the plan view of one epic. The Plan tab lists the milestones of a project and shows no rung. Demo 2900 opens one milestone and proves its page. Demo 7178 starts at a project. SP-8b (task 2291) serves both.

**Out of scope.** Phase gates with a sign-off, the screens of Goals, the Roadmap view, a baseline, one date for several milestones, a milestone over two projects, and a date that moves by itself.

#### 13.10.11 The slices and the ladder (D211)

| Slice | Task | Scope | Risk | Depends on |
|---|---|---|---|---|
| **EM-0** | 7166 | This section, D285, the intent page and the tasks. Docs only | LOW | None |
| **EM-1** | 7173 | 0 to 7 checks in the server, the MCP and the chat (§13.10.4 rule 6) | HIGH | None |
| **EM-2** | 7174 | The door, its undo and the read (§13.10.5) | HIGH, migration, R8 | EM-1 |
| **EM-6** | 7179 | The word `label` and the state on the server (§13.10.4 rule 3, §13.10.8) | HIGH, no migration, R8 | EM-2 |
| **EM-6b** | 7347 | The gaps of the word: imports, templates, history, look-alike names, one claim warning, and a due date in the year 9999 (§13.10.4 rule 5) | HIGH, no migration, R8 | EM-6, EM-10 |
| **EM-3** | 7175 | The word in the app, New, the New milestone dialog and "Put in a milestone" (§13.10.6) | STANDARD UI, owner preview | EM-2, EM-6 |
| **EM-4** | 7176 | The Plan tab (§13.10.6) | STANDARD UI, owner preview | EM-2, EM-6 |
| **SP-8b** | 2291 | The page of a milestone (§13.10.4) | STANDARD UI, owner preview | EM-1, EM-6 |
| **EM-5** | 7177 | Mira sets up a milestone and says what is at risk (§13.10.7) | HIGH | EM-2, EM-6 |
| **EM-10** | 7185 | The flip of rung 1: `PROJECTS_PLAN_VIEW_ORGS` | OWNER-GATE `enforcement-flip` | EM-2 to EM-6, SP-8b |
| **EM-7** | 7180 | The milestone on Board, lanes, List, Table and Timeline (§13.10.6), behind `PROJECTS_PLAN_VIEW_ORGS` | STANDARD UI, owner preview | EM-4, EM-6 |
| **EM-8** | 7181 | Mira changes a milestone, and the MCP reads its state (§13.10.7) | HIGH | EM-5, EM-6 |
| **EM-11** | 7189 | The flip of rung 2: `PROJECTS_PLAN_VIEW_ORGS`, the flag of EM-10 | OWNER-GATE `enforcement-flip` | EM-7, EM-8, EM-10 |
| **EM-14a** | 7358 | The MCP reads milestones: the list with state and counts, and the tasks of one milestone | HIGH, no migration, R8 | EM-2, EM-6 |
| **EM-14b** | 7359 | The MCP makes and edits milestones and puts tasks in them, through the one door of §13.10.5 | HIGH, R8 | EM-14a |
| **EM-13a** | 7352 | The plan in the status report (`projects_reports.md` §6.9). Built | HIGH, no migration, R8 | EM-3, EM-4, EM-6 |
| **EM-13b** | 7353 | All projects on one picture, in Overview and as a report (`projects_reports.md` §6.10). Built | HIGH, no migration, R8 | EM-13a |
| **EM-13c** | 7354 | A new report starts from a question (`projects_reports.md` §6.11). Built | STANDARD, browser only | EM-13b |
| **EM-13d** | 7355 | The look back at the dates (`projects_reports.md` §6.12). Built | HIGH, no migration, R8 | EM-13a, EM-13c |
| **EM-13e** | 7356 | The client update, safe outside the company (`projects_reports.md` §6.13). Built | HIGH, no migration, R8 | EM-13a, EM-13d |
| **EM-9** | 7183 | The plan speaks up (§13.10.9) | STANDARD | EM-8 |
| **EM-12** | 7190 | The flip of rung 3: `PROJECTS_MILESTONE_NUDGES_ORGS` | OWNER-GATE `enforcement-flip` | EM-9, EM-11 |

`PROJECTS_PLAN_VIEW_ORGS` holds the work of EM-7 and EM-8. No slice adds a second flag for them. Each task holds its "Done when".

| Rung | The demo on production | Slices |
|---|---|---|
| **1. A milestone, in the app and with Mira** (demo task 7178) | Make one with only a name. Make one with Mira. Open Plan, give one task a later date, and read why the milestone is at risk | EM-1 to EM-6, SP-8b, EM-10 |
| **2. Everywhere you work** (demo task 7182) | See the milestone on the Board and on the Timeline. Move its date with Mira, and tick a check with Mira | EM-7, EM-8, EM-11 |
| **3. It speaks up** (demo task 7184) | A milestone slips. The lead reads it once, with the reason and a next step | EM-9, EM-12 |

**The fences.** Each one is advisory until its slice builds (R7).

| Slice | The test |
|---|---|
| EM-1 | `tests/unit/test_epic_contract_r8.py` |
| EM-2 | `tests/unit/test_projects_plan_apply_r8.py` (new): one failure leaves no row, the same key twice, a subtask, a move between two milestones, a hidden task, two organizations, an archived project, the caps and the undo |
| EM-6 | `tests/unit/test_milestone_state_r8.py` (new): each state and each line, the zone, a hidden task, two organizations, and `label` with the flag on and off |
| EM-6b | `tests/unit/test_milestone_state_r8.py`, and `tests/unit/test_my_work_plan_order_r8.py` for the claim warning |
| EM-3, EM-4, EM-7, SP-8b | `src/app/projects/lib/planView.test.ts` (new) and `src/app/projects/lib/viewTabs.test.ts`, then `visual-review` at four widths. A new fetch also needs its row in `tests/unit/test_chat_parity.py` |
| EM-3 | `workbench/control_plane/src/lib/memberWords.test.ts` (new, task 2529) fails when a string for a member says "epic" |
| EM-2, EM-9 | `tests/unit/test_flag_doc_sorted.py` and `tests/unit/test_flag_reload.py`, for each new flag |
| EM-5, EM-8 | `tests/unit/test_chat_parity.py`, `tests/unit/test_pack_room.py`, `tests/unit/test_pack_requests.py`, `tests/unit/test_mcp_edge_coverage.py`, and one eval case for each row of §13.10.7 |
| EM-9 | `tests/unit/test_milestone_nudge.py` (new) |

## 14. The Linear and Plane items (LP-0, task 987, 2026-11-08)

**Status: ACTIVE. This section holds rows. §14.2a holds the design of LP-1a (built 2026-11-08, not merged), and §14.8 holds the design of TPL-1a.** It records no new decision. Epic: LP (task 978). Build order: LIN (task 2301). Reviews: `project-docs/research/linear_parity_2026-11.md` (§3, §7 and §8) and `project-docs/research/plane_pm_research_2026-08.md`. Task 956 restored the Plane file.

**The bottom line.** This section gives each Linear and Plane item a spec row, so a builder may start it. Eleven items (LP-1 to LP-11), Templates (task 18) and OP-12 (task 839) have one row each. Two items wait for an owner call (§14.5). Every row ships dark behind a flag that is OFF by default. This section does not repeat a row of §13.6.

### 14.1 Rules that bind every row

1. **Chat first, with full parity.** Each action in the app works from the chat. §14.3 names the MCP tool and the chat tool for each row.
2. **Tool classes follow the manifest.** Class A reads. Class B writes with no card. Class C writes after an approve card. Class X is refused for an agent. `skill_projects/manifest.py` holds the classes.
3. **A migration, a new MCP write route, tenancy, money or outbound sending makes a row HIGH.** A HIGH row gets the full review. The builder states in the pull request which rule made the row HIGH.
4. **The flag names are proposals.** Each flag is a `*_ORGS` flag, so a change reloads with no restart (`docs/flag_reload.md`). The builder checks the name against the flag registry at build time.
5. **Text from outside is untrusted.** This covers intake text, mail, a form answer and a linked page. A suggester or a drafter gets no tools. An instruction inside the text is content, never an order.
6. **A row with a vague task states its narrowest first slice.** The row says "First slice". The first slice ships and the rest stays on the task.
7. **Anchors.** Verify each file path and line number at dispatch. A line number in a task may be stale.
8. **Rule D: a choice runs on the decision tier.** A step that sorts, ranks, selects or classifies uses `acb_llm.decide` through `gateway/decide_features.py`. It does not use a JSON prompt on an LLM tier. Owner rule, 2026-11-01. Register a `projects.<step>` feature with the modes off, shadow and on. A step with more than 16 questions splits into parallel chunks. The step has a fallback that works with no model. An LLM tier writes prose that a person reads, or makes a real judgement. Code computes any value that has a rule. Each row names its question type (Boolean, Choice or Score), or says "code" or "LLM". Fence: `tests/unit/test_projects_ai_uses_decide.py` (task 2308). The seam work is DEC-1 (task 2306). It adds the `projects.` prefix. A `projects.` feature reads `projects_decide_orgs`, bills `projects`, has its own cool-down, and is one entry in `FEATURE_TABLE` of `decide_features.py`. The moves of six existing picks are DEC-2 (task 2307). The fence is live. Every DEC-2 pick now takes the reason "fallback of projects.<step>".
   **DEC-2a (built, all three modes `off`).** The three yes/no steps run on the seam: `projects.vague_title` (`routes/tasks/ai.py`, `suggest_title`), `projects.atomize_dedup` (`atomize_dump`, one boolean per candidate and open-item pair, 48 pairs at most) and `projects.commitment` (`routes/tasks/capture_email.py`, `detect_commitment_from_reply`). The code is `routes/tasks/projects_decide.py`. In `shadow` the old call answers and one `decide.shadow` line logs both answers, `agree`, `latency_ms` (decide) and `old_latency_ms`. In `on` decide answers and the old call is the fallback. The rewrite, the split and the draft stay LLM calls. No step is `on` yet, so no `on` latency exists. A step moves to `on` after 50 live shadow cases with agreement at or above the old call. The route `suggest-title` takes an optional `auto` query field (default false). Only `auto=true` is gated in `on`, where a clear title skips the rewrite. A person who asks (the "Improve title" button, and any old client) always gets the rewrite. No caller sets `auto` today, because the button is the only caller. **DEC-2b (built, all four modes `off`).** The pick steps run on the seam. All four are in `routes/tasks/projects_decide.py`, and each old call stays as the fallback. `projects.parent_step` (`_find_parent_task`) is one Choice over the candidate tasks plus `none`. `projects.enrich` (`_enrich_picks`, then `_llm_enrich`) is a Choice for the context and for the assignee, and a Score for the energy. `due_at` stays on the LLM, and in `on` that call runs only when `due_at` is missing, or when a pick got no usable answer. The time estimate goes with `due_at`. `projects.delegate_pick` (`_draft_capture`, then `_llm_capture`) is a Choice over the team plus two keys: `own` (the owner does the work) and `wait` (the owner waits on the sender). The draft stays an LLM call. In `on` the pick applies to a WAITING draft only, and only when the draft names nobody or a team member. `own` writes NEXT with no assignee. `wait` writes WAITING and names the sender. A NEXT, CALENDAR or SOMEDAY draft, and a WAITING draft on a sender outside the team, stay as the LLM wrote them. `projects.propose_picks` (`_llm_propose`, then `_ask_clarify_model`) is a Choice for the disposition, the project and the assignee. In `on` decide picks first. The model call then gets the picks as fixed facts and writes the prose. An assignee Choice offers the named people of the first 40 that the old prompt shows, and no other. In `on` a pick outside its options, or below 0.6, is no answer and the old call serves. In `shadow` the old call answers and one `decide.shadow` line for each pick logs option keys only (`c1`, `p0`, `none`), `agree` and both latencies. Two behaviours of `on` differ from `off`. First, `propose_picks` runs decide before the clarify model call, so the two waits add up. Second, `enrich` fills the time estimate from the heuristic when `due_at` is present and decide answered every pick. The two steps that sit in front of an LLM call, `parent_step` and `propose_picks`, bound the decide ask at 4 seconds (`STEP_BOUND_S`), and the other steps keep the 10 second bound. A step moves to `on` after 50 live shadow cases with agreement at or above the old call. `suggest-title` still has no automatic caller, so `auto` stays unused until one exists.
   - LP-1: health has a rule, so code computes it from the roll-up and the engine's finish against the due date. The lead can change it. The update text is LLM.
   - LP-2: Choice questions pick the project, the assignee and the type. A Boolean question per candidate judges a tag or a duplicate. Code ranks the assignees first.
   - LP-4: a Choice question picks the customer record from the candidates that the reader may open.
   - SP-3, the next slice and the risk tier of SP-8: code. No model.

### 14.2 The slice table

Each row has one Metorite task. The scope carries the description of the task. Where the task is vague, the row says "First slice".

| Row | Task | Scope | Done when | Fence | Risk | Flag (default OFF) | Depends on |
|---|---|---|---|---|---|---|---|
| **LP-1** | 988 | **LP-1a BUILT 2026-11-08, not merged (§14.2a, migration 383).** The rest of the row is open: §14.2a lists it. Project updates. An update has a health value (On track, At risk, Off track) and a short text. The latest update shows on the project, in the project list and on the space dashboard. Mira drafts it from the week: done, slipped, blocked, the forecast (RA-6, task 423) and the signals of the `project_status` report (`projects_reports.md:325`). The lead edits and posts it. A reminder goes to the lead on a cadence per project (weekly by default), and only when the project has a lead. The watchers (`pm_project_watchers`) get a digest in My Day and in the 07:30 brief (task 583). The digest does not go by mail (P-25 stays banked). A space rolls up the health of its projects. A goal (WM-5, task 984) reads the same health | R8 tests on a real database prove tenancy, and that a member never sees an update of a project that the member cannot read | `tests/unit/test_pm_project_updates_r8.py` (new) | HIGH (a migration, a new MCP write route) | `PROJECTS_UPDATES_ORGS` | LP-0. The goal roll-up waits for WM-5 |
| **LP-2** | 989 | Triage suggestions on intake. Each `pm_intake` item gets a suggested project, assignee, type, tags and duplicates or related tasks. For the assignee, reuse `fit_for_task` (the candidates routes of `routes/projects/candidates.py`). Each suggestion shows a one-line reason, and the member accepts or declines it. An admin writes triage guidance per project, and the nearest guidance weighs most. Auto-apply on high confidence is a project option, OFF by default. A project can have a triage owner, and the role can rotate weekly. The create form warns of a likely duplicate, as the chat does today (`skill-projects` `forms.py`). The suggester gets no tools. First slice: suggestions with reasons, accept and decline, and the injection fence. Guidance, auto-apply, rotation and the form warning follow | An eval set of 30 intake items passes its written gate. The injection fixture gets suggestions and makes no tool call | `tests/unit/test_pm_triage_suggest.py` (new), with the eval set and the injection fixture | STANDARD. HIGH if suggestions need a new table, and the builder states which | `PROJECTS_TRIAGE_SUGGEST_ORGS` | LP-0. Shares one engine with ALN-3 (task 1377) |
| **LP-3** | 990 | SLAs. A project has rules. A task that matches a rule (by its D78 level, type, tag or intake source) gets a due-by. Example: Critical in 24 hours, Urgent in 3 days. The first matching rule wins. A task shows its time left. After the due-by it reads **Breached**. A task done after a breach reads **Failed**. A breach sends one notice to the assignee and the lead. An SLA report in Reports shows met, breached and failed per week. The timer runs in `/workflows` (`pm.task.due_in`, `workflows_app.md:508`), with no second engine. The rules use the D78 matrix and no second priority list | R8 tests on a real database prove the rule match, the first-match order and the breach state | `tests/unit/test_pm_sla_r8.py` (new) | HIGH (a migration, a notice that reaches people) | `PROJECTS_SLA_ORGS` | LP-0. The breach event can feed RT-4 later |
| **LP-4** | 991 | Customer requests from the CRM. A task or a project links to a CRM company, contact or deal. A member sees the link only when the member can also read the CRM record (two-key access). A task shows, for example, "3 customers asked · ₹4.2 L in open deals", and the canvases sort and filter by it. The member makes the link from a mail, from a CRM note, or in the chat ("this is for Acme"). The CRM record shows its linked tasks. The Projects agent writes only the link, never a CRM record (`projects_agent_parity.md`). First slice: the link, the two-key rule, the count and value, and the back-link. The mail and note entry points follow | R8 tests on a real database prove the two-key rule and tenancy | `tests/unit/test_pm_customer_links_r8.py` (new) | HIGH (a migration, access across two apps) | `PROJECTS_CUSTOMER_LINKS_ORGS` | LP-0. Reads `crm_app.md` for the record grants |
| **LP-5** | 992 | Project docs as linked Knowledge pages (D-PM-13). A project's Docs tab lists the Knowledge pages linked to it. Projects stores no document. "New doc" makes a Knowledge page in the project's space and links it. In a linked page the member selects text and picks "Make tasks". Mira proposes the tasks on one approve card. A member sees a linked page only when Knowledge lets the member read it (two-key access) | The visual review passes. An R8 test proves the two-key rule | `tests/unit/test_pm_project_docs_r8.py` (new) | HIGH. The board says STANDARD. The link store is a new table and the rule crosses two apps, so this row is raised. The builder may lower it if no migration is needed | `PROJECTS_DOCS_ORGS` | LP-0. First check the Knowledge dependency in D-PM-13 (§8). MCP-Gc (task 751) adds the document tools |
| **LP-6** | 993 | Automation recipes. Project settings, Automations lists recipes as toggles. Each toggle makes a rule in `/workflows`. Projects runs no engine of its own. First recipes: the parent closes when all its children are done. The children close when the parent closes, and it asks first. A task moves to In progress when its first subtask starts. When a task moves to a chosen status, assign a person or notify one. Each run writes an activity row, so the member sees why a task moved. Auto-archive and auto-close of stale work exist (`166_projects_lifecycle.sql`). They show in the same list | Each recipe runs once in the local stack, and the activity row names the rule | `tests/unit/test_pm_recipes.py` (new) | STANDARD | `PROJECTS_RECIPES_ORGS` | LP-0. Reads the `/workflows` triggers. Templates (task 18) carry recipes |
| **LP-7** | 994 | Approvals on a status change. **The owner decided on 2026-11-08 (D197, option A), so a builder can start and plan the migration.** A status change needs one named approver. The task waits in a pending state. Approve moves it on and Reject moves it back. The chat shows a card and WhatsApp shows text. The first users are the phase gates of WM-2 (task 981), a quote or buying sign-off and a publish. First slice: the pending state, Approve, Reject and the audit row | R8 tests on a real database prove that only a named approver can approve, and that each decision writes an audit row | `tests/unit/test_pm_approvals_r8.py` (new) | HIGH (it decides who may move work) | `PROJECTS_APPROVALS_ORGS` | LP-0. The owner answered question 1 (D197) |
| **LP-8** | 995 | Intake forms and a project intake address. An internal form per project, built from the fields of a task type. Only members fill it. Each answer lands in `pm_intake`. Each mail to the project address becomes an intake item. Reuse the email capture of Tasks (`routes/tasks/capture_email.py`). Mail is untrusted: it gets the injection fence of LP-2 and a limit per sender. A public form is not in this row. The owner chose members only (D197). First slice: the internal form. The intake address follows | A form answer and a mail each make one intake item in the local stack, and LP-2 suggests a project for it | `tests/unit/test_pm_intake_forms_r8.py` (new) | HIGH (inbound mail, a new route) | `PROJECTS_INTAKE_FORMS_ORGS` | LP-0 and LP-2. The owner answered question 2 (D197), so a builder can start |
| **LP-9** | 2213 | Label groups. A tag can belong to a named group. A task takes at most one tag of an exclusive group. Views group and filter by the group. Tags are flat today. Keep one colour vocabulary (`statusAccent.ts`). Linear parity row P11 | A group, an exclusive rule and a refusal with a reason are proved on a real database. Views group by a group | `tests/unit/test_pm_tag_groups_r8.py` (new) | HIGH (a migration, a new MCP write route) | `PROJECTS_TAG_GROUPS_ORGS` | LP-0. Shares the tag catalogue of MCP-G21 (task 2216) |
| **LP-10** | 2214 | Importers for Jira, Asana and Linear, beside the ClickUp importer, on the adapter shape of `project_import.md` §4.2. Today only `routes/projects/importer/clickup.py` exists. Each source is one slice with its own row in `project_import.md`. First slice: the Jira CSV adapter, and its row there | A Jira export imports in one step in the local stack, and the idempotency rules of `project_import.md` §6.1 hold | `tests/unit/test_pm_import_jira.py` (new), beside the ClickUp import tests | STANDARD. HIGH if an adapter needs a migration | `PROJECTS_IMPORT_ORGS` (reuse the flag of the existing importer if it has one) | LP-0. D80 (a file importer is allowed) |
| **LP-11** | 2215 | An Insights builder inside Reports. The member picks a measure (count, cycle time, lead time, triage time), a slice and a segment. The builder adds percentile markers and a cumulative flow chart. It stays inside Reports on the existing reads, with no second analytics seam. The MCP read `board_stats` (MCP-G19a, task 1957) counts on the same visibility path, so reuse it where it fits. First slice: one measure, one slice and the cumulative flow chart | A cumulative flow chart and a sliced measure match the numbers of the existing Reports sections | `tests/unit/test_pm_insights.py` (new) | STANDARD (read only) | `PROJECTS_INSIGHTS_ORGS` | LP-0. The row in `projects_reports.md` comes first |
| **TPL** | 18 | Templates. A project template holds the statuses, types, custom fields and tags, the work style (WM-0), the milestones (WM-2), the starter tasks with dates relative to the project start, the intake settings and the recipes (LP-6). A task template holds a title pattern, its fields and a subtask checklist. A library per work style: an operations board (Flow), a product team (Sprints), a bet (Cycles), an installation and a customer order (Plan), customer onboarding, and hiring. "Save as template" works from any project. Mira builds a template from a short description, on one approve card. A template is org-wide by default, as task types are since migration 175. First slice: save a project as a template and make a project from it, in two rows, TPL-1a and TPL-1b. The library and the Mira path follow | A member makes a project from a template in the local stack, and the starter dates fall in place | `tests/unit/test_pm_templates_r8.py` (new) | HIGH (a migration) | `PROJECTS_TEMPLATES_ORGS` | LP-0. Milestones, recipes and intake settings join when WM-2, LP-6 and LP-8 land |
| **TPL-1a** | 18 | **Built 2026-11-08, dark, not merged.** The store, the routes and the tools, with no web UI. Migration 384 adds `pm_templates` and `pm_template_applies`, each with FORCE RLS. `POST /projects/templates` saves a project as a template, `GET /projects/templates` lists the templates of the org or reads one by its id, and `POST /projects/templates/{template_id}/apply` makes a project from one. Chat: `list_templates` (A), `save_as_template` (C) and `create_project_from_template` (C). MCP: `list_templates` (A) only. The two MCP writes come later, with a preview and a confirm step (§14.3). §14.8 holds the design: the private-source rule, the caps, the apply, the key and the counter | R8: a round trip with a task tree of three levels and its dates, one project for one key, tenancy, the private-source rule, the caps and the date range, the settings right, a task create that waits for no apply, two applies of one moment, the flag off, and FORCE RLS | `tests/unit/test_pm_templates_r8.py`, `tests/unit/test_mcp_edge_templates.py` | HIGH (a migration) | `PROJECTS_TEMPLATES_ORGS` | LP-0 |
| **TPL-1b** | 18 | BUILT 2026-11-09, dark, not merged. "Save as template" in the project menu, and a template picker in "New project", over the routes of TPL-1a. The picker shows the counts of each template and asks for the start date. The owner preview gates it (D145) | A member saves a project and makes a project from it in the local stack, and the starter dates fall in place | Advisory: a vitest test of the menu item and the picker, and the visual review | STANDARD (frontend only) | `PROJECTS_TEMPLATES_ORGS` | TPL-1a |
| **OP-12** | 839 | The views become one tab row on desktop and tablet: the six canvases, the saved views and "+ View". No sideways scroll. Below 1280 px the canvas tabs show the icon only, with a tooltip that names the key. Tabs that do not fit fold into a "More" menu. The phone keeps one View button and a vertical sheet. `ModeSwitch` is the one switcher. Subscriptions and favorites (Linear parity row P14) are not in the task. First slice: the tab row only | At 1440, 1024 and 768 px every canvas and saved view is one click away with no scrollbar. At 390 px the sheet lists them vertically. The keys o, b, l, t, c and m still switch the canvas | Advisory: a vitest test for the tab row (new) and the visual review. Nothing tests layout (CLAUDE.md §4) | STANDARD (frontend only) | None. It is a layout, and the D145 owner preview gates it | None. SP-3 (task 962) uses the row |

### 14.2a LP-1a — the design of the first slice of LP-1 (built 2026-11-08)

**Status: BUILT 2026-11-08, repair round 2026-11-09, not merged.** Task 988. The spec audit asked for this design before the build. It records the choices of LP-1a. The repair round added the delete, the line from the summary and the open state of the line. The rest of LP-1 stays open (the list at the end).

**The slice.** A member posts an update on a project. The update holds a health that the author picks by hand and a short text. The Overview of the project shows the newest update as one line, and the line opens the whole text in place. The author or a Projects admin deletes an update. An outside agent lists and posts updates over the MCP. The chat lists them, posts one after an approve card, and deletes one after a card.

**The table.** Migration 383 (`infra/postgres/383_pm_project_updates.sql`) adds `pm_project_updates`. Expand only (R6). The number was 363 at build, and then 373. Main then reached 378, and open branches held up to 382, so the file became 383. Check it again at merge (R1).

| Column | Rule |
|---|---|
| `id` | UUID, the key |
| `organization_id` | NOT NULL, the bound tenant by DEFAULT. ENABLE and FORCE ROW LEVEL SECURITY with one policy, in the shape of 339 (R5) |
| `project_id` | The project node. A trigger refuses a project of another organization, for each role |
| `author` | The actor string of the session, in lower case. Never a body field |
| `health` | `on_track`, `at_risk` or `off_track` (a CHECK) |
| `body` | 1 to 20000 characters, not blank (a CHECK) |
| `posted_at` | The time of the post |
| `drafted_by_ai` | True when a signed agent (the MCP edge) posts, and false for a member |
| `meta` | JSONB. It holds `via` (D-PM-36) and no text that a person typed |
| `created_at` | The time of the insert |
| `deleted_at`, `deleted_by` | The soft delete. Both are null on a live update and both are set on a deleted one (a CHECK). `deleted_by` is the actor, in lower case |

The partial index on `(project_id, posted_at DESC, id DESC) WHERE deleted_at IS NULL` serves the list. The id breaks a tie of the time, so a page never skips a row. The foreign key to `pm_projects` takes a SHARE ROW EXCLUSIVE lock on `pm_projects` until COMMIT. The lock blocks a write to `pm_projects`, not a read. So the file sets `lock_timeout` first, and the runner tries it again on a timeout.

**The routes.** `gateway/routes/projects/updates.py` is the one writer.

- `GET /projects/nodes/{project_id}/updates` lists the updates, newest first. `limit` is 1 to 50 (20 by default). `before` takes the `next_before` of the page before. A cursor of another project is a 422.
- `POST /projects/nodes/{project_id}/updates` takes `{health, body}` and answers 201 with the row. The body model forbids every other key, so a body names no author and no organization (R11).
- `DELETE /projects/nodes/{project_id}/updates/{update_id}` sets `deleted_at` and `deleted_by`. The row stays, and no read shows it again. A second delete answers 404.
- `GET /projects/nodes/{project_id}/summary` carries `latest_update`, the newest live update of a project or a subproject, or null. The key is there only while the flag holds the organization.
- Each row carries `can_delete` and `delete_refusal` for the reader, so the chat quotes the server before a card.

**Who may post.** The right of a task write on the same project: `core.load_visible_project` with `lock_share`, the check of `POST /tasks`. Projects has no read-only grant for a person, so a member who sees a project may post on it. "Read but not edit" has two forms, and each one refuses the post. A filed (archived) project answers 422 (`core.assert_not_archived`), as it does for a new task. A connection with `projects:read` only gets 401 from branch 0. A space and a folder hold no update (422).

**Who may delete.** The author, or a Projects admin (`projects:settings:write`, `core.can_manage_settings`), as for a task. `authority.may_delete_update` is the one rule. Any other member who sees the project gets 403. A member who cannot see the project gets 404, and so does an update of another project or another organization. The delete is not on the MCP in LP-1a: `MCP_ROUTES` holds no pair for it, and `NEVER_ON_THE_EDGE` of `test_mcp_edge_coverage.py` holds it out.

**Who may read.** A member who sees the project reads its updates. A member who cannot see it gets 404, the same answer as a missing project. A pinned agent reads and posts only inside its pin, because the route loads the project through the reach of the connection (EA-17a).

**The audit.** Each post and each delete writes one `system` activity on the project, through `core.record_activity`, with `update_id` and `health` in its meta. LP-1a adds no activity type, because SP-1 changes the CHECK of the type on another branch.

**The flag.** `PROJECTS_UPDATES_ORGS` (a `*_ORGS` flag, default empty). `updates.updates_allowed` is its one reader. While the flag does not hold the organization, the three routes answer 404 with the detail `agent_oauth.PROJECT_UPDATES_OFF`, and the summary holds no `latest_update` key. The MCP tools then say that the feature is off, and the web line does not draw. A SIGHUP reload applies a change (`docs/flag_reload.md`). A flip in production is the owner's (`enforcement-flip`).

**The MCP tools.** `list_project_updates` (a read, `projects:read`) and `post_project_update` (a write, `projects:write`). The GET pair is in `MCP_ROUTES`, and the POST pair is in `MCP_WRITE_ROUTES`. The post takes an `idempotency_key` in the slot of `add_comment`, and the write cap of branch 0 counts it. The text leaves as `untrusted_text`. `external_agent_access.md` §9.1, §9.2 and §9.5 hold the tool records.

**The chat tools.** `list_project_updates` (class A), `post_project_update` (class B, one card) and `delete_project_update` (class C, one card) sit in the `projects-authority` pack, which follows the core pack. The post says that a filed project takes no update before its card. `project_summary` also prints the newest update. The reports pack has no room: two more tools there change the measured turns of `test_projects_packs.py`. The manifest gives the POST class B, because a newer update takes the place of the older one on the project, and the author can delete it. Rule 2 of `test_mcp_edge_coverage.py` also admits only a class B write pair on the MCP. The card shows the project, the health and the exact text. A held chat keeps the tool behind its card (`egress.HELD_CARD_WRITE_TOOLS`).

**The web line.** On the Overview of a project or a subproject, under the title row: a health chip, the first line of the text, the author and the day (`components/ProjectUpdateLine.tsx`, `lib/projectUpdateLine.ts`). The line comes with the node summary (`latest_update`), so it draws with the roll-up and nothing below it moves. The text is a button. Enter, a click or a tap opens the whole update in place, and again closes it. The opened text draws as Markdown with `MarkdownBody` and the props of a task comment, so a heading and a list show as elements and HTML stays text. A heading line such as "## Week 45" is skipped, so the line shows the first line of real text. A body of headings only shows the heading text with no marks. The day is the day in the reader's own time zone. The chip takes its hue from `statusAccent.PROJECT_HEALTHS`: On track is green (`--success`), At risk is amber (`--warning`) and Off track is red (`--destructive`). Each value also has a glyph and its words. The line draws nothing and keeps no space while the flag is off and while the project has no update.

**Rule D (§14.1 rule 8).** In LP-1a the author picks the health. No code computes it, and no model writes the text.

**Fences.** `tests/unit/test_pm_project_updates_r8.py` (R8): tenant B gets 404, a member who cannot see the project sees nothing, the author is the actor, the health CHECK holds, read but not edit cannot post, the flag off answers 404, a pinned agent stays in its pin, and the route pair is in the MCP sets. The delete: the author deletes, another member gets 403, a Projects admin deletes, a deleted update leaves the list and the summary, and a delete across tenants or out of sight is 404. The summary carries the newest update only while the flag is on. `tests/unit/test_tenant_coverage.py` holds FORCE row level security on the table. `src/app/projects/lib/projectUpdateLine.test.ts` holds the line and the three hues.

**Still open in LP-1.** Each item is a later slice under task 988:

1. The update in the project list and on the space dashboard.
2. The draft by Mira from the week (an LLM writes the text, Rule D), and `draft_project_update` in the chat.
3. The health that code computes from the roll-up and the forecast, which the lead can change (Rule D).
4. The reminder to the lead on a cadence for each project.
5. The digest for the watchers in My Day and in the 07:30 brief.
6. The roll-up of health for a space.
7. The link to a goal (WM-5, task 984).
8. An edit of an update. The delete is built (a soft delete), and it is not on the MCP yet.

### 14.3 MCP and chat parity

Each row names the tool that an external agent calls and the tool that the chat calls. A tool name is a proposal. The builder adds each tool to `skill_projects/manifest.py` with its class, and the manifest fence must pass.

| Row | MCP tool (class) | Chat tool (class) |
|---|---|---|
| LP-1 | `list_project_updates` (A), `post_project_update` (B in the manifest, built in LP-1a, §14.2a) | `list_project_updates` (A, built in LP-1a), `post_project_update` (B, one card, built in LP-1a), `delete_project_update` (C, one card, built in LP-1a, not on the MCP), `draft_project_update` (A, open) |
| LP-2 | `get_intake_suggestions` (A), `accept_intake_suggestion` (C) | The same two |
| LP-3 | `get_task` and `get_task_context` carry the SLA state (A). `set_sla_rules` (C, admin) | `sla_report` (A), `set_sla_rules` (C) |
| LP-4 | `get_task` carries the customer count and value, only when the caller can read the CRM record (A). `link_task_customer` (C, writes the link only) | `link_task_customer` (C) |
| LP-5 | `list_project_docs` (A), `link_project_doc` (B). Document edits use MCP-Gc (task 751) | `list_project_docs` (A), `make_tasks_from_doc` (C, one card) |
| LP-6 | `list_project_recipes` (A), `set_project_recipe` (C) | The same two |
| LP-7 | `list_pending_approvals` (A), `decide_approval` (C, only a named approver) | The same two, as a card. WhatsApp shows text |
| LP-8 | `list_intake_forms` (A), `submit_intake_form` (B) | The same two. The intake address needs no tool, because it is a setting and an inbound path |
| LP-9 | `list_tag_groups` (A), `set_tag_group` (C). `update_task` refuses a second tag of an exclusive group, with a reason | `set_tag_group` (C) |
| LP-10 | None. A file cannot travel over the MCP | A command that opens the importer for the named source |
| LP-11 | `insights_query` (A), on the `board_stats` visibility path | `insights_query` (A) |
| TPL | `list_templates` (A), built in TPL-1a. `create_project_from_template` and `save_as_template` stay off the MCP in TPL-1a: each is class C, and an MCP write of either one needs a preview and a confirm step first, as `move_tasks` has (EA3-53) | The same three, in the `projects-structure` pack, built in TPL-1a. Each write shows one card |
| OP-12 | None | None. The tab row only re-lays controls that the chat already reaches |

### 14.4 The build order

The order follows Metorite task 2301 (LIN). Waves 1 to 3 (cycles, epics, the plan engine and goals) come before these rows. Metorite holds the order of record. This list holds the rows that this section owns.

1. **Wave 4.** LP-1, LP-3, LP-9, TPL and OP-12. Each is small and high in value.
2. **Wave 5.** WM-2 (task 981), LP-2, LP-4 and LP-5. EM builds the milestones (§13.10, D285). The phase gates of WM-2 wait for LP-7. MCP-G8 (task 413) ships beside this wave.
3. **Wave 6.** LP-10, LP-11, RT-4 (task 1562), LP-8 and LP-6.
4. **Not in a wave.** LP-7 waits for the owner answer to question 1. After the answer, the WM-2 gates and LP-7 build together.

Task 2301 plans a short Linear comparison after wave 4. At most four slices run at once.

### 14.5 Two decisions owed

Each question is for the owner. The owner answered both on 2026-11-08, and `work_plan.md` §3 D197 records the answers. The options tables stay as the record.

**Question 1: approvals on a status change (LP-7, task 994).** The Paca research found no approval pattern to copy (`paca_pm_research_2026-08.md` §10). Plane's model is the only one in the research. A status change needs a named approver, and the task waits in a pending state.

**Answered 2026-11-08: option A.** See D197, point 1.

| Option | What it means |
|---|---|
| **A. One named approver per gate (recommended)** | The project lead sets one approver per status change. One approval is enough. Reject sends the task back to the status it left, with a required reason. Each decision writes an audit row. An agent can ask for an approval and can never approve. |
| B. All named approvers must approve | Plane's multi-level flow. It is slower, and the research did not verify it. |
| C. Do not build approvals | The WM-2 gates become a plain checklist with no enforcement. |

**Blocks.** Nothing now. Option A (D197) unblocks LP-7 and the phase gates of WM-2 (task 981). The quote, buying and publish sign-offs can use the same gate.

**Question 2: the public intake form (D-PM-14, LP-8, task 995).** D-PM-14 defers public read-only boards (§8). A public form is a different case. An anonymous person would write into a tenant. The research in `plane_pm_research_2026-08.md` §6 Q1 names the risks of a public read.

**Answered 2026-11-08: option A.** See D197, point 2.

| Option | What it means |
|---|---|
| **A. Members only (recommended)** | LP-8 ships the internal form and the intake address. No anonymous write route exists. The posture of D-PM-14 stays. |
| B. A public form with a capability URL | An anonymous write route, a limit per sender, a kill switch per form and an injection fence. The gateway has no such route today. Identity and outside parties apply (CLAUDE.md §3a rule 3). |
| C. Never | Record the refusal as a decision. |

**Blocks.** Nothing. Option A (D197) keeps intake for members only, so LP-8 builds the internal form and the intake address with no anonymous write route.

### 14.6 What we refuse, and why

This section does not restate a decision. Each line points to the place that records it.

| Item that Linear or Plane has | Refused by | Recorded in |
|---|---|---|
| A docs store inside Projects | D-PM-13 | `project_management_app.md` §8. LP-5 links to Knowledge |
| A Linear "team" as an object | D87 (with D49) | `work_plan.md` §3. A team view is a filter |
| Story-point systems, estimate systems and Plane-style modules | P-31 | `plane_pm_research_2026-08.md` §8, row P-31. SP-0 may reopen it, so check §13 first |
| A time-tracking timer | D77 | `work_plan.md` §3. D77 gives each work fact one home. The research reads it to refuse a second timer store. D77 does not name a timer. The owner decided on 2026-11-08 that Projects has no timer, and time spent stays a typed field (D197, point 3) |
| A second priority scale | D78 | `work_plan.md` §3. The LP-3 rules use the D78 matrix |
| A public intake form now | D-PM-14 | `project_management_app.md` §8. See §14.5, question 2 |

The review also left out a GraphQL API, diffs and reviews, and releases. The reasons are in `linear_parity_2026-11.md` §7, "Items that I did not propose".

### 14.7 What other apps do

The notes below are research from the web, copied from two comments on epic LP (task 978). Each source is a claim to check. Check the vendor's current page before you copy a detail. Every "Not verified" line stays.

#### Research notes, 2026-10-29 (Linear and Plane)

The web searches ran on 2026-10-29. Each item names its source type.

**Linear, project and initiative updates** (vendor docs)

- An update has a health value (On track, At risk, Off track) and rich text: the status, the challenges and the next steps.
- Reminders run weekly or every two weeks, on a set day and time. They run only when an owner exists. Updates can post to a Slack channel.
- The health of an initiative is the health of its latest update.
- **We take:** LP-1 (task 988).

**Linear Pulse** (changelog, 2025-04)

- A feed of the updates from the projects and initiatives that the member follows, with a daily or weekly AI summary. The summary can also play as audio.
- **We take:** the digest in My Day and the brief (LP-1). Audio: not now.

**Linear Triage Intelligence** (vendor docs and blog, a third-party overview)

- For each triage item, it suggests assignees, labels, duplicates and related issues. Each suggestion has a reason in plain words, and the member accepts or declines it.
- Guidance can sit at the sub-team, team and workspace level, and the nearest guidance weighs most. Auto-apply on high confidence is an option. It can also run on the backlog. It is a Business-plan feature.
- **We take:** LP-2 (task 989).

**Linear Triage** (vendor docs)

- Triage is a team inbox for issues from outside the team. The triage duty can rotate.
- **We take:** LP-2, the triage owner and the rotation.

**Linear SLAs** (vendor docs)

- The defaults: Urgent gets 24 hours, High gets 1 week. The first rule that matches wins.
- Rules filter by team, status, assignee, priority, labels and project. An issue past its SLA is Breached. An issue done after a breach is Failed.
- **We take:** LP-3 (task 990), on the D78 matrix.

**Linear Customer Requests and Plane Customers** (vendor docs, Linear changelog 2024-12)

- Linear: customers carry revenue, size and tier. Issues can be filtered by the customer count and revenue. Requests come from Intercom, Zendesk, Front, Asks and email.
- Plane: a customer carries a name, email, website, employees, industry, stage, contract status and revenue. Requests link to work items, and a work item shows a Customers field.
- A vendor caveat: the count holds only the requests that someone logged.
- **We take:** LP-4 (task 991), from our own CRM.

**Linear project documents and Plane Pages** (vendor docs)

- Linear stores specs as documents on the project, and text in a document can become issues. Plane has nested pages and a wiki, linked to work.
- **We take:** LP-5 (task 992), under D-PM-13 (docs live in Knowledge).

**Templates** (Linear and Plane docs)

- Linear: a template fills the description, the milestones, the issues and the properties. It belongs to the workspace or to one team.
- Plane: a template holds the states, labels, workflows, estimates, types, epics, members, intake settings, milestones, modules, recurring items, automations and starter items.
- **We take:** Templates (task 18).

**Linear automations** (changelog 2024-09, vendor docs)

- The parent completes when all its sub-issues are done. The sub-issues complete when the parent is done.
- Stale issues auto-close after a set time. Done issues auto-archive after 1 to 12 months.
- **We take:** LP-6 (task 993). The stale and archive parts exist already.

**Plane workflows and approvals** (vendor docs)

- A workflow sets the allowed transitions, and "by" limits who may move a task. An approval flow (Enterprise plan) sets "on approve, move to X" and "on reject, move to Y". The task waits in a pending state, with Approve and Reject buttons.
- A pre-validation script can block a move. A post action cannot.
- **We take:** LP-7 (task 994), decision first.

**Plane Intake** (vendor docs)

- Public forms need no project access. A custom form is built from the fields of a work item type.
- Every answer lands in Intake under Triage. The member accepts it into a state or rejects it.
- **We take:** LP-8 (task 995), with internal forms first (D-PM-14).

**Plane time tracking** (vendor docs)

- A member logs work on an item. A worklog sits at the workspace level, with a CSV export.
- **We do not take** a timer (D77). Our time blocks already give `time_spent_mins`.

**Linear agents** (developer docs)

- An agent is a delegate, and the human stays responsible. A session has the states pending, active, error, awaitingInput and complete. Agents are not billable seats.
- **We have this** (`pm_agent_runs`). The rule "the human stays responsible" is a candidate for the agent board (task 321).

**Plane AI** (vendor docs and changelog)

- Pi chat makes work items, projects, cycles and modules from a chat, with a preview first.
- **We have this:** the chat `create_tasks`, with an approve card.

**What we do not take.** The list is in §14.6 and in the epic description.

**Not verified.** The details of Linear Asks and its Slack intake. Plane multi-level approvals. Plane "text to work items" in Pages, which comes from a second-hand source.

**Sources.**

- https://linear.app/docs/initiative-and-project-updates
- https://linear.app/changelog/2025-04-16-pulse
- https://linear.app/docs/triage-intelligence
- https://linear.app/now/how-we-built-triage-intelligence
- https://linear.app/docs/triage
- https://linear.app/docs/sla
- https://linear.app/docs/customer-requests
- https://linear.app/docs/project-templates
- https://linear.app/enablement/guide/building-blocks
- https://linear.app/changelog/2024-09-06-auto-close-parent-and-sub-issues
- https://linear.app/docs/delete-archive-issues
- https://linear.app/docs/insights
- https://linear.app/docs/agents-in-linear
- https://docs.plane.so/workflows-and-approvals/workflows
- https://docs.plane.so/intake/intake-forms
- https://docs.plane.so/customers/customers
- https://docs.plane.so/templates/project-templates
- https://docs.plane.so/core-concepts/issues/time-tracking
- https://plane.so/llms.txt
- https://plane.so/changelog/2025-10-15-ai-work-creation-inline-comments-filters

#### Research notes, 2026-11-08 (Linear parity review, task 2211)

The file is `project-docs/research/linear_parity_2026-11.md`. The source type is Linear's own pages (linear.app/docs, /developers, /changelog), fetched 2026-11-08. One third-party MCP tool catalogue is marked as such.

**The verdict.** The review has 90 rows: 28 covered, 22 partial, 36 gap and 4 not wanted. Metorite covers the daily core: tasks, subtasks, links, priority, tags, five views, saved views, intake, watchers, the bell, the command palette, GitHub, the ClickUp import, and the full MCP with agent runs.

**The gaps, mapped to tasks under epic LP:**

- Cycles: tasks 19, 959 and 977. The Scrum non-goal blocked them until SP-0 decided. §13 now records the decision.
- Milestones: epic task 7172 (§13.10). Initiatives and the roadmap: task 977.
- Project updates, health and the Pulse digest: LP-1 (task 988) and SW-36.
- Triage suggestions, rules and rotation: LP-2 (task 989), SW-35 (task 1052), ALN-3 (task 1377) and LP-6 (task 993).
- SLAs: LP-3 (task 990). Customer requests from the CRM: LP-4 (task 991). Templates: task 18. Documents over MCP: LP-5 (task 992).
- Slack and support-desk intake: LP-8 (task 995). Outbound webhooks: RT-4 (task 1562). Views, subscriptions and favorites: task 839.
- New on 2026-11-07: LP-9 label groups (task 2213), LP-10 Jira, Asana and Linear importers (task 2214), LP-11 an Insights builder in Reports (task 2215) and MCP-G21 members and tags tools (task 2216).

**Not wanted** (the decisions are in §14.6): a Linear "team" as an object (D87, D49), a time tracker (D77), story points (P-31 unless SP-0 reopens it), a second priority scale (D78), a docs store in Projects (D-PM-13) and a public intake form now (D-PM-14).

**Not verified.** Linear's SLA page (it answered 404). Linear's full MCP tool list (a third-party catalogue only). The changelog entries for January to March 2026.


---

### 14.8 The template store (TPL-1a)

**Status: BUILT 2026-11-08, dark, not merged. Task 2454 (built 2026-11-28, dark) split the apply into three transactions, see "The apply".** This section is the design of the row TPL-1a of §14.2. Code: `apps/services/gateway/gateway/routes/projects/templates.py`. Migration: `infra/postgres/384_pm_templates.sql`. Fence: `tests/unit/test_pm_templates_r8.py` (R8).

**The tables.** Each has the tenant `organization_id` and FORCE RLS, and only `templates.py` writes them.

- `pm_templates` holds one template: `kind` (`project` or `task`), `name`, `description`, `work_style`, `payload`, `source_project_id`, `created_by`, `created_at` and `updated_at`. The unique index is on `(organization_id, lower(name), kind)`. TPL-1a writes `kind = 'project'` only.
- `pm_template_applies` holds one apply: the member, the idempotency key, the SHA-256 of the request, the template and the project. The unique index is on `(organization_id, applied_by, idempotency_key)`.
- A delete of the source project sets `source_project_id` to NULL, because a template is a copy and not a link. A delete of the new project sets `project_id` of the apply to NULL.
- No work style exists yet (WM-0), so `work_style` is NULL in each row of TPL-1a.

**The payload (`schema_version` 1).** It holds `statuses`, `types`, `fields`, `tags`, `tasks` and `counts`.

- Each status keeps its name, its stage, its color and its position. Each type keeps its name, its icon, its color and `is_epic`. Each field keeps its key, its name, its type, its options and `required`. Each tag keeps its name, its color and its description.
- `tasks` is a tree. Each task keeps its title, its description, the name of its status and of its type, its tags, its custom field values, `importance`, `leveraged`, `estimate_mins`, and `start_offset_days` and `due_offset_days`. A subtask sits in `children`.
- The payload holds no id of the source, no assignee, no comment and no activity. It also holds no milestone, no recipe and no intake setting.
- The save reads only the tasks of the project itself. It skips an archived task, and a task in triage, because intake text comes from outside. A done or a cancelled task keeps no status, so it starts open in a new project.
- The offsets count in calendar days from the start date that the save names, or from the earliest start or due day of the tasks. A due day is the day of `due_at` in the zone of the member who saves.

**Who may do what.**

- **Save:** the right that edits the source project, which is `core.load_visible_project`.
- **List:** each member of the org with `feature:projects`. A template is org-wide, as a task type is since migration 175. `?template_id=` reads one template by its id, so a caller never looks for an id inside the first page of 200.
- **Apply:** the right to make a project under the parent, which is `tree.create_node_in`, the one creator of `POST /projects/nodes`.
- **A status set of its own:** `projects:settings:write` (`core.SETTINGS_WRITE`), the right of `set_status_set`. Step 3 of the apply reads it.

**The private-source rule (the safer of the two choices).** A save refuses a project that the whole org cannot see, with 403 `source_not_org_wide`. The project, or a project above it, must hold the `org` grant. A sealed project and a personal project never pass. The check asks the one visibility seam as a member with no group, no grant of its own and no admin right. So a template never holds a title or a description that a lister could not read at the save. The other choice, a template that only the readers of its source see, fails open when the source moves or goes, so TPL-1a does not take it.

**A template is a copy made at the save.** The source must be org-wide at the moment of the save, and the template keeps what it copied then. A later change of the source does not reach the template: a new grant, a new seal, a move into a private tree or a delete. Each member can still read and apply the template. To take the text back, a person deletes the template (a later row). This is the price of a copy, and it is the reason for the org-wide rule above.

**An outside agent.** A connection with pins or a left-out list sees less than its member (D-EA-12). An agent lists only a template whose source project it can see now. No agent sees a template whose source is gone.

**The payload is data, never code.** `parse_payload` checks it on each save and on each apply.

- It needs `schema_version` 1 and refuses an extra key and a value of the wrong type.
- The caps: 500 tasks, 10 levels of tasks, 50 statuses, 50 types, 40 fields, 500 tags, 2,000 characters of a title, 20,000 characters of a description, and 1 MiB of JSON text.
- It walks the tree with a stack before any parser, so it refuses a payload by its depth before a parser reads it.
- A task may name only a status and a type of the template, and the statuses must hold one Done status (D79).
- Three CHECKs of the table hold the object, the version and the 1 MiB. A refusal is 422 `template_too_large` or `template_invalid`.
- Each date of an apply must fall in the years 1900 to 2999: the start date, and each start date and due date of a task. A date outside them answers 422 `date_out_of_range`, never 500, and the apply writes nothing.
- Each text of the payload leaves the MCP edge as `untrusted_text`.

**The apply.** Three transactions (task 2454, built 2026-11-28, dark).

1. A short first transaction answers a replay of a settled key at once. Else it reads the template and the parent. Then it runs each check that can refuse the apply: an archived parent, the tree grammar and the dates. Then it reserves one task number for each starter task with `core.reserve_task_numbers`, the one allocator. The file import does the same. So a refused apply spends no number. It commits at once. So the lock of the counter row of the space lasts one statement. A task create of another member in the space never waits for the apply. A failed apply leaves a gap in the task numbers. So does a replay that wins the claim after the reserve. The apply accepts that gap.
2. A second, short transaction claims the key with `INSERT … ON CONFLICT DO NOTHING`. It makes the empty project under the parent through `tree.create_node_in`. It writes the project on the claim and commits at once. `create_node_in` holds a share lock on the parent and on each node above it until the commit. So the lock ends before the long fill. A rename of the parent never waits for the apply. Before task 2454 it waited 11.0 s for 500 tasks. A space holds no tasks, so the apply needs `parent_project_id`. The template always makes a project or a subproject. The parent can move to another space after the reserve. Then the apply answers 409 and makes nothing, and the client sends the same key again.
3. The third transaction fills the project. It holds the claim `FOR UPDATE` to its end, so one fill runs for a key. A replay with the same key waits for the fill. Then it answers 200 with the first project and `replayed: true`. The same key with another body answers 409 `key_used`. So does a key whose project is gone. The fill takes no lock of its own on the chain above the project. Its inserts hold a key share lock on the space through their foreign keys. A key share lock is the weakest row lock, and a rename never waits for it. After its last task, the fill takes a share lock on the whole chain (`tree.hold_ancestor_chain`). Then it reads the root and the status owner again. A move to another space changes the root. A status-set switch above the project, or a move under a node with another set, changes the status owner. The remap of that write did not see the new tasks. So when either value changed, the apply answers 409 and gives the key back. A write of the chain that starts after the lock waits for the end of the fill. Then its remap sees the new tasks. A rename of the parent waits only for that end, never for the whole fill. An archive of the parent waits for the whole fill. When the archive starts before the last lock of the fill, the two can deadlock. Then PostgreSQL stops the fill, the apply answers 409, and `_discard` gives the key back. The archived parent then refuses a retry. That is correct: the archive stamps the subtree, and the fill holds a share lock on the new project. A fence test refuses a call of `create_node_in` in the fill.
4. The statuses: when the parent's set holds the same names and stages, the project keeps that set. Else the caller's right decides. With `projects:settings:write`, the project owns a copy of the template's set, as `set_status_set` mode `own` does for an empty node. Without it, the project keeps the parent's set, and each template status maps to the lane of the same name and stage, else to the first lane of the same stage (backlog, to do, in progress), else to the first open lane.
5. The apply adds to the space each task type, field and tag that the space lacks, by the identity of `core.VOCABULARY_IDENTITY`. Each insert is `ON CONFLICT DO NOTHING`, then a read again, so two applies of the same moment into one space both land with one row of each. A field of the same key and another type answers 409 `field_conflict`. A field that the apply adds is never required, because it lands on the whole space.
6. It makes the task tree through `tasks.create_task_in`, parents first, and each task takes the next reserved number. A date is the start date plus the offset, in calendar days. The repo has `work_schedule.working_days_between`, which counts working days, and no helper that adds them, so TPL-1a uses calendar days. A due date goes through `personal.stored_due`, so it is noon of that day in the zone of the member.
7. It writes one activity row on the project, "Made from the template".

**A failed fill.** When a step of the fill fails, the fill removes the empty project and gives the key back. It does both in the same transaction. So a refused apply leaves nothing, and the same key works again. The fill writes the template on the claim as its last write. A claim with a project and no template is the leftover of a fill that died with its process. A replay of its key fills that project and makes no second one. A cancel of the request also removes the empty project and gives the key back. The fill removes the project only while it holds no task and no node. So when another member adds a task to it during the fill, the project stays with that task.

**Two known limits of the apply.** We accept both, and no task fixes them yet.

- A delete of the parent during the fill can deadlock with the fill. Then the apply answers 409, but the key can stay used, so the client must send a new key.
- A failed fill can keep the project, because another member added work to it. The fill still gives the key back. So a retry with the same key makes a second project.

**What the card approves.** The apply writes the importance, the `leveraged` mark, the estimate, the tags and the custom field values of each task as the template holds them. The chat card names the template and its counts, and the person who approves it approves those values, as a person does who fills the same values in by hand. Each value still passes the checks of `create_task_in` and `custom_fields.apply_values`. The narrowing of an agent's body (EA-6d, MCP-G2) does not apply to them, because the server builds them from the stored template, and no agent sends them.

The apply is quiet, as the file import is (§6.10 of `project_import.md`). It emits `pm.project.created` once, and no event, text link or ALN-1 check job for each task. A deadlock or a lock timeout answers 409. A fill gives its key back first, so the client sends the same key again.

**The flag.** `PROJECTS_TEMPLATES_ORGS` is a `*_ORGS` list with the default empty. While it does not hold the org, each route answers 404 and writes nothing. `templates_allowed` is its one reader. A change is a SIGHUP reload (`docs/flag_reload.md`).

**MCP and chat.** The chat has the three tools: `list_templates` is class A, and `save_as_template` and `create_project_from_template` are class C, so the chat asks one card for each. They are in the `projects-structure` pack. The MCP has `list_templates` only. The two writes stay off the MCP in TPL-1a, because rule 2 of `external_agent_access.md` §9.5 keeps a class C pair off the edge. An MCP write of a template needs a preview and a confirm step first, as `move_tasks` has (EA3-53). A later row adds them.

**Not in TPL-1a.** The web UI is TPL-1b (built 2026-11-09). A rename, an edit and a delete of a template, the library of work styles, the task template kind and the Mira path wait for later rows.

### 14.9 Teams (epic E7, task 2530, replan 2026-11-09)

Decided 2026-11-10: the owner approved this on task 2531 (scope value, flag `TEAMS_ORGS`, and who is a team). PX-2 (task 967) is folded in as T-2. A team is a group (`group:<slug>`, D12). There is no team object (D87, D49). A member sees two words: Team and Space.

1. **One team has many spaces.** A grant of a space to a group in `pm_project_grants` makes the space part of that team's view.
2. **A space shared with no team of the member is hidden from that team's view.**
3. **A member in several teams picks one team scope or "All my teams".** These are the altitudes of D87 (`navigation_shell.md` §4.1).
4. **A hidden space is never named and never counted.** This holds in a list, a count, a search, `board_stats`, an assistant answer and an MCP read. A direct link answers "not found".
5. **A scope never grants.** The team scope narrows a view. It opens nothing that the member could not already open.

The scope value `all` means every team of the member, so no group may take the slug `all` (task 2886). `routes/admin/groups.py` `_clean_slug` refuses it with 400. Fence: `tests/unit/test_admin_groups.py`.

Fence: `tests/unit/test_team_scope_isolation_r8.py` (T-7, task 2538) binds rules 2 and 4 on a real database (R8), for the surfaces that it drives. These are the tree, the board, `board_stats`, My tasks, search, the CSV export, the delta feed, the direct link, six chat tools and six MCP tools. The MCP tools run with an OAuth token and with a box token. The fence does not cover all of rule 4. Its docstring lists each read that it does not drive, and that list is follow-up work. Rule 4 stays advisory for those reads (R7). Rules 3 and 5 stay advisory until the T-4 fence lands (R7).

**A hidden parent (task 3852, slice 1).** Each node that the gateway returns carries `parent_hidden`. The tree, the node list, the node read, each node echo and each top of `GET /projects/teams` carry it. The value is true when the node has a parent that the member cannot see. `tree.attach_parent_hidden` decides it through `Visibility.project_clause`, so the gateway has no second rule of visibility. The frontend, the MCP edge and the chat skills read one root rule: no parent id, and no hidden parent.

**The guard.** `move_node` refuses a move to the top level of a node with a hidden parent (403, `tree.HIDDEN_PARENT_MOVE_REFUSED`). The words do not name the parent. A move into a project that the member can see still goes. The words give a path of two steps. Move the node into a team space that the member can see, then move it to the top level.

A team node under the personal root of another member has no one above it who can move it. Fences: `tests/unit/test_hidden_parent_flag_r8.py` (R8) and `tests/unit/test_hidden_parent_flag.py`, with `hiddenParent.test.ts` for the frontend.

**No id of a hidden parent (task 3885, slice 2, row HP-2).** A node with a hidden parent gets `parent_project_id: null`. `tree.attach_parent_hidden` nulls it after the stamp, so each route that stamps the flag sends no id. The 412 body of a node write goes through `tree.require_node_precondition`, which stamps the flag and nulls the id on the 412 path only.

The status set (`admin.describe_status_set`, `admin.list_statuses`) masks an owner and an inherit target that the member cannot see. The id goes null, the name reads "a space you cannot see", and `owner_hidden` or `inherit_from_hidden` is true. Each lane row of a hidden owner has `project_id: null`. The preview of a switch and the echo of a new lane mask a lane the same way (`admin._shown_lanes`). The project rows of `GET /projects/summary` send no `parent_id` of a hidden parent. The chat's same-name check skips a node with a hidden parent, so the node is no top-level twin.

Task 6484 (HP-3) masks the echo of a status-set change in the same way (`owner_hidden`). A preview with `copy_from` loads that node through the visibility seam, so a hidden node is 404. The other ids go in two slices. Row HP-3a masks `archived_root_id` of a node, and the owner of a type, a tag and a field. Row HP-3b masks `root_project_id` of a task and the two roots of a move preview.

**The two null ids of row HP-3a (task 6484).** `tree.attach_parent_hidden` nulls `archived_root_id` and stamps `archived_root_hidden`. A null id with no true flag means that the root is gone, because the foreign key is `SET NULL`. `core.attach_owner_hidden` nulls the `project_id` of a type, a tag or a field and stamps `owner_hidden`. A null `project_id` with no true flag means organization-wide. So each reader checks the flag first. The chat reads it in `writes._org_wide`, and the app in `lib/vocabOwner.ts`.

**Two gaps that row HP-3a left.** The first was a leak. A single move into a space with a missing required field answers 422. That body held each missing field, with the `project_id` of the destination root (`custom_fields.assert_required_fields_present`). Row HP-3b closed it. The second is a dead end. A member can still make a type, a tag or a field under a hidden root, and then cannot change it.

**The root of a task (task 6656, row HP-3b).** `core.mask_task_roots` nulls `root_project_id` and stamps `root_hidden` on a page of task rows, with one read (`core.visible_parent_ids`). `core.task_rows` and `core.task_row` build the wire row and mask it, so a route uses those. `core.require_task_precondition` builds the 412 body of a task, on the 412 path only. A feed whose reader uses no root drops the two keys (`core.drop_task_roots`), and it reads no visibility.

The mask binds only what goes out. The apply of a move, the events, the workflows and each stored row keep the real root. The move preview nulls `source_root_id` and `destination_root_id`, and each has its own flag. The move answer carries `crosses_root`, because two hidden roots both read as null. The app reads that key before it offers Undo.

The activity row of a move stores the id of the old project. That project is often the personal root of the person who moved the task. The timeline gives `from_project` only to a reader who can see that project (`activities.drop_unseen_sources`).

A reader that needs the lanes, the fields or the tags of a task with no root asks its `project_id`. `GET /projects/search/refs?task=` resolves the numbers of one task in its real root. The rename of an organization tag names no hidden space. The chat refuses a required field under a hidden root before its card. Fences: `tests/unit/test_hidden_task_root_r8.py` (R8) and `tests/unit/test_task_root_mask_coverage.py`.

| Row | Task | Scope | Done when | Fence | Risk | Flag (default OFF) | Depends on |
|---|---|---|---|---|---|---|---|
| **T-0** | 2531 | This section | The section and the D204 record are merged | `tests/unit/test_doc_names_resolve.py` | LOW | none | none |
| **T-1** | 2532 | The read model. One tenant-safe read returns the teams of the member and the spaces of each team. **Merged 2026-11-27 (PR 2090):** `GET /projects/teams` and the `team` value of `gateway/routes/projects/team_scope.py` | A member of 2 teams gets 2 lists. A space shared with no team of the member is absent | `tests/unit/test_teams_read_model_r8.py` (R8) | STANDARD | `TEAMS_ORGS` | T-0 |
| **T-2** | 2533 | The team chip on the Projects board. It folds in PX-2 (task 967) | The chip filters the board to the spaces of one team. "All my teams" shows every space the member may open | Component test and the R8 test of T-1 | STANDARD | `TEAMS_ORGS` | T-1 |
| **T-3** | 2534 | Share a space with a team. Check the existing grants route first and build only the gap | A lead shares a space with a group. The space shows in that team's view | R8 test of the grant | STANDARD | `TEAMS_ORGS` | T-1 |
| **T-4** | 2535 | The team scope in the shell. One contract of one value: a team slug or "all" (`navigation_shell.md` §4.2a) | The shell holds one scope value, and every app reads it | `src/lib/shell/teamScope.test.ts` (new) | STANDARD | `TEAMS_ORGS` | T-2, T-3, T-7 |
| **T-5** | 2536 | Apps adopt the scope. One task for each app. Planning only | Each app has a task that names its adopt step | Advisory | LOW | none | T-4 |
| **T-6** | 2537 | Chat and MCP through the app door. A write shows an approve card | A chat read and an MCP read of a hidden space answer "not found" | The R8 test of T-7 | STANDARD | `TEAMS_ORGS` | T-3, the MCP-G24 decision |
| **T-7** | 2538 | The isolation fence: two teams, three spaces and the surfaces that the fence lists. **Merged 2026-11-11 for those surfaces (PR 2060).** The reads that its docstring names as not driven are follow-up | Each listed surface of rule 4 passes with a hidden space. `tests/unit/test_team_scope_isolation_r8.py` | R8, full loop | HIGH | none | T-1 |
| **T-8** | 3758 | The access panel of a space or a project: who can see it, and a change to everyone, one or more teams, or named people. It uses the grants routes and D-OP-11, and it warns before the last grant goes (owner ask, 2026-11-18, `one_projects_app.md` §9d.2) | Later. A lead changes who sees a space from the panel, and the change shows in the team view | R8 test of the grant | STANDARD | `TEAMS_ORGS` | T-3 |
| **HP-2** | 3885 | Slice 2 of task 3852. No body of the scope names a hidden parent or a hidden status owner by its id. | The R8 test passes. A member who cannot see the parent gets no id of it. A member who sees it keeps the id. | `test_hidden_parent_flag_r8.py` (R8). `test_hidden_parent_flag.py`. | HIGH. AGENT-SAFE. Rung 0. | none | Slice 1 (PR 3092) in production. |
| **HP-3a** | 6484 | No node body names a hidden archive root. No type, tag, field or reach body names a hidden owner. | A1 to A8 pass | `test_hidden_parent_flag_r8.py` (R8), `test_hidden_parent_flag.py`, `test_shared_vocab_reach_r8.py`, `archiveBar.test.ts`, `taskTypes.test.ts` | HIGH. AGENT-SAFE. Rung 0. | none | HP-2 |
| **HP-3b** | 6656 | No task body and no move preview names a hidden root. **Built 2026-12-24, not merged** | B1 to B8 pass | `test_hidden_task_root_r8.py` (new, R8), `test_task_root_mask_coverage.py` (new), `taskRefs.test.ts`, `taskUndo.test.ts` | HIGH. AGENT-SAFE. Rung 0. | none | HP-3a |

**Acceptance of HP-3a (task 6484).**

- **A1.** A node whose archive root the member cannot see has `archived_root_id: null` and `archived_root_hidden: true`. This holds in the tree, the node list, the node read, the PATCH echo, the 412 body and `GET /projects/teams`. The hidden id appears nowhere in those bodies.
- **A2.** A member who sees the archive root keeps the id, and the flag is false. A node that was archived by itself keeps its own id, and the flag is false.
- **A3.** `POST /projects/nodes/{id}/unarchive` on such a node answers 422 and changes no row. The detail is: "This was archived together with a space or project that you cannot open. Ask a person who can open it to restore it." It holds no id and no name. When the member can see the root, the refusal stays as it is.
- **A4.** The bar says: "Archived on <date> together with a space or project that you cannot open. Ask a person who can open it to restore it." It has no Restore button. The rail menu of that node has no Unarchive.
- **A5.** The chat tool `unarchive_project` gives the refusal of A3 before any card, and it posts nothing. The chat says "is not visible to you" in place of "you cannot open". The reason is that `test_projects_agent_grants.py` allows no new permission claim in a tool.
- **A6.** For a hidden root, each root-owned row of the type, tag and field lists has `project_id: null` and `owner_hidden: true`. The create echoes do too. An org-wide row has `project_id: null` and `owner_hidden: false`. A member who sees the root keeps the id.
- **A7.** The app and the chat never call an `owner_hidden` row organization-wide. The type, tag and field managers show its name and lock each edit control. The chat refuses an edit, a delete and a merge before the card. A task can still use the row. The direct PATCH and DELETE stay 404.
- **A8.** `GET …/vocabulary/reach` gives `root_id: null` and `root_hidden: true` for a hidden root. `projects` keeps the count, and the chat card still shows its reach line. A null `root_id` with no true flag stays a bad shape.

**Acceptance of HP-3b (task 6656).**

- **B1.** Each route that returns a `TaskModel` row sends `root_project_id: null` and `root_hidden: true` when the member cannot see the root. The R8 test drives the list, the single read, the PATCH echo, the 412 body, delta, calendar, My Tasks inbox, assigned-to-me, archive and batch. For a task in a visible child project, the hidden id appears nowhere in the body.
- **B2.** A member who sees the root keeps the id, and the flag is false. This includes the owner of a personal root.
- **B3.** One helper in core.py masks a page of rows with one read. An AST test fails when a function calls `row_to_dict(…, TaskModel)` and its rows do not pass through that helper. The 412 body goes through one async precondition helper.
- **B4.** The move preview nulls `source_root_id` and `destination_root_id` with `source_root_hidden` and `destination_root_hidden`. The apply still uses the real ids.
- **B5.** `GET /projects/search/refs?task=<id>` loads the task through `load_visible_task` and answers only with tasks of its root. An unseen or malformed task id gives no rows. A task card with a null root uses this form, and never the org-wide lookup.
- **B6.** The app requests no path that holds `null`. Lanes, fields and tags load by `project_id`. A drag saves its patch and shows no error when no board view is readable.
- **B7.** The move answer carries `crosses_root`. The app offers no Undo when it is true. A move inside one hidden root keeps its Undo.
- **B8.** The five chat reads show status names for a task under a hidden root. MCP `get_task` gives `root_project_id: null` with no schema change.
- **Out of scope:** `project_id` and `project_name` of a task that is assigned to the member in a project that the member cannot see.

**R8 cases for both slices.**

- An outsider with a grant on the child only.
- A lead who sees both nodes (control).
- A visible parent under a hidden grandparent.
- A team node under the personal root of another member.
- A pinned agent whose pin leaves out the root.
- An archive filed by a hidden middle project, not only by a root.
- A type, tag or field of the same name at the org level and at the hidden root.

Each mask has one recorded mutation, as M1 to M13 of `test_hidden_parent_flag_r8.py` have.

**Order.** T-0, then T-1. Then T-2, T-3 and T-7. Then T-4, then T-5. T-6 follows T-3 and the MCP-G24 decision. T-1 confirmed the flag name `TEAMS_ORGS`.

**The T-1 read (built 2026-11-11).** `gateway/routes/projects/team_scope.py` holds the value, the reach and the flag. `teams.py` holds the read.

* `GET /projects/teams` gives one row for each group of the member, a group with no space too. A row names the team and its spaces, and counts the tasks of each space. `?team=<slug>` gives one row.
* A space of a team is a top of the team view: a node whose parent the team does not hold. A grant of a project below a space makes that project a top, and its `level` says `project`. The space above it is not named.
* The `team` value is a slug or `all`, as `navigation_shell.md` §4.2a says. `all` narrows nothing. `GET /projects/tree`, `/projects/nodes`, `/projects/tasks`, `/projects/tasks/stats` and `/projects/search` take it. The tree keeps `personal` as it is, because the own tree of the member is no team.
* The one subject grammar checks the slug. A malformed value is 422. A slug that names no group of the member is 404, with the body of a slug that names no group.
* Each read ANDs the team clause beside its own visibility clause, so the clause only narrows (rule 5). The count of a team comes from `tasks._task_scope`, the scope of the list and of the count read, so the three agree.
* While `TEAMS_ORGS` does not hold the org, `GET /projects/teams` is 404, and so is each read that sends a `team` value.

**One pass for every team (task 2886, item 3).** `GET /projects/teams` sent three statements for each team. Now `team_scope.teams_reach` reads the reach of every team in one statement. It uses the one template `_TEAM_PROJECTS_SQL`, with the subject as a parameter. No visibility clause changes.

The nodes, the task counts and the readable ids then take one read each, over the union of the teams. Python splits the rows for each team.

⚠️ Each fact of a team comes from the reach of that team, and never from the union. This binds the tops, the ids outside the view and the task counts. A task count comes from the reach, and not from the nodes that the caller reads.

Done when (R8, `tests/unit/test_teams_read_model_r8.py` unless a line names another file):

- **P1.** The read costs the same number of SQL statements for two teams, and for three, as for one.
- **P2.** Each row of the answer for all teams equals the row of `?team=<slug>`, for each member of the world.
- **P3.** A node whose parent only another team holds is a top of its own team. When the caller cannot read the parent, `parent_project_id` is null and `parent_hidden` is true. When the caller reads the parent through the other team, the id stays and the flag is false. `archived_root_id` follows the same rule.
- **P4.** `GET /projects/tree` and `/projects/nodes` with a `team` value keep P3 (`tests/unit/test_hidden_parent_flag_r8.py`).
- **P5.** A planted fault that splits the union wrongly turns a named test red. The docstring of the test file records each fault.

## Board record (2026-08-09) — moved from work_plan.md §2

> Moved here in the 2026-08-09 consolidation (work_plan.md D18): board rows now
> carry state + gates only. The narrative below is preserved verbatim from the
> final long-form row; the dated corrections after it win where they conflict.

### WS-27 — **Projects app — native project management + ClickUp retirement** *(minted 2026-08-05)*
**State cell (as of the move):** ✅ **a + b + d + e + i BUILT 2026-08-06 · j + k + l + m + n BUILT 2026-08-07** · 🟢 f dispatchable · 🟡 c gated · 🟡 h sequenced
**Narrative (verbatim):** Research pass 2026-08-05: `Paca-AI/paca` v0.11.0 (Apache-2.0 — **patterns adopted, no code translated**; findings + the adopt/adapt/refuse table live in `research/paca_pm_research_2026-08.md`, reference-only), plus a full-tree ClickUp sweep. **ClickUp today is TWO independent systems** — the Phase-0 graph mirror (read-only, shallow) *and* the per-user Tasks-app connector with a **live broker-gated write path** — so leaving ClickUp is coexistence-sync-then-invert, **not** WS-26's import-and-retire; the constraint-8 inversion is staged and recorded in spec §7. Spine: Paca's two-self-FK hierarchy (departments→projects→subprojects→tasks→subtasks as `pm_projects` + `pm_tasks`, types-as-data with the Epic-root rule), statuses-as-data with a semantic `category` (D-CRM-2 convergence), per-view fractional ordering (`pm_view_task_positions` — what lets People-Center and Center-slice boards order the same task differently), and a single activity spine. **First data-scoped app:** `pm_project_grants` on the shipped `email|group:<slug>|org` vocabulary (D12; sibling of C1's D13, which is unchanged), 404-not-403, and the full-portfolio view gives D14's zero-consumer `data:org:read` its **first consumer**. **Three owner answers recorded 2026-08-06 as D-PM-8/9/10, and two of them changed the build:** **D-PM-8** no portfolio/program layer — grants are the only grouping axis, a cross-department project simply carries several (a `pm_programs` table stays purely additive if wanted later); **D-PM-9** agent edits to ClickUp-linked tasks are treated **exactly like human edits** (*the agent proposed queueing agent-originated pushes for approval and was overruled*) — so during coexistence a mistaken agent edit reaches the live workspace with no human in between while `ACTION_BROKER_ENFORCE` is off; bounded by attribution (`agent:<name>`), timeline-reversibility, and the fact that the enforce flip converts the whole class to queue-on-approval. Read D-PM-9's Cost paragraph before building WS-27f; **D-PM-10** ClickUp Spaces map to Centers **explicitly**, from agent-proposed suggestions (assignee-overlap → name match → EVAL-LOCKED content classification), owner-confirmed, applied as `group:<slug>` grants — and an **unmapped Space still imports in full with no group grant**, staying reachable in `/projects` for `data:org:read` holders and its assignees. This supersedes the "pilot vs all Spaces" framing: scope is now a per-Space decision the plan step surfaces, so a pilot and a full import are one code path. Tickets: **a** schema + `feature:projects` both sides + core API on the `gateway/db.py` seam — **BUILT 2026-08-06** (mig `146_projects.sql`, `routes/projects/` with zero `create_async_engine` calls, 115 hermetic cases + 5 mutants measured red; **not deployed — the migration has not been applied anywhere**) · **b** ClickUp org importer **+ the Space→Center mapping plan** — **BUILT 2026-08-06** (`routes/projects/mapping.py` + `import_clickup.py`; `POST /projects/import/clickup/plan` proposes and writes nothing, `POST /projects/import/clickup` applies the confirmed mapping; 25 hermetic cases, 4 mutants red incl. *applying the suggestion instead of the confirmed mapping*; **neither endpoint has been run — prod execution stays OWNER-GATE, §6**) · **c** two-way coexistence sync — three-way field merge, conflicts logged to the timeline (🟡 **blocked on WS-1's BO-1a + BO-1b, named prerequisites**; enabling push is OWNER-GATE) · **d** UI + Center (app + scope) projections, no forks — **BUILT 2026-08-06** (`src/app/projects/` tree + board + list + task panel + timeline, BFF proxy, nav/access registration, all six Centers linking at the SAME `/projects` path and differing only by `?center=`; 34 vitest cases incl. a registration fence, 6 mutants red) · **authoring landed 2026-08-06** — d shipped a UI that could read and drag but never **create**, so a member could only work with rows a ClickUp import had put there: new department / subproject (from the node, where the parent already is), new task (status not sent — the API picks the project's default), subtask from the panel, and **assignees as chips where an agent and a person share one field** (`lib/assignees.ts`, 17 vitest cases, 7 mutants red). That last one is where D-PM-4 stops being a schema note and is the precondition for WS-27f's dispatch being reachable at all · **e** the personal lens — **BUILT 2026-08-06** and **its shape changed**: `D-PM-6` was revised (owner-directed — *"the personal task manager should be a proper extension … a cohesive whole"*) from a mirror into **one store**. `pm_tasks` is THE task table; private work is a personal project (`pm_projects.personal_owner`); the GTD overlay is **per-member** (`pm_task_personal`, mig `147_projects_personal.sql`) so two assignees can hold different dispositions. Assignment is no longer a sync — the inbox row IS the project row, and completing it there moves the shared status. 31 hermetic cases, 6 mutants red. **Its surface landed the same day** — "My work" above the project tree in the SAME app (`components/MyWork.tsx` + `lib/mywork.ts`, 17 vitest cases, 7 mutants red): capture-first, four work lanes that render even when empty, untriaged counted in the header (the Weekly Review's question, answerable only because dispositions are derived not stored), and a completion checkbox that moves the **shared** status. e had shipped API-only, so the cohesion the revision bought was true in the schema and invisible to a member. One repair it forced: `TaskPanel` read the *selected* project's statuses, wrong for a task opened from My work — now resolved from the task's own root project. **Cost accepted: `gtd_items` becomes legacy and WS-27h retires it** · **f** automation + agent dispatch — **BUILT 2026-08-06** (`routes/projects/automation.py` + `agent_dispatch.py`, the `pm_task` node type in `workflows/engine/`, `PM_EVENT_TOPICS` served by the catalog; 34 hermetic cases, 10 mutants red). Both halves of `workflows_app.md` §13 — **U1** the task-mutation node and **U7** dispatch. The engine imports a transport-free SERVICE, not a route, so an automation's edit is indistinguishable in validation from a human PATCH and lands the same timeline row; **status is named, never keyed** (a graph pinned to one project's status UUID could only automate that project); a `pm_task` node is deliberately **not** write-class (the approval gate is for outward writes — now pinned by a test rather than true by accident); and "already in target state" is asserted to issue **no UPDATE at all**, because `update_row` stamps `updated_at` and a redundant write is invisible in a diff while making a task look freshly touched. Assignment dispatches from an event SINK beside the workflows dispatcher, so a broken agent cannot fail the act of assigning somebody a task, and the handoff activity is committed BEFORE the run starts. **Engine defect found and fixed:** `resolve_value` keeps an unresolvable `{{ref}}` as-is at run time by design and `{{trigger.missing}}` passes the publish gate because its *root* is legal — the literal would have reached Postgres as a would-be uuid and returned "Task not found", pointing the maker at the wrong thing · **i** attachments — **BUILT 2026-08-06** (mig `150_projects_attachments.sql`; 25 cases, 10 mutants red): one file store (`gtd_attachments` reused, upload rules imported) with a thin `pm_task_attachments` join that carries the ACCESS decision, so a file is readable by whoever can see the task rather than only its uploader; no attach-by-id endpoint exists, because naming an arbitrary attachment id would let a caller attach somebody else's private capture to their own task and read it back. **Caught before shipping:** the projects BFF proxy re-serialised every POST as JSON, so a multipart upload would have reached the gateway with NO FILE while still answering 201 · **j–r** the rest of the ClickUp-parity gap, measured against the built tree and sequenced in spec §11 (attachments, notifications/@mentions, filters+saved views, custom fields, tags, bulk edit, recurring, dependency UI, calendar, search) — all 🟢, and **n (bulk edit) gates g — and n is now BUILT (2026-08-07), so that dependency is SATISFIED**: an import that cannot be re-triaged in bulk is one somebody abandons halfway, leaving two live systems, which is the state the retirement exists to end. g itself stays 🔴 OWNER-GATE for its own reasons (§6); this changes the prerequisite, not the gate · **g** cutover + retirement inventory (both ClickUp systems) + token revoke + the root-`AGENTS.md` constraint-8 amendment (🔴 OWNER-GATE end-to-end) · **h** `gtd_items` retirement — the cost D-PM-6's revision accepted: union read, row migration into `pm_tasks` + `pm_task_personal`, then `items.py`'s 27 owner-scoped predicates retire with the table they scope (🟡 after e; the data move is 🔴 OWNER-GATE — it rewrites the owner's live task store).. **j BUILT 2026-08-07** (mig `152_projects_notifications.sql`, `routes/projects/notifications.py`, the header bell + mention picker; 39 hermetic + 27 vitest cases, 10 mutants red): closes §11.2's second gap — *"assignment is silent"*. **Three rules decide who hears**, each the whole reason for a rule: never the actor (a bell that pings you about your own click gets muted, and a muted bell notifies nobody about anything); never an agent (they are handed work by the WS-27f dispatch sink, so a row addressed to one sits unread forever inflating a badge nobody can clear — enforced in Python AND by a CHECK); and **never somebody who cannot open it**, which is the security property: the notification carries the task's TITLE, so delivering one outside the grant closure leaks it and lands them on a 404. That third rule needed `resolve_visibility_for`, which answers for a THIRD PARTY — `resolve_visibility` reads a `UserContext` and the recipient of a mention has no request in flight — by reading the tables `/auth/me` reads and handing them to the **real** `build_access`, so wildcards and allow/deny overrides resolve identically on both paths. Notifications are written **inside the transaction**, not emitted on the bus: `emit` swallows failures by construction so a broken workflow can never fail a task edit, which is right for agent dispatch and wrong here. A mention is an **address, not a name**, because 148 dropped `UNIQUE(name)` — `@Priya` has no answer. **Two bugs found on the way in, both shipping at the time:** every project-task file upload was answering **422** (`ACTIVITY_TYPES` never learned 150's `attachment`; all 25 attachment tests passed because they monkeypatch `record_activity` — the seam under test was mocked out), fixed with two tests that READ the migrations; and `/projects?task=<id>` did nothing, though the People Center has linked there since WS-28b. **WS-27b's UI BUILT 2026-08-07** (`components/ImportClickUp.tsx`, `lib/importPlan.ts`; 18 vitest cases, 3 mutants red): the importer shipped with WS-27b and was **unreachable from the product** — the empty state named "import a ClickUp workspace" and no control anywhere did it, so a new install stayed empty and the only route to real data was curl. Three steps, only the last of which writes: Preview (`/plan`, reads the tenant) → Dry run (`dry_run:true`, exercises the flattening) → Import. **The mapping stays the owner's act (D-PM-10)** and the UI is built so it stays one: the suggestion is pre-filled and shown beside its confidence IN WORDS ("a guess — check it", not `0.45`, because a bare number invites acceptance without looking), and a CONFIRMED mapping always beats a fresh suggestion so a re-run never silently re-maps a Space somebody already ruled on. Unmapped Spaces are a notice rather than a blocker, matching the importer. ⚠️ The gate is unchanged and is now exactly one click: building this was agent-safe, pressing Import is the owner's act, and no agent has run either endpoint against production. **The Tasks-app mirror path BUILT 2026-08-07** (`routes/projects/import_tasks.py`, `POST /import/from-tasks`; 43 hermetic cases, 7 mutants red) — owner-directed: *"just show up all the data that is there in the Tasks app inside the Projects app"*. A SECOND importer rather than a flag: the ClickUp one needs a live token, spends LLM budget and demands a Center mapping BEFORE anything is written, which is backwards for "show me my work today". This reads `gtd_projects`/`gtd_items` — the mirror already on the box — so no API call, no token, no model spend, and it works when the connector is stale. One named department, with the real ClickUp shape beneath it — **Space → Folder → List** rebuilt as projects, each carrying its own `clickup_id`/`clickup_kind`, so promoting a Space node is how the department split happens later. **Verified against a real Postgres** (full migration set + seeded mirror), which found THREE defects the hermetic suite could not: `gtd_projects.space_id` is LOCAL-only so the Space was always NULL; `pm_projects` has no `clickup_snapshot` column, so the first real click would have 500'd (this shipped in #393 and was fixed before anybody pressed it); and the preview under-counted 4 vs 7 because container nodes were only tallied on the write path. The root IS org-granted (same act as `create_node`, narrower than bulk-granting a tenant). Pinned: nothing outside `pm_*` is written; only `source <> 'LOCAL'` rows are read (a personal capture must not be published to a shared board); the provider's own status names are kept; an orphaned task is COUNTED, not dropped. **Mutation found a real gap**: deleting `dry_run` from the write guards left every test green, because on a FIRST dry run `root_id is None` blocks the write anyway — on a SECOND one the department exists and `dry_run` is the only protection. That is the realistic case (preview → import → preview again) and it now has its own test. **k BUILT 2026-08-07** (`routes/projects/filters.py`, `lib/grouping.ts`, `components/FilterBar.tsx`; 34 hermetic + 24 vitest cases, 13 mutants red, and 23 checks against a REAL Postgres) — closes §11.2's third gap, the one whose name was the sentence *"my open bugs in Ops, grouped by assignee"*. **ONE filter builder serves both the list endpoint and saved views**, because a saved view is nothing but a stored set of these filters and two implementations would drift — a *saved* view showing a different set than the same filters typed by hand is the one thing it may not do, so a test compares the two outputs directly. **Every filter is a WHERE clause**: paging happens in SQL, so a filter applied in Python after `LIMIT` returns short pages, and *"page 2 is empty but there are 40 more"* is a bug people work around for months instead of reporting. **`overdue` means past due AND still open** — a finished task with a past due date is done, and permanent red is how a board teaches people to ignore red. **An unknown category is a 422 naming the five real ones**, not an empty board a client reads as "this project is empty". Unknown config **keys** are DROPPED while a bad **value** falls back, because those are different failures: a view is a preference written by an older client, so refusing one over an unrecognised key would make every deploy a migration of everybody's saved views, whereas rendering still has to produce something. On the board, **a task with two assignees appears in BOTH columns** (it is both people's work; picking one hides it from the other, so the header counts tasks not group sizes), **empty status lanes are kept** while every other grouping drops empties (a missing "In progress" column reads as "no such state", not "nothing in progress"), and **dragging is offered only when the columns are statuses** — a drop writes the field the columns represent, and status is the one that is a plain PATCH, so a card that can be dragged into a column which cannot accept it and snaps back is worse than an honestly static column. `toConfig` is deliberately NOT `toQuery`: a query string carries only text so `toQuery` writes `"true"`, and `fromConfig` refuses a string where a toggle belongs, so a view built from query shape would come back with every toggle silently cleared. The project's **order-bearing board is withheld from the chips** — `tree.py` seeds one `board` view per project and it owns every `pm_view_task_positions` row, so offering its ✕ would offer to delete every hand-arranged position; saved views sit at position 300 above the seeded pair and `orderBearingView` is one function used by both the drag handler and the delete guard. **A FIFTH live bug, found the same way as the previous four:** `due_before` was `CAST(:due_before AS timestamptz)` with the raw query-string value — asyncpg infers the parameter's type FROM that cast and then refuses to encode a `str`, so the query never reached Postgres and **`?due_before=…` answered 500** while the hermetic fake, which agrees with whatever SQL it is handed, stayed green. `parse_when` parses on this side and binds a real `datetime`; garbage is a 422 that says what was expected; a naive value is read as UTC rather than inheriting the connection's TimeZone. Two tests — one on the bound value's TYPE, one refusing any `CAST(:param AS timestamp…)` anywhere in the builder — so the next `after=` filter written the obvious way fails in CI instead of in front of a member. **l BUILT 2026-08-07** (mig `155_projects_custom_fields.sql`, `routes/projects/custom_fields.py`, `lib/customFields.ts` + the panel block and the Fields dialog; 47 hermetic + 36 vitest cases, 23 mutants red, 35 checks against a REAL Postgres) — ClickUp's signature feature, and the shape §5's non-goals already recorded as the additive path: **definitions in a table, values denormalised onto the task as JSONB keyed by `field_key`**. NOT a row per (task, field): that is the textbook EAV answer and costs a join per field on every board paint — five fields across two hundred imported tasks is a thousand rows to gather and re-pivot, per render — whereas the JSONB column arrives with the task for free. **The cost is stated rather than discovered**: a value is not referentially tied to its definition, so the DATABASE cannot stop a key no definition owns from being written, and that guarantee moves into Python. Hence the validation IS the feature: an unknown key is a **422 not a silent drop** (a typo that no-ops looks exactly like a save); a patch **MERGES** (a client that knows three of five fields must not wipe the other two — and an older client, or an automation written before a field existed, is precisely that client); an explicit **null CLEARS the key** rather than storing a null, because it is the only way to express "unset this" and a stored null makes "never filled in" and "deliberately emptied" one value in every filter; and **`true` is not the number 1** — `isinstance(True, int)` is True in Python, so the coercers are one-per-type in a dispatch dict specifically so the boolean check can never drift below the number one. **The deliberate departure from Paca:** its research notes record "deleting a definition does not clean task data" as an accepted cost; it is NOT accepted here, because a key left in the JSONB is invisible — no definition means no column, no form row, no filter — until somebody recreates the name and every old value resurfaces carrying the new meaning. The cleared count is reported (R7/R8). Two things a definition may not change once values exist, both because the stored values would stop meaning what they say: **`field_key` is never editable** (it is the identity every value is filed under) and **`field_type` is a 409 naming the count** (text→select cannot re-interpret what is already written); dropping a select option some task holds is refused the same way, adding one is free, and the UI shows the derived key while the name is still being typed since that is the last moment anybody can change it. **Custom fields are REVERTIBLE, which is what makes them first-class:** `patch_task` folds a custom edit into the SAME `field_change` activity under `custom.<key>` rather than inventing an activity type — `record_activity` refuses a type the CHECK does not list, the trap that made every attachment upload answer 422 — and revert restores by **merging onto what the task holds NOW**, never writing back the whole object, since another field may have been edited since and replacing the blob would silently undo that too. **A bug the ticket's own tests caught before it shipped:** `changedValues` compared a form's boolean against a `null` baseline, so a task with an unanswered checkbox sent `open:false` on EVERY save and posted a timeline entry for an edit nobody made — a checkbox has no "unset" state to render, so `false` is its baseline. **And a fence that was quietly a subset check:** `test_projects_routes` asserted a LIST of mounted paths, which catches the module somebody remembered to add a path for; it now also reads the package directory and asserts every module declaring a `@router` route is imported by `__init__.py` — the C1 trap where a missing import mounts nothing while every direct-call test still passes. Verified by deleting the import and watching it fail. **m BUILT 2026-08-07** (mig `156_projects_tags.sql`, `routes/projects/tags.py`, `lib/tags.ts` + the panel picker, the filter row, a `tag` board axis and the Tags dialog; 31 hermetic + 37 vitest cases, 16 mutants red, 30 checks against a REAL Postgres) — the row the research notes left open ON PURPOSE: `paca_pm_research_2026-08.md` row 13 REFUSED Paca's model (*"a bare jsonb string array on tasks. No registry, no colors, no rename/merge — the weakest part of Paca's model"*) and §5 shipped `pm_tasks.tags TEXT[]` in its place with a registry named as additive later. **The array STAYS** — a join table would add a row per tag per task and a join to every board paint, to buy referential integrity this app enforces in one place, whereas the array arrives with the task and its GIN index (146) already answers "tagged X". What the registry buys: **one spelling per tag** (identity is case-INSENSITIVE via a unique index over `lower(name)` so two racing requests cannot create both, display is case-PRESERVING, and the task's array stores the REGISTRY's form — which is what makes "filter by bug finds all of it" true rather than aspirational, and what lets a rename be one statement); **rename**; **merge**; and a **colour**. **Applying an unregistered tag REGISTERS it** — refusing would make tagging a two-step errand (leave the task, create the tag, come back), which is how tagging gets abandoned, and an abandoned tag set is worse than a messy one. **The cost is stated: every typo becomes a tag** — which is exactly why merge is here and is not optional, and why the picker SHOWS the moment of creation rather than minting silently. **A rename onto an existing name is a 409, not a silent merge**: different operations, different outcomes, and one of them destroys a tag — quietly doing the destructive one because the names collided is what stops people using a rename button. **A task carrying BOTH tags ends a merge with the target ONCE** — the case that is easy to get wrong, and getting it wrong leaves a duplicate that renders twice and survives the next merge too; `merged_tags` is pure so that case is asserted directly, and the rewrite runs over affected rows in Python rather than as an `array_replace`, which would leave the duplicate. **TWO tag filters** because both questions get asked and neither answers the other: `tags` is ANY (`&&`) and `tags_all` is ALL (`@>`); collapsing them would silently pick a meaning, and with three tags the answers differ by almost everything. On the board a task with three tags appears in three columns, the same honesty as two assignees appearing in both theirs. **The migration backfills AND rewrites data, deliberately and narrowly:** `tags` has been on `pm_tasks` since 146 and the import path writes them, so an empty registry beside a tagged corpus means the first rename finds nothing; the winning display form is **the spelling people actually use** (most frequent, ties broken deterministically — `min()` alone would canonicalise 400 "Bug" to a single stray "BUG"), and task arrays are then made to agree, only ever swapping one CASING of a tag for another, with the count reported in a NOTICE. **A bug the live run caught in that block:** the canonicalisation used the implicit-comma `FROM pm_tasks t, unnest(t.tags) ... LEFT JOIN` form, where the LEFT JOIN binds only to `unnest(...)` and `t` is not in scope for its ON clause — the migration aborted with "invalid reference to FROM-clause entry for table t". Rewritten as `CROSS JOIN LATERAL … WITH ORDINALITY`, which also fixed a second problem the first version would have shipped: `array_agg(DISTINCT ...)` sorts by its own expression, so every task's tag list would have come back alphabetised. **n BUILT 2026-08-07** (`routes/projects/bulk.py` → `POST /projects/tasks/bulk`, `lib/selection.ts`, `components/BulkBar.tsx` + checkboxes on board and list; 35 hermetic + 32 vitest cases, 16 mutants red, 34 checks against a REAL Postgres; **no migration**) — **the ticket §11.3 names as gating g, so that prerequisite is now satisfied.** It **reuses `automation.apply_task_patch` rather than growing a second writer**: that service exists because WS-27f needed an edit indistinguishable in validation from a human PATCH, and a bulk endpoint with its own field handling would be a third opinion about what a task edit is. Tags go through the same registry the panel uses, because the registry cannot be true if bulk is a second door into the array. **Status is named, never keyed — load-bearing here rather than stylistic**: a selection spans projects and a status id belongs to one root, so `status_id` for fifty tasks across three projects puts two thirds of them in a lane that is not theirs; it is a 422 with its OWN message, because it is the mistake somebody makes by copying a single-task PATCH body and "unknown field" would not explain why the thing that works on one task is refused on fifty. **Assignees and tags are ADD/REMOVE, never SET** — "assign these to Priya" means ALSO Priya, and a replace wipes every individual assignment the fifty tasks already carried; the destructive spelling is absent rather than discouraged. **Shape validated once, outcomes per task**, because those are different failures: an unsettable field is the same mistake for all fifty (422 before any write), while a status name present in one project and absent from another is a fact about THAT task — failing the batch for it makes a mixed selection unusable, which is precisely the selection somebody makes after an import. **An invisible task is SKIPPED, not an error** (R5: per-id reporting says exactly what a per-id 404 says, and aborting would let a caller probe for existence). **One transaction** — a re-triage that half happened is harder to recover from than one that did not, because nobody can tell which half. **Re-asserting a value is not a change** (`moved_people` is pure so the claim is asserted directly): fifty tasks already Priya's would each gain a timeline entry saying nothing, and a count nobody can trust is worse than no count. **ONE notification per person per batch, not one per task** — being handed fifty tasks should ring once and say fifty; fifty bells is a bell people turn off, which is WS-27j's own argument applied to the case that would have broken it. In the browser the selection is **pruned whenever the filter changes** (select forty, narrow to three, press Done must not act on thirty-seven nobody can see), a shift-click ranges over the board's ON-SCREEN order, a two-assignee card drawn in two columns counts once, and the outcome line names every category including the boring ones. **AND IT UNCOVERED A SHIPPED WS-27j BUG** (spec §11.12): `notifications.deliverable` probed only `project_clause('t.root_project_id')` while `core.task_visibility_clause` — whose docstring warns a second implementation "would drift the moment one is edited alone" — carries TWO ways in. So (1) anybody assigned work in a project they hold no grant on was judged undeliverable: they could OPEN the task, the assignment notified nobody, and the response told the assigner they could not see it — the silent assignment WS-27j exists to end, still open for the most common case in a grant-scoped app; and (2) scoping to `root_project_id` ALSO missed a grant made on a SUBPROJECT — the old test asserted that scoping on the argument that "probing `project_id` would miss a grant made on an ancestor", which is BACKWARDS, as a real-Postgres run showed: the closure is recursive and expands DOWNWARD. Fixed to use the shared clause; the test that encoded the wrong reasoning now records why it was wrong. **A fake collision the fix exposed:** `FakeDB` matched the rule-3 probe by substring, and the new clause embeds both `pm_task_assignees` and the closure's `UNION` — exactly the AUDIENCE branch's fingerprint — so `deliverable` got a list of assignees where it expected a visibility answer and four tests failed for a reason unrelated to the code under test. A fake that dispatches on substrings needs fingerprints that are SPECIFIC, not merely present

**Corrections applied 2026-08-09:**
- a/b/d/e/f/i/j/k/l/m/n are MERGED TO MAIN (#390, #393, #394, #398 + fixes) — the 'BUILT (branch)' wording was stale
- the state cell's 'f dispatchable' contradicted the body's 'f BUILT 2026-08-06' — f is built and merged
- the WS-27j notifications.deliverable clause bug (probes project_clause instead of core.task_visibility_clause) is an OPEN defect recorded at spec §11.12, found by n's tests.
