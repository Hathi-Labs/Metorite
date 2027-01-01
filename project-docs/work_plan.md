# Work Plan of Record

**Owner:** vjvarada · **Reset:** 2026-10-27, by D118.

**Purpose.** This file holds the rules, the decisions and the owner gates of record. §1 is the spec contract and the standing rules. §3 holds the decisions. §4 names the owner of duplicated work. §6 holds the owner gates.

**The authority split (D118).**
- **Metorite holds the state.** It holds the status, the priority, the owner and the order of every work item.
- **This repository holds the rules.** It holds the specs, the decisions, the standing rules and the owner gates.
- **§2 is an index.** It keeps one short row for each workstream, with its owning spec and its Metorite epic.

For what to build and how, the owning spec wins. For the order and the owner of a work item, Metorite wins.

**Where the state lives.** The state lives in the HathiLabs project **Metorite**, in the Metorite app. §2.1 names the epic or the project of each workstream.

**How an agent finds work.**
1. Call `my_work` through the Metorite MCP, and take the top row.
2. Call `claim_task` on that row before you start the work.
3. For the workstream index, run `uv run python scripts/board.py`. Add `--row WS-CZ` to read one row.

**Navigation.** `project-docs/INDEX.md` is the classification of record (D26). Build only from a spec that INDEX lists ACTIVE.

**History.** The slice histories, the earlier passes and the old §5 backlog are in git. Read them with `git log -p project-docs/work_plan.md`.

---

## 1. The agent-ready spec contract

A workstream may be handed to an independent agent only when its owning spec
carries all seven. (Exemplars: `permissions_sandbox_b6.md` Tier 0 for tests +
decision table; `drawio_integration.md` for per-ticket "done when";
`task_manager_app.md` §9.3 for the runbook; `observability_e2.md` for
verification commands.)

1. **Status header** — dated, with "verified against code on <date>". A header
   that contradicts the body (WhatsApp, task-manager) is worse than none.
2. **Scope and non-goals** — explicit, like email master §1.
3. **Acceptance per item** — a "done when" an agent can test, not "owner call".
4. **Current file paths** — `apps/services/...` tree; anchors re-verified at
   dispatch, not trusted from authoring time.
5. **Verification commands** — the exact pytest/tsc/build/feature_check calls.
6. **Single owner** — one owning spec; every other doc that mentions the work
   links here and adds nothing.
7. **Gate labels** — every item marked **AGENT-SAFE** or **OWNER-GATE**
   (see §6). An agent must refuse OWNER-GATE work and say so.

**Standing rules** (bind all specs from today):
- **R1 — no absolute future migration numbers.** Write "next free number at
  build time". The audit found ~12 wrong citations (117/118/119/120/122/123/
  128/131/133/134/135 all point at unrelated shipped migrations).
- **R2 — no phase-ID reuse across docs.** "Phase 2" currently means three
  different things. New work uses the WS-n IDs below.
- **R3 — nomenclature per `department_centers.md` §1.** "Agent Workshop" not
  "Agent Creator" (5 spec sites violate this); "Agent Registry" for `/agents`;
  Center/module/group as defined there.
- **R4 — status changes propagate.** A PR that ships spec'd work updates the
  owning spec's status header in the same PR.
- **R5 — tenant-ready by construction** *(owner-directed 2026-08-09, D18; binds
  every PR while WS-29 is in flight)*. App work continues in parallel with the
  tenancy retrofit on these terms, each enforced by an existing test, not by
  prose: **(a)** every new persisted table is tenant-scoped — it must satisfy
  `tests/unit/test_tenant_coverage.py`'s source gate (covered by the generated
  RLS migration, or in `gen_tenant_migration.EXEMPT` with a reason a reviewer is
  expected to challenge); **(b)** no new database connection sites outside the
  seam — additions to `_SYNC_ENGINE_ALLOWED` / `_PSYCOPG_ALLOWED` need a cited
  reason in the PR; **(c)** new Redis keys go through the tenant-prefix wrapper
  (allow-list additions likewise); **(d)** session acquisition uses the current
  seam idiom only, so H2's conversion stays mechanical — do not invent new
  acquisition idioms; **(e)** never trust a tenant (or identity) from request
  input — `user_management_contract.md` R11/R3. The ratchet tests **bind `main`** (PR #404 merged 2026-08-09).
- **R6 — expand/contract migrations** *(D28, 2026-08-10; owning spec
  `specs/engineering_practice.md` §3).* **The deploy applies migrations BEFORE
  restarting services**, so old code always runs against new schema for a window.
  A migration must therefore be compatible with the code currently running: new
  columns **nullable with a default**; **no rename in place** (add, backfill,
  switch readers, drop in a LATER release); constraints over existing data land
  `NOT VALID` and validate in a guarded block (migration 148 is the reference).
  The tightening half is always a second, later migration. ⚠️ **We cannot roll
  back** — forward-only ladder, no blue/green — so recovery is roll-forward or
  restore, which is why §8's off-box backup and SHA-in-`/health` items are
  business risks rather than tech debt.
- **R7 — a rule names its fence, or it is advisory** *(D28; the generalisation of
  R5's "enforced by an existing test, not by prose").* Any PR introducing an
  architectural rule must name the test that makes breaking it fail, or label the
  rule advisory. Prose binds nobody: the next agent has not read that paragraph.
  Prefer **structural fences** (assert the invariant over the whole tree) to
  example tests — they are what defend against future agents.
- **R8 — SQL is verified against a real database** *(D28; `engineering_practice.md`
  §4).* Hermetic fakes agree with whatever SQL they are handed, which is how five
  live bugs shipped green (an unencodable `CAST(:param AS timestamptz)`; a fake
  matching `lower(col) = :param` against NULL; a `LEFT JOIN` whose `ON` could not
  see its table). Any change whose subject is a query, a migration or a predicate
  is run against a real Postgres before it is believed. **Verified-red-first**
  applies to every fence and every bug fix; **mutation testing** applies to money,
  auth, tenancy and outward writes.
- **R9 — an app spec declares its shell manifest** *(D89, 2026-10-05. Owning
  spec: `specs/navigation_shell.md` §5.)* Every app joins the one shell, and no
  app builds a shell of its own. So the spec of an app carries a section named
  **"Shell manifest"**. It names the app's team, a one-line purpose and its jobs,
  each with a verb, its fields and its form route. It also names the app's search
  provider, its "needs you" items, its Home cards with their altitudes, and its
  agent. It names no palette, bell, assistant rail or ⌘K listener of the app's
  own. R9 binds a NEW app spec, and the spec of an app the owner promotes. An
  older app spec gains the section when its app is next worked on.
  **Fences.** The code half is a test: `src/lib/shell/seams.test.ts` fails on a
  new palette, bell, assistant rail or ⌘K listener in any app. The spec half is
  advisory: the spec-auditor refuses an app spec with no "Shell manifest"
  section, and nothing in CI reads specs for it.
- **R10 — plan by the gratification ladder** *(D211, 2026-11-11. Owning text:
  `specs/orchestration_playbook.md` §6d.)* A plan is a set of rungs. Each rung
  ends in a demo that a person sees and uses on production. A spec's slice
  table names the rung of each slice. The board holds one demo task for each
  rung, with the tag `Demo`, and a `Rung N` tag on each slice. Rung 0 (a
  leak, data loss, a broken live feature, a dated owner gate) outranks the
  ladder. R10 binds where the ladder is on, which is the default. A
  plan-driven project, or a project that turns the ladder off, follows its own
  style (D211 point 9). **Fence.** `tests/unit/test_playbook_ladder.py` (LAD-1,
  task 2888) fences the playbook half. The spec half is advisory: the
  spec-auditor checks the rung column.

---

## 2. The dispatch board

This section is an index of the workstreams, not their state (D118). Metorite holds the status, the priority, the owner and the order of each item. `scripts/board.py` reads the rows of §2.1 and §2.2.

### 2.0 Roadmap

The core function brief sets the phases (D119). Customer zero comes first inside Phase 1.

⚠️ **D211 (2026-11-11) sets the order of work inside each milestone.** Each app project climbs its own ladder of rungs, and each rung ends in a demo. AI Studio and the MCP climb first, and the other apps follow (task 2885). The milestones below stay as the company's dates. The critical path below still names the rung 0 work.

⚠️ **D190 (2026-11-07) sets the order of work.** The M0 items and the cheap isolation fixes go first: steps 1 and 4 of the critical path below. Studio and the package host (lane L7) continue beside them. M2 has no date. The owner sets the date of the first paying customer after the main components of Metorite are built.

| Milestone | Phase | Date | Meaning |
|---|---|---|---|
| **M0** | Phase 1, weeks 1 to 3 | about 17 Nov 2026 | Customer zero uses Metorite every day: Fracktal and Shaurrya Tele. The backups are safe. |
| **M1** | Phase 1, the rest | December 2026 | Pilot-ready. Brief tasks 1 to 7 are done, the isolation tests pass, and a second organization is safe. |
| **M2** | Phase 2 | no date (D190.2) | The first paid customer. Brief tasks 8 to 15 and the money path. |
| **M3** | Phase 2 operations | 31 March 2027, if the brief needs it | Restore, compliance and observability. An item that is not on the brief moves to Phase 3. |
| **M4** | Phase 3 | after Phase 2 | The UX System, Writing Help, MCP data parity and Notes. Studio and Workflows left M4 on 2026-10-31 (D141, WS-STU). |

⚠️ **Timing.** Ten six-week pilots must complete in December, so they start by mid-November. Phase 1 has about three weeks of build time before the first pilot. **Ten pilots are ten organizations.** Tenant isolation (M1) lands before the first pilot outside customer zero (D119.5).

**The critical path** to a safe, then paying, second organization:

1. **Customer zero safe and working** (M0, P0): H-259, BO-23b, M0.4, the chat flag, H-163, H-373, H-120, H-326 and CZ-DEWIN-1.
2. **The shared job queue**: BR-1a. Every brief task runs on it, so build it first and small.
3. **Issue reporting and the Get started checklist** before the pilots: IR-0 to IR-3 and OB-1. Help follows in M1: HLP-1 to HLP-3.
4. **The cheap isolation fixes** (M1, P0): H-249, H-201 and AX-0. On 2026-11-04, H-312 closed its five reads and H-334 closed the owner check. H-334b (task 1692, 2026-11-05) closed its three list reads. H-334c (task 1812, 2026-11-06) closed the self reads and `_display_labels`. H-334d (task 1990, 2026-11-07) closed the pair set and fenced the self readers. AX-0 (D129, task 808, built 2026-11-21) withholds the host shell tools from personal agents.
5. **The isolation spine**: H2, then H3.2 (D120), then H3 in a maintenance window. H4, H5 and H6 run beside it.
6. **The owner answers**: WS-40-Q (D121) and H3.2 (D120). Both gate P0 work.
7. **Branch protection**: WS-38a, then WS-5a and WS-38b.
8. **Secrets**: H-97, H-207 and H-3, then WS-24b.
9. **Enforce the designed controls** (brief tasks 6 and 7): WS-1e, WS-3, BH-3, BH-4, BR-6a to BR-6c, BR-7a and WS-40. Agent code runs in a sandbox: D130 answers SBX-0, so SBX-1 of `specs/agent_sandbox.md` is next.
10. **The daily promise** (brief tasks 2, 4 and 5): BR-4, BR-2a to BR-2d, BR-5 and WS-58. The brief reads across every app, so fast retrieval comes with it: KG-1 to KG-3 (D128). The brief runs unattended, so AUTO-2 makes each run happen at most once.
11. **Email and calendar out of preview** (brief task 3): E-05, E-09, E-11, E-07, WS-21-P4 and CE-0.
12. **A real second organization**: MT-1j-exec provisions it and runs the smoke. E-58 and BR-14 follow.
13. **Pay** (Phase 2): H-14, the rate card and the spend gate (D123), SC-5, H-292 and H-287. WS-PLN holds the offer, its slices and the launch gate (D152).
14. **The Phase 2 brief tasks**: BR-10, BR-11, BR-12, BR-9, BR-8, BR-13 and BR-15.
15. **Project alignment and the proactive agent** (M2, D160 and D161): the order is in `specs/project_alignment.md` §10 and `specs/proactive_agent.md` §9. H-328 comes first for any second org.

**The full item list is in Metorite**, in the HathiLabs project Metorite, under the epics that §2.1 names.

### 2.1 Workstreams

One row for each workstream. State: 🟢 active, 🟡 gated or ⏸ after Phase 2, then the milestone. The last column names the next P0 or P1 plan ID. A workstream with no P0 or P1 item names its next item.

| WS | Workstream | State | Owning spec | Gates · next |
|---|---|---|---|---|
| WS-CZ | **Customer Zero**: Fracktal and Shaurrya Tele (DEWiN) | 🟢 active · M0 | none yet | Metorite: epic 519 (Metorite Application) · next H-259, BO-23b, CP-8-act, H-326 |
| WS-TS | **Tenancy and Security**: a second organization is safe | 🟢 active · M1 | `specs/saas_multitenancy.md` · `specs/saas_multitenancy_handover.md` | Metorite: epic 520 · gates H3.2 (D120) and WS-40-Q (D121) · H6a done 2026-10-29 (parity fence, H3.3 enacted) · H-312 five `user_settings` reads built 2026-11-04 (the other `:uid` statements wait on H-104, task 1646) · AX-0 built 2026-11-21 (task 808, D129) · next H-249, H2 |
| WS-CM | **Console and Money**: seats, credits, invoices | 🟡 gated · M2 | `specs/customer_console.md` | Metorite: epic 478 (Billing & Accounts) · gates H-14 and the rate card (D123) · WS-PLN holds the new offer (D152) · next H-170, CP-10 |
| WS-TO | **Trust and Operations**: enforced controls, restore, compliance | 🟢 active · M1 | `specs/box_hardening.md` | Metorite: epic 521 (Platform & CI/CD) · SBX-0 decided (D130, `specs/agent_sandbox.md`) · next WS-1e, WS-3, BH-3 with SBX-1, the WS-37 spec (D119.4) |
| WS-PL | **Platform and CI**: delivery, staging, branch protection | 🟢 active · M1 | `specs/development_and_delivery_framework.md` · the local loop LD-7 to LD-10: `specs/engineering_practice.md` §1.3 (D145) | Metorite: project Platform & CI/CD, and epic 1100 in Developer Workflow · next LD-8c (the backup verify fails each night), LD-8a, LD-8b, LD-9, LD-10, then WS-38a, WS-38e, WS-5a |
| WS-PT | **Projects and Tasks** | 🟢 active · M1 | `specs/project_management_app.md` · `specs/one_projects_app.md` | Metorite: project Projects/Tasks App · D170 (the inbox holds captures), D172 (the task card), D181 (one record card: `specs/one_record_card.md`, ORC-2 and ORC-3) · `one_projects_app.md` §9b and §9c: the phone (epic 1500), the inbox, Undo, select many, the archive · next MOB-1 and INB-1 (in build), then UNDO-1, SEL-1, MOB-2 · H-257, H-387 |
| WS-CAL | **Calendar**: events, reminders, external sync | 🟢 active · M1 | `specs/calendar_focus_os.md` · `specs/calendar_events_reminders.md` | Metorite: project Calendar App · CE-0 decided (D138, 2026-10-29) · RE-9b BUILT 2026-10-31 (migration 318). Not dark: it sends wherever `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS` are on (production: both on) · CE-4 BUILT, dark (2026-10-31, migration 331, `CALENDAR_EVENTS` off) · next CE-1, CE-3, CE-5, then CE-10 with CE-11 |
| WS-PP | **People and Profile** | 🟢 active · M1 | `specs/people_center_app.md` | Metorite: project My Profile · next E-58 |
| WS-EM | **Email** | 🟢 active · M0 | `specs/email_app_master_plan.md` · `specs/shared_mailbox.md` | Metorite: project My Email · Gmail in test mode (D122.4) · next E-05, E-09, E-11 |
| WS-CRM | **CRM**: native mode, the Zoho mirror, and the cutover from one to the other | 🟢 active · M1 | `specs/crm_platform.md` | Metorite: epic 477, cutover sub-epic CRM-Z10 · CRM-Z10f decided (D133) · next H-333, CRM-Z10a to Z10e (the switch, owner ask 2026-10-28), CRM-U13, the whole-app UX batch, H-366· CRM-M, the CRM you talk to: `specs/crm_conversational.md` (D164 to D166), epic #1429, CRM-M1 (Change history, #1431) PR 1 merged (2026-11-04, migration 341). Next CRM-M1 PR 2 · D181, one record card: `specs/one_record_card.md`, ORC-1 (#1834) · CRM-SIG, customer signals: `specs/crm_conversational.md` §14, epic task 2430, slices in tasks 2435 to 2441 (spec only) |
| WS-WA | **WhatsApp** | 🟡 gated · M2 | `specs/whatsapp_message_manager.md` · `specs/whatsapp_assistant_channel.md` | Metorite: epic 476 · D115 freeze, lifted for brief task 8 (D122.3) and for WA-C4a/b (task 664) · next BR-8a, E-20 (WA-C4a/b built dark, flip in 6694) · CH-TEAM, Mira in team channels: `specs/whatsapp_assistant_channel.md` §19, epic 2431, tasks 2442 to 2447 (1a built. D115 binds the WhatsApp parts) · Nudges: `specs/proactive_reach.md` §20, epic 7150 · D205.3: the direction is bots, see WS-WB, and the inbox of `whatsapp_message_manager.md` is on hold · Team chats and Connect WhatsApp: `specs/team_chats.md` (D271, D272, D286, task 6218) |
| WS-KB | **Knowledge** | 🟢 active · M2 | `specs/knowledge_base.md` · `specs/knowledge_curation.md` | Metorite: project Knowledge · no P0 or P1 · next H-401, KC-1 |
| WS-KG | **Knowledge graph and retrieval**: one graph over every app, for Mira and the MCP | 🟢 active · M1 | `specs/knowledge_graph.md` · `specs/knowledge_base.md` §20 · `specs/company_context.md` | Metorite: epic 783 (Knowledge) · D128, D132, D235, D236 · rungs under task 4150, cohesion map in `specs/building_blocks.md` §10 · next KG-6, KG-21, KG-22 |
| WS-MCP | **MCP, external agents and agent coordination**: every app over the MCP, and many agents on one board | 🟢 active · M2 | `specs/external_agent_access.md` · `specs/agent_coordination.md` (D140, D183, D186) · `specs/orchestration_playbook.md` (D186) | Metorite: epics 321 (coordination, D135 and D140), 354 (MCP gaps) and 495 (parity, D124 and D136, M3) · MCP-P1a built dark 2026-10-30 (`external_agent_access.md` §19) · next tasks 1045 and 1054, SW-4, SW-10b (the sweep on staging first), then SW-29a and SW-30a, and MCP-P1b and MCP-P2a · P9 planned 2026-11-06 (D183, SW-44 to SW-63, task 1874) |
| WS-STU | **AI Studio**: skills, workflows and apps that a company builds | 🟢 active · started 2026-10-31 (D141) · Stage 1 in M1, Stage 2 in M2 (D146) | `specs/ai_studio.md` · `specs/app_store.md` (D259) | Metorite: project "AI Studio", epic 491 · D127, D139, D141, D146, D193, D202 · the epics hold the plan and the state: 491 (all stages), 5271 (STU-ONE) and 5554 (the reference apps) · finish line of Stage 2: K3 |
| WS-PKG | **Package host**: every app is a package, and Metorite reshapes itself around the organization and the person | 🟢 active · started 2026-11-01 (D147) · M1 | `specs/package_host.md` | Metorite: project "Package Host", epic 1234 · D89, D127, D136, D141, D146, D147 · Studio H1, H2, J2, J3 and M1 run on this registry · the spec header holds the state of each slice · next PKG-14b (task 2321) |
| WS-WEB | **Web research**: search, read any page or file, crawl, browse and research jobs for Mira, on open-source parts | 🟢 active · started 2026-11-01 (D148) · M1 | `specs/web_research.md` | Metorite: project "Agent Tooling", epic 1235 · D85, D117, D139, D148 · WS-43 CA-4 (task 1032) calls this service · gates WEB-Q1 (SearXNG) for WEB-5. The spec holds the state of each slice. Next WEB-7b, WEB-8, or WEB-5 (waits on WEB-Q1) |
| WS-CIV | **CI velocity**: each PR runs the tests its diff can affect, and `main` runs the full suite in batches after the merge. No merge queue (D-2026-10-16 stays) | 🟢 active · started 2026-11-04 (D176) | `specs/ci_velocity.md` | Metorite: project "Developer Workflow", epic 1628, slices CIV-1 to CIV-9 = tasks 1629 to 1637 · CIV-1 (outside contributors need approval) done 2026-11-04 · CIV-4 is HIGH (deploy path) · CIV-13 (task 1721, D178, HIGH): the home box starts the 21:30 release, built 2026-11-05 · CIV-21 (task 2210, D194, HIGH): production releases three times a day, at 05:30, 13:30 and 21:30 UTC, built 2026-11-07 |
| WS-ALN | **Project alignment**: Metorite knows the project of each task, checks work against the project's accepted rules, and asks a person and the lead when work deviates | 🟢 active · started 2026-11-02 (D160) · M2 | `specs/project_alignment.md` | Metorite: project "Projects/Tasks App", epic 1368 · reports to WS-PT · D75, D100, D104, D140, D160 and workflows G5 · the owner answered ALN-Q1 to ALN-Q5 on 2026-11-06 (D192, `project_alignment.md` §14) · ALN-0 is this spec · ALN-1 (durable trigger) built dark: `ALIGN_JOBS_ORGS` empty, the handler a stub · ALN-2a built (migration 332, backend and chat tools, dark behind `DECISIONS_ORGS`) · ALN-4 (pin: migration 339, routes and chat tools, no UI) built dark behind `AUTHORITY_PINS_ORGS` · ALN-5a (project rules: rows on the SW-31a store, migration 343, routes, no UI, no chat tool) built dark behind `PROJECT_RULES_ORGS` · next ALN-2b, ALN-4b, AUTO-7b and ALN-5b, then ALN-6, ALN-7 |
| WS-AUTO | **Proactive agent**: Mira acts for each person without being asked, within limits that the person sees | 🟢 active · started 2026-11-02 (D161) · M2 | `specs/proactive_agent.md` | Metorite: project "Automations", epic 807 · D103, D124, D131, D161 and workflows G5 · AUTO-2 first slice, AUTO-3 (D131) and AUTO-7a are merged · AUTO-7b is built, dark behind `AUTO_PARK_ORGS`, in review (task 1411) · the owner answered AUTO-Q1 on 2026-11-06 (D192, `proactive_agent.md` §12) · H-328 parts (a) and (b) are merged, and part (c) is open · AUTO-8a is built, dark behind `HEADLESS_TURN_ORGS`, with no production caller (task 1392) · AUTO-8b-1 is merged (task 2194) · next AUTO-8b-2a (task 3080), with 8b-2b to 8b-2d (tasks 3081 to 3083) after it, then AUTO-6, then AUTO-1, AUTO-4, AUTO-5, AUTO-9, AUTO-10 · **Prepared work** (D262): `specs/proactive_agent.md` §13, epic PW in Proactive Intelligence, and the Company map in §13.10 |
| WS-PJP | **Plan with Metorite**: the AI plans projects with the member. It finds the critical path, the critical chain and its buffer, the constraint and the risks, proposes the stages that fit the work, and shows three or more changes on one card | 🟢 active · started 2026-11-02 (D168) · M2 | `specs/project_planning.md` | Metorite: project "Projects/Tasks App", epic 1476 · reports to WS-PT · D99, D145, D168 · PJP-0 is this spec · next PJP-1 (pills and swatches), PJP-2 (no hand-off to projects-assistant) and PJP-4 in parallel · PJP-2 needs the owner's `TOOL_PACKS` line before its release |
| WS-AP | **Waiting**: one list of every agent, approval and person that waits on a member, and of every person the member waits on | 🟢 active · started 2026-11-06 · M2 | `specs/waiting_on_me.md` | Metorite: project "Proactive Intelligence", epic 1615 · D12, D87, D103, D124, D171 and ALN-Q5 · AP-0 is this spec (task 1855) · owner, 2026-11-06: accepted AP-Q1 to AP-Q8, and at 10:33 UTC answered AP-Q10: a person of the circle only (AP-16) · AP-1a (task 1616) merged dark. AP-1b: the owner chose the run's member only (2026-11-06, task 1616), and the spec holds D1 to D10 · AP-8a (task 1858) merged dark, migration 359 · AP-8b is NO-GO until the spec answers B4 to B6 of §8 · AP-2a (task 1617) merged dark: `/waiting` as a `preview` pane. Its `/approvals` part waits on AP-Q12, and AP-Q13 closed on 2026-12-01 and AP-Q14 is open (spec §13). AP-2b is task 2000 and AP-2c is task 2001 · AP-15 (task 1875) routes a wait that no person owns |
| WS-MDC | **My Day command centre**: capture, plan, start, focus and close the day from My Day, joined with Calendar and Projects | 🟢 active · started 2026-11-07 · M2 | `specs/my_day_command_centre.md` | Metorite: project "Calendar App", epic 1946 · D12, D89, D101, D170, D171 and D188 (D-MD-1 to D-MD-9) · CC-0 is this spec (task 1967) · next CC-1 (task 1968), CC-2 (task 1969) and CC-4 (task 1971) in parallel · CC-11 (task 1973) waits on PR 1789 |
| WS-CO | **Chat organization**: topics, picking up a chat, one search, and the full-screen chat | 🟢 active · started 2026-11-02 (D162, D163) · M1 | `specs/chat_organization.md` · `specs/artifact_management.md` §6.0 | CO-0 built (PR 1607). CO-11, the pin, built and dark behind `CHAT_PIN_ORGS` (task 3510). Epic task 3495, with the ladder in §11.1. Next: rung 1, CO-10 (task 3509), an owner flip. §15 to §20 (task 3491) stay PROPOSED |
| WS-PLN | **Seat plans**: seat tiers with an AI allowance, mixed tiers, individual mode, the upgrade to a team, and global sales from day 1 | 🟡 gated · D152 · M2 | `specs/seat_plans.md` | Metorite: project "Billing & Accounts", epic 1273 · D19, D49, D66, D67, D108, D123, D152 · gates PLN-Q6, PLN-Q7, task 524 · next PLN-6, PLN-20, PLN-42 |
| WS-UX | **UX System**: the one look, the action contract and the motion vocabulary | 🟢 active · M1 | `workbench/control_plane/DESIGN_SYSTEM.md` (§4b, §11, §12) · `specs/glass_look.md` (phase GL, D143) | Metorite: epic 492, sub-epic UX-D, task 1125 (GL) · UI-G1 is built · GL: glass is the only look (D149), live since 2026-10-31. Next GL-Z2, GL-5 and GL-6 · then UXD-1 to UXD-3 (the silent failures), then UXD-5 and UXD-6 (D119.3) |
| WS-WH | **Writing Help** | ⏸ after Phase 2 · M4 | none yet | Metorite: epic 493 · next WA-1 |
| WS-CHAT | **AI chat**: Mira, the one assistant | 🟢 active · M1 | `specs/one_assistant_context.md` · `specs/chat_first_surface.md` · `specs/chat_failure_modes.md` (the hardening ladder, epic 2978, HRD-0 to HRD-19) | Metorite: project AI Chat Interface, epic 470 · a parallel session owns it · next #469 with BR-5, #471, WS-58, SUB-1 (the sub-agent policy for OA-9) |
| WS-PRE | **Preview apps**: Notes, Meetings, Dashboard | ⏸ after Phase 2 · M4 | `specs/note_taker_app.md` · `specs/meeting_bot_platform_plan.md` | Metorite: epic 494 · next E-28, E-25 |
| WS-DOC | **Docs and repo cleanup** | 🟢 active · M1 | none yet | Metorite: epic 522 (Developer Workflow) · next DOC-1, DOC-2 |
| WS-BRIEF | **Core brief**: brief tasks with no earlier plan line | 🟢 active · M1 | `specs/core_brief.md` (ACTIVE) | Metorite: epics 479 (Proactive Intelligence) and 480 (Secrets & Security), connectors in epic 481, automations in sub-epic AUTO of epic 479 · gate AUTO-3 (the trust ladder) · BR-1a built, dark (`JOB_QUEUE`, `docs/job_queue.md`) · AUTO-2 built, dark (`UNATTENDED_LEDGER`, `docs/job_queue.md` §9) · BR-4 slice 1 built: migration 315 and `gateway/brief/store.py`, with no producer · BR-2a-2 slice 1 built, dark (`BRIEF_COMPOSE`) · BR-2c-1, BR-2c-2, BR-4b, BR-2d, BR-7a, BR-5 slices 1 and 2a built (dark where a flag exists) · next BR-2b, BR-5 slice 2b, BR-7b-1 (task 2171) |
| WS-IR | **Issue Reporting** | 🟢 active · M0 | The store and the fingerprint: `specs/tool_failure_log.md` (D225). The rest: none yet | Metorite: epic 475 (Observability & Alerts) · D126 · next IR-0, IR-1, IR-2 |
| WS-OB | **Onboarding and Help** | 🟢 active · M1 | `specs/onboarding.md` (D150, D153). OB-8: `specs/calendar_events_reminders.md` §10.4 | Metorite: Onboarding project, epic 669 · OB-0 (the founder's welcome closes at once) and OB-0b (a new founder lands with no apps, HIGH) MERGED 2026-11-02 · next OB-0c, OB-0d, OB-1a, OB-1b, OB-4, OB-10, OB-24 · AI-led layer: epic 1351, `specs/onboarding.md` §12, D153 · The guide (tour, Show me, practice): `specs/assistant_guide.md`, D167, epic 1451, next GD-1 to GD-5 · The buddy (the hello, then Reach's chat channel, mark, pop and pause): D177, epic 1693, `specs/onboarding.md` §13 and `specs/proactive_reach.md` §19, next BUD-1 · HLP-1, ADM-1. OB-8 (the chat push prompt) BUILT 2026-10-30, dark |
| WS-BB | **Building blocks**: the product shape, the seams and the rule that a vertical is a preset over core blocks | 🟢 active · M1 | `specs/building_blocks.md` (D205) | Read it before a new table, registry, manifest, queue or engine · D205 points 5 to 10 decided 2026-11-11 (task 2816) |
| WS-LL | **Learning loop**: each week Metorite reviews the agent sessions and the plan, learns, and changes the harness | 🟢 active · M2 | `specs/orchestration_playbook.md` §6c, §7a | Metorite: epic 2624 (MCP & External Agents), LL-0 to LL-13 = tasks 2625 to 2639 · until LL-3 ships a person runs the review each Monday |
| WS-KIT | **Agent kit**: one neutral core and a pack for each coding agent (Claude Code, Codex, Copilot, Gemini) | 🟢 active · M2 | `specs/orchestration_playbook.md` §6a, §6b | Metorite: epic 2547, KIT-0 to KIT-9 · next KIT-0 (task 2548) |
| WS-RC | **Rich email composer**: formatting, tables, images, and a faithful send | 🟢 active · M1 | `specs/email_app_master_plan.md`, new section (RC-0, task 2641) | Metorite: epic 2640 (My Email), RC-0 to RC-8 = tasks 2641 to 2649 |
| WS-WB | **WhatsApp bots**: a company's own number, with bots for customers, the team and scheduling (D205.3) | 🟢 active · M2 | `specs/whatsapp_bots.md` (WB-0, task 2651) · base `specs/whatsapp_assistant_channel.md` | Metorite: epic 2650 (WhatsApp) · D205.6 and D205.8 decided, D206.1 · D115 lifted for the dark WS-WB build (2026-11-30) · WB-1a to WB-1c, WB-45 built dark (`WHATSAPP_BOTS_ORGS` owner-only, §6 D4) · next WB-5, WB-1d (tasks 2656, 4636) · owner gate: task 666 (Meta Tech Provider review) |
| WS-BK | **Booking**: a guest books a person's free time and pays the company (D205.2) | 🟢 active · M2 | `specs/calendar_events_reminders.md` §13 (BK-0, task 2676) | Metorite: epic 2675 (Calendar App), rows BK-1 to BK-8 in §13.10 · payments through task 1515 |
| WS-KS | **Knowledge everywhere**: one shared read seam, a home article for each project, media, and MCP access with review | 🟢 active · M2 | `specs/knowledge_shared.md`, planned (KS-0, task 2714) | Metorite: epic 2713 (Knowledge), KS-0 to KS-16 = tasks 2714 to 2730 · D205.10 decided, D206.3 |
| WS-CX | **CRM complete**: quotes, forecast, automation, AI on every part, the CRM through the MCP (D205.4) | 🟢 active · M2 | `specs/crm_complete.md`, planned (CRX-0, task 2733) · base `specs/crm_platform.md` | Metorite: epic 2732 (CRM), slices CRX-n · D205.5 and D205.7 decided, D206.4 · the Zoho cutover (tasks 806, 803) stays first |
| WS-HX | **App harness**: setup items, nudges, insights and agent prompts declared in the app manifest | 🟢 active · M2 | contribution points in `specs/package_host.md`, planned (HX-0, task 2762) | Metorite: epic 2757 (Proactive Intelligence), HX-0 to HX-7 = tasks 2762 to 2769 · extends My Day, Reach and setup health, never a second engine |
| WS-CH | **CRM sales harness**: nudges, insights, the setup coach and agent skills for the CRM | 🟢 active · M2 | `specs/crm_complete.md`, planned (SLH-0, task 2770) | Metorite: epic 2758 (CRM), slices SLH-n · waits on WS-HX |
| WS-MIR | **CRM mirror and connectors**: HubSpot, Salesforce, Pipedrive, Zoho and files, with AI mapping | 🟢 active · M2 | `specs/crm_connectors.md` (MIR-0, task 4700) | Metorite: epic 2790 (CRM) · Salesforce first (owner ask, 2026-12-01): rung 1 is MIR-1a, MIR-1b, MIR-2, MIR-12, MIR-4 = tasks 4705, 4706, 4710, 4708, 4709 · the Zoho cutover stays first |
| WS-MKT | **App marketplace**: a company installs ready apps, customizes them with an overlay, and keeps getting updates through a three-way merge | 🟢 active · M3 | `specs/app_marketplace.md` (MKT-0, task 2820) · base `specs/package_host.md` | Metorite: epic 2818 (Package Host), MKT-0 to MKT-15 · D207 |
| WS-OPS | **Operations apps**: inventory, procurement, BOM, production, MRP, shop floor, quality, maintenance, costing, dispatch and operational accounting, as AI Studio apps | 🟢 active · M3 | `specs/operations_apps.md`, written (OPM-0, task 2824) · base `specs/ai_studio.md` K3, K4 | Metorite: epic 2819 (AI Studio), OPM-0 to OPM-17 · D207.5, D207.6 · pilot Fracktal (owner act) |
| WS-AGA | **Agents: the member view**: a section of the Agents panel in Projects, with an honest cost and the D12 visibility. No new pane | 🟢 active · M2 | `specs/agents_view.md` (AGA-1) | Metorite: epic 2103 (MCP & External Agents), AGA-1 to AGA-18 = tasks 2104 to 2121 except AGA-3 and AGA-4 (no task yet) · D204.5 · AGA-1, 5 to 10 are MCP Rung 3 (demo task 2897) · next AGA-5, AGA-6 |
| WS-LAD | **The gratification ladder**: the default way to plan, in the playbook, the Projects planning AI, `get_plan` and `my_work` (D211) | 🟢 active · M1 | `specs/orchestration_playbook.md` §6d | Metorite: epic 2887 (Projects/Tasks App), LAD-1 = task 2888 (MCP), LAD-2 to LAD-4 = tasks 2889 to 2891 · replan task 2885 |
| WS-CON | **Company content**: Metorite files, reads and reuses what a member drops in the chat, in decks and reports in the company's own style (D216) | 🟢 active · M2 | `specs/company_context.md` §16 | Metorite: epic 3039 (Knowledge), CON-0 to CON-5 = tasks 3040 to 3045, AM-7 = task 206, demos 3046 to 3048 · flag `COMPANY_CONTENT_ORGS`, default empty |
| WS-OTW | **One-time workflows**: ask someone, wait for the one answer, run once to propose the record updates, then retire (D214) | 🟢 active · M2 | `specs/workflows_app.md` §14 | Metorite: epic 3010 (AI Studio), OTW-0 to OTW-10 = tasks 3011 to 3021, demos 3022 to 3024 · flag `ONE_TIME_WORKFLOWS_ORGS`, default empty |
| WS-FIND | **Find anything**: one search engine with near names, related records, past chats and an honest zero, as the chat's find tools (owner ask, 2026-11-14) | 🟢 active · M1 | `specs/find_engine.md` · `specs/knowledge_base.md` §20 | Metorite: epic 3232 (AI Chat Interface), FIND-0 = task 3233, rung 1 demo = task 3234 · in flight: KR-ZERO (2974), HRD-18a (2997) · next FIND-1, HRD-4 (2983), FIND-2, then HRD-18b (3226) and FIND-3 · D-FIND-1 to D-FIND-8 wait for the owner |
| WS-CSY | **Connected systems in chat**: the chat knows what each connected MCP server holds, keeps it in reach beside mail, and reads it with no card (owner ask, 2026-11-15) | 🟢 active · M1 | `specs/chat_connected_systems.md` · `specs/agent_architecture.md` §12.2 WS-8c | Metorite: epic 3390 (AI Chat Interface), CSY-0 = task 3391, rung 0 = task 3399 (owner act), rung 1 demo = task 3396 · built: CSY-1, CSY-2, CSY-3 (scripted eval), CSY-5, CSY-6, CSY-7 (description), CSY-8, CSY-10 · CSY-4 (3403) built dark behind `MCP_MAIL_PRECEDENCE_ORGS`, an owner-only flag · next demo 3396 and CSY-9 (3409) · the owner said yes to D-CSY-2 on 2026-11-20, and D-CSY-4 is open |
| WS-TOF | **Tools on the fly**: the chat saves, finds, repairs and shares chains of existing actions, and a tool failure becomes one task (D224, D225) | 🟢 active · M1 | `specs/agent_sandbox.md` §0b · `specs/tool_failure_log.md` (ACTIVE 2026-11-18) | Metorite: epic 3393 (AI Chat Interface), TOF-2a = task 3416, rung 2 demo = task 3417 · TOF-Q1 to TOF-Q4 answered 2026-11-18 · next TOF-2b to TOF-2e |
| WS-SEM | **The semantic model**: one way for the chat to read any large data source, the CRM first, then a connection profiled at connect time (owner ask, 2026-11-17) | 🟢 active (accepted parts) · M2 | `specs/semantic_model.md` · `specs/crm_platform.md` §18.13 to §18.16 · `specs/chat_connected_systems.md` | Metorite: epic 3731 (CRM epic 3689) · CI rung 3 = task 4166 · rung 1 maps to CRM-Q34 (§10.3) · D-SEM answered by the owner (D226) · order (task 4964): first SEM-14 and SEM-15, which give the profiler its reader. SEM-VM runs before any D247 flag. Then the rows of §15.9 and §16.2 |
| WS-ONT | **The company model (ontology)**: one model of each company, built with its members by role, that finds and forecasts risks and opportunities across functions (owner ask, 2026-12-05) | 🟢 active · ONT-1a built | `specs/company_model.md` · base `specs/semantic_model.md`, `specs/knowledge_graph.md` §13, `specs/building_blocks.md` §10 | Metorite: project "Company Model (Ontology)", epic 5304, ONT-0 = task 5311, demos 5305 to 5310, slices 5311 to 5346 · D257 (owner confirmed 2026-12-06) · order: ONT-1a starts now, beside CI rung 2 (D276, 2026-12-28), in the place of CI rung 3 · D263 (2026-12-09): money measures, §3.9, FIN-1 to FIN-5 = tasks 5820 to 5824, demo 5825 · D281: rung 3 and 4 designs |
| WS-CT | **Contacts from mail**: the chat finds the people a member writes to by name, a People view in Email, then a Contacts app (owner ask, 2026-11-17) | 🟢 active · M1 | `specs/contacts.md` | Metorite: epic 3591 (My Email) · in build: CT-1 (3602) · next CT-2 (3607), then CT-3 (3608) and CT-4 (3609, rung 2 demo) · Q1 to Q3 wait for the owner |
| WS-MIQ | **Mail intelligence**: find anything in a large mailbox, files included, and know each customer from the member's own mail (owner ask, 2026-12-08) | 🟢 active · rungs 1 and 2, the slices are in the spec §9 | `specs/mail_intelligence.md` · base `specs/email_app_master_plan.md` §13, `specs/knowledge_graph.md`, `specs/semantic_model.md` §15 | Metorite: epic 5650 (My Email), MIQ-0 = task 5651, demos 5652 and 5653, slices 5654 to 5665 · rung 1 first: 5643, 5644, 5648 · Q-MIQ-1 to Q-MIQ-4 wait for the owner |
| WS-TKT | **Tickets and queues**: a support queue on the one task store, fed by chat, a shared mailbox, a workflow and a Studio app, with a round-robin rule over a team (owner ask, 2026-11-16) | 🟢 active · M2 | `specs/ticket_queues.md` · `specs/project_management_app.md` §9.1 | Metorite: epic 2202 (Projects/Tasks App), TKT-0 = task 3492, TKT-1 to TKT-14 = tasks 3518 to 3531, demos 3532 to 3535 |
| WS-PPL | **People intelligence**: goals with measures, evidence of work, scorecards and reviews (D240) | 🟢 active · M3 | `specs/people_intelligence.md` | epic 3872 · PPL-A1 to A7 = tasks 3873 to 3879 |
| WS-SF | **Software factory**: report to live on one task store (D237) | 🟢 active · M2 | `specs/software_factory.md` | epic 4305 |
| WS-SND | **Sound cues**: a few tasteful sounds for an email sent or arrived, the agent needs me, new in My Day, and a reminder (D210) | 🟢 active · M2 | `workbench/control_plane/DESIGN_SYSTEM.md` §4c and `specs/proactive_reach.md` §8.4, planned (SND-0, task 2864) | Metorite: epic 2862 (My Day), SND-P to SND-7 = tasks 2863 to 2872 · flag `NEXT_PUBLIC_SOUND_CUES`, default OFF |
| WS-FO | **Front office apps** (D241) | 🟢 active · M2 | `specs/front_office_apps.md` | epic 4425 · task 4414 |
| WS-DATA | **Datasets**: rows never pass through the model. The platform fetches every page of a connection into a short-lived dataset, queries it with the one grammar, and writes the file (owner ask, 2026-12-06) | 🟢 active · M1 | `specs/datasets.md` · `specs/api_connections.md` §2.15 · `specs/one_assistant_context.md` §7.2 | Metorite: epic 5398 (DATA-0). The slices are its subtasks, with one `Demo` task for each rung · builds on 5396 (API-10c-P) and 5399 (SBX-PROD-6a′) · flag `DATASETS_ORGS`, default empty · DATA-2a, 2b, 2c, 2d, 2e, 2g and the texts of 2f are built dark · next the measurement of 2f (task 5532), DATA-1a |
| WS-SGN | **Sign-in and joining**: a person signs in and lands in the right company, on Metorite and on Aroh (Ishaan's ask, 2026-12-23) | 🟢 active (SGN-1 to SGN-8) · M1 | `specs/signin_and_joining.md` | Metorite: SGN-1 to 3 = tasks 6614 to 6616, SGN-4a, 4b and 4c = tasks 6944 to 6946 (each built dark), SGN-6 = task 6619 (built, no flag), SGN-7 = task 6620 (built dark), SGN-8 = task 6621 (built dark), plan = task 6610 · flags `SIGNIN_LANDING_ENABLED`, `DOMAIN_JOIN_ORGS`, `SEAT_WAITING_ORGS` and `OPERATOR_PROVISION_BOTH_PLANES`, default OFF · the owner answered Q1, Q2, Q3 and Q5 · next: SGN-4d = task 6947 · SGN-9 waits for Q4 |

### 2.2 Earlier rows (WS-0 to WS-67)

These are the rows of the board before D118. Each row keeps its ID, so a spec that cites `WS-31` still resolves. State: ✅ done, 🟢 open, ⏸ parked or ⛔ withdrawn. The last column names the workstream that holds the work now.

| WS | Workstream | State | Owning spec | Gates · next |
|---|---|---|---|---|
| WS-0 | Documentation remediation (the old §5) | ✅ done | none | now in WS-DOC |
| WS-1 | Action Broker truth and completion (BO-1) | 🟢 open | `specs/waiting_on_me.md` §8 | now in WS-TO (WS-1e) |
| WS-2 | Secrets (BO-8): rotate, purge, fail closed | 🟢 open | `docs/secrets_drop.md` §6 (the startup check) | now in WS-TS (WS-2d) · 574: shadow |
| WS-3 | Isolation ladder (BO-7, HH-6, T0 to T2) | 🟢 open | `specs/permissions_sandbox_b6.md` §P5 | now in WS-TO (WS-3a, WS-3b) |
| WS-4 | Event-bus consumer and durable queue (BO-20) | 🟢 open | none, the BO checklist is in git | now in WS-BRIEF (BR-1a) |
| WS-5 | CI gates real (BO-17, BO-18) | 🟢 open | none, the BO checklist is in git | now in WS-PL (WS-5a) |
| WS-6 | Observability wiring and attribution (BO-5) | 🟢 open | `specs/observability_e2.md` §7 | now in WS-TO |
| WS-7 | Memory activation and search (BO-21, BO-22) | 🟢 open | `specs/llm_caching_memory.md` (2026-10-29: Mem0 and Graphiti retire after KG-6 per D132, so read its Mem0 parts as RETIRED) | now in WS-CHAT |
| WS-8 | Agent architecture A0 to C | 🟢 open | `specs/agent_architecture.md` §12.2 | now in WS-CHAT |
| WS-9 | Memory tiers 3b, 3c and 4 | 🟢 open | `specs/memory_architecture.md` §9 (re-scoped 2026-10-29 by D132: Mem0 and Graphiti are not tiers, see its banner. Left: file-tier 3b and 4, and the 3c correction UX on the profile and org knowledge. If no slice survives, the row closes into WS-KG at KG-11) | now in WS-CHAT |
| WS-10 | Multiplayer remainder: S1 compartments | 🟢 open | `docs/multiplayer/memory-clearance.md` §7 (2026-10-29: compartments still hold under D132, but the Mem0 scopes in it are RETIRED) | now in WS-CHAT |
| WS-11 | Workflows slice 3: gallery, fan-in, loops | ⏸ parked | `specs/workflows_app.md` §8.3 | after Phase 2 (D119.3) · now in WS-STU (STU-2) |
| WS-12 | Framework uplift, Phase 4 only (D6) | 🟢 open | `specs/multi_agent_orchestration.md` | now in WS-CHAT |
| WS-13 | Centers B: groups become real | ⏸ parked | `specs/department_centers.md` | parked by D49 · now in WS-TS |
| WS-14 | Centers C: scoping deepens | ⏸ parked | `specs/department_centers.md` §3 | parked by D49 · now in WS-TS |
| WS-14a | Tenancy TV-1: the org_group slug-only joins | ✅ done | `specs/tenancy_and_visibility.md` §2 | absorbed by MT-1i · now in WS-TS |
| WS-15 | Centers D: dashboards and the Company Center | ⏸ parked | `specs/department_centers.md` | parked by D49 · now in WS-PRE |
| WS-16 | Centers E: AI budgets | ⏸ parked | `specs/department_centers.md` | parked by D49 · now in WS-CM |
| WS-17 | Email completion | 🟢 open | `specs/email_app_master_plan.md` | now in WS-EM |
| WS-18 | Tasks phase 3: weekly review, waiting-for | 🟢 open | `specs/task_manager_app.md` §13 | re-based by D53 · now in WS-PT |
| WS-19 | Notes and the meeting bot | ⏸ parked | `specs/note_taker_app.md` · `specs/meeting_bot_platform_plan.md` | after Phase 2 (D119.3) · now in WS-PRE |
| WS-20 | WhatsApp activation and remainder | ⏸ parked | `specs/whatsapp_message_manager.md` §11, §12 | D115 · now in WS-WA |
| WS-21 | Calendar F2 and F3 | 🟢 open | `specs/calendar_focus_os.md` §9 · `specs/calendar_timeboxing.md` §13 | re-homed by D54 · now in WS-CAL |
| WS-22 | draw.io | ⏸ parked | `specs/drawio_integration.md` | parked by the owner (D25.7) · no workstream |
| WS-23 | Skills registry and per-agent toggles | 🟢 open | `specs/skills_registry.md` | now in WS-STU |
| WS-24 | Colleague onboarding readiness | 🟢 open | `specs/colleague_onboarding.md` | now in WS-TS (WS-24b, WS-24c) |
| WS-25 | Deploy delivery path | 🟢 open | `specs/deploy_delivery_path.md` | now in WS-PL · WS-25d is in WS-CZ |
| WS-26 | CRM app: native CRM and Zoho retirement | ✅ done | `specs/crm_app.md` (the as-built record) | new work went to WS-53 · now in WS-CRM |
| WS-27 | Projects app: native PM | 🟢 open | `specs/project_management_app.md` §9.7 | now in WS-PT · WS-27bm chat cards: EAC (editable approval cards, planned 2026-11-16, task 2493, `projects_ai_chat.md` §32) |
| WS-28 | People Center: directory, org chart, assignment | ✅ done | `specs/people_center_app.md` | now in WS-PP |
| WS-29 | Multi-tenancy: Metorite sold to other companies | 🟢 open | `specs/saas_multitenancy.md` · `specs/saas_multitenancy_handover.md` | now in WS-TS |
| WS-30 | Subscription Console | 🟢 open | `specs/subscription_console.md` | now in WS-CM |
| WS-31 | Customer Console: subscription, seats, AI metering | 🟢 open | `specs/customer_console.md` | now in WS-CM |
| WS-32 | Organization identity | 🟢 open | `specs/organization_identity.md` | now in WS-PP |
| WS-33 | Marketing site on the apex | 🟢 open | `specs/marketing_site.md` | now in WS-OB |
| WS-34 | Launch surface | 🟢 open | `specs/launch_surface.md` | now in WS-CM |
| WS-35 | Workspace identity | 🟢 open | `specs/saas_multitenancy.md` MT-1k | now in WS-TS |
| WS-36 | Per-tenant restore | 🟢 open | none yet | now in WS-TO |
| WS-37 | Trust and compliance | 🟢 open | none yet, written in Phase 1 (D119.4) | now in WS-TO |
| WS-38 | Development and delivery framework | 🟢 open | `specs/development_and_delivery_framework.md` | now in WS-PL |
| WS-39 | Projects, Tasks and Calendar: the re-plumbing | 🟢 open | `specs/project_management_app.md` §12 · `specs/my_tasks_cutover.md` | now in WS-PT |
| WS-40 | Content-app write authority | 🟢 open | `specs/org_access_control.md` §8d | D121 · now in WS-TS |
| WS-41 | Project import by file | ✅ done | `specs/project_import.md` | now in WS-PT |
| WS-42 | Projects settings | 🟢 open | `specs/projects_settings.md` | now in WS-PT |
| WS-43 | MAF coding engine and the sandbox terminal | 🟢 open | `specs/maf_coding_engine.md` | now in WS-CHAT |
| WS-44 | The shell | 🟢 open | `specs/navigation_shell.md` | now in WS-UX · App Home (D253), epic 5126 |
| WS-45 | AI tier routing | 🟢 open | `specs/ai_tier_routing.md` | now in WS-CHAT |
| WS-46 | Projects agent parity | 🟢 open | `specs/projects_agent_parity.md` | now in WS-PT |
| WS-47 | WhatsApp assistant channel | ⏸ parked | `specs/whatsapp_assistant_channel.md` | D115 · now in WS-WA |
| WS-48 | Data narrowing pipeline | 🟢 open | `specs/data_narrowing_pipeline.md` | now in WS-CHAT |
| WS-49 | Box hardening | 🟢 open | `specs/box_hardening.md` | now in WS-TO |
| WS-50 | Operator Console: money and the UI rebuild | 🟢 open | `specs/operator_console_money.md` | now in WS-CM |
| WS-51 | Chat run continuity | 🟢 open | `specs/chat_run_continuity.md` | now in WS-CHAT · §4.12 RESUME (task 3255): a chat picks up exactly where it left off, SPEC 2026-11-14, RESUME-0a to RESUME-8 on rungs 0 to 3 |
| WS-52 | How Metorite writes: one voice | 🟢 open | `specs/agent_writing_voice.md` | now in WS-CHAT |
| WS-53 | CRM: two modes and the Zoho mirror | 🟢 open | `specs/crm_platform.md` | now in WS-CRM |
| WS-54 | Integrations: one registry and a console | 🟢 open | `specs/integrations_console.md` | now in WS-BRIEF (connectors, epic 481) |
| WS-55 | External agent access over MCP | ✅ done | `specs/external_agent_access.md` | the follow-ups are in WS-MCP |
| WS-56 | External agent dispatch | 🟢 open | `specs/external_agent_dispatch.md` | no decision yet · now in WS-MCP |
| WS-57 | Task references | ✅ done | `specs/task_references.md` | now in WS-PT |
| WS-58 | My Day as a live feed | 🟢 open | `specs/my_day_feed.md` | now in WS-CHAT |
| WS-59 | Reach: Metorite speaks first | 🟢 open | `specs/proactive_reach.md` | now in WS-CHAT · §20 in WS-WA |
| WS-60 | Artifacts: one library | 🟢 open | `specs/artifact_management.md` | now in WS-CHAT |
| WS-61 | Knowledge | 🟢 open | `specs/knowledge_base.md` · `specs/knowledge_curation.md` | now in WS-KB |
| WS-62 | Chat first | 🟢 open | `specs/chat_first_surface.md` | now in WS-CHAT. CF-4b (D-CF-8): the starter pills become action prompts from the feed, built 2026-11-03 |
| WS-63 | Personalization | 🟢 open | `specs/personalization.md` | now in WS-CHAT · §15 (D142, 2026-10-30) adds PZ-33 to PZ-36 · PZ-33a and PZ-35 built (dark) 2026-11-01, PZ-33b (the summary job) built (dark) 2026-11-02, and its round 4 adds the ONE typed mark (D-PZ-37, migration 337). PZ-34 (the briefing at the start of a chat) built (dark) 2026-11-04, behind `ASSISTANT_BRIEFING_ORGS`, and the owner decided its two defaults as D-PZ-38. PZ-36 is not built · D282 |
| WS-64 | One Projects app | 🟢 open | `specs/one_projects_app.md` | now in WS-PT |
| WS-65 | Shared mailbox | 🟢 open | `specs/shared_mailbox.md` | now in WS-EM |
| WS-66 | Reminders and web push | 🟢 open | `specs/calendar_events_reminders.md` §5 | now in WS-CAL |
| WS-67 | One assistant: context, OCR, tool packs | 🟢 open | `specs/one_assistant_context.md` | now in WS-CHAT |

---

## 3. Decisions recorded

Resolutions for the cross-doc conflicts the audit surfaced. D1–D8, **D13**, **D14**,
**D16**, **D17** and **D43** are **proposed defaults, adopted unless the owner objects**
(`agent-proposed, owner may overrule`); D9, D10, D11, D12, D15, **D18** and **D32**
are owner calls, taken and dated; **D34 and D35** are owner calls of 2026-08-12 (D35
agent-recommended, owner-accepted). ⚠️ Two entries below are superseded and kept
as records: **D11** (re-taken by D15) and **D10 part 1's planning premise** (re-scoped
by D15/D16) — read their banners before citing either.

- **D70 — Google Workspace, not Entra. The `hd` hosted-domain claim replaces
  the Entra `tid` as directory check 1.** *(owner call, 2026-09-01. Owning spec:
  **`specs/operator_identity_and_access.md`**. Board: **WS-31**, ticket series
  **CP-12**. This decision **amends D64.1** and restates **D35.3**'s mechanism.)*

  **What forced it.** The owner answered a direct question on 2026-09-01.
  We do not have Entra, and staff can sign in with email or Google *"like we do
  in the app itself."* Asked whether `hathilabs.com` is a Google Workspace
  domain with an admin console, the owner answered **yes**. So the directory
  D35.3 and D64.1 named does not exist. A different one does, and we already
  pay for it.

  1. **Supabase Auth, with the Google Workspace provider, authenticates staff.**
     The `hd` hosted-domain claim replaces the Entra `tid` as check 1. The
     Console asserts that `hd` equals a new `OPERATOR_GOOGLE_HD` value.
     **D35.3's intent stands** — one directory, ours, admin-managed. Do not
     "fix" this to multi-directory. Only the mechanism moves, and D64.1's
     provider name moves with it.
     ⛔ **D278 (2026-12-28) amends this clause for the Aroh console.** There, a
     code by mail and then a passkey prove the person. Vijay decided the
     same for the Metorite console on 2026-12-29. Read D278 first.
  2. ⚠️ **Email OTP is refused for this console**, although the tenant app
     offers it. The tenant app carries a Resend 6-digit OTP, and its blast
     radius is one organization. The Operator Console reaches EVERY customer
     organization. Inbox control would then become staff access, with no
     directory, no offboarding, and nobody who can revoke.
     ⛔ **AMENDED 2026-12-28 by D277.** A staff row has a scope, so a person can
     reach only the assigned customers. The refusal of an email code is not part
     of that change. D71 owns it.
  3. ⚠️ **The `hd` claim is load-bearing, and a domain match alone is not
     enough.** Google lets a person create an account on a non-Gmail address.
     Google verifies that address by mail. It then returns `email_verified:
     true` and NO `hd` claim. So a domain match alone admits anybody who
     receives mail at a staff domain. That includes a former employee's alias,
     a forward, a catch-all address, and a compromised mailbox. The `hd` claim
     appears only for an account the Workspace admin manages.
     ⛔ **D278 (2026-12-28) amends this clause for the Aroh console.** The mail
     of `dewin.in` is on Microsoft 365, so no Aroh staff token has an `hd`.
     With passkey sign-in on, the Console reads no Google token. The reason
     of this clause stands. Vijay decided the same for the Metorite console.
  4. **Checks 2 and 3 of D64.2 do not move.** The email domain stays in
     `OPERATOR_STAFF_DOMAINS`. The `operator` registry row stays the answer to
     *may you*. D64.3 to D64.6 are untouched.
  5. **The strength that replaces `tid` is the admin-managed account, not the
     domain string.** An Entra `tid` names a directory nobody outside it can
     present. An `hd` claim names a Workspace account an admin created and an
     admin can delete. Both give the same property, which is offboarding that
     works.

- **D64 — The Operator Console gets real staff identity: one directory, three
  roles, and no standing destructive privilege.** *(owner call, 2026-08-26,
  answering three questions put by an agent in session. Owning spec:
  **`specs/operator_identity_and_access.md`**. Board: **WS-31**, ticket series
  **CP-12**.)*

  **What forced it.** The console was deployed on 2026-08-22 and is gated by
  **one shared passphrase** (`OPERATOR_CONSOLE_STAFF_SECRET`). The cookie holds
  that passphrase itself, there are no roles, removing one person means changing
  the secret for everybody, and `control_audit.actor` records the literal string
  `operator` for every write. The measured findings are F1–F7 in the spec's §2.
  The posture was correct while the app was dark. It stopped being correct the
  day the app was deployed.

  1. ⛔ **AMENDED 2026-09-01 by D70. The provider is GOOGLE WORKSPACE, not
     Microsoft, and the `hd` claim replaces the Entra `tid` as check 1.** Read
     D70 before you cite this clause. Was: **Supabase Auth, with the Microsoft
     provider, authenticates staff.** This
     reconciles **D35.3** with **D34**, which nobody had done for four months.
     D35.3's *intent* is kept — one directory, ours, and never multi-directory.
     D35.3's *mechanism* is dropped: we do not stand up a second identity
     integration to say what the one we already pay for says.
  2. **Three checks admit an operator, and all three must pass** — the directory
     claim *(the `hd` hosted domain since D70, and the Entra tenant id before
     it)*, the email domain, and a row in a new `operator` registry. The
     directory answers *who are you*. The registry answers *may you*. This is
     **D34.4 applied to staff** rather than a new idea. ⚠️ Without check 3, every
     person our directory ever admits becomes a platform operator on first
     sign-in.
     ⛔ **D278 (2026-12-28) amends this clause for the Aroh console.** With
     passkey sign-in on, the staff row is the gate, and no directory or mail
     domain is read. Vijay decided the same for the Metorite console (task 7027).
  3. **Three roles: `viewer`, `editor`, `admin`**, bound in a matrix to the
     Console routes that exist today (spec §5). `admin` is the only role that
     adds, re-roles or deactivates another operator.
     ⛔ **AMENDED 2026-12-28 by D277.** The roles become four, and only
     `super_admin` administers operators. Read D277 before you cite this clause.
  4. **No standing destructive privilege.** An `admin` holds the *right to
     elevate*, not the privilege. Elevation is time-boxed, needs a stated reason,
     and is logged. The shared operator token is kept as the **break-glass**
     path — alerted on every use, and rotated after each one. It is the only
     thing that bypasses the role system, and using it is an owner act.
  5. ⚠️ **Operators reach the commercial record only.** Plan, seats, credits,
     lifecycle, invoices. **No tenant content, and no impersonation, ever.** This
     is the single largest cut to the blast radius, and it is why the 2020
     Twitter failure mode is not reachable here. Widening it is a **new owner
     decision**, not a code change an agent may take.
  6. **Four-eyes approval and per-action step-up are DEFERRED, with triggers
     written down** (spec §9). Four-eyes needs a second admin to mean anything,
     and today it would only lock the owner out. ⚠️ The trigger is *"a second
     admin exists, or the first SOC 2 engagement starts"*, and it must not pass
     unnoticed — four-eyes is the control that still holds when every other one
     has failed.

- **D61 — The eight open AI-access questions, ANSWERED. Seven are agent calls taken under
  the `agent-proposed, owner may overrule` convention; one (G-1) was mis-classified as an
  owner call and is corrected here. §6A.10's register closes with this decision.**
  *(owner directive, 2026-08-26: "make all the obvious decisions for me and clearly explain
  the decisions and their consequences which I have to make so that we can close this
  documentation and start building." Owning spec: `specs/customer_console.md` §6A.9/§6A.10.
  Board: **WS-31**.)*

  **The point of this decision is to leave the owner a SHORT list.** Every question below
  had one defensible answer that follows from a decision already taken; taking them here
  removes them from the owner's queue rather than adding to it. The genuinely owner-owed
  items are collected in `work_plan.md` **§6.0**, and none of them blocks building.

  - **D61.1 — G-1: per-task, OpenAI-shaped Router endpoints, added one task at a time.
    ⚠️ And this was NOT an owner call — I mis-classified it.**
    ⚠️ **AN AMENDMENT IS PROPOSED, 2026-09-23, by D75, and the owner has not acknowledged it.**
    The `decide` task has no OpenAI shape to copy, so `POST /v1/decide` takes a Metorite
    shape. Until the owner acknowledges it (H-166), the text above stands unchanged. The Router is an
    **internal seam** (our gateway → our Console, on a `cc_depl_`/`cc_live_` credential we
    issue), not a public API, so its shape is not a commitment to anyone outside. The
    choice is also **lower-regret in both directions**: OpenAI's shapes are what litellm
    already implements *on both sides*, so following them costs nothing now and leaves the
    option of exposing the Router publicly later without a redesign. A generic
    `/v1/invoke` would have us inventing a protocol nothing speaks and making file upload
    awkward for audio.
    **Order: `transcribe` first, and only when a caller needs it.** It is the only
    non-chat task that already ships. **An endpoint nobody calls is CP-4's mistake
    repeated** — that is the whole lesson of the first-caller ticket (D57.3).
  - **D61.2 — G-2: widen `acb_stt`'s provider pattern; do not author a second dispatch
    abstraction.** `SttProvider` + `resolve_stt_provider` already implement D60's
    `(model, task) → invocation` for one task, including the case that broke the naive
    design (AssemblyAI's submit-then-poll API, which *"can't be expressed as a LiteLLM
    `atranscription` call"*). The package generalises to `ProviderHandler` +
    `resolve_handler(model, task)`; **litellm verbs become one family of handler, native
    providers another.** A second dispatch seam beside this one is the CLAUDE.md §5 defect.
  - **D61.3 — G-3: the CALLER declares the task. The Router never sniffs the payload.**
    D32.7 already refuses inference in this exact area — *"a bare model id is rejected
    400, not coerced; silent coercion hides a misconfigured agent behind a bill."* Payload
    sniffing is that same inference wearing a helpful face, and it would make the model a
    call is routed to depend on the *content* of the message, which is unpredictable for
    the caller and unexplainable in a bill.
    **Consequence, stated plainly: a chat call carrying an image and NOT declaring
    `vision` is routed by `(chat, tier)` and may be refused by the provider.** That is the
    intended behaviour — a loud failure the caller can fix, rather than a silent
    reroute. ⚠️ The tier *alias* carries the task (D60.4), so **existing call sites do not
    change**; only a caller that wants a non-default task states one.
  - **D61.4 — G-4: the rate card gains `pricing_mode` ∈ {`unpriced`, `absorbed`,
    `priced`}, and `absorbed` is what D19.2 means.** A zero cannot carry three meanings.
    Today `rate_call` raises `UnpricedModel` on a zero card **by design** (*"refusing to
    bill it as free"*), which is right for *not priced yet* and **wrong for embeddings**,
    which D19.2 deliberately absorbs into the package price — an absorbed task hitting
    that path would **refuse the customer's call**.
    So: **`unpriced`** raises (today's behaviour, and the seeded ladder stays here, so
    `test_the_rate_card_ships_unpriced` is unaffected); **`absorbed`** rates to zero
    *deliberately* and still writes the `usage_event`, because we want the volume even
    when we do not charge for it; **`priced`** uses the rates. **The distinction is
    explicit rather than encoded in a magic zero**, which is the whole point.
  - **D61.5 — G-5: tasks are an ALLOWLIST the Router publishes; tiers stay free text.**
    Asymmetric on purpose. A **tier** is a label with no behaviour, so a new one is an
    INSERT (D59.1) — that flexibility is the design working. A **task** binds to a handler
    the Router must already know (D61.2), so free-text tasks let an operator create a
    binding that looks configured and 500s. The allowlist rides the tier-capabilities
    document **CP-5 already owes**, so the operator UI can only offer what can be served.
  - **D61.6 — G-6: BYOK is per PROVIDER, therefore per task-as-served, and a
    partially-BYOK organization is a NORMAL state.** `provider_credential` already prefers
    an org's own row per provider (`router.py:165`), so the mechanism exists; this fixes
    the billing reading. An org is **not charged for tokens on any call served by its own
    credential**, and is **charged normally on calls served by ours** — so an org that
    brings an OpenAI key but takes images from our account is billed for the images and
    not for the chat. **No new table, no new flag**: what is billed follows from which
    credential served the call, which `usage_event` can already record.
  - **D61.7 — G-7: `model_capability` gains `deprecated_at`, surfaced in the operator
    catalog.** Vendors retire models; `effective_from` re-points forward cleanly but
    nothing tells an operator that the model behind `(chat, balanced)` is on its way out.
    A nullable timestamp plus a badge is the whole change. It **warns, never refuses** — a
    deprecated model that still answers is still serving customers, and failing their
    calls because of a date in our catalog would be us causing the outage.
  - **D61.8 — G-8: per-organization rate limiting is DEFERRED, with a named trigger.**
    The credit balance bounds *spend*, not *rate*, so one organization can still saturate
    a vendor quota. This is deliberately not designed now: **the right ceiling is
    unknowable before real traffic**, and a guessed one either throttles a paying customer
    or does nothing.
    **Trigger, so this is a decision and not an omission:** the first time a single
    organization's burn threatens a quota recorded in `provider_subscription` (§6A.3), or
    the first vendor 429 we serve onward to a customer. `provider_subscription` is what
    makes that observable — which is why it is in CP-10 at all.

- **D60 — The AI access model, final: a call names a `(task, tier)` pair; the operator
  binds that pair to a model; and HOW a model is invoked for a task is a property of the
  MODEL, not of the task. ⚠️ This SUPERSEDES D59.2 and D59.3 — "modality on the tier" does
  not survive a multimodal model.** *(owner directive, 2026-08-26: "in the future we might
  have a model that is actually multimodal, in the case in which we might be using one
  model to do multiple things like text-to-speech, image generation, as well as the raw
  performance. I want to ensure that the system we are building for AI access is
  future-proof and robust." Owning spec: **`specs/customer_console.md`** — **CP-10**,
  design in **§6A.9**. Board: **WS-31**.)*

  **The correction first, because it is mine and it matters.** D59.3 put a `modality`
  column on the **tier** and argued for two axes. That is right about there being two
  axes and **wrong about where modality lives.** If `tier-balanced` binds to a model that
  does text *and* vision *and* image generation, a single `modality` value on that tier
  cannot express it — and the design would need a special case for exactly the future the
  owner is asking about. **A design that needs a special case for "one model, many jobs"
  is the wrong design**, and multimodal is not an edge case any more; it is where the
  vendors are going.

  - **D60.1 — three concepts, separated once, and never conflated again.**

    | Concept | The question it answers | Belongs to |
    |---|---|---|
    | **Task** | *what is being asked* — `chat` · `vision` · `transcribe` · `speak` · `image` · `embed` | the **call** |
    | **Tier** | *which performance/cost rung* — `fast` · `balanced` · `powerful` | the **choice** |
    | **Capability** | *what a model can do, and how it is invoked for that* | the **model** |

    Today all three are tangled in one flat string: `tier-fast` is a tier, `tier-stt` is a
    task, and the invocation verb is a Python `frozenset` (`client.py:95`).
  - **D60.2 — resolution is TWO steps, and the second is the future-proofing.**
    **(1) `(task, tier) → model`** — `tier_binding`, effective-dated, gains a `task`
    column. **(2) `(model, task) → invocation`** — a new `model_capability` row carrying
    the litellm verb.
    ⚠️ **The invocation belongs to `(model, task)` and NOT to the task alone, and this is
    the clause that survives contact with the future.** A multimodal model may expose
    image generation through its **chat** endpoint while another provider exposes the same
    task through a dedicated images endpoint. Same task, different verb, **depending on
    the model.** Any design that derives the verb from the task alone breaks the first
    time two providers disagree — which they already do.
  - **D60.3 — multimodal then needs NO special case, and that is the test of the design.**
    One model appears in several capability rows and several bindings:
    `('openai/gpt-4o','chat','acompletion')`, `('openai/gpt-4o','image','aimage_generation')`,
    `('openai/gpt-4o','speak','aspeech')` — and `('chat','balanced','openai/gpt-4o')`,
    `('image','balanced','openai/gpt-4o')`. **Nothing in the schema knows or cares that it
    is the same model.** If a future change needs a "multimodal" flag, the design has
    already failed; there is no such flag here on purpose.
  - **D60.4 — the flat slugs SURVIVE as aliases, which is what makes this affordable.**
    `tier-fast` → `(chat, fast)`; `tier-stt` → `(transcribe, ·)`. **The 80+ hardcoded call
    sites do not change** (D59.4). ✅ And the alias table already exists — `_TIER_ALIAS_MAP`
    (`acb_llm/client.py:86`) is exactly this mapping, in Python; it moves to data and
    stops being a mirror that *"must stay in sync with `v1_compat.py._TIER_NAME_TO_ID`"*,
    which is a synchronisation hazard the file already documents against itself.
  - **D60.5 — 🔴 PRICING IS THE REAL GAP, IT IS LIVE TODAY, AND MULTIMODAL ONLY MAKES IT
    ACUTE.** Measured 2026-08-26: `credits.rate_call` is **tokens-only** — it divides
    `fresh_prompt_tokens` / `cached_tokens` / `completion_tokens` by 1000 against per-1k
    rates and knows no other unit. `model_rate_card` has only those three columns, and
    `usage_event` records only those three counters.
    **So `tier-stt` — which ships in production seed today — cannot be priced**, even
    though D19.2 says *"LLM + **per-minute STT** metered"*. Image generation (per image)
    and TTS (per character or per second) are equally unpriceable. **This is a
    pre-existing hole that predates the multimodal question and would have surfaced the
    day anyone priced the card.**
    **The fix, and note where the key goes:** `model_rate_card` keys on
    **`(model, task, effective_from)`** — because the same multimodal model costs a
    different amount for chat than for images, so pricing cannot key on the model alone —
    and carries a **`unit`** ∈ `{token_1k, second, character, image}`. `usage_event` gains
    `task`, `quantity` and `unit` (nullable, R6-safe); the token columns stay, because
    chat is the common case and they are indexed and load-bearing.
  - **D60.6 — degradation stays WITHIN a task.** D32.8's default on credit exhaustion is
    *"degrade to `tier-fast`"*. Under `(task, tier)` that must mean
    `(image, powerful) → (image, fast)` — **never** `(image, powerful) → (chat, fast)`,
    which would answer an image request with a paragraph. If a task has no cheaper rung,
    the call is **refused**, not silently re-tasked.
  - **D60.7 — an unbound task is a 400, never a coercion.** D32.7 already rules that a
    bare model id is *"rejected 400, not coerced — silent coercion hides a misconfigured
    agent behind a bill"*. The same rule extends: asking for a task with no capable
    binding at that tier is a **refusal**. Quietly serving an image request from a text
    model is that defect wearing different clothes.
  - **D60.8 — capability is NOT availability, and keeping them apart is the operator's
    whole value.** `model_capability` says what a model **can** do; `tier_binding` says
    what we **use it for**. Two tables, because the interesting operator question is
    exactly the gap between them — *"gpt-4o can generate images and we have not bound it
    to anything"* is a sentence only a schema that separates them can produce.
  - **D60.9 — streaming is a property of `(model, task)` too**, and belongs on the
    capability row rather than being assumed. Only `chat` and `speak` stream; the Router's
    pass-through (**CP-4b**, minted and unbuilt) is what consumes this, and §6B.5 already
    warns that silently de-streaming a chat UI is a behaviour change nobody will attribute
    to the flag.
  - **D60.11 — ⚠️ TWO CORRECTIONS TO THIS DECISION, found by auditing it against the tree
    the same day it was taken** (owner asked *"is anything still undecided?"*; the honest
    register is `customer_console.md` **§6A.10**).
    **(a) `invocation` is NOT merely a litellm verb (G-2).** `packages/acb_stt/` exists
    because **AssemblyAI's batch API is submit-then-poll and, in its own words, "can't be
    expressed as a LiteLLM `atranscription` call"** — it is reached by a native provider
    chosen by model prefix. So the column names a **handler**, of which litellm verbs are
    one family. ✅ **And this is a reuse finding: `acb_stt`'s `SttProvider` +
    `resolve_stt_provider` already implements D60's step 2 for one task.** Widen that
    package's pattern; do not author a second dispatch abstraction beside it.
    **(b) The Router serves ONE task (G-1).** `POST /v1/chat/completions` is its entire
    `/v1` surface — no transcription, image or speech endpoint exists. So this decision's
    catalog can *describe* six tasks while the Router can *serve* one. **It bounds how
    much of the multimodal promise is reachable; it blocks neither CP-10 slice 1 nor
    CP-11**, because chat is 96 of the 110 measured call sites. The endpoint-shape fork
    (per-task OpenAI-shaped routes vs one generic `/v1/invoke`) is in §6A.10 with a
    recommendation, and is an owner call.
    📌 Three smaller open items go with them: **`vision` needs a declarer** (caller or
    payload sniff — G-3), **`embed` must be rated *free by decision* rather than
    *unpriced*** or it contradicts D19.2's absorption (G-4), and **tasks must be an
    allowlist** the Router publishes, unlike tiers which stay free text (G-5).
  - **D60.10 — what does NOT change, stated so the blast radius is honest.** The wire
    vocabulary (callers still name a tier slug) · D32.7 (customers never see a **model**)
    · D58 (litellm SDK, credentials per call, no Proxy — the verb table sits behind
    `set_provider_call()`, so this stays one seam) · the INSERT-only write contract
    (§6A.5) · `test_the_rate_card_ships_unpriced` (this decision builds the mechanism to
    price correctly and prices nothing) · and D59.4/D59.5/D59.6 — the feature→tier
    registry, customer-visible tiers and the build order all stand, re-expressed over
    `(task, tier)` instead of over a flat slug.

- **D59 — The tier catalog gets TWO axes: modality × performance. Modality becomes DATA,
  not a Python frozenset** ⚠️ **PARTLY SUPERSEDED THE SAME DAY BY D60 — read D60 first.**
  *D59.2's and D59.3's placement of `modality` on the TIER does not survive a multimodal
  model and is replaced by D60's `(task, tier) → model` + `(model, task) → invocation`.
  **D59.1, D59.4, D59.5 and D59.6 all stand** — the indirection needs no schema change,
  feature→tier binding is hardcoded at 80+ sites, customer-visible tiers are allowed, and
  the build order holds — re-expressed over `(task, tier)` instead of a flat slug. Kept
  unedited below because the reasoning that got to "two axes" is the reusable part; only
  the placement was wrong.* — original text:* — and that one column is what makes image generation, TTS and
  vision possible without a code change per modality.** *(owner directive, 2026-08-26:
  "we still should be able to configure tiers and models and have different models for
  different kinds of functionality, like image generation, text-to-speech, speech-to-text,
  and different levels of performance… different features could use the different model
  tiers… customers' chat app might be able to see these tiers depending on the kind of
  performance that they are looking at." Owning spec: **`specs/customer_console.md`** —
  **CP-10**, scope extended; detail in **§6A.9**. Board: **WS-31**.)*

  **Short answer: yes, and D32.7 predicted it** — *"adding `tier-vision` / `tier-embed` /
  `tier-voice` later is a data change, so this decision deliberately does not decide
  them."* This decision decides them. Measured 2026-08-26, two of the three pieces already
  exist and the third is the real work.

  - **D59.1 — the indirection already supports it, with no schema change.**
    `tier_binding.tier` is plain `TEXT` with **no `CHECK`, no enum and no foreign key**
    (`001_customer_console.sql:231`). Adding `tier-image` or `tier-tts` is an **INSERT**.
    ✅ And one modality tier is *already in production seed*: `tier-stt` →
    `groq/whisper-large-v3-turbo` (`002_seed_catalog.sql:76`).
  - **D59.2 — 🔴 but the MODALITY is hardcoded in Python, and that is the actual blocker.**
    `acb_llm/client.py:95` holds `_STT_TIER_IDS: frozenset({"stt"})` — *"Kept separate so
    chat-only call sites can ignore them"* — and the litellm **verb** is chosen from it:
    `atranscription` for STT, `acompletion` for everything else. Measured verb usage
    across the tree: **`acompletion` ×96, `atranscription` ×11, `aembedding` ×3, and no
    image or speech verb at all.** So today, adding `tier-image` inserts a row that
    **every caller would send to `acompletion`** and the provider would reject — a data
    change that silently does not work.
    **The fix is one column on the tier catalog: `modality`** ∈ `{text, vision, stt, tts,
    image, embed}`, from which the Router picks the verb. That is what turns *"add a
    modality"* from a code change into the data change D32.7 promised.
  - **D59.3 — TWO AXES, TWO COLUMNS — not a naming convention.** The namespace is flat
    today and already mixes them: `tier-fast` / `tier-balanced` / `tier-powerful` are a
    **performance** ladder, `tier-stt` is a **modality**. Left flat, the fourth modality
    forces names like `tier-image-fast`, which is a **convention that has to be parsed**,
    and parsers drift. So the catalog carries `modality` **and** `performance`
    (`fast|balanced|powerful`, nullable — an STT tier has no meaningful performance rung
    until we offer two). The tier *slug* stays the wire vocabulary and stays opaque to
    callers; the two columns are how the Router and the operator reason about it.
  - **D59.4 — 🔴 "different features use different tiers" is TRUE TODAY, and it is
    hardcoded.** Measured: tier strings are string literals at **80+ call sites across 12+
    files**, frontend included — `assistant.py` ×21, `settings.py` ×8, `_common.py` ×8,
    `drafting.py` ×7, `tasks/ai.py` ×6, `notes/summaries.py` ×5, and four in
    `taskStore.ts`. **So changing which tier the email digest uses is a code change and a
    deploy, not an operator action.** If the operator is to bind features to tiers, that
    needs a **feature→tier registry**, and it is a large change — deliberately phased
    behind D59.2 (see D59.6).
    📌 **There is already a precedent to reuse rather than invent:** the Apps feature
    declares its tier in its **manifest** (`ai:tier-1` scope → `_SCOPE_TIER_MAP` →
    `tier-fast`, `apps/_common.py:66-79`) with a documented fallback to the cheapest
    alias. That is a feature→tier binding that is already declarative. **Generalise it;
    do not author a second vocabulary.**
  - **D59.5 — ✅ customers MAY see tiers, and this does not contradict D32.7.** D32.7 says
    *"customers never see a **model**"* and makes **tiers the only vocabulary outside the
    Router** — so a customer-facing *performance* choice (Fast / Balanced / Powerful) is
    not an exception to that rule, it is the rule working as designed. The tier is a
    stable promise; the model behind it is ours to change.
    ⚠️ **Two consequences to design in from the start, not retrofit.**
    **(a) Commercial:** a customer who can choose `tier-powerful` can choose our most
    expensive model, so tier choice must draw credits at that tier's rate — which the
    existing `model_rate_card` already does per **model**, so nothing new is needed
    except *not* flat-rating tiers. **(b) Entitlement:** whether a plan may reach
    `tier-powerful` is an **entitlement** question, and the `intersect()` seam plus the
    402-vs-403 partition already answer that shape (`saas_multitenancy.md` §2.3). D49
    made the module intersect trivially total for a seated member; **tier access is where
    a flat plan may still legitimately differentiate later**, and keeping the seam is why
    that stays possible.
  - **D59.6 — order, because these are very different sizes.**
    **(1) `modality` column + Router verb selection** — small, unblocks image/TTS/vision
    as data, and is the only part CP-10 needs. **(2) `performance` column + the operator
    tier-catalog UI** — small, and it is what the owner asked to *configure*.
    **(3) The feature→tier registry** — large (80+ sites), generalises the Apps manifest
    precedent, and is **its own ticket, not a CP-10 slice.** **(4) Customer-visible tier
    choice in chat** — last, because it is meaningless until (1)–(3) make the tiers real
    and until entitlement decides who may pick what.
    ⚠️ **Do not let (4) lead.** A picker over tiers whose modality is a frozenset and
    whose feature bindings are literals would look finished and change nothing.

- **D58 — The AI calling architecture: the litellm PYTHON SDK, credentials passed PER
  CALL, and no LiteLLM Proxy. The Console Router is our proxy.** *(owner question
  2026-08-26 — "do we use full-blown LiteLLM, or stick to the Python bindings? What
  exactly is the issue?"; agent-recommended, owner-accepted. Owning spec:
  `specs/customer_console.md` §4.)*

  **The question decomposed into a different one on measurement.** We have never run a
  LiteLLM Proxy — `infra/docker-compose.yml:92` says *"LLM routing — handled by litellm
  Python SDK directly (no proxy container)"*. And we already built our own proxy: the
  Console Router (D32.1). So the real finding is that **the same SDK is called two
  different ways, and only one of them is tenant-safe.**

  - **D58.1 — the measured difference, which is the whole issue.** The **Console Router**
    passes credentials **per call** (`main.py`'s `call_kwargs["api_key"] = secret`) —
    no shared state, tenant-safe by construction. The **tenant gateway** goes through
    `_ensure_keys_loaded()` → `key_store.configure_litellm()`, a **once-per-process latch**
    assigning `litellm.<provider>_api_key` module attributes **and `os.environ[...]`**.
    That is the §6 (f) blocker, and `client.py:262`'s own docstring states the
    consequence: *"Calling it per organization would not scope anything; it would make the
    LAST organization's key the one every caller sends."*
    **This is a property of how we call the SDK, not of the SDK.** A proxy would fix it by
    accident — by moving the call out of our process — which is an expensive way to buy a
    keyword argument.
  - **D58.2 — standardise on the Router's convention: credentials per call, never
    global.** The fix for §6 (f) is the shape `router.py` already uses. No new
    infrastructure.
    🆕 **Status 2026-11-22 (task 625, H-43): D58.2 is built for the direct arm.** Each
    direct litellm call now takes its key per call from `acb_llm.client.call_credentials`.
    `configure_litellm` is gone. No code writes a provider key into `os.environ`, into a
    litellm attribute or into the env file. With BYOK off (the default), each call sends
    the operator's platform key and reads no row, as production did before. With BYOK on,
    the stored key of the bound organization wins. A BYOK save writes only that store.
    Fence: `tests/unit/test_llm_call_credentials.py`. ⚠️ This does not close §6 (f). The
    `/v1` door still binds no tenant, and its credential scope is task 569, an owner
    decision.
    🆕 **Status 2026-11-30 (task 4382, H-43b): the three review items of task 625 are
    built.** The first-boot seed is gone. It copied the env provider keys into the store
    of the sole organization, so with BYOK on a rotated platform key did not reach that
    organization. `provider_key` keeps a miss for 60 s per `(org, provider)`, and a
    `put` or `delete` clears it. The litellm verb fence covers rerank, moderation, the
    retry, batch and image-edit verbs, and a `getattr` call. R8 fence:
    `tests/unit/test_provider_key_r8.py`. ⚠️ Before BYOK turns on, an operator must
    still delete the `llm` rows that the old seed and migration 158 wrote.
    🆕 **Status 2026-12-01 (task 4569, H-43d): the verb fence covers the submodule
    routes and a verb passed as a value.** A call through any `litellm.*` module is
    seen, such as `litellm.anthropic.messages.acreate` or `import litellm.main as lm`.
    Each litellm entry is a request API or not, with its reason. Each function on
    the face of a request API is a verb or a named non-verb. A verb passed to
    another call, such as `asyncify(litellm.completion)`, takes its key where it is
    passed. Fence: `tests/unit/test_llm_call_credentials.py`. ADVISORY (R7), with no
    fence: a verb in a dict or a list, a verb that a function returns, a module that
    `importlib` loads, and a direct call into `litellm.llms` or `litellm_core_utils`.
  - **D58.3 — do NOT adopt LiteLLM Proxy as the billing or entitlement plane.** Its
    headline features — virtual keys, team budgets, spend logs, rate limits — **duplicate
    `llm_api_key`, `credit_ledger`, `usage_event`, `model_rate_card` and
    `_spend_refusal`**, and ours are the *product*: ₹10 credits, provider cost × 2, GST
    invoices, an append-only ledger a customer can dispute. Adopting it means running two
    billing systems or migrating our margin logic onto someone else's schema. It would
    also add a third hop (agent → gateway → Router → Proxy → vendor) and a second home for
    keys and models — the CLAUDE.md §5 second-implementation defect at infrastructure
    scale. **What the SDK genuinely earns and we keep buying:** normalising ~100
    providers' request, response and usage shapes.
  - **D58.4 — three sources of tier→model truth collapse to one.** `tier_binding`
    (Console) is the store of record. ⚠️ `infra/litellm/config.yaml` is **proxy-format
    config that no proxy reads** — our own code parses it at import time
    (`acb_llm/client.py:144`, `routes/settings.py:70`) — and `model_config.tier_overrides`
    is the third. The file becomes a seed or is deleted; `tier_overrides` retires with
    CP-10 slice 6.
  - **D58.5 — the vocabulary bleed is evidence, and it is worth naming once.**
    `LITELLM_MASTER_KEY` is a proxy-ism that leaked into our auth and is now
    **byte-identical to `GATEWAY_INTERNAL_TOKEN`** on the box (§6, measured 2026-08-05).
    Half-adopting a system's naming without its architecture is how that happens; the
    split is already an owner gate.
  - **D58.6 — the named trigger that would REVERSE this, so it is not re-argued
    from scratch.** LiteLLM Proxy earns its place if we want **cross-provider fallbacks,
    load-balancing across multiple keys, or semantic caching** and do not want to write
    them. At that point it goes **BELOW the Router** — `Router → Proxy → vendor`, as a
    supplier — **never above it, and never holding the budget.**
    📌 **The swap is already cheap by design and that is the main reason to leave this
    alone:** `router.py` has `set_provider_call()` (*"Tests use this; production never
    does"*), so re-pointing `_litellm_call` at a proxy endpoint is a one-function change.
    The current architecture is positioned for that decision without pre-committing to it.

- **D57 — "AI features work" means the tenant app SERVES them through the Console's
  configured models. The serving hop is the missing link, and it gets the ticket that
  `work_plan.md` §6 (d) has been waiting for since 2026-08-18.** *(owner directive,
  2026-08-26: "The next main task is assigning AI credits and managing AI API keys
  through the Operator Console. Ensure all documentation is ready so the app can sync
  with the console and access AI features via the configured models." Owning spec:
  **`specs/customer_console.md`** — **CP-11**, minted with this decision; detail in its
  **§6B**. Board: **WS-31**.)*

  **The measurement that shapes this decision, taken before it was written.** Of the three
  things named, **one is already built, one is ticketed, and the third had no ticket at
  all** — and the third is the one that makes the other two matter.

  - **D57.1 — ✅ Assigning AI credits through the Operator Console ALREADY WORKS, end to
    end. Do not re-build it.** Measured 2026-08-26: `Actions.tsx::CreditsPanel` (`:354`)
    → `POST /api/operator/credits` → `lib/console.ts::grantCredits` → Console
    `POST /credits/grant` (`main.py:2608`) → an append-only `credit_ledger` row. The
    customer page already renders `org.credit_balance` (`page.tsx:229`), and
    `ActivatePanel` can include an opening credit grant at activation. `GET
    /credits/balance` exists. **An agent asked to "build credit assignment" must read
    this clause and stop.** What is genuinely missing around credits is narrower and is
    named in D57.4.
  - **D57.2 — 🔴 "AI API keys" is TWO credentials, and conflating them is the trap this
    clause exists to stop.** They live in different tables, have different blast radii,
    and only one of them is CP-10's.
    **(a) Provider API keys — ours.** Our DeepSeek / Anthropic / Groq account secrets,
    Console table `provider_credential`. **Zero writers today** (D56.2), which is why
    the Router cannot call a provider at all. Ticketed: **CP-10 slice 1**.
    **(b) Organization LLM keys — theirs.** The `cc_live_…` token a deployment presents
    to call our Router, Console table `llm_api_key`, minted by `POST /keys`
    (`main.py:2645`, `Operator`-gated, **returned exactly once**). The route exists;
    ⚠️ **the Operator Console has no UI for it** — `lib/console.ts` has no `issueKey`
    caller and there is no keys page. Ticketed here: **CP-11 slice 1**.
    ⚠️ **The naming precedent is already recorded and must be kept:**
    `packages/acb_common/acb_common/settings.py:163-171` argues at length why
    `CUSTOMER_CONSOLE_DEPLOYMENT_KEY` (`cc_depl_`, capability `{resolve}`) and
    `CUSTOMER_CONSOLE_ORG_KEY` (`cc_live_`, org-scoped, read-only) are deliberately
    **different names for different credentials** — *"reusing one name for two
    credentials is how a box presents the wrong one and gets a 401 nobody can explain."*
    A third credential enters that same file and follows that same rule.
  - **D57.3 — 🔴 THE FINDING: the tenant app does not call the Console Router, and nothing
    was ever ticketed to make it.** `apps/services/gateway/gateway/routes/v1_compat.py`
    serves `/v1/chat/completions` and its own header says it *"routes through the litellm
    SDK directly (no proxy)"*. Repo-wide, `CUSTOMER_CONSOLE_URL` is read only by
    `console_resolve.py` (sign-in), `seats.py` and `signin.py` — **never for an LLM call**.
    So **every model, tier binding, rate card and provider key configured in the Operator
    Console is inert as far as the product is concerned.** `work_plan.md` §6 (d) recorded
    the shape of this on 2026-08-18 — *"the flag named in CP-4's done-when does not exist
    in code; CP-4 ships dark by having no caller, and this gate binds the first caller
    ticket, which is where the flag arrives"* — and **the first-caller ticket was never
    minted.** It is **CP-11**, and the flag arrives with it.
  - **D57.4 — what "AI features work" means, stated as acceptance so it cannot be
    declared done early.** All five, in this order:
    1. An operator installs a provider key through a route (**CP-10 s1**).
    2. An operator issues an organization key through the Operator Console (**CP-11 s1**).
    3. A tenant deployment holding that key serves a real completion **through the Router**,
       against the tier binding the operator set — verified by the call appearing in
       `usage_event` with that organization's id (**CP-11 s2/s3**).
    4. Re-pointing `tier-balanced` in the Console changes what that deployment gets on its
       next call, **with no tenant deploy** (this is CP-5's clause, and it is the whole
       value of the indirection).
    5. Granted credits are **drawn down** by that traffic and a zero-balance org is refused
       402 — which needs the rate card **priced** and `CUSTOMER_CONSOLE_SPEND_GATE` **on**,
       both 🔴 owner acts (D19.2, §6). **Until then the ledger records grants and nothing
       consumes them, and that is the honest state to report.**
  - **D57.5 — ordering: CP-10 slice 1 → CP-11 → the rest of CP-10.** CP-11 cannot be
    proven without a provider key to call with, so slice 1 of CP-10 comes first; but the
    remaining CP-10 slices (the UI move, the tenant-side deletions) are **not** on
    CP-11's critical path and must not delay it. ⚠️ **Do not delete
    `v1_compat.py`'s direct path when CP-11 lands** — it is the BYOK and
    Console-unreachable fallback, and R6 forbids removing the old path in the release
    that adds the new one.
  - **D57.6 — an unexpected dividend, recorded because it changes an owner-gated item.**
    §6 (f) records that `/v1/chat/completions` **cannot be tenant-threaded**:
    `require_llm_api_auth` is a pure token check binding no identity, so
    `current_tenant()` is `None` by construction. **Routing outward through the Console
    inverts that**: the `cc_live_` key IS the organization identity, resolved
    Console-side by `KeyCaller`, so a Router-served call carries a tenant where the local
    path cannot. This does **not** close §6 (f) — the local path and
    `configure_litellm`'s process-global injection both remain — but it means the
    *served* path stops being the one that cannot name its tenant. Recorded so nobody
    reads the two facts as contradictory.
  - **D57.7 — failure semantics are decided here, not at 2 a.m.** The Console is a
    **supplier**, and a supplier outage must not become a silent quality change.
    A Router call that fails because the Console is unreachable **fails the call** with a
    clear error; it does **not** fall back to the local litellm path, because a silent
    fallback would serve traffic on tenant-local keys at tenant-local models, unmetered,
    and nobody would learn it happened. ⚠️ **The one exception is BYOK and it is not a
    fallback** — a BYOK org is *routed* locally by configuration, deliberately, not by
    a failure. `saas_multitenancy.md` §3.3 already says failure semantics get decided in
    advance; this is that clause applied to the hop CP-11 adds.

- **D56 — AI model management is an OPERATOR capability. The customer never chooses a
  model, and the operator console is where models, provider accounts, provider API keys
  and their subscriptions are managed.** *(owner call, 2026-08-26. Verbatim intent: "we
  need to move the management of the AI models to the operator console. The end user does
  not manage the models that they use and just gets the one that we give them. On the
  operator console, we are supposed to be managing the models, the subscriptions, and the
  API keys of all the models that we are using for our application… This should be the
  next thing that we are working on so that we can deliver the AI-related features."
  Owning spec: **`specs/customer_console.md`** — **CP-5** (the removal half, already
  specced and unbuilt) + **CP-10** (the operator management plane, minted with this
  decision). Board: **WS-31**.)*

  **This does not re-open D32.7 — it executes it and finishes it.** D32.7 already ruled
  *"customers never see a model"* and *"the customer-facing provider/model/tier picker is
  removed from the product"* on 2026-08-12. Fourteen days later the picker is still in
  the product and the operator has no surface at all. D56 says where the capability
  lands, and makes it the next thing built.

  - **D56.1 — the surface already exists, on the WRONG SIDE of the tenancy boundary.
    Move it; do not build a second one.** Measured 2026-08-26:
    `workbench/control_plane/src/app/settings/models/page.tsx` is a **complete three-tab
    model-operations console** — *Providers* (with API-key entry), *Models* (enable /
    disable per provider), *Tiers* (edit the model bound to each tier) — sitting inside
    the **customer's** application, hidden from navigation only by D49's `preview` status.
    The **operator** console (`workbench/operator_console/`) has `activate · catalog ·
    credits · lifecycle · orgs · provision · purge · seats · session` and **no model
    surface whatever**. So the work is a **relocation across the boundary**, not a build:
    re-point that UI at the Console's own tables and delete the tenant-side copy per CP-5.
    Authoring a fresh operator UI while this one exists is the CLAUDE.md §5
    second-implementation defect.
  - **D56.2 — 🔴 THE FINDING THAT MAKES THIS URGENT: `provider_credential` has ZERO
    writers, so the Router cannot call any provider on the platform's account.**
    `customer_console/router.py:165 provider_credential()` SELECTs from a table that
    **no migration seeds, no route writes and no script populates** (measured repo-wide,
    2026-08-26). On a fresh Console database it returns `None` every time. The AI product
    therefore cannot serve a customer on our account **at all** — not because metering is
    unpriced, but because there is no way to put a key in. This is why the owner's
    sequencing is right: **CP-10 is not a convenience surface, it is the missing half of
    CP-4's Router.**
  - **D56.3 — the Console's tables are the store of record, and there are four objects,
    not three.** `tier_binding` (tier → model, effective-dated), `model_rate_card`
    (per-model price, effective-dated) and `provider_credential` (our accounts; a non-NULL
    `organization_id` means BYOK) already exist in `infra/customer_console/001` and `004`.
    ⚠️ **The fourth has no table and is new work: the provider SUBSCRIPTION** — which
    vendor plan we hold, its quota and rate limits, its spend to date and its renewal.
    The owner asked for *"the subscriptions… of all the models we are using"* and nothing
    in the corpus models it. Named here so it is not silently dropped into "keys".
  - **D56.4 — effective-dating is the write contract, and it is already the shape.**
    `resolve_tier` and `resolve_rate_card` both take *the newest row whose `effective_from`
    has passed*. So **every operator write is an INSERT with a future or present
    `effective_from`, never an UPDATE** — re-pointing a tier and re-pricing a model are
    both appends, and a past invoice is never recomputed. CP-10 must not add an UPDATE
    path; that would make billing history mutable, which is the same defect as a balance
    column (CP-6).
  - **D56.5 — what retires on the tenant side, under R6.** `model_config` (migration 35)
    and the `/api/settings/llm/*` write routes stop being written, then are dropped a
    release later.
    ⚠️ **Get the reason right, because the obvious one is out of date.**
    `saas_operations_doctrine.md` §4 finding **7** called these *deployment-singleton*
    config, and **MT-0d fixed that** — migration **158** re-keyed `provider_keys`,
    `model_config`, `mcp_servers` and `plugins` onto `(organization_id, …)` on
    2026-08-08. (`schema.generated.sql` still shows the pre-158 shape; it is a snapshot,
    not the ladder.) So the defect is **not** a singleton any more. It is the opposite
    and it is worse: **per-organization state holding what is a single platform decision
    that is the same for every tenant.** Two consequences follow, and both are the
    argument for this refactor — the operator would have to configure models **N times,
    once per tenant**, and each tenant **can** configure them, which is exactly what
    D32.7 forbids. The fix is not to re-scope the tables; it is that these rows should
    not exist on the tenant side at all. **BYOK survives** as the one case where an organization legitimately holds a
    provider key (§3.4, *"BYOK is a tier, not an exception"*), and it is served by
    `provider_credential` with a non-NULL `organization_id` — **on our side of the
    boundary, not on the customer's box.**
  - **D56.6 — this closes four recorded items at once**, which is the argument for doing
    it now rather than later: **CP-5** (specced 2026-08-12, never built); ops-doctrine
    finding **7**'s *successor* (per-tenant copies of one platform decision — D56.5);
    finding **10** (*"a
    customer-facing model picker fixes your provider cost to the customer's choice and
    gives away the margin lever"* — marked *already overridden by D32.7* and never
    executed); and it shrinks the blast radius of **§6 (f)**, because a tenant deployment
    that no longer stores platform provider keys is a deployment where
    `configure_litellm`'s process-global injection is no longer a cross-tenant credential
    write for platform-served orgs.
  - **D56.7 — priority: NEXT, ahead of the remaining WS-39 tail.** The owner named it.
    §2.0 M2.9 is re-ordered accordingly. ⚠️ **It does not jump M1** — CP-10 writes the
    *Console* plane, which is cross-tenant by design and unaffected by the tenant RLS
    promotion, so the two proceed in parallel and neither blocks the other.
  - **D56.8 — the gates do not move.** Issuing or installing a **real** provider API key
    against the live Console remains the credential class of §6 **(e)/(f)**; **pricing the
    rate card on a live system remains D19.2 / §6**, and `test_the_rate_card_ships_unpriced`
    still refuses a priced ladder. CP-10 builds the *mechanism* and is AGENT-SAFE against
    fixtures and scratch databases; putting our real DeepSeek/Anthropic/Groq keys in, and
    setting a real price, stay the owner's acts.

- **D55 — The environment ladder and the promotion model: direct-to-production until
  customer #2, then development → staging → production, with features promoted by FLAG
  and code promoted by SHA.** *(owner call, 2026-08-26. Verbatim intent: "Initially,
  before the first customers, we will work directly in production. After launch, follow
  this workflow: stage changes in development, develop and test there, promote features
  to production individually… If needed, use three environments: development, staging,
  production, where new features flow from development → staging → production." Owning
  spec: **`specs/development_and_delivery_framework.md`**, which moves from 🟠 PROPOSED
  to **ADOPTED** with this decision. Board: **WS-38**, minted here.)*

  This decision **answers D-A, D-B, D-C, D-E and D-G** of that spec's §9. **D-D (where
  staging runs and what it costs) and D-F (the CODEOWNERS map) remain owner-owed** —
  the first is money plus an external account, the second cannot be written before the
  second person exists.

  - **D55.1 — the framework is ADOPTED, and `engineering_practice.md` §1 is amended on a
    premise change** (D-A). That section says *"We do not run a classic dev → staging →
    prod triple, and should not"*, and its stated premise is **one box, single-digit
    customers, one developer**. The owner is changing all three. The reasoning was sound
    for the world it described and is not being overruled on taste; it is being retired
    with its premise. §1 gains a banner pointing here.
  - **D55.2 — ⏳ PHASE 0: until customer #2 exists, we work directly in production —
    and this phase has a NAMED END, because a bridge with no trigger is a destination.**
    That is the owner's stated intent and it is correct today: there is one customer, and
    it is us (D36), so Ring 0 *is* production and a staging box would be a second thing to
    keep truthful for no reader. **Phase 0 ends at whichever of these comes first:**
    **(a)** a second organization is provisioned on a real deployment; **(b)** a second
    human contributor gets commit access; or **(c)** the tenant RLS promotion (H3) is
    executed — after which a mistake in production is no longer recoverable by one person
    who knows what they did. ⚠️ **Phase 0 is a statement about ENVIRONMENTS, not about
    discipline.** Everything else on this board still binds while it lasts: ship dark
    (`engineering_practice.md` §2), expand/contract migrations (R6), the owner-gate
    registry (§6), and R5. Working directly in production is precisely the condition
    under which *"every feature lands behind a flag, defaulting OFF"* stops being a
    nicety.
  - **D55.3 — trunk plus two fast-forward-only promotion refs; no long-lived `develop`**
    (D-B). `feature → PR → main → (auto, on green) staging → (owner promotion of a named
    SHA) release`. **Nothing ever merges into `staging` or `release` and nothing is ever
    cherry-picked onto them** — they are pointers at commits that already exist on `main`.
    A long-lived `develop` branch is rejected on measurement, not taste: it
    institutionalises the drift already charged here as three migration-number collisions,
    two green-alone/red-together PRs in one day, and a duplicated multi-tenancy design.
    The thing a `develop` branch is wanted for — *somewhere green that is not customers
    yet* — is an **environment**, and D55.5 supplies it.
  - **D55.4 — ⚠️ THE LOAD-BEARING CLAUSE. "Promote features to production individually"
    means FEATURE FLAGS. It does not, and must not, mean promoting one feature's commits.**
    A `release` ref is a pointer at a SHA, so promoting a SHA promotes **everything merged
    before it** — the unit of *code* promotion is the whole trunk up to that commit, and
    no branching scheme changes that. The unit of *feature* promotion is **the flag**.
    So the owner's requirement is met as: merge continuously to `main`, promote SHAs to
    `release` in batches, and turn each feature on **for production independently, when it
    is ready, by flipping its flag** — which is already this repository's habit and is why
    merges here rarely become incidents.
    🔴 **Cherry-picking one feature's commits onto `release` is FORBIDDEN BY NAME**, and
    the reason is R6 rather than tidiness: migrations are numbered, forward-only and
    applied before services restart, so a `release` that contains migration 191 but not
    190 is a database no ladder describes and **we cannot roll back**. It also
    re-creates the "this fix has to be applied twice" divergence that fast-forward-only
    refs exist to prevent. An agent asked to cherry-pick onto a promotion ref must refuse
    and say so.
  - **D55.5 — three environments; staging is a nightly RE-DERIVATION of production, not a
    maintained copy.** Local/CI → **staging** → production. Staging is rebuilt each night
    from production's own backup, **anonymised on the box before the dump leaves it**
    (DPDP — this is an acceptance clause, not a best-effort step), with the pending
    migration ladder replayed on top. This answers the doctrine's objection instead of
    overruling it: an environment that is *derived* cannot drift from what it is derived
    from. It is the same object as `engineering_practice.md` §1's practice item **P-1**,
    already ranked item 3 of its "fix before customer #1" list — build it once, get both
    the migration rehearsal and the soak.
    ⚠️ **Staging is a real Metorite deployment and R5 binds it identically** —
    `organization_id` populated, RLS on, pooled schema. *"It's only staging"* does not
    create a phase in which single-tenant code is acceptable (D15).
  - **D55.6 — migration numbers keep their scheme and gain a coordinator** (D-C, option
    (a)). The collision fence runs on every PR **including conflicted ones**, plus a
    re-check against `origin/main` at merge. Timestamp/ULID prefixes (option (b)) are
    held in reserve for *if (a) still collides* — they touch the ledger, the replay job,
    the `[0-9]*` globs and the promotion set, and that is a schema-adjacent change for a
    quieter quarter.
  - **D55.7 — promotion cadence: on demand, with a soak floor of one working day for the
    tenant plane and one successful lifecycle rehearsal for the Console plane** (D-E,
    `agent-proposed, owner may overrule`). The ring ORDER is not optional; the clock is.
    The Console plane earns the stricter gate because its blast radius is different in
    kind: a tenant-plane regression annoys one deployment's users, a Console regression
    stops sign-in for **every customer at once** and can mis-bill.
  - **D55.8 — one repository** (D-G): `site/` and `workbench/operator_console/` stay.
    Their deploy, dependency and design boundaries already exist; a repo boundary would
    add only an **access** boundary. **Named reversal triggers:** an outside agency or
    marketing hire who must not see product source (for `site/`), or a separate ops team
    owning the operator console. ⚠️ **Before any operator-console split, two things must
    exist first:** a contract test between the Console's operator routes and the BFF that
    consumes them (there is none today in either topology), and a decision about how
    `.claude/`'s owner-gates reach the new repository — otherwise the surface that assigns
    seats and grants AI credits becomes the one surface with no gate enforcement (D29).
  - **D55.9 — what is still owed from the owner, so it is not mistaken for decided:**
    **D-D** — where staging runs and what it costs (a second VPS, a second Supabase pair,
    or both; external accounts are owner-side); **D-F** — the CODEOWNERS map, which cannot
    be written before there is a second person to name. Both are registered in `HANDOFF.md`.

- **D52 — ClickUp is retired outright, not cut over. Projects IS the
  project-management system of record.** *(owner call, 2026-08-24; owning spec
  `specs/project_management_app.md`, board **WS-39**. Verbatim intent: "remove all
  the ClickUp integrations. The projects app becomes the ClickUp clone itself, and
  we don't have to have an external integration. We have a full-blown project
  management app within Metorite itself.")*
  - **D52.1 — the staged retirement is cancelled, and its gates die with it.**
    WS-27 **c** (two-way sync) is **unbuilt by decision**, not deferred — it was
    blocked on BO-1a/BO-1b and is now cancelled. WS-27 **g** loses its cutover
    half: there is no parity sign-off against an external system because there is
    no external system. What survives of **g** is the retirement half, and it ships
    now instead of behind a migration that will never be scheduled. In §6, WS-27
    gate **(a)** (running either import endpoint against the production workspace)
    and gate **(b)** (enabling the outbound push) are **dead** — an agent cannot be
    asked to refuse an endpoint that does not exist. Gate **(c)** narrows to the two
    acts that are still the owner's: **revoking the ClickUp tokens** wherever they
    are stored, and any **drop of ClickUp-sourced columns on a live database**.
  - **D52.2 — both importers go.** `POST /projects/import/clickup` (live API) and
    `POST /projects/import/from-tasks` (the local `gtd_*` mirror) are deleted. The
    owner was offered keeping the second as a one-shot and declined. This does not
    strand D53's data: the `gtd_*` → `pm_*` move is a **backfill migration** run
    once under R6, not an HTTP endpoint. An importer kept "just in case" is a live
    credential dependency plus a second write path into `pm_tasks`, which is the
    CLAUDE.md §5 second-implementation defect wearing a migration's clothes.
  - **D52.3 — what is NOT deleted, and why.** The `clickup_id` / `clickup_kind` /
    `clickup_snapshot` / `clickup_synced_at` columns on `pm_projects`/`pm_tasks`,
    and the `clickup_*` columns on the `gtd_*` and `acb_graph` tables, **stay**.
    R6 forbids dropping in the same release that stops writing them — the deploy
    applies migrations before restarting services, so old code would meet a dropped
    column. They stop being written and stop being read here; a **later, separate**
    migration drops them. ⚠️ `pm_projects.clickup_id` and `pm_tasks.clickup_id` are
    still GLOBALLY UNIQUE (migration 161 §424) and that is now pointless rather than
    wrong — fold the widening into whichever release drops them.
  - **D52.4 — root `AGENTS.md` constraint 8 is amended in THIS PR.** "Source systems
    are authoritative — Metorite is a read-mostly mirror" was slated to be amended in
    the WS-27g PR, which will now never exist. It stays true of Zoho and Gmail. It is
    **false of project management from today**, and a constraint that is false in a
    file every agent loads is worse than no constraint.
  - **D52.5 — why outright rather than staged.** The staged plan existed to keep an
    operating company running on ClickUp while Metorite caught up. §11.2's parity
    backlog CLOSED on 2026-08-09, and u–z, aa–ag, S1–S6 and ah–bj have landed since.
    The app is not catching up any more. Past that point the connector buys nothing
    and costs a token, a webhook receiver, a poll scheduler, a rate limiter and a
    three-way merge — five things that can break in a product nobody is using them for.

- **D53 — One task store. Tasks is the personal lens over Projects; `gtd_*` is
  retired.** *(owner call, 2026-08-24; owning specs `specs/task_manager_app.md` +
  `specs/project_management_app.md`, board **WS-39**. Verbatim intent: "The projects
  app and the tasks app are tightly coupled to each other. The tasks app is just the
  personal view of the company-wide projects. And in addition, the tasks app has
  personal tasks that are not configured in the projects app because they are specific
  only to the person.")*
  - **D53.1 — `pm_*` is the store of record for every task**, personal or shared.
    `gtd_items` and its satellites are retired.
  - **D53.2 — this is not new architecture; it is finishing WS-27e.**
    `routes/projects/personal.py` has implemented exactly this shape since D-PM-6:
    `/projects/my/inbox`, `/projects/my/project`, `/projects/my/tasks`,
    `PATCH /projects/tasks/{id}/personal`, with the per-member **overlay** on
    `pm_task_personal`. Measured 2026-08-24: that table already carries
    `disposition`, `next_action`, `context`, `energy`, `time_estimate_mins`,
    `is_two_minute`, `defer_until` and `clarified_at` — the GTD overlay, column for
    column. What never happened is the second half: the `/tasks` UI still calls
    `/api/tasks/*` and reads `gtd_items`. D53 says finish it.
  - **D53.3 — a personal task is a PRIVATE task in the member's personal project**,
    not a row in a second table. "I don't want this on the company board" is answered
    by `visibility = private` on a task in the member's own `pm_project` — a grant
    question D12's visibility model already answers — and never by a separate store.
    A second store would re-create the coupling this decision exists to remove.
  - **D53.4 — promotion is a MOVE, not a copy.** Publishing a personal task to a real
    project is an update of `project_id` + `visibility`. No sync, no id mapping, no
    reconciliation, because there was never a second row. Completing it in Tasks
    completes it in Projects because it *is* the same row — that property is the
    entire point, and it is the one a two-store design cannot buy at any price.
  - **D53.5 — retirement is expand/contract (R6), in three releases.**
    (1) the `/tasks` UI moves onto `/projects/my/*` and `gtd_*` writes stop;
    (2) a backfill migration moves surviving `gtd_items` rows into their owners'
    personal projects; (3) a later migration drops the `gtd_*` tables.
    **(2) and (3) against a live database are OWNER-GATE** — the same data-move class
    as WS-29's pooled cutover, registered in §6 by this decision.
  - **D53.6 — what `gtd_*` KEEPS past (3).** `user_settings`, `calendar_day_state` and
    `calendar_rollover_log` are per-member state, not task rows. They are NOT part of
    this retirement. Named here so a later sweep does not take them with the rest.
    ⚠️ **Renamed 2026-09-22**, from `gtd_settings`, `gtd_day_state` and
    `gtd_rollover_log`. The last two belong to D54's app. `gtd_settings` did NOT
    become `calendar_settings`, because it also carries the Tasks app's model tiers
    and capture toggles. It is the member-level sibling of `org_settings`, and the
    owner took that call on 2026-09-22.
  - **D53.7 — the SCHEDULED BLOCK is per-member; the DEADLINE is per-task.**
    *(Taken 2026-08-24 while building S3a; migration **187**.)* `scheduled_start`,
    `scheduled_end`, `flexible`, `is_hard_date`, `actual_start`, `actual_end` land
    on **`pm_task_personal`**, not on `pm_tasks`. This is D53.5's overlay argument
    one axis over, and it is the same fact rather than an echo: two people assigned
    one task hold different *dispositions* because they are doing different things
    with it, and for exactly that reason they hold different *calendars* — each
    blocks their own Tuesday. A `scheduled_start` column on the task would let
    whoever writes last delete the other's afternoon, silently, with neither told.
    **`due_at` is the opposite case and stays on the task**: one date, shared by
    everyone assigned, and a fact about the work rather than about anyone's week.
    ⚠️ `flexible` is **nullable, not `NOT NULL DEFAULT true`** — NULL means "never
    stated", which the reader resolves as flexible but which is deliberately not the
    same as a member pinning it. The Ideal Week packer (WS-21) needs that
    difference: "never stated" is what it is allowed to fill in.
    Verified two-member on real Postgres — `tests/live/live_ws39_s3a.sql`, 8 checks.
  - **D53.8 — the MATRIX, the RANK and WAITING-FOR are per-member too.**
    *(Taken 2026-08-25 building S3a-server-2; migration **188**.)* `important`,
    `leveraged`, `deep_work`, `kept_mine`, `sort_key`, `waiting_on`,
    `delegated_at`, `expected_by` and `last_nudged_at` land on
    **`pm_task_personal`**. Third application of D53.5's argument, unchanged:
    each is a fact about how ONE PERSON is holding the task. "I am waiting on
    Priya" is true for the delegator and false for the doer of the very same
    row; `sort_key` is my drag order in my own list. This closes H-33's
    prerequisite — **every `GtdItem` field now has a `pm_*` home**, so
    S3a-client can be written without silent data loss.
    ⚠️ **`important` is NOT `pm_tasks.importance`, and the names invite the
    mistake.** `importance` is an INTEGER the Projects UI labels **"Priority"** —
    shared, per-task, seen by everyone assigned. `GtdItem.important` is the
    BOOLEAN axis of the Eisenhower matrix, paired with an `urgent` that is
    DERIVED from `due_at` and never stored. Mapping one onto the other (say
    `important = importance >= 3`) would invent a threshold no decision records,
    publish one member's private triage to the whole task, and change what the
    Projects Priority column means. Two facts, two homes; `importance` is left
    alone.
    ⚠️ **AMENDED by D77 (2026-09-23), by owner directive.** The owner asked for
    one field per work fact. The overlay's `time_estimate_mins` is retired, and
    `pm_tasks.estimate_mins` is the one estimate. `important` stays on the
    overlay: D76 lets the shared Priority seed it and never writes it. The rest
    of D53.8 stands.
    ⚠️ **Waiting-For collapses to four columns rather than porting
    `gtd_waiting`.** That table allows many rows per item with a `resolved`
    flag — a delegation HISTORY — but **every reader in the tree filters
    `resolved = false`** (measured: `routes/tasks/core.py:479` and
    `routes/tasks/ai.py:1645`, the only two), and `GtdItem` exposes one of each
    field rather than a list. So nothing displayed is lost. Resolved history is
    deliberately **not** carried; "how many times have I chased this" would be a
    new feature with a new home, not a restoration.
    ⚠️ `clarified_at` is **not** in 188 — it has existed since 147. It was
    WRITTEN on every triage and projected by nothing, so it had been collecting
    a real value no caller could read. A wiring gap, fixed without a migration.
    Verified on real Postgres — `tests/live/live_ws39_s3a_server2.sql`, 9 checks,
    including the partial Waiting index being CHOSEN rather than merely present.

- **D54 — Calendar is its own app under Personal Center.** *(owner call, 2026-08-24;
  owning spec `specs/calendar_focus_os.md`, board **WS-39**. Verbatim intent: "it
  might make sense to also remove calendar from the tasks app and make it into an app
  by itself under personal center.")*
  - **D54.1 — the surface moves.** The calendar becomes **`/calendar`**, a
    top-level pane in the **Personal Center** section of `src/lib/nav.ts`.
    ⚠️ **AMENDED 2026-08-24 while building S2, on two measurements:**
    **(a)** there was never a `/tasks/calendar` route — the calendar was a
    **view mode** (`selectedView === "calendar"`, a `ViewKey` in the shared task
    store), so this is a genuine extraction and there is nothing to redirect;
    **(b)** the gate stays **`feature:tasks`**, not a new `feature:calendar`.
    A new slug is a grant nobody holds: it would ship the app **dark to every
    existing member**, and un-darkening it is an owner-gated role write (§6, the
    WS-24 (d) class) on top of a migration that has to reach a box first — and
    ~~H-1 records `main` as many migrations ahead of every box.~~ ⚠️ **Corrected 2026-08-26 — H-1 no longer exists in `HANDOFF.md` (its Check passed and the entry was deleted), and its premise is now false**: the 2026-08-25 deploy run reported *"Migrations complete (0 applied, 186 already recorded)"*, i.e. the box is current with `main`. The argument for riding `feature:tasks` is unaffected and stands on its own — a new slug is still a grant nobody holds. The calendar lived
    *inside* Tasks, so every `feature:tasks` holder already had it; riding that
    grant keeps reachability exactly as it is. Minting `feature:calendar` is a
    later act that must ship **with** its grant migration, never before it.
  - **D54.2 — it ships `live`, not `preview`, and the fence moves with it.** The
    calendar is reachable today *inside* a live app, so classifying the extracted
    pane `preview` would withdraw a shipped capability. `launch_surface.md` §2's live
    set therefore goes from **eight rows to nine**, and `nav.test.ts`'s count fence is
    updated in the same PR that adds the pane. That fence exists precisely so adding
    a pane without deciding its launch status fails — so this is a deliberate edit,
    not a test that needed fixing.
  - **D54.3 — "Personal Center" is D49's section label, not a Center projection.**
    D49 withdrew the Centers *surface*; `lib/centers.ts`, the `center.*` features and
    the `group:<slug>` grant vocabulary are untouched by this decision.
  - **D54.4 — scope is personal.** My time blocks, my scheduled work, my connected
    external calendars. Center-wide and company calendars are **explicitly out of
    scope**: they need a model for whose blocks are legible to whom, and that is a
    separate owner decision, not an extension of this one.
  - **D54.5 — ⚠️ the calendar has no store of its own, and that changes the ordering.**
    Measured 2026-08-24: `routes/tasks/calendar.py` reads and writes **`gtd_items`
    directly** (scheduling is fields on the task row) plus `user_settings`,
    `calendar_day_state` and `calendar_rollover_log`. There is no `gtd_time_blocks` table and no
    `calendar_accounts` table — WS-21's S1–S4 and the OAuth work are unbuilt, and two
    specs cite those tables as if they exist. So Calendar is a **third lens on the
    same rows**, not a separate system: Projects is the company board, Tasks is my
    list, Calendar is my time. Its own three tables survive D53; its **task reads
    re-point from `gtd_items` to `pm_tasks` when D53's release (1) lands**, which is
    why D54 is sequenced with D53 rather than before it.
  - **D54.6 — WS-21 keeps ownership of calendar BEHAVIOUR** (F2/F3, Focus Shield,
    timeboxing, and Horizons per §4). D54 changes where the surface lives and who
    renders it, not who owns the semantics. External-sync OAuth stays OWNER-GATE.

- **D49 — Flat pricing, one seat, and a launch surface: Centers leave the product,
  ₹500/user/month + AI credits replaces the package ladder, and every app not
  finished is held back rather than shipped half-built.** *(owner call, 2026-08-24;
  owning spec `specs/launch_surface.md`, WS-34.)*
  Four parts, taken together because they are one decision about what we sell on
  day one.
  ⚠️ *Part 1 stays the live offer until D152 takes over at PLN-50 (`seat_plans.md`). Build no new seat, checkout or signup work against it.*
  **(1) Pricing is flat.** ₹500 per user per month, carrying everything that is
  live, plus AI credits metered as before. This **supersedes D23 and D24** —
  `saas_multitenancy.md` §2.4b's Center packages, the two org-wide add-ons, the
  ₹1,800 all-Centers seat and ₹3,000 Complete are retired as customer objects;
  §2.4b keeps its banner as the decision record and prices nothing. **`core`
  stays the one seat slug** (membership IS the seat, D19.3) and is repriced
  rather than replaced: a second slug would immediately raise "which seat does
  this member really hold", which is the CLAUDE.md §5 second-implementation
  defect. **Explicitly NOT superseded:** D19.3's hard cap (assignment still 409s
  with `buy_more` and never auto-upgrades), D32.5's three counts, the entitlement
  seam and the 402-vs-403 partition, and the credit ledger with its
  unpriced-until-measured fence. A flat plan makes the module intersect
  trivially total for a seated member; it does not delete the seam, because
  deleting it is a one-way door the first time we sell a tier again.
  **(2) Centers leave the surface, not the tree.** The "Centers" nav section is
  deleted and the Center landing pages are unlinked; `lib/centers.ts`, the
  `/centers/<slug>` routes, the `center.*` feature rows (migration 140) and the
  `group:<slug>` slice grants (D12) are **all kept, unchanged**. The concept
  stops being a *destination* and stays the *scoping primitive* — deleting the
  registry would take the group vocabulary with it and break the live Projects
  grant model. **D22's Center roster is not repealed**; WS-13/14/15/16 are
  **parked, not cancelled**, and `department_centers.md` stays ACTIVE as the
  design record with a banner. Personal Center survives **as a nav section
  label** — a category of apps mapped to the signed-in person, which was never a
  departmental projection anyway.
  **(3) The launch surface is an allowlist, and it is written down.** Eight panes
  go live (`launch_surface.md` §2); every other pane is marked `preview` and
  disappears from navigation while its **routes, API, tests and board row stay
  exactly as they are**. `preview` is NOT a permission — a member holding
  `feature:email` still does not see Email, because access answers *may you* and
  launch status answers *are we selling it yet*; conflating them would mean
  revoking grants to hide an app and re-granting them to promote it, i.e. a
  migration per launch decision. One escape hatch, `NEXT_PUBLIC_SHOW_PREVIEW_APPS`,
  default OFF, which restores the nav entries and changes no authorization.
  **(4) Seats are a thing a customer admin does, from the app.** Invite → assign →
  release → **Unassigned** → reassign, all four in Organisation, with the same
  four available to an operator per customer. *Unassigned* is a first-class state:
  a released member stays on the roster, stays `active`, and keeps an enabled
  Assign control — which is why the seat surface reads the **gateway's** member
  roster (everybody) rather than only the Console's seat rows (only those who
  ever held one). The invite is **never** rolled back by a failed assign: two
  systems, two transactions, and a member who exists without a seat is precisely
  the state the surface exists to show.
  **Rejected alternatives.** (a) *Delete the Center code.* It is the group
  vocabulary D12's grants are built on; the directive says remove the concept
  from the application, not delete the work. (b) *Delete or 404 the unfinished
  apps' routes.* The directive says they remain in the application, and a route
  that 404s is a deleted app with extra steps. (c) *Hide apps by revoking
  features.* See (3) — it makes a product decision into a data migration and
  makes `/access` lie about why a pane is missing. (d) *A new `flat` plan slug
  beside `core`.* See (1).
  **Owner-gated consequence, refused by name:** anything touching an organization
  that already holds seats on a plan this decision retires — repricing,
  converting, refunding, proration (`launch_surface.md` LS-11, §6 money-on-a-live-
  system).
- **D50 — Member invites: a NOTIFICATION email, a Console membership written at invite
  time, and auto-activation at first resolve.** *(owner-ratified, 2026-08-24. Three
  clauses, one design; specced as `customer_console.md` CP-2f + `subscription_console.md`
  SC-2c, board WS-30/WS-31.)*
  - **D50.1 — no accept-token, ever.** The invite email is a **notification**
    (*"you've been added to &lt;org&gt; on Metorite — sign in with this address at
    `https://app.metorite.com/signin`"*). Identity is proven at sign-in by the IdP
    (Google / email OTP, CP-2d), so there is no token, no query parameter and no secret
    in the mail. A token would be a **second identity system** beside the one
    `user_management_contract.md` already binds, and a mail-borne bearer is a credential
    in a mailbox we do not control. Consequence, stated rather than implied: the email is
    pure copy, so losing it costs the recipient nothing but a nudge — the membership is
    already written.
  - **D50.2 — the invite writes the Console-plane membership IMMEDIATELY,
    `status='invited'`.** `POST /admin/members` mirrors the member into the Customer
    Console's `org_membership` at invite time, so the seats grid sees the person and a
    seat is assignable **before** their first sign-in. **Core-seat burn is unchanged and
    still happens at first resolve (D19.3 / D32.5)** — a membership row is not a seat.
    This is the load-bearing clause: without it an invited member is invisible to
    `GET /me/members`, 404s at `_seat_admin_target`, and — with resolve ARMED — resolves
    `console-empty` and is funnelled into creating **their own** organization instead of
    joining their employer's.
  - **D50.3 — first sign-in auto-activates an `invited` member, guarded to `invited`
    ONLY.** On a successful deployment-arm resolve, a Console membership whose status is
    exactly `invited` is promoted to `active` (and `joined_at` stamped
    `COALESCE(joined_at, now())`). **Never** `suspended`, `removed`, or any other status
    — the guard is the `AND status = 'invited'` in the UPDATE's own `WHERE`, not an `if`
    a later edit can widen. Scope, named honestly: this closes the **registry** half of
    `colleague_onboarding.md` N6b. The **tenant** plane's `app_user.status` is untouched
    by this decision — activation there is still §2 Step 1b (`PATCH /admin/members/
    {email}`), and folding it in is a change to the live auth path with its own ticket.

- **D51 — Subdomain workspaces are WITHDRAWN; the organization is explicit in the UI;
  the multi-org workspace choice is a session claim (MT-1k).** *(owner directive,
  2026-08-24: "Drop subdomains entirely; they can cause future complications. Ensure
  the UI clearly indicates which organization a user is signing into. Since a user's
  email may belong to multiple organizations, provide a way to select and switch
  organizations during login." D50 is the member-invites decision, in flight on
  `ws-30-invites`.)*
  - **D51.1 — one door.** `app.<domain>` is the only product hostname. MT-1f's
    slice-1 code (host parser, proxy branch, flag) is REMOVED, not left dark —
    dark code nobody will flip is future complications by another name. What
    survives is the slug **vocabulary**: `RESERVED_LABELS`/`SLUG_RE` in
    `lib/subdomain.ts` + the gateway slug gate (CP-2c 4a) — a slug is a public
    identifier regardless of DNS. The browser tier now reads NO request hostname
    at all (`subdomain.test.ts`'s zero-reader sweep — the old sole-reader fence,
    inverted).
  - **D51.2 — the organization is explicit in the UI.** A logo-less org's NAME is
    the sidebar caption (`lockup(branding, fallback, orgName)`); the org-less
    signed-in state is an explicit JOIN-vs-CREATE chooser (AccessGate's org-less
    arm — it used to show the suspended-member copy and route nowhere); `/signup`
    says loudly it creates a NEW organization and points invited people back to
    sign-in; `/signin` carries the fork line. Built as WS-35 slice A.
  - **D51.3 — multi-org is a SESSION-CLAIM choice, later.** One email in several
    organizations, selectable at sign-in and switchable in-session — **MT-1k**,
    slices B (session claim + gateway per-request bind from the claim; the claim
    only ever selects among the identity's own memberships, R11) and C (the
    tenant-plane enabler: per-org `app_user` uniqueness — today `app_user.email`
    is globally UNIQUE — plus the H6 re-key's completion). Owner-noted for later
    development; not launch-blocking (first customers' employees are single-org).

- **D48 — H6 identity cutover re-keys RBAC onto `user_identity`, resolved in TWO phases,
  with status mirrored FORWARD.** *(owner-ratified, 2026-08-22. ⚠️ AMENDED by D51,
  2026-08-24: D48's "multi-org active-org = per-request bound org (host = workspace
  choice)" loses its selector — subdomains are withdrawn, so the workspace choice is
  a SESSION CLAIM chosen in UI at sign-in (MT-1k). The claim may only SELECT among
  the identity's own memberships, never grant — the rule survives its mechanism.)*
  H6 re-keys RBAC (`user_role`, `user_permission_override`, `org_group_member`) from
  `app_user.id` → `user_identity.id`, resolved in TWO phases: identity+org+status from the
  RLS-EXEMPT `user_identity` ⋈ `org_membership` on the UNBOUND session (feeds
  `bind_tenant`), then roles/permissions from the RLS-forced RBAC tables on the BOUND
  session within the active org. **`app_user`-as-view REJECTED** (can't preserve the id
  linkage without re-keying anyway; can't express multi-org role-sets; unfences the ~18
  bound RBAC reads; needs `INSTEAD OF` triggers). **Status is mirrored FORWARD into
  `org_membership.status`** (reconcile-from-`app_user` is impossible post-RLS — the
  identity leg reads unbound while `app_user` is RLS-forced). Multi-org active-org = the
  per-request BOUND org (host = workspace-choice). Ships dark behind `IDENTITY_CUTOVER`
  (default OFF); H6 must land dark BEFORE H3 phase-4 promotion. R6 expand/contract.
  *(Slice 3a — this change, WS-29 — records this decision and builds the forward status
  mirroring the read-cutover (slice 3b) depends on: `acb_auth.access.mirror_membership_status`
  on `members.py`'s suspend/remove/reactivate + `provision_member`, and reconcile migration
  183. Still dark: no reader consumes `org_membership.status` yet.)*
  *(Superseded-in-part 2026-08-22 by the H6 ORPHAN-CLOSURE slice, WS-29: the invite/approve
  mirror moved OUT of `provision_member` to its callers POST-COMMIT — `members.invite_member`
  and `access_requests.approve_access_request` — so a rolled-back caller txn commits no shadow
  orphan; and purge now deletes the shadow via `acb_auth.access.purge_identity_shadow`. Decision
  unchanged; only the call site moved. See `saas_multitenancy_handover.md` §H6.)*

- **D47 — The Customer Console SERVICE runs on the production VPS, for now.** *(owner
  call, 2026-08-19: "ok, let's just use the same VPS for the customer console as well."
  Answers `customer_console_infrastructure.md` §5 item 4 AGAINST that document's own
  default — which explicitly invited the disagreement.)*
  1. Own systemd unit + own env file beside `acb-gateway`/`acb-workbench`; the data
     plane is unchanged (D34's Supabase Console project) — a box loss loses no Console
     data, and CP-2b's fail-soft cache covers sign-in through a Console outage ≤24h
     while purchases fail closed.
  2. **Public surface: the Razorpay webhook path ONLY.** Gateway and BFF calls target
     `127.0.0.1` and never leave the box.
  3. **Obligation on the way in:** the deploy pipeline gains the
     `infra/customer_console/` ladder-apply step — closing the recorded "platform_api
     is on the box but inert" gap. Until then the unit's schema changes never land.
  4. **Named move trigger:** the day a second deployment exists, the service leaves
     the box; relocation is re-pointing `CUSTOMER_CONSOLE_URL` (data unmoved).
  5. Deploying the unit, its env file, and its Caddy block remain §6(a) — owner act or
     a dated D45 grant. Artifacts travel as ready-made blocks (plan-guard forbids
     agent writes under `deploy/`).

- **D46 — Self-serve signup is the next build: the apex site, the signup flow, then the
  in-app growth MVP; 2FA/email-OTP documented-deferred.** *(owner directive, 2026-08-19:
  "let us first work on the entire sign-up flow and build that out … Build a basic website
  on metorite.com where users can sign up … They have to set up an organisation, and the
  first user becomes the admin and can then log into the application. Eventually … two-factor
  authentication and email OTP … Not made it by MVP, but documented … Purchasing extra
  seats and then inviting users to fill those seats, buying AI credits are all then done in
  their app, which I want to see an MVP for after building the signup workflow." The
  ticket-mapping below is agent-proposed, owner may overrule.)*
  1. **The apex marketing site is WS-33** (`specs/marketing_site.md`, minted with this
     decision) — D41's "apex reserved for a future marketing site" clause, now exercised.
     One static page, CTA into the signup flow. Apex DNS record + Caddy vhost + deploy stay
     owner acts.
  2. **The signup flow is CP-2c** (`customer_console.md`, minted with this decision) — the
     form over CP-2a's ✅ API, Google-attested identity, GST fields at signup (doctrine
     §3.1), both provisioning planes driven through ONE orchestration (Console
     `/orgs/provision` + migration 179's `provision_organization`), first user = owner on
     both. Dark behind `SELF_SERVE_SIGNUP_ENABLED` (minted there; existed nowhere).
     **Hard dependency: MT-1j slice 4** — CP-2c's step (b) IS the Console↔tenant seam,
     `org_placement` hole included. D36.1 stands: Fracktal onboards through this same flow,
     no first-party bypass.
  3. **2FA + email OTP are CP-2d, DOCUMENTED-DEFERRED** — not MVP by the owner's words;
     the stub records the eventual shape (IdP-attested identity means no password system
     exists to add a factor to; OTP arrives only with a non-OAuth identity ticket) so
     nothing builds against a guess. No board row until minted.
  4. **The in-app growth MVP (seats · invites · AI credits) runs AFTER the signup
     workflow** and is mostly existing tickets: SC-4a's ₹0 checkout is code-complete dark,
     SC-4h is the paid hand-off (needs H-14's Razorpay account), member invites are live
     (`POST /admin/members`), and **credit packs remain blocked on §9 input 4** (the pack
     ladder is an owner price call) — the owner's ask re-sequences these, it does not
     re-litigate D19.2/D23/D24 pricing.
  5. **Sequencing consequence:** CP-2c's chain (MT-1j slice 4 → CP-2c → WS-33 deploy)
     runs ahead of MT-1f (subdomains) and the remaining MT-1j slice-5 ratchet rounds.
     The owner's §6 Fracktal go-live sequence (H3 → provision → Console deploy → flips)
     is unchanged and stays the gatekeeper of anything LIVE.
  6. **The deployment-identity adjudication** *(added 2026-08-19, same day, after the
     slice-4 dispatch audit returned NO-GO on exactly this: nothing said where
     `org_placement.deployment_id` comes from, and CP-2c proposed the auth answer slice
     4 forbade its implementer from taking — one seam, two owners, three answers.
     `agent-proposed, owner may overrule`.)* `POST /orgs/provision` gets **two arms,
     one per ticket**: **MT-1j slice 4** ships the **operator arm** — a required
     `deployment_label` names the deployment explicitly (breaking API change, free
     while the Console is deployed nowhere); provisioning **never moves** a placement
     (same label no-ops, different label 409 — moves are a future operator ticket);
     the sole-deployment `count(*)=1` heuristic is **forbidden by name** (it would be
     a fourth copy of the sole-org guess MT-1j retires). **CP-2c** builds the
     **deployment-key arm** — the key IS the deployment identity, carries no label
     (400 if presented, the R11 rule), and the `{resolve, provision}` capability
     growth stays the owner's §6 (f)/(h) act at issuance. Slice 4 is thereby decoupled
     from D43-2's open sub-question; slice 4 also owns the tenant-side seam function
     (`provision_local_organization`, the one wrapper over migration 179) and CP-2c
     may not invoke the SQL directly.
     ⚠️ **Amended 2026-08-19 (CP-2c's dispatch audit, blocker B1 — same class, same
     day):** the two-arm route cannot keep `deployment_label` required AT THE MODEL,
     so when CP-2c slice 1 lands the model becomes `str | None = None` on the
     `ResolveRequest.org_slug` precedent, both arms' rules move to the handler, and
     the operator arm's missing-label answer moves **422 → 400** — slice 4's
     mutation-proved no-inference fence is amended in that same PR, red-first. Ruled
     in writing in both owning specs; an implementer changes neither silently.

- **D43 — Tenant-side organization provisioning gets its own ticket (MT-1j), and the three
  defaults that shape it.** *(`agent-proposed, owner may overrule`, 2026-08-19 — the D16/D17
  class. Owning spec: `specs/saas_multitenancy.md` §11 **MT-1j**, minted the same day.)*
  **The finding first:** four specs and one migration disclaimed per-org role seeding,
  owner bootstrap and local `organization`-row creation to *"the org-provisioning ticket"*
  (`saas_multitenancy_implementation.md` §7.1/§8 · `customer_console.md` CP-2b §6(k) ·
  `subscription_console.md` `:196`/`:987` · `user_management_contract.md` §3 ·
  `178_billing_purchase_permission.sql:39-48`) — **and that ticket did not exist**, while
  **D36.1** already asserts customer zero onboards through `/orgs/provision`. Each
  individual refusal was correct; the chain had no terminus.
  1. **Seed per-org roles with ONE SQL function, not a role-template table.**
     `provision_org_roles(org_id)` replays migrations 130/131/133/178's grants as data.
     One seeding doctrine — 178's own comment refuses *"a second seeding doctrine"* and
     assumes the successor parameterises the existing one. A template table is more
     general and buys nothing until customers edit system roles, which no ticket asks for.
  2. **Provisioning runs PULL, not push** — the box asks the Console which organizations it
     should host, symmetric with CP-2b's fail-closed resolve, which already carries the
     deployment key. Push would give the Console a write credential into every tenant
     database. ⚠️ **Open sub-question, deliberately not answered by an agent:** if pull
     needs more than the deployment key's `{resolve}` capability, that is a
     credential-scope change and belongs to §6 gate (f).
  3. **H3 (the RLS promotion) is a hard prerequisite for EXECUTING MT-1j against a real
     second organization — and blocks neither building nor R8-testing it.** Provisioning
     org #2 before promotion yields a tenant with **no database-level isolation**:
     `infra/postgres/generated/04_policies.sql` had not been replayed on 2026-08-19
     (`scripts/dev_up.sh` now says that production applied the promotion once), and
     `tests/unit/test_tenancy_boundary.py:126`'s `BASELINE_UNSCOPED` names **114** tables
     carrying no `organization_id` (measured 2026-08-19). A scratch database applies the
     generated phases in-fixture, so the build is unblocked today. **Registered as an
     execution gate in §6.**
  4. **What this decision does NOT do.** It does not move MT-2's one-assignment act
     (D23.2), does not build CP-2a's signup form, does not re-point
     `_BOOTSTRAP_ORG_SLUG` (**D36.3** keeps it as the fresh-box path), and does not
     weaken `key_store._resolve_org` — item 3 of the D33 findings below records that
     convenience as one that **must NOT be "fixed"**, and MT-1j slice 5 threads the
     tenant through the call sites instead.

- **D42 — Customer zero goes through the REAL purchase rails at ₹0: discount codes are a launch feature of the checkout.**
  *(owner directive, 2026-08-18: "ensure that we have some ability to put some
  discount coupon so that [Fracktal] does not have to pay anything, but still
  goes through the payment onboarding process … so that we actually can test it
  out like the production.")*
  1. The checkout (WS-30 SC-4a / **CP-9**) ships WITH operator-issued discount
     codes. The contract is **`subscription_console.md` SC-4g** — minted with
     this decision; do not build a purchase slice that treats codes as a
     later add-on. *(Ticket re-pointed 2026-08-18: this read "CP-8", which is
     the Operator Console. The payment seam had no ticket body anywhere and is
     now `specs/customer_console.md` **CP-9**. SC-4g was **completed** the same
     day — code storage via `keys.py`'s split-key pattern, the two tables,
     percent-in-basis-points against the **pre-GST** base, the named
     `credit_ledger` reason/ref vocabulary, and the honest note that clause 2's
     test-mode rehearsal is not in an agent's reach.)*
  2. The two-leg reality is recorded there and binds: Razorpay cannot capture
     ₹0, so the 100% coupon path completes **without a provider order** while
     writing the identical records (referenced to the redemption id), and the
     capture leg is rehearsed with **test-mode keys**. Together they cover the
     whole flow; neither alone does. A coupon that fakes a capture, or a test
     that skips the invoice, defeats the owner's stated purpose.
  3. Gates unchanged: issuing a code against a live org is owner-gated (the
     SC-4e adjustment gate class); live Razorpay keys stay owner-gated (§6).

- **D41 — “Customer Console” is the name; both IdPs at launch; slug subdomains ride MT-1f; the box is the wiped VPS.**
  *(owner calls, 2026-08-18: rename direction given — "something more
  descriptive about the job that system is actually doing" — concrete name
  recommended and accepted; IdPs and VPS stated directly.)*
  1. **Rename.** The WS-31 engine (D32) is now the **Customer Console** — the
     operator-side system that registers customer companies and manages their
     subscriptions, seats, keys, credits and provisioning. Mapping, applied
     2026-08-18: package `platform_api` → `customer_console`
     (`apps/services/customer_console/`) · ladder `infra/platform/` →
     `infra/customer_console/` (`001_control_plane.sql` →
     `001_customer_console.sql`) · env `CONTROL_PLANE_*` →
     `CUSTOMER_CONSOLE_*` (`_DATABASE_URL` · `_OPERATOR_TOKEN` ·
     `_INTERNAL_TOKEN` · `_ENCRYPTION_KEY` · the workbench billing proxy's
     `_URL`/`_ORG_KEY`) · specs `platform_control_plane.md` →
     `customer_console.md`, `control_plane_infrastructure.md` →
     `customer_console_infrastructure.md` · tests `test_platform_*` →
     `test_customer_console_*` (`_platform_ladder` →
     `_customer_console_ladder`). Pre-rename records below (D32, D33, D34,
     D40, board history) keep the old names — read them through this mapping;
     they are records, not anchors. Two deliberate non-renames: ⚠️
     **`workbench/control_plane/` is NOT this system** — it is the workbench
     UI's historical directory name; renaming it is pure churn across CI and
     design-system anchors and would be its own mechanical PR, if ever. And
     **WS-30 keeps the name Subscription Console** (the *customer-facing*
     billing surface); "Customer Console" always means the operator-side
     platform system.
  2. **Sign-in launches with BOTH Google and Microsoft** (extends D40.4's
     "Google first"). The code is already provider-driven
     (`workbench/control_plane/src/auth.ts`; issuer defaults to
     `organizations`, i.e. any customer's directory). The Microsoft half is
     an owner act: a **multi-tenant** Entra app registration with redirect
     `https://app.metorite.com/api/auth/callback/microsoft-entra-id`, then
     `AUTH_MICROSOFT_ENTRA_ID_ID`/`_SECRET` in the box `.env` with
     `_TENANT` left **unset** (setting a tenant GUID pins sign-in to one
     directory — the exact defect CP-0 removed).
  3. **Per-tenant hostnames (`<slug>.metorite.com`) are MT-1f, unchanged**
     (`saas_multitenancy.md` §MT-1f): the subdomain is a *lookup*; the tenant
     claim rides the authenticated session; sign-in stays on the fixed host
     `app.metorite.com` because OAuth redirect URIs cannot be wildcards. DNS
     gets a **wildcard `*.metorite.com` A record now** so MT-1f needs no DNS
     act later. Wildcard TLS is a Caddy change under `deploy/` (owner-gated)
     when MT-1f ships: on-demand TLS gated by an `ask` endpoint backed by the
     org registry, or a DNS-01 wildcard cert — decided then, not now.
  4. **The production box is the existing VPS, wiped.** The old CommandCenter
     deployment on it is torn down, not migrated; Fracktal re-onboards as a
     customer through the product path (D36). Wipe and SSH-credential
     rotation (H-3) are one owner session.

- **D40 — Production identity & topology for the Metorite fork.**
  *(owner calls, 2026-08-17: control-plane placement picked directly; domain
  layout and IdP explicitly delegated — "help me make these decisions for me" —
  recommended and accepted in-session.)*
  1. **Hostnames:** `app.metorite.com` (workbench) + `api.metorite.com`
     (gateway). The apex is reserved for a future marketing site and should
     redirect to `app.` until one exists. Rationale: the app's hostname is
     effectively immovable once OAuth redirect URIs, `NEXTAUTH_URL` and
     bookmarks pin it, so the apex stays free from day one, and per-tenant
     slug subdomains (MT-1f) coexist under the same apex when built.
  2. **Tenant database:** the owner's Supabase project, reached through the
     session-mode pooler. The complete ops delta and its traps live in
     `docs/EXTERNAL_POSTGRES.md`.
  3. **Control plane:** a SECOND Supabase project — never the tenant DB. Both
     planes define an `organization` table with different shapes
     (`infra/customer_console/001_customer_console.sql` — pre-D41:
     `infra/platform/001_control_plane.sql` — vs
     `infra/postgres/130_org_access_control.sql`); they cannot share a schema.
  4. **Sign-in:** Google first (Fracktal is a Google Workspace shop; identity
     is keyed by email, not provider, so the provider switch is transparent
     to `app_user` rows). The signin surface renders whichever providers are
     configured, so Microsoft Entra returns by configuration alone. An Entra
     app registration, when used, must itself be multi-tenant — Azure
     configuration, owner act (`saas_operations_doctrine.md` §8).

- **D39 — Pending work crosses sessions in the REPO, not in the owner's head.**
  *(owner-directed 2026-08-14: "I don't want to remember anything… create a
  system so old sessions can put information into and remove information from
  the system prompt as needed.")* `project-docs/HANDOFF.md` is a **queue of
  actions**, injected at session start by `.claude/hooks/session-handoff.mjs`
  and maintained by `/handoff`. Sessions append when they create an obligation
  and **delete** when its Check passes.
  ⚠️ **The design constraint that shapes everything else: this must not become a
  second board.** §2 is the only current-state authority, and a mutable queue
  that also described state would be the CLAUDE.md §5 defect in its purest
  form — two descriptions of one truth, and the *stale* one trusted precisely
  because it is the one loaded into every prompt. So an entry may never restate
  state; it carries a **Check**, a cheap read-only command whose output says
  whether the entry is still real. A stale entry then costs one command and gets
  deleted, and it can never be quietly believed, because believing it requires
  running something that would have contradicted it. Two Checks were wrong in
  the first draft and both were caught by running them — which is the mechanism
  working, not an argument against it.
  **Why a hook rather than a line in CLAUDE.md:** CLAUDE.md is the router, edited
  when the architecture changes; a queue changes every session, and a stale entry
  inside a stable document is indistinguishable from doctrine. Separate file,
  separate lifetime, separate trust level. The hook does **not** execute Checks —
  running commands out of a markdown file at session start would be an
  arbitrary-execution seam pointed at the one file every session loads — and it
  fails open and silent, so a missing or malformed queue can never stop a session
  starting. **R7 fence:** `.claude/hooks/session-handoff.test.mjs`, blocking in
  CI beside `plan-guard`'s, covering the silent failures (no file, garbage file,
  content below `# DONE` resurfacing as live work, `[OWNER]` surviving into the
  injected text).

- **D38 — Billing is a surface we own, and the tax invoice is OURS to issue.**
  *(owner-directed 2026-08-13: admins must be able to download bills for AI usage
  AND subscriptions, monthly, see all of them, and manage their billing. Owning
  spec `subscription_console.md` **SC-5**.)*
  1. ⚠️ **Corrects a wrong assumption carried since WS-30 was written.** Its
     non-goals called invoicing and tax *"the processor's job"*. **That does not
     survive Indian GST:** Razorpay collects money and issues a *payment
     receipt*; a **tax invoice** is the obligation of the **supplier of record**,
     which is us. It must carry OUR GSTIN, our serial, the SAC code, the place of
     supply and the CGST+SGST vs IGST split — none of which a processor can
     assert on our behalf. Left as-is, a year of invoices turns out
     non-compliant all at once.
  2. **One billing home, two document types.** The admin sees one chronological
     list; underneath, a seat subscription (recurring, monthly) and a credit pack
     (discrete prepaid sale) are **separate documents**, because they are
     separate taxable events. Merging them would mean delaying the credit invoice
     to the cycle boundary or back-dating the subscription — both wrong.
  3. **Three rules that are law, not preference, and all three constrain the
     schema:** invoice serials are **gapless and sequential per financial year**
     (April–March) and allocated at *issue* not at *attempt*, so a failed payment
     consumes no number; **an issued invoice is never edited**; corrections are
     **credit notes** referencing the original. SC-4e's ledger adjustment and a
     credit note are two halves of one act.
  4. **Download is the deliverable, not a list view.** Per-invoice PDF plus a
     period export, all history, forever, with **no processor round-trip** —
     which is also what keeps it working if we ever change processor.
  5. **The billing profile is admin-editable**: legal name, GSTIN, billing
     address and **state** (it decides the tax split, so it is not cosmetic),
     a billing contact distinct from the login, and a PO/cost-centre reference
     that mid-size finance teams require. A GSTIN edit is a tax-relevant act and
     lands an audit row; a state change affects the NEXT invoice, never a past one.
  6. **E-invoicing (IRN) is designed for, not built.** Mandatory above ₹5 crore
     turnover; SC-5b's field set is deliberately the IRN field set, so compliance
     later is registration plus a QR code rather than re-modelling invoices.

- **D37 — The AI-credit product: how customers buy, and how they find out.**
  *(owner-answered 2026-08-13 in session; owning spec `subscription_console.md`
  SC-4, which was previously a one-sentence placeholder. The credit ENGINE was
  well specced — ledger, rating, rollover, gate, member caps; the credit
  PRODUCT was not, and this closes that.)*
  1. **Fixed packs, self-serve** via Razorpay — not a free-text amount. Every
     pack is priced **under ₹15,000** so a repeat purchase never trips the RBI
     e-mandate AFA threshold, which would otherwise demand an OTP from a
     customer who is already dry mid-workflow (D33.4b). **Auto-top-up ships OFF**
     and opt-in, reversing §3.3's "default for paid plans": an auto-charge that
     silently fails at the cap is worse than one that never existed.
  2. **Alerts are delivered, not merely rendered.** Email to billing admins at
     80% / zero / failed top-up, an in-app banner while the condition holds, and
     **the affected member is told why their own call was refused and who to
     ask** — without figures. The 80% state was previously specced only as
     something the console draws, which requires the admin to already be
     looking. Once per cycle, not per call. *Operator-side push was considered
     and declined: CP-8's console already shows burn across all customers.*
  3. **Runway, not just balance.** "About N days left at your current rate" is
     the number that prompts a purchase; a balance alone is not.
  4. **Adjustments are ledger rows, distinguishable forever.** Goodwill credits
     after a runaway agent get `reason='adjustment'` plus a mandatory note —
     never an edit, and never indistinguishable from a purchase. 🔴 OWNER-GATE
     against a live org.
  5. **A monthly usage statement** the customer can export, read from
     `usage_rollup` so it survives the 90-day raw retention.
  6. **GST on prepaid credits — working assumption: TAXED AT PURCHASE**
     *(owner, 2026-08-13: "GST will probably apply".)* Credits are read as a
     **single-purpose voucher**: the supply is identifiable at issue — one
     supplier, one service, one SAC, one rate — which is the condition that puts
     the tax point at issue rather than redemption. **This unblocks SC-4a**,
     which may now issue a tax invoice.
     Two consequences built in rather than discovered: **(a) consumption is not
     a taxable event**, so SC-4f's usage statement is *informational* — no
     serial, no tax line, and it says so on its face, or the same supply is
     taxed twice; **(b) expiring or unused credits need no adjustment**, since
     tax was discharged at purchase and D32.6 already makes credits
     non-refundable in cash. That the two rules agree is a point in favour of
     the reading.
     ⚠️ **Still confirm with a CA before the first invoice goes out.** The design
     is robust either way: `invoice.tax_point` (`purchase | redemption`) is
     recorded **per document** rather than assumed in code, so a reversal is a
     policy flip plus credit notes — not a re-model. **"Probably" is not
     settled, and never appears in customer-facing copy.**

- **D36 — Fracktal Works is customer zero, and gets no special path.**
  *(owner-directed 2026-08-13: "Fracktal Works itself becomes another
  organization that is signed up as a tenant.")*
  1. **Fracktal signs up through the same provisioning flow as any customer** —
     same `/orgs/provision`, same trial, same seat cap, same credit ledger, same
     lifecycle. It is an `organization` row, not a hard-coded identity.
  2. ⚠️ **Therefore: no first-party bypass, anywhere.** No `if org == 'fracktal'`,
     no "internal" flag that skips the seat cap or the balance gate, no
     `EXECUTIVE_EMAILS` shortcut into a customer-shaped surface. Every such
     branch is a code path that only WE exercise, which means the path our
     customers use is the one nobody tests. Recorded as a rule because the
     temptation arrives disguised as convenience, usually at 6pm before a demo.
  3. **The `default` bootstrap org stays** (`acb_auth/access.py`
     `_BOOTSTRAP_ORG_SLUG`) as the first-run path for a **fresh box**, and is
     not Fracktal's tenancy. D33.5's finding is unchanged: provisioning a
     *customer* organization never routes through that constant.
  4. **This is the dogfooding argument, and it is the point.** If seat
     exhaustion, a suspended-state lockout or a credit soft-block is unpleasant,
     we feel it first and on our own operations — which is the only reliable way
     these get fixed before a customer meets them.
  5. **Consequence for the test deployment:** the acceptance bar for "the
     platform works" is *two* organizations provisioned through the same API,
     with data isolation demonstrated between them — not one org that happens
     to be us. MT-1i's two-org fixture is the tenant-side half of the same
     proof.

- **D35 — Two consoles, two deployables: the customer's inside the product, ours
  outside it.** *(owner-accepted 2026-08-12 — agent-recommended in session, owner
  replied "everything looks good"; sub-parts 3 and 4 are the ones a future agent
  would otherwise "fix". Owning specs: `subscription_console.md` (WS-30) and
  `saas_multitenancy.md` §4.1a.)*
  1. **Subscription Console — inside Metorite**, at `/settings/billing` in
     the workbench, admin-gated, one org, tenant-scoped. Unchanged from
     `subscription_console.md`; restated here so both halves sit in one place.
  2. **Operator Console — a SEPARATE Next.js app** in this monorepo, deployed at
     its own hostname. Chosen over a gated route tree inside the existing
     workbench because *"they share tables and must never share routes"* is then
     enforced **structurally** — the surfaces are different applications — rather
     than by a guard that is one misconfiguration away from serving cross-customer
     data into a tenant's UI. **R7: the fence is the deployment boundary itself,
     not a test.**
  3. ⚠️ **The Operator Console SHOULD pin one directory — ours.**
     This is the exact assumption D33.1 recorded as fatal, and it is **correct
     here**: the console is staff-only, and every user of it *is* in our
     directory. **Do not "fix" this to multi-directory** — that would widen a
     cross-customer surface to identities we do not control. D33.1 binds the
     *customer* product; this is its inverse and the distinction is the point.
     ⛔ **The MECHANISM moved on 2026-09-01. D70 makes the directory GOOGLE
     WORKSPACE, and `hd` the claim.** This clause read *"one Microsoft Entra
     directory"* until then. The intent above is unchanged, and it still
     binds.
  4. ⚠️ **The Operator Console is EXEMPT from the theming engine**
     (`workbench/control_plane/AGENTS.md`'s eight rules and its conformance
     suite). "One product, one look" exists for surfaces **customers** see; this
     is an internal tool for a handful of staff. Exempt structurally — it is a
     different app, so the conformance suite does not scan it — which is why the
     exemption must be *written down* rather than merely observed.
  5. **Neither console is on the critical path to customer #1.** Provisioning,
     seat assignment, credit grants and balance reads all work through the
     Control Plane API today (CP-1). The console makes that pleasant; it does not
     make it possible — which is why the **Operator** console is CP-8 and
     deliberately last. **Revenue order is enforcement, then checkout:** CP-3 →
     CP-4 → CP-6 makes credits real and sellable against a hand-issued invoice
     (D19.4's manage-only launch posture), and **CP-9's** self-serve checkout
     follows once manual invoicing is the bottleneck rather than the plan.
     Shipping checkout before enforcement would mean taking money for something
     we cannot yet limit.
     > ⚠️ **Corrected 2026-08-18.** This clause said *"CP-8's self-serve
     > checkout"*. CP-8 is the Operator Console and reconciliation and always
     > was; the checkout's payment seam had **no ticket anywhere** until it was
     > minted as **CP-9** (`specs/customer_console.md` §6). Two consequences of
     > this clause that a dispatching agent must read together: the ordering
     > binds the **flip to live checkout**, not the dark build — CP-6's
     > mechanism is already BUILT with its refusals OFF behind
     > `CUSTOMER_CONSOLE_SPEND_GATE` — so CP-9 and WS-30 SC-4a/SC-4g are
     > dispatchable now, and the four-item flip set is in `subscription_console.md`
     > SC-4a.

- **D34 — Supabase is the Control Plane's database AND its authenticator.**
  *(owner call, 2026-08-12: "Let's use Supabase for auth configuration." Owning
  spec: **`specs/customer_console_infrastructure.md`** *(pre-D41:
  `control_plane_infrastructure.md`)*, whose §4 recommended exactly
  this and whose §3 disqualified Firebase on technical grounds.)*
  1. **Managed Postgres, Mumbai (`ap-south-1`)** for DPDP residency (§2 R-f).
     CP-1's migrations apply **unchanged** — Supabase *is* Postgres, which is
     why this decision was safe to take late and stays reversible by `pg_dump`.
  2. **Supabase Auth is the authenticator** — Google, Microsoft and email/OTP for
     customers on no directory at all. This is the half of CP-0 that was never
     code: the providers are wired, but *operating* per-customer SSO is work we
     now buy instead of build.
  3. **NextAuth keeps issuing the Metorite session; Supabase Auth becomes
     one upstream provider inside it** — *not* a replacement. Chosen over
     swapping NextAuth out because it (a) preserves **D32.4 exactly** (the
     Control Plane owns the registry, CC issues sessions), (b) keeps CP-0's
     conditional-provider wiring and its 16 fences rather than discarding them,
     and (c) does not cut the **live auth path** of a running system in the same
     quarter as everything else here.
  4. **Supabase Auth authenticates; it never decides entitlement.** Seats,
     membership and credits stay the Control Plane's authority. A signed-in
     person with no seat is still refused at `/registry/resolve` — sign-in and
     *admission* are two questions and Supabase answers only the first.
  5. ⚠️ **Do NOT adopt Supabase's client-direct + RLS idiom.** That is the
     *tenant* plane's model and explicitly wrong for this plane, which is
     cross-tenant by design (§0.9.2). Our FastAPI service stays in front; no
     browser talks to Supabase directly.
  6. 🔴 **OWNER-GATE:** creating the project, configuring providers, and holding
     the keys. Everything above is buildable against fixtures without them.

- **D33 — The personal-brain assumptions that do not survive, and the two nobody had
  found.** *(owner-directed 2026-08-12 — "we might have made a lot of decisions
  initially that are not scalable anymore… create documentation to overwrite some of
  the initial architecture decisions"; audit `agent-taken` and measured against the
  working tree the same day. Owning spec: **`specs/saas_operations_doctrine.md`** —
  §2 the eight capability domains, §3 the Indian commercial/legal layer, §4 the
  twelve-finding audit, §5 the gap table.)*
  1. **Two findings are NEW, in one file, and both block customer #1 —
     not customer #2.** `workbench/control_plane/src/auth.ts`: **(a)** sign-in is
     pinned to **one Microsoft Entra directory** (*"the tenant-level app registration
     ensures only users in the Fracktal Microsoft 365 directory can sign in"*) — a
     paying customer's staff are not in our directory, so **today the product can
     onboard exactly one customer: us**; **(b)** auth **fails OPEN** when unconfigured
     (*"if no AUTH_MICROSOFT_ENTRA_ID_ID is set, middleware allows all traffic"*) —
     a mis-provisioned production box is wide open and reads as working. **No existing
     ticket covered either.** Now **CP-0**, ordered ahead of the whole WS-31 sequence.
  2. **There is no signup.** No `signup`/`register`/`onboard` route exists in the app
     tree; the only way in is `ensure_owner_bootstrap()` promoting an
     `EXECUTIVE_EMAILS` address (`acb_auth/access.py:581`). Invite-only is a product
     decision; *no signup at all* is a missing product. Now **CP-2a**, with
     provisioning required to be **idempotent and resumable**.
  3. **Not every old convenience is a defect, and one must NOT be "fixed".**
     `ProviderKeyStore._resolve_org` resolving "the sole organization" and **raising
     once a second exists** (`acb_llm/key_store.py:124`) is the correct pattern — it
     **fails closed and names its successor**. Recorded so a future agent does not
     helpfully replace it with a silent default. `colleague_onboarding.md` likewise
     stays as-is: it is the **internal staff** path and must not be merged with the
     customer path, because a customer is not a colleague — no shared directory, no
     shared threat model.
  4. **Three build-order changes with legal, not architectural, reasons**
     (`saas_operations_doctrine.md` §3, sources dated in §9 — re-check before relying):
     **(a)** capture **GSTIN + registered state at signup**, in the org-creating slice
     — SaaS is an 18% service supply and B2B invoices need both; **(b)** the **RBI
     E-mandate Framework 2026** clears recurring debits without OTP only to
     **₹15,000/transaction**, which makes ~25 seats at ₹600 a real product boundary,
     makes annual billing a friction escape rather than just a discount, and means
     **auto-top-up above the cap will fail exactly when a customer is out of credits
     mid-workflow** — so cap the default top-up below it and treat a failed mandate as
     the §3.3 soft-block path; **(c)** **model the DPDP consent record now**, while the
     tables are empty — *model training / product improvement / benchmarking are named
     secondary purposes needing their own consent*, which for an AI product is the
     sharp edge (Consent Manager obligations Nov 2026, full compliance May 2027).
  5. **Two capability domains have NO owner** and need one before customer #1:
     **compliance** (§3.3, and it carries a date) and **per-tenant restore** (D31 /
     `saas_multitenancy.md` §6.6 — a whole-cluster restore rolls every other customer
     back). Naming them here is not the same as ticketing them; both still need a
     seven-point contract before dispatch.
  6. **The audit is the record; do not re-run it from the same starting point.**
     Findings 6, 7, 9, 10 and 12 were already tracked (MT-1i, §6.3, D31, D32.7, D10) and
     are listed in §4 only so one table answers "what did we assume as a personal app".

- **D32 — The platform engine: eight calls taken 2026-08-12** *(owner-directed in
  session — "Metorite is evolving to a SaaS platform… I want to rework the way
  we set up model access"; the sub-calls marked `agent-taken` were delegated
  explicitly: "you can take the decisions accordingly". Owning spec:
  **`specs/customer_console.md`** *(pre-D41: `platform_control_plane.md`)* (WS-31).)*
  1. **⚠️ `saas_multitenancy.md` §3.1 is REVERSED.** Its blockquote —
     *"Do not reintroduce a separate proxy. The gateway's /v1 already IS the
     proxy"* — no longer binds. **The reason it gave still binds**: Metorite
     must not grow a second tenancy boundary, and it does not, because the Router
     sits OUTSIDE CC as a supplier and never resolves a CC session. What §3.1 did
     not weigh is **§5.1's silo rollout**: with one deployment per customer,
     "meter inside Metorite" puts the rate card, the margin and the credit
     balance on the customer's own box, N times over. A meter the metered party
     hosts is a suggestion. §3.1 carries a banner pointing here.
  2. **The Control Plane is ONE CENTRAL SERVICE, built at full scope now** —
     org registry, subscriptions, seats, AI metering and routing together, not AI
     alone. This is `§0.9.2`'s Control plane extracted from each deployment rather
     than a new concept, and it pulls MT-2/MT-4 forward of their board position.
     *(Owner chose full scope over the narrower agent recommendation; the size
     was flagged and accepted.)*
  3. **D15 is untouched.** Tenancy stays a ROW (`organization_id` + FORCE RLS at
     the seam); the deployment stays a PLACEMENT. Silo-vs-pooled remains a
     `tenant_placement` row. The Control Plane is what makes that indirection
     worth having — it can move a customer between placements; N sovereign
     deployments cannot.
  4. **Identity: the Control Plane owns the registry; Metorite keeps issuing
     sessions** (`agent-taken`). Global `user_identity`/`org_membership` authority
     moves central; NextAuth Google SSO and the session cookie stay exactly where
     they are, resolving against the registry on sign-in and caching the answer
     into migration 159's (currently inert) tables as a projection. **No
     authentication server is built and nothing on the live auth path is cut
     over.** Cost accepted: deprovisioning is cache-TTL fast, not instant. The
     full-IdP option is not foreclosed — the registry table is the same either way.
  5. **Seat semantics, defined once** (`agent-taken`): purchased =
     `SUM(seat_grant)`, assigned = live `COUNT(seat_assignment)`, available =
     the difference. **Membership is the Core seat (D19.3, unchanged)** and a seat
     is consumed at **first successful sign-in resolution**, not at invitation —
     an invited person who never signs in costs nothing. D19.3's hard cap is
     carried verbatim: over-assignment is a **409 with a buy-more payload**, never
     an auto-upgrade.
  6. **Credits roll over indefinitely while the subscription is active**
     (`agent-taken`, owner-stated intent "credits that roll over monthly").
     Balance is a ledger sum, so rollover is the default and expiry is what would
     need machinery. Not refundable in cash; expire only at `cancelled` + export
     window. No purchase-lot tracking until a grant with an expiry exists.
     **D19.2 is carried unchanged** — ₹10 credit, fractional draw at provider
     cost × 2, INR-native rate card, LLM + per-minute STT metered, embeddings and
     WhatsApp per-number fees absorbed into package prices.
  7. **Model access is reworked: customers never see a model** (`agent-taken`).
     Tiers are the only vocabulary outside the Router; `_TIER_ALIAS_MAP`
     (`acb_llm/client.py:86`) becomes a cache of a Router-published **tier
     capabilities document**, not truth. The customer-facing provider/model/tier
     picker is **removed from the product** (it was correct for a personal
     application where the operator was the user). A bare model id is **rejected
     400, not coerced** — silent coercion (`_model_resolution.py:35`) hides a
     misconfigured agent behind a bill. Consequence: adding `tier-vision` /
     `tier-embed` / `tier-voice` later is a data change, so **this decision
     deliberately does not decide them**.
  8. **Per-member metering and WS-16 Phase E are ONE mechanism**, as the board
     already required ("design once, serve both"). Credits are an **org pool**;
     a per-member cap is a policy against the pool, never a sub-wallet, so
     unallocated headroom is never stranded. Default on exhaustion is **degrade to
     `tier-fast`**, not block — which is itself an argument for keeping tiers.
  > 🔴 **Unchanged prerequisite:** per-org keys are meaningless until
  > `GATEWAY_INTERNAL_TOKEN` is split from `LITELLM_MASTER_KEY` (§6, measured
  > 2026-08-05 as byte-identical). Owner's act, via redeploy.

- **D31 — D15 re-tested against Odoo, Salesforce and SAP; it stands. One gap found.**
  *(owner-raised 2026-08-11 — "Odoo is also a large complex app with multiple sub-apps
  for one company; is shared-database still ideal?"; agent-answered,
  `agent-proposed, owner may overrule`.)* Full record in **`saas_multitenancy.md`
  §0.9.9**; do not re-run the comparison from the same starting point. **The rule it
  yields: what forces a database per customer is not customization, it is
  customization implemented as DDL.** Odoo adds a custom field by issuing real DDL and
  keeps modules/views/rules as rows in the tenant database, so its tenants cannot share
  one — a fact about Odoo's implementation, not about RLS (Odoo's own `ir.rule` is
  row-level filtering, trusted to separate legal entities inside one database).
  Salesforce/ServiceNow/NetSuite run the deepest per-tenant extensibility in the
  industry **pooled**; SAP's answer to the same pressure was to constrain *how*
  extension is expressed (key-user + side-by-side on stable APIs), not to silo. We are
  already on the metadata side and shipped it: `155_projects_custom_fields.sql` —
  definitions as rows, values as JSONB + GIN — and apps as rows (migration 114).
  **Recorded against ourselves:** SAP CAP runs §7 item 1c's schema-per-tenant in
  production, and it survives rejection here only because *we* ship continuously
  against a 160+ file ladder applied before restart with no rollback — so §7 item 1c
  now carries that as the first rejection to re-open if our cadence changes.
  **The one genuine finding: there is no per-tenant restore — only a whole-cluster one
  (§6.6).** Due before customer #2, not before customer #1 (with one tenant they are the
  same operation). **Caution carried:** keep custom fields typed and narrow; a general
  EAV/metadata platform is a priced feature with its own spec, not a pattern to spread.
- **D30 — `CLAUDE.md` at the repo root is the always-loaded briefing.**
  *(owner-directed 2026-08-10 — "any cloud instance must understand the
  development philosophy, the work plan and the architecture at all times".)*
  Claude Code auto-loads `CLAUDE.md` into **every** session including cloud and
  headless ones; the repo had none, and the 16 KB root `AGENTS.md` is not
  guaranteed to be in context at session start — so a cloud instance began
  blind. `CLAUDE.md` is a **router plus the minimum that must be known before
  the first tool call**, and deliberately duplicates nothing: where truth lives
  and in what order (INDEX → §1 rules → §2 board → §6 gates → §3 decisions →
  engineering practice → owning spec); the architecture in one screen (Centers
  are projections · apps have two access paths and one permission model ·
  modules are billing atoms and Center packages are what customers buy · tenancy
  is a row and we are multi-tenant from customer #1 · visibility is
  private→Center→org); the non-negotiables (never commit on main, refuse
  owner-gated work by name, R5/R6/R7/R8/R1, verify delivery by evidence); the
  development method (one narrowed slice, audit → implement → verify → review →
  PR → stop, verifier ≠ implementer, adversarial reviewer, re-verify anchors,
  extend seams never fork them, short branches); what NOT to do (re-litigate
  D1–D29, refactor to conform, build a second way to do an existing thing, mark
  done from the write-up); and the environment traps that waste the most time.
  **Rule: `CLAUDE.md` stays a router.** Anything that grows into content belongs
  in an owning spec with a pointer here — a briefing nobody finishes reading is
  a briefing nobody follows.
- **D29 — The agent harness is tracked in git; derived indexes are not.**
  *(owner-raised 2026-08-10 — "cloud instances should use the full development
  philosophy"; `agent-proposed, owner may overrule`.)* `.claude/` was a **blanket
  gitignore**, so every checkout that was not the owner's laptop — a cloud Claude
  instance, a fresh clone, a headless run, an agent's own worktree — ran with
  **no `plan-guard`** (i.e. no §6 owner-gate enforcement at all), no
  supervisor-worker agent definitions and no `/next-ticket`. A safety control was
  travelling by accident. **Now tracked:** `.claude/AGENTS.md`, `agents/`,
  `commands/`, `hooks/` (`plan-guard.mjs` + test, `rtk-bash.sh`),
  `settings.json` — scanned, no secrets. **Still ignored:**
  `settings.local.json` (per-machine), `worktrees/` (ephemeral checkouts),
  `scheduled_tasks.lock`, `skill-observations/`, `skills/` (third-party bundles —
  tooling, not doctrine). **Derived artifacts stay ignored and are rebuilt:** the
  CodeGraph index (`.codegraph/`) would be large, churn every commit and conflict
  every merge; its config (`.mcp.json`, `codegraph.json`) is already tracked, so a
  fresh environment installs the tool and builds its own. General rule: **anything
  derivable from source is rebuilt on the new machine; only sources of truth are
  tracked.** Fence (R7): `node .claude/hooks/plan-guard.test.mjs` now runs
  **blocking** in `pr-check`. Recorded in `engineering_practice.md` §5.1.
- **D28 — The development doctrine is written down and three of its rules
  bind.** *(owner-requested 2026-08-10 — "document all of this for our
  development process"; the doctrine itself is `agent-proposed, owner may
  overrule`.)* Owning spec: **`specs/engineering_practice.md`** (CONTRACTS &
  DOCTRINE in `INDEX.md`). Two premises: **(i)** our failures are *delivery and
  integration* failures, not coding failures — the evidence table in §0.1 is
  seven measured incidents from one fortnight, none of which a unit test could
  see; **(ii)** *a rule binds an agent only when a test refuses to break it*,
  which R5 already said and R7 now generalises. Recorded as binding: **R6**
  expand/contract migrations (the deploy applies migrations before restarting
  services, so old code always meets new schema), **R7** name-the-fence, **R8**
  real-database verification for SQL plus verified-red-first and mutation
  testing. Recorded as doctrine, not enforced: deploy≠release with **ring order
  us → one friendly customer → all** (the silo phase makes rings free), seam-based
  work partition with short branches and a **3–4 in-flight cap** (long branches
  are the single root cause behind the renumber trap, the cross-PR fences and the
  duplicated tenancy design), the adversarial-reviewer rule, and the
  customer-grade definition of done (delivery verified by evidence, never by a
  green job). §8 lists five items to close before customer #1, each pointed at an
  existing board row — SHA-in-`/health` (WS-25), off-box backup (BO-23,
  owner-deferred and **due for revisit**), migration rehearsal against a
  prod-shaped restore (WS-5, new), RLS promotion (MT-1b), lifecycle-sweep tenant
  binding (MT-1d).
- **D27 — The WS-27 × WS-29 alignment audit.** *(agent-run 2026-08-10 at the
  owner's request; findings fixed or recorded the same day.)* **Verdict:
  substantially aligned** — the Projects app's 19 `pm_*` tables are all
  tenant-keyed, `routes/projects/` uses the one shared seam with no Redis and
  no route reading a tenant from request input (R5 a–e hold), and no `pm_*`
  column repeats the CRM `organization_id` homonym. **Three gaps, all closed or
  ticketed:** (1) **the generated RLS set was stale and contained a phantom** —
  `pm_intake`/`pm_task_watchers` had no policy in any phase file (they would
  have promoted tenant-keyed but cross-tenant readable), and
  `04_policies.sql` carried `ALTER TABLE if ENABLE ROW LEVEL SECURITY`, a
  statement that cannot run, in a script promoted **by hand against production**;
  root cause was the generator regexing `CREATE TABLE` out of comment prose.
  Fixed: comments stripped, phantom names now RAISE, set regenerated (135
  tables), and a new CI fence compares the committed artifact against
  `discover_tables()` — nothing did before. (2) ~~**`run_lifecycle_sweep` sweeps
  every tenant's projects with no predicate on a scheduled path H2 never
  reaches**~~ ✅ **CLOSED 2026-08-10 by WS-27aa** — the sweep takes a required
  `organization_id` (blank → `TenantUnbound`, before any statement) and filters
  roots on it; `_pm_lifecycle_sweeper` resolves that tenant from the workflow
  **owner** through `app_user` (the `workflows` table has no `organization_id`
  until H3 phase 1) and binds `tenant_session(org)`. MT-1d's own "it needs a
  per-tenant loop" is struck: the loop is over *workflows*, one per tenant —
  a loop inside the sweep would be the unbounded-job shape H4 forbids. Proven
  two-org against a real Postgres (`tests/live/live_ws27aa.py`, 23 checks). (3) **`resolve_organization_id` resolves the tenant from
  inside the session and encodes one-person-one-org** — recorded on **H2/H6**,
  which also gained the measurement that 21 `app_user`-derived org reads across
  6 modules sit behind H6's one-line "app_user reads are gone" criterion. Also
  swept: migration 161's header now covers the generated **phase 3** (duplicate
  FK + the 17 indexes it argues against), `intake.py`'s recursive descent
  repeats the tenant predicate like `core.py`'s, and
  `project_management_app.md` — which had cited **no tenancy decision at all** —
  now cites D15 and records D23's placement of Projects inside Center packages.
- **D26 — The docs consolidation: `ai-company-brain/` → `project-docs/`, and an
  ACTIVE/DEFERRED classification of record.** *(owner-directed 2026-08-10 —
  "retire what is not in the immediate work plan, make active vs deferred
  clear, simplify so agents focus on required code".)* The folder renamed
  (261 tracked files swept, CI path filters included); **`project-docs/INDEX.md`
  is the classification of record** — ACTIVE (dispatch) · CONTRACTS & DOCTRINE ·
  REFERENCE · DEFERRED/HISTORICAL (19 files banner-marked, dispatching
  nothing). Standing rule: a new spec enters INDEX in its creating PR, in
  exactly one section; leaving ACTIVE takes a banner in the same PR. The
  `docs/` root stays engineering reference (one ACTIVE owning spec lives
  there: `docs/multiplayer/memory-clearance.md`). #399's docs classified:
  `multi_tenancy.md` superseded-measured-record, leak audit = MT-1i reference,
  branch HANDOVER historical, plane research reference-only.
- **D25 — Seven standing gates answered in one round (owner, 2026-08-10).**
  1. **Identity/IdP (MT-1a):** homegrown auth through the silo phase; an
     external IdP (WorkOS/Clerk/Keycloak) becomes a precondition of the §5.1
     pooled cutover **or** the first enterprise SSO ask, whichever first.
  2. **Version skew (§1.4b): meaning B only** — one codebase, one schema,
     always latest; orgs differ by per-org feature flags + release channel
     (`org_feature_flag`). A/C/D are not supported and no spec may assume them.
  3. **WS-14 C4 approvals routing:** **Center leads approve their Center's
     actions** — approver role on the `org_group`, proposals carry a
     requesting-Center column, fallback to org admins when unset. The
     "answer Q2, then add a column" ticket is now dispatchable.
  4. **WS-10 floor control: CUT.** Steer suffices; the five floor modes, turn
     queue, observer lane, handoff-with-note and HITL floor-holder routing are
     retired unbuilt. WS-10's remaining mandate is the S1 `subject:` slice
     (+ the still-gated prefs/user backfill APPLY).
  5. **WS-24 N5:** the nine unscoped `routes/notes` modules do **not** block
     colleague #1; the D12 grant-table treatment is owed **before colleague #2
     or any external member**. · **D14(ii) closed:** `manager` keeping the
     `/admin` read surface is acceptable — department privacy protects work
     content, not the org chart.
  6. **WS-12 Phase 4.0: minimal bump** (SDK 0.1.32 → 1.0.2, breaking-fixes
     only). Phase 4.1 evidence → 4.x now dispatchable; the 4.6 human soak
     remains owner-gated. · **WS-20 OCR: fast/cheap vision tier** via LiteLLM;
     per-call escalation later; Meta env/app review remains its own gate.
  7. **WS-22 draw.io: ⏸ PARKED by owner** (officially; re-enters when a real
     need pulls it). · **Guest access to Centers: deferred** until the first
     real guest; the standing rule holds — no external sharing before that
     design exists.
- **D24 — The customer-framing round: §8 item 5 CLOSED (owner, 2026-08-10).**
  1. **The ₹600 headline stays** — Core is the advertised base; the agent's
     "Workspace ₹1,200 default" framing was considered and REJECTED.
  2. **Slices-only Centers stay ₹300**, pitched as "a full team workspace"
     (projects, knowledge, dashboards for that department), never as a filter.
  3. **An all-Centers seat exists: ₹1,800/user** — every Center package, NO
     add-ons (Builder/Workflows stack on top). The multi-hat relief.
  4. **Complete reprices ₹3,600 → ₹3,000** — the all-Centers seat made ₹3,600
     dominated (full stack = ₹3,200); Complete = Core + all Centers + both
     add-ons at ₹3,000, keeping D20.5's all-GA + price-protection promise at
     the new number. Ladder of record: 600 · 1,200 · 1,800 · 2,400
     (Core + all-Centers) · 3,000 (Complete).
  5. **Role presets ship in SC-2's launch scope** ("Sales rep", "Field staff",
     "Founder" generate the users × Centers grid). Also standing: a
     typical-month credit anchor on the pricing page; internal vocabulary
     (atoms/slices/modules) never appears customer-facing.
- **D23 — Pricing is CENTER-SHAPED: Center packages are the sales object,
  modules stay the billing atoms.** *(owner-directed 2026-08-10, four knobs
  answered in session; supersedes D19's module-first customer framing and
  **D20's Team/Business tiers** — Complete survives, recast below. D19's credit
  model (₹10 fractional unit), seat rules (hard cap · member = Core seat ·
  processor proration) and Complete's price-protection promise (D20.5) all
  carry over unchanged.)*
  1. **Three layers.** **Core ₹600/member, mandatory** (basic AI chat — the
     front door stays lit and burns credits — personal tasks, calendar, people
     directory, personal dashboard, approvals, admin plane). **Center packages,
     per user per Center**: each bundles the Center's own apps **plus that
     Center's slice of the base cross-cutting set (Projects, Knowledge Base,
     Dashboards)** — app-bearing Centers **₹600** (Personal = Email + WhatsApp +
     Meetings, **optional per user, never mandatory**; Sales = CRM incl. CPQ;
     Marketing; Finance; Support), slices-only Centers **₹300** (R&D,
     Operations, People until its HR apps ship). **Org-wide add-ons, per user,
     light up in all the user's Centers**: Builder (App + Agent, incl. custom
     agents) **₹500** · Workflows **₹300** (deliberately an upsell — the
     highest-leverage credit driver). **Company Center is free for leadership**
     — a projection of data the org already bought.
  2. **The unification that kills the admin complexity: one assignment act.**
     Granting a user a Center package = the billing seat + the `org_group`
     membership + the module entitlements + the D12 slice grants, one row;
     unassignment reverses all of it. The console's seat surface becomes a
     **users × Centers grid** (+ an add-ons column) — the customer's org chart
     IS the invoice. WS-30's SC-2 inherits this shape.
  3. **Union semantics.** A multi-Center user holds each shared module once
     (never billed twice for a module) but pays per Center, because each
     package buys a new *slice of team data*, not a re-purchase. Enforcement is
     untouched: MT-2 modules at the seam + D12 grants; schema delta is one
     `center_package(center_slug, module_slugs[], price)` catalog beside
     `plan_catalog`, and seat `source` gains `'center'`.
  4. **Bundles.** Team and Business (D20) are retired — Center packages replace
     them. **Complete recast** *(price agent-proposed, owner may overrule)*:
     all Centers + both add-ons + Core, ~~₹3,600~~ **₹3,000/user/month (amended
     by D24.4 — the all-Centers seat made ₹3,600 dominated)**, keeping D20.5
     verbatim — every GA Center and
     add-on, always, price-protected per contract term, wildcard row.
  5. **Worked seats (as amended by D24):** shop-floor member ₹600 · desk worker
     (Core + Personal) ₹1,200 · sales rep (+ Sales) ₹1,800 · Core + all-Centers
     seat ₹2,400 · everything (Complete) ₹3,000.
- **D22 — The Center roster of record, and four architecture calls.**
  *(owner statement + question round, 2026-08-10; owning spec
  `department_centers.md` §5.)* The full shape: **Personal Center** (per-user
  private workspace — Email/WhatsApp/Meetings/Tasks/Calendar — **NOT a
  department**, no `org_group`, exists for every member automatically; the §2
  registration checklist needs a caller-scoped variant, never a fake group) ·
  **seven department Centers** — Sales, Marketing, Finance, **R&D (new)**,
  People, Operations, **Support (new)** — answering that spec's open questions
  2 and 3; **R&D and Operations launch slices-only** (cross-cutting apps
  scoped to their teams, unique apps deferred) · **Company Center kept** as the
  leadership surface (WS-15; multiple configurable rollups per D21, in-app
  all-slices filters as explicit org-tier grants). **Sales' products, price
  books, brochures and proposal generator are CRM-module features — sold only
  inside the Sales Center package (₹600, D23), never separate SKUs** —
  `crm_app.md` gains them as future phases. The admin/IT
  plane (Appearance, Membership/roles, Live activity, Integrations, Approvals,
  Agent Registry, AI credits) is Core capability surface, not a Center.
  **Amended 2026-08-10 (owner): dual access paths** — every cross-cutting app is
  also a standalone top-level app whose primary grouping is **by Center**: the
  caller sees the Centers they hold access to, each containing its slice (e.g.
  Projects opens to Center groups, each with its projects and tasks). Both paths
  resolve through the same D12 grants — the app view is the union of the
  caller's Center slices, never a second permission model
  (`department_centers.md` §5).
- **D21 — The future module roster is named.** *(owner-directed 2026-08-09;
  roadmap `agent-drafted, owner may amend`.)* Five directions beyond the D19
  catalog, recorded in **`specs/future_modules_roadmap.md`** so future specs
  start from what exists: **Knowledge Base** (graph-based org memory surface —
  new; builds on Mem0/D17, the OFF-by-design Graphiti, notes, acb_graph) ·
  **Marketing** (social + sites + ads insights — new; the Center exists, the
  module does not) · **Customer Support & Success** (tickets + customer pages +
  AI resolution — new; declares a real dependency on Knowledge Base) ·
  **Department Dashboards** (⚠️ NOT new — this is WS-15's mandate; the owner's
  statement adds scope colour: per-department *configurable* dashboards and
  *multiple* leadership rollups — carry into WS-15 acceptance) · **Builder +
  Workflows as cross-department substrate** (⚠️ NOT new — the slicing IS the D12
  doctrine; the one addition is a standing review rule: Builder apps and workflow
  definitions declare a visibility tier at creation). SKU posture *(rewritten
  2026-08-10 for D23 — no a-la-carte list, no D20 tiers)*: a future module joins
  a Center package (Marketing → Marketing Center, Support → Support Center, KB →
  the base slices in every package) or, exceptionally, becomes a new org-wide
  add-on; the spec-time owner call is placement, not a price. Sequencing:
  nothing here precedes WS-29/WS-30 or in-flight
  apps; expected order Dashboards → KB → Support → Marketing. Nothing in the
  roadmap is dispatchable until it earns an owning spec per §1 and a WS row.
- **D20 — Plan tiers: four bundles beside the a-la-carte list.** *(⚠️ **Team and
  Business SUPERSEDED by D23** (2026-08-10, Center packages); Complete survives
  recast at ₹3,600 all-in — cite D23 for the pricing shape, this record for
  Complete's all-GA + price-protection promise (part 5), which D23 keeps
  verbatim. Original record: owner-directed
  2026-08-09 — "bundle modules into three to four plan tiers"; the specific
  packaging is `agent-proposed, owner may overrule`.)* Tiers are **per-user
  assignable plans** (Microsoft-365 style: a user holds one plan, a-la-carte
  module seats stack on top), so they reuse D19.3's seat machinery — a plan seat
  expands to its module seats; no org-level plan concept exists. The ladder,
  chosen for clean ₹600 steps and standard bundle discounts:
  **Core ₹600** (the D19 base alone) · **Team ₹1,200** = Core + Projects +
  Meetings + Workflows (₹1,500 a-la-carte, 20% off — "run your team's work") ·
  **Business ₹1,800** = Team + CRM + Email + WhatsApp (₹2,400 a-la-carte, 25%
  off — the customer-facing layer, the expected default landing tier) ·
  **Complete ₹2,400** = Business + Finance + Builder (₹3,200 a-la-carte, 25%
  off — the Zoho-One-style everything play). Schema consequence for MT-2:
  `plan_catalog(slug, module_slugs[], price_per_seat_month)` beside
  `module_catalog`; `user_module_seat` gains a `source ∈ (plan, alacarte)` so
  unbundling is computable. **Included-monthly-credits per tier is deliberately
  NOT decided** — launch default is none (credits sold separately); bundling
  credits into tiers is an owner knob left open. **Amended 2026-08-09 (owner,
  final review round): Complete = every GA module, always, with price protection
  for existing subscribers within their contract term** — encoded as a wildcard
  `plan_catalog` row, never a hand-maintained list (§2.4a rule 5). Recorded in
  `saas_multitenancy.md` §2.4a; console impact in `subscription_console.md`.
- **D19 — Twelve owner calls taken 2026-08-09** *(the subscription/pricing
  clarification round, answered question-by-question in session; supersedes D18's
  SKU list and §2.4's module table wherever they disagreed — cite D19 for the SKU
  model, D18 for the parallel-plus-ratchet and board-format calls).*
  1. **SKU list of record.** **Core ₹600/user/month** = chat, memory, dashboard,
     artifacts, settings, **tasks (personal lens)**, **calendar**, **people
     directory**, **approvals**, **observability**. **Add-ons ₹300/user/month
     each**: CRM, Projects, Email, Meetings (was `notes`), WhatsApp, Workflows
     (was `automation`), **Finance**. **Builder ₹500/user/month.** Customer-facing
     SKU names are Meetings and Workflows; internal slugs may stay. Consequence
     for the one-store merge (D-PM-6/WS-27h): the Core/Projects boundary is drawn
     on FEATURES over the single `pm_tasks` store — personal task management is
     Core; portfolios, project boards, dependencies, ClickUp import/sync and
     org-wide views are the paid Projects module. A `calendar` feature slug must
     be minted (none exists today). The old paid `people` module row folds into
     Core; approvals + observability leave the `automation` bundle for Core.
  2. **The credit unit.** A **credit is the ₹10 purchase/display unit**; each
     model call draws credits **fractionally** at provider cost × 2 via the rate
     card (a cheap call ~0.2 credits, a large agent run ~15). Customers see a
     credit balance, never tokens; "AI action" is marketing shorthand for the
     credit, not a flat per-call price. **STT (Meetings) is metered as credits**
     on the same rate card; **embeddings and WhatsApp per-number fees are
     absorbed into module prices**. The rate card is **denominated natively in
     INR** — hand-maintained per-model prices, no FX machinery.
  3. **Seats.** **Hard cap**: assigning beyond `seats_purchased` is blocked with
     a buy-more prompt — purchase is always an explicit act. **Every member
     consumes a Core seat** (membership IS the Core billing event; no zero-seat
     members). Mid-cycle changes use the **processor's standard proration**.
  4. **The customer subscription console ships manage-only first.** Launch scope:
     view modules/seats/credit balance and per-module burn, assign/unassign seats
     within purchased caps, request module or seat changes (fulfilled manually
     while invoicing is by hand, per §5's Phase-2 posture). Online
     checkout/top-up arrives with MT-4. Owning spec:
     `specs/subscription_console.md` (WS-30).
  5. ⚠️ *Amended by D152, 2026-11-01: two rails at launch. PLN-Q6 picks the second one.*
     **Payments (§8 item 3 — closed): Razorpay only at launch**, behind the
     `payment_provider` seam; Stripe lands as a second implementation of the same
     seam when the first international customer appears.
  6. ⚠️ *Amended by D152, 2026-11-01: it stays for storage, and the data agreement names where AI providers process text.*
     **Data residency (§8 item 4 — closed): promise India-only at launch.** All
     customer data on India-region infrastructure until a second residency tier
     is deliberately priced. Amended for email triage by D-EM-9 (2026-10-02). Mail content may go to TypeSafe and AI/ML API for a triage decision.
- **D18 — Three owner calls taken 2026-08-09** *(via the consolidation session's
  question round; recorded here so none is re-litigated. ⚠️ Part 3's SKU list is
  superseded by **D19**, and D19's module-first customer framing in turn by
  **D23** — cite D23 for anything a customer buys; module boundaries survive as
  internal atoms).*
  1. **Priority of record: parallel + ratchet.** App workstreams continue at full
     speed alongside WS-29; the price is **R5** (§1) — tenant-ready by
     construction, enforced by the shipped ratchet tests, so H2's 561-site
     conversion surface stops growing in unconvertible ways. Neither an MT-first
     freeze nor unruled parallelism was chosen.
  2. **Board format: compact rows.** §2 rows carry state + gates + pointers only;
     narrative lives in each owning spec's "Board record (2026-08-09)" section.
     Rationale: rows had reached 29.5k characters and §2 ~77k tokens — unreadable
     in one pass by the dispatch loop's supervisor, whose own contract says to
     read §2 only.
  3. **MT-2/MT-3 business inputs answered** (were the blockers in
     `saas_multitenancy.md` §8 items 1–2): **modules sell as Core ₹600/user/month**
     (Tasks, Calendar, Chat, People directory) **+ ₹300/user/month per add-on
     module** (CRM, Projects, Email, Meetings, WhatsApp, Workflows); **AI resells
     as a ₹10 "AI action" credit unit at ~50% gross margin** (rate card prices
     each model call at provider cost × 2, denominated in credits; credits sold
     via the rate card, never provider tokens). Recorded in `saas_multitenancy.md`
     §8; MT-4's payment-provider split (§8 item 3) remains the one open input.
- **D17 — Mem0 binds the tenant via connection options (Option A).**
  *(`agent-proposed, owner may overrule` — 2026-08-09; owning spec
  `saas_multitenancy.md` §0.1 path 8, shapes in `_implementation.md` §2.4.)*
  MT-1c's done-when 4 required this decision taken and written down — "leaving it
  undecided fails the ticket". The call: Mem0's pgvector conninfo gains
  `options=-c app.tenant_id=<org>` so the same RLS policies govern memory rows as
  every other table; per-tenant roles (B) add operational surface for no isolation
  gain, and scope-string-only (C) is an accepted-risk fallback nobody has accepted.
  Consequence: `org:global` memory scope becomes tenant-global, not
  deployment-global — coordinate with WS-10 S1 before adding any scope shape
  (`saas_multitenancy.md` §1.9).

- **D16 — The agent sandbox splits; the raw-SQL tool goes now, the container
  tier waits for the pooled cutover.** *(`agent-proposed, owner may overrule` —
  2026-08-08, owner delegated the call.)* MT-0c bundled four clauses of wildly
  different cost and urgency, so the cheapest and most valuable waited behind the
  most expensive. **MT-0c-1 (built):** `query_history` took a *model-generated SQL
  string* and ran it through `acb_graph` — and its keyword guard was wrong both
  ways, rejecting its own documented example (`CREATED_AT` contains `CREATE`)
  while letting `SELECT * FROM provider_keys` straight through. That is a live
  within-org read primitive **today**, so it is fixed now: search criteria, bound
  parameters, two tables, plus a build-failing ratchet against the shape
  returning. **MT-0c-2 (still parked, still OWNER-GATE):** the container/microVM
  tier. **D10's reasoning survives for the silo phase** — one tenant per box means
  an escaped agent reaches only the data it already had — so T2 becomes a
  precondition of the **§5.1 pooled cutover** (customer 8–12), not of Phase 0.
  Building Firecracker-grade isolation before customer #1 is speculative
  infrastructure paid for out of the runway that should be buying customers.
  Owner: **WS-29**, spec `specs/saas_multitenancy.md` MT-0c.
  *[Amended 2026-10-03 by **D83**, owner decision: T2 is un-parked for the
  WS-43 sandbox terminal only. The rest of MT-0c-2 stays parked, and so does
  T2 as a precondition of the pooled cutover.]*
- **D15 — The tenant boundary is a ROW, not a deployment.** *(owner-requested
  2026-08-08; re-takes **D11**.)* Tenant = `organization_id`, enforced by Postgres
  **FORCE ROW LEVEL SECURITY** bound at the `get_db()` seam with `SET LOCAL
  app.tenant_id`; the deployment becomes a *placement* (region/tier), and a dedicated
  database or stack survives as a **priced tier**, not the architecture. D11's cost
  objection — *"a `WHERE organization_id = ?` on 111 tables and every query"* — does not
  hold: connection sites are a bounded set of **eight** (`saas_multitenancy.md` §0.1) and
  **zero existing `SELECT`/`INSERT` statements are rewritten**. **D11's §2–§5 survive
  untouched** — this changes tenancy only, never visibility. Consequences: row-level
  tenancy, an org switcher, multi-org users and per-org credentials all move **into**
  scope (D11 §6 listed all four as out); leak sites 1–10 stop being moot and become
  MT-1i; and **MT-0c requires un-parking D10's T2**, because "trusted colleagues, not
  hostile users" is exactly the threat model that selling externally retires. Owner:
  **WS-29**, spec `specs/saas_multitenancy.md`.
- **D1 — Cost attribution is one workstream.** Stamp every LLM call at the
  gateway choke points with (run_id, member_email, agent, instance). Per-room
  (multiplayer §5.3), per-instance (agent-kinds §9.4), per-member and
  per-Center views are all rollups of that one record. Owner: WS-6.
- **D2 — Budget subject: member first.** Per-member monthly caps ship first
  (WS-16); per-room `token_budget` + degrade-to-read-only (multiplayer Phase 4)
  builds later on the same records. Per-group rollups after.
- **D3 — Instancing storage: columns now, manifest later.** Add the `sharing`
  columns to `dynamic_agents` now (agent-kinds §3 shape; next free migration
  number) to unblock WS-14. When WS-8 Phase A lands, those columns become
  *derived from* `agent_defs` manifests — one store, not two. The
  agent_architecture manifest is the long-term source of truth.
  **Amended 2026-08-03:** WS-14's unblock does **not** wait on WS-8 Phase A.
  `config.json`-based instancing already ships via `AgentManifest.instance_key()`
  and is live on the blob store and the workspace file manager with no schema
  change (`agent_architecture.md` §12.1/§12.5). The `dynamic_agents` columns are
  WS-14's own migration; Phase A only changes where they are *derived from*.
- **D4 — Orchestrator org-memory: patch now, unify later.** The missing
  org/agent-scope read on the orchestrator path (`agent_architecture.md`
  §11.1.2) is fixed as a small standalone defect in WS-15. WS-8's A1 runtime
  unification remains the structural fix and deletes the duplicate path.
- **D5 — Shared mailboxes:** `email_app_master_plan.md` owns implementation;
  Centers C sequences it; research §16.7 is design reference only.
- **D6 — The Workflows app won.** `workflows_app.md` + `docs/workflow-editor/`
  are authoritative for graphs, compiler, editor, and workflow-as-tool.
  `multi_agent_orchestration.md` Phases 2–3 and §5.3 are superseded; its
  **Phase 4 alone remains live as WS-12; Phase 1 was struck to WS-23 and
  Phase 5.1 to WS-11 on 2026-08-03** (Phase 5.2 shipped as multiplayer rooms
  under WS-10).
- **D7 — MCP registry exists, with a MAF-side gap.** `13_mcp_servers.sql` +
  gateway CRUD + per-run injection are live (the coherence audit missed it by
  searching for the spec's planned name — R1's disease exactly).
  `mcp_plugin_integration.md` Phase A = shipped; Phases B/C remain research.
  **Verified 2026-08-01:** `_inject_mcp_servers` runs for every agent but
  writes `agent._mcp_servers`, which only the Copilot runtime reads — for
  native-MAF agents MCP injection is a **silent no-op** (no
  `MCPStdioTool`/`MCPStreamableHTTPTool` wiring exists). Any manifest
  `capabilities.mcp_servers` promise (agent_architecture §6) is unimplemented
  on MAF until WS-8 closes this. **Retargeted 2026-08-03:** that instruction is
  now carried in the owning spec as the ticket **WS-8c**
  (`agent_architecture.md` §12.2, AGENT-SAFE) — dispatch it from there, not from
  this decision record.
- **D8 — Budgets/caps enforcement lives at the gateway choke points**, never
  per-app. (Same principle as prompt caching and model tiers: one seam.)
- **D9 — "Pomad Centre" — RESOLVED 2026-08-01.** Owner confirmed it is not a
  real venture (a stray name that should have read Metorite). All 12
  sites across 8 files rewritten as "a second tenant deployment" — the
  phrasing that preserves each sentence's meaning, including the two
  security-requirement sites (`agent_platform_hardening` §64's T2 gate now
  reads "Before multi-tenant (a second org on this platform)"). The name no
  longer appears anywhere outside this decision record. *(2026-08-09: the
  replacement phrase itself — "a second tenant deployment" — embodied D11 and
  was re-swept to organization/placement language after D15;
  `department_centers.md` §4 Q1 keeps the twelve-site inventory as history.)*
- **D10 — Two owner calls taken 2026-08-03.** Recorded here so neither is
  re-litigated by a later dispatch.
  1. **Metorite is an internal Fracktal tool.** *(⚠️ Premise re-scoped
     2026-08-08 by D15/D16: still true as a fact today — no external tenant
     exists yet — but no longer the planning posture; WS-29 exists to retire it.
     The T2 parking below survives in narrowed form: un-parking is a
     precondition of the §5.1 pooled cutover (D16), not "a second org on this
     platform, or agent authorship from outside Fracktal". Every doc decision
     that rests on this premise was annotated with its expiry trigger in the
     2026-08-09 sweep — `agent_platform_hardening_2026-07.md` §1.5,
     `permissions_sandbox_b6.md` §P5-c/d, `workflows_app.md` §1.4,
     `FOUNDATION_BUILDOUT_CHECKLIST.md` §BO-1's enforce posture,
     `meeting_bot_platform_plan.md`'s ELv2 argument.)* The team uses it; there
     are no external tenants and no third-party agent authors. **Consequence,
     already applied in the specs:** WS-3's T2 / full run sandboxing
     (`permissions_sandbox_b6.md` §P5-c) is **parked** under a
     trusted-colleague threat model — the ladder must hold against colleagues,
     not hostile users, and P5-a's credential scoping plus P5-b's ceilings plus
     WS-3a/WS-3b address the concrete standing exposures. **Un-parking is
     OWNER-GATE and has an explicit condition: a second org on this platform,
     or agent authorship from outside Fracktal.** Until then P5-c carries no
     acceptance criteria and none should be written; P5-d is blocked behind it.
     *[Amended 2026-10-03 by **D83**: the owner un-parked T2 for the WS-43
     sandbox terminal only. P5-c, P5-d and T2 for the pooled cutover stay
     parked.]*
     The same threat model is what makes `ACTION_BROKER_ENFORCE` OFF an
     acceptable posture (audit-and-chokepoint rather than per-click approval)
     and what bounds the Agent Workshop's value in `agent_architecture.md` §12.
  2. **Loops in the workflow engine are approved**, against `workflows_app.md`
     §11's standing anti-n8n rule R1. Real automations iterate; an engine that
     cannot iterate pushes makers back to the toil the app exists to remove.
     The engine-complexity cost was stated and accepted. **R1 keeps its original
     meaning unchanged — it governs the node *catalog* (a node exists only if
     the Integration Registry has the integration), not the control-flow
     *vocabulary*** — and must not be cited as a blocker on WS-11's 8.3c.
     Recorded in `workflows_app.md` §8.3c and §11 R1.
- **D11 — ⛔ SUPERSEDED: the tenant boundary is THE DEPLOYMENT.** *(owner call,
  2026-08-03 — **re-taken 2026-08-08 by D15**. Retained verbatim below as the
  decision record; do not build against it and do not cite it for tenancy — cite
  D15. Its §2–§5 visibility content was never touched; its TV-1 carve-out is
  absorbed as WS-29 MT-1i, where the three joins are re-classed from
  "wrong within one org" to "leak across tenants".)*
  One deployment per tenant: a second organization gets its own box, its own
  database, its own credential set. **Row-level organization isolation is
  explicitly NOT being built.** Consequences, each verified against code and
  recorded in `specs/tenancy_and_visibility.md` §1: `organization_id` stays a
  **label, not a mechanism** — it is on **3 of 111** own tables (`app_user`,
  `org_role`, `org_group`) and is read by **zero** authorization decisions
  (`UserContext.organization_id` is populated by an extra `SELECT` at
  `acb_auth/deps.py:155-157` and never consulted; every `WHERE organization_id`
  in the gateway binds from `get_org_id()`'s hardcoded `slug='default'`, not
  from the caller). Nine of the ten enumerated leak classes are **moot by
  definition** rather than by fix; deployment-singleton credentials
  (`provider_keys.provider` is the PK; integration secrets go into the
  process-global `os.environ`) become **correct** rather than a gap. The cost of
  a second tenant — new box, new DB migrated from zero, new credential set, DNS
  + TLS + systemd units — is written down in §1.2 so the choice stays honest.
  **Do not** "fix" this by threading `user.organization_id` into queries: that
  is the first 5% of row-level multi-tenancy and creates a second scoping
  doctrine alongside D12's. The one carve-out is **TV-1** (§2 of that spec): the
  three `org_group` joins that match on **slug alone** are wrong *within* one org
  too, two of them inside the session-authority intersection —
  `gateway/rooms.py:181-199` (the `SELECT g.slug` at `:192`), `:368-403`
  (`SESSION_VISIBLE_SQL` from `:368`, slug join `:377`), `acb_auth/access.py:330-336`.
  *(The first two were published as `:170-179` and `:332-340`; both were wrong at
  `520476ab` and were corrected 2026-08-03 — see `tenancy_and_visibility.md` §2. The
  third was and is correct.)* AGENT-SAFE, one small PR, with a two-org fixture that
  must be verified red first — **but see the board row for the skip-green trap that
  made "verified red" unsatisfiable as originally written.** Owner: the new spec;
  **board row: WS-14a**, minted 2026-08-03 (it had none, which is why it never
  dispatched).
- **D12 — Visibility is private → Center → org, plus ad-hoc groups by invite;
  and a project belongs to a team by an explicit `group:` grant.** *(owner call,
  2026-08-03; owning spec `specs/tenancy_and_visibility.md` §3–§4.)* The owner's
  words were *"department-wise privacy so that the sales team cannot see what the
  finance team is doing… at the same time organizational-level sharing… and
  projects and groups where information can be shared between select users of
  different departments, depending on invite."* **department = Center =
  an `org_group` row** (R3; `department_centers.md` §1) — write "Center".
  **The primitive exists and must be generalised, not reinvented:**
  `routes/rooms.py::_valid_subject` (`:100-111`) already accepts
  `email | group:<slug> | org` and `chat_session.visibility` is already
  `private|people|org`, with group membership expanded at read time
  (`gateway/rooms.py:181-199` — corrected 2026-08-03 from the stale `:163-179`).
  **Correction to the claim that reached this
  board:** `app_grants` does **not** share that vocabulary — `routes/apps/
  grants.py::is_valid_subject` (`:68-85`) is `email | agent:<name> | agents:*`
  and **rejects the literal `org`** (`:77`), with no `group:` case at all; the
  docstring at `rooms.py:103` claiming the two are "identical" was **false** and
  was corrected 2026-08-03 (a docstring-only edit — the false claim was actively
  misdirecting implementers of this very decision).
  Rooms is the only surface honouring `group:` today; the gap table in §5 of the
  spec is the app-by-app map. **"A project belongs to a team" = an explicit grant
  row carrying a `group:<slug>` subject** — *not* derived from assignees (access
  would become a side effect of task assignment) and *not* an owning column
  (single-valued, so it cannot express the cross-Center project the owner asked
  for). This is the semantic that has blocked **WS-14** for weeks; it is
  answered. **Standing review rule:** a new persisted user-facing surface
  declares its tier — it does not inherit one by accident. Two doctrines in one
  codebase is what produced the Notes hole — **PR #346 merged as `d2ef7fa0` on
  2026-08-03**, so the Notes owner filter has landed
  (`routes/notes/core.OWNED_MEETING_PREDICATE`) and a grant table is the remaining
  work there; the spec's §3.3 and §5 rows were updated to match.
- **D13 — The project grant table is `gtd_*`-local, and it has no `role` column.**
  *(`agent-proposed, owner may overrule` — 2026-08-03; owning spec
  `specs/tenancy_and_visibility.md` §4.1.)* Registered here 2026-08-03 because it was
  discoverable only through a parenthetical in the WS-14 row, while being the first
  decision the tasks team slice makes. **The call:** `gtd_project_grant (project_id,
  subject, granted_by, created_at)` — a `gtd_*`-local table with a real FK onto
  `gtd_projects`. **Three alternatives, all rejected in §4.1:** a polymorphic
  `object_grants` (no FK, an index per `object_type`, and a platform migration
  decision taken inside an app ticket — if the owner takes it, it is its own ticket
  that *also* migrates `app_grants`); reusing `app_grants` itself (impossible without
  dropping its `app_id … REFERENCES apps(id)` key, `114_custom_apps.sql:58-67` — i.e.
  the `object_grants` option reached by mutating a live table four Custom-Apps code
  paths read); and an owning `group_id` column on the project row (single-valued, so
  it cannot express the cross-Center project D12 requires). **The `role` column is
  cut, not deferred:** every clause of the slice's acceptance is a read-path clause,
  so `role` would ship with one legal value and no reader — write-through-grant is
  unanswered and arrives later as an additive `ALTER TABLE` at the next free number
  (R1). **What must not fork is the subject grammar:** one validator for
  `email | group:<slug> | org`, and §4.1 now names its home —
  `packages/acb_auth/acb_auth/permissions.py` (pure, already owns the permission
  vocabulary, no new import edge), because "the shared validator" previously named no
  module and no shared home existed. Acceptance: `department_centers.md` C1.
  *(⚠️ 2026-08-09: re-audit C1 against WS-27e's owner-directed one-store revision
  (D-PM-6 — `pm_tasks` is THE task table, WS-27h retires `gtd_items`) before
  dispatching — the `gtd_*`-local grant table may be building on a floor that is
  scheduled for demolition. The subject grammar rule above is unconditional either
  way.)*

- **D14 — `manager`'s "org-wide visibility" is not `data:org:read`, and
  `data:org:read` should not be relied on by anything.** *(`agent-proposed,
  owner may overrule` — 2026-08-04; owning spec `specs/colleague_onboarding.md`
  §3.0(b).)* Minted because WS-24's capability matrix had to answer "does
  `manager` contradict D12's department privacy?" and the received answer named
  the wrong permission. **The measurement:** `data:org:read` is declared
  (`packages/acb_auth/acb_auth/permissions.py:132`), granted to `admin`,
  `manager` and `agent_service` (`130_org_access_control.sql:205, 221`;
  `:258`), and listed in the legacy-fallback set (`acb_auth/access.py:148`) —
  and **no route, query, predicate or frontend check in the repository ever
  reads it.** A repo-wide search outside the vocabulary, the seed migrations and
  the specs returns nothing. `org_access_control.md:81` described `manager` as
  "sees org-wide data" on the strength of it; that sentence was aspirational
  and was corrected on 2026-08-04 (the same edit replaced that row's *"all
  `feature:*` except `build.*`"* grants cell, which was wrong in five slugs —
  `manager` also lacks workflows, integrations, models, agents and every
  `center.*`).
  **The proposed call, in two parts.** (i) **No spec, ticket or acceptance
  criterion may rest on `data:org:read` until it has a consumer.** Writing one
  is its own ticket: either give it a meaning (which is an org-wide read path,
  i.e. the exact thing D12 constrains) or strike it from `CAPABILITIES` and the
  three seed grants. Leaving it as-is is also acceptable — it grants nothing —
  provided nobody *cites* it. (ii) **The department-privacy question the owner
  actually has to answer is about `admin:members:read`**, which is the floor for
  the **entire** `/admin` package (`routes/admin/_common.py:77-91`), not just
  the member list: a `manager` reads the full member directory, the role
  catalogue and the group list, and `/auth/me` returns `is_admin: true` for them
  (`routes/admin/me.py:96`). Combined with `feature:approvals`,
  `feature:observability` and `memory:write_org` (`131:62`), that is the real
  breadth of the role. **Rejected alternative:** quietly narrowing `manager` in
  a migration. It is a policy call about who may see the shape of the
  organisation, it is exactly the shape of D12, and no acceptance should be
  written for it until the owner decides. **Consequence if the owner does
  nothing:** `manager` stays as seeded and WS-24's matrix labels it accurately;
  nothing breaks, and the only standing rule is (i). *(2026-08-09: the
  zero-consumer measurement is retired — WS-27d's full-portfolio view is
  deliberately `data:org:read`'s first consumer, and granting it to a real
  member is owner-gated in §6 WS-27 (d). Part (i) still binds for every other
  spec: name the consumer or don't cite the permission.)*

- **D62 — A task may only move INTO a personal project it already lives in.**
  *(2026-08-26, owner-directed.)* Five combinations, one rule: team→team,
  personal→team (**promotion**, D53.4) and moves **within one member's own tree**
  are allowed; **team→personal** and **personal→somebody else's personal** are
  refused. ⚠️ The reason is not access. Moving a task into a personal tree is not
  an organising act, it is a **taking** act — `tree.py`'s list filters
  `personal_owner IS NULL`, so the task leaves the company board and everyone
  whose access came from a project grant loses it, **with no timeline entry and
  no way to undo it**. Every other route off a board (archive, delete, move to
  another team project) is recorded and reversible. The organising need it
  *resembles* is already met by the per-member overlay (D53.7/D53.8): a member
  can hold a team task with their own disposition, context, energy and schedule,
  none of which anybody else sees — so refusing costs nothing that was
  achievable. Deliberately phrased on the two PROJECTS, never on the caller: an
  unrestricted (`data:org:read`) admin is refused too, because the act is
  incoherent regardless of permission. Fence: `assert_move_keeps_privacy`,
  `test_personal_boundary.py`, `live_ws39_personal_boundary.sql`.

- **D63 — A departed member's personal tree is SEALED, not inherited.**
  *(2026-08-26, owner-directed. ⚠️ There is no member-deactivation flow yet —
  `app_user.status` only ever holds `'active'` — so this is settled BEFORE the
  thing exists rather than retrofitted onto it. Whoever builds deactivation
  implements this. They do not get to pick a default under time pressure.)*
  ✅ **The seal is BUILT (H-49 slice 1, 2026-09-23).** Migration **215** adds
  `pm_projects.sealed_at`, both visibility clauses filter it on both arms, and
  both off-boarding doors stamp the tree inside the status transaction.
  `tests/live/live_member_seal.sql` carries 14 checks on real Postgres.
  ✅ **H-304 (2026-10-13):** the `data:org:read` task clause now hides a sealed
  tree too, and `tests/unit/test_sealed_tree_visibility_r8.py` proves it.
  ✅ **H-305 (owner, 2026-10-13: "Stop counting them."):** a sealed tree no
  longer counts in its owner's load, and a handed-over task still counts for
  its new assignee.
  ⚠️ **The hand-over needed NO code, and that is a finding rather than a
  shortcut.** `task_visibility_clause` has a second arm over
  `pm_task_assignees` that never consults the project, so a task the leaver
  assigned outward stays visible to its assignee while the tree seals. No row
  moves. ✅ The dialog that states the split in numbers is built. It calls
  `seal_counts` through `GET /admin/members/{email}/seal-preview`
  (`admin/members.py:1123`). 📌 Still owed: the owner-only LOGGED door that
  lets somebody else open a sealed tree. `unseal_personal_tree` is the
  mechanism for it. Its one caller today is reactivation
  (`admin/members.py:362`), which gives the tree back to its owner.
  The principle: **the company is entitled to the work, not to the workspace.**
  So the tree is split by what was *already shared*, not treated as one object:
  * tasks in their tree **assigned to somebody else** → **handed over**. They
    were never private; that person can already see them (WS-27j's assignee arm).
  * tasks only ever theirs → **sealed**. Retained, invisible, **never deleted** —
    the same reasoning R6 applies everywhere else: you cannot undo a delete.
  * their `pm_task_personal` rows on TEAM tasks → nothing to do. The task is the
    team's and needs reassigning; the overlay is theirs and simply stops being read.
  * the Areas themselves → sealed with the tree.
  🔴 **One door, and it is watched:** an **owner-only, logged** action may open or
  export a sealed tree. A door that exists and is recorded beats no door — with
  no door, business-continuity pressure gets resolved by somebody sharing a
  password instead. "An admin read a departed colleague's private tasks" must
  never be an invisible act. Member writes are already §6 owner-gate, so this
  sits where it belongs by construction.
  ⚠️ **The deactivation dialog must state the split in numbers before the click**
  ("14 tasks — 3 handed over, 11 sealed, not deleted; later access is recorded").
  A policy nobody is told about at the moment it applies is one they discover by
  being surprised.

- **D65 — Horizons of Focus leaves the UI. The per-member grouping of personal
  projects is called AREAS.** *(owner call, 2026-08-26, in session. Owning spec:
  **`task_manager_app.md`**. Board: **WS-39**, and it releases **WS-21**'s hold
  on the surface only, not on the store.)*

  **What forced it.** The owner asked what a member's private projects should be
  called, and how they should be grouped. Two vocabularies were live at once.
  `task_manager_app.md` §F7 offered **Horizons of Focus** — six review altitudes
  from Purpose down to Next Actions. The WS-39 backfill built something else: a
  flat grouping from each member's old `gtd_projects`. Six altitudes is GTD's own
  model and it is correct. It is also a **reflection** feature, and nothing in
  the live product does reflection yet.

  **The decision, in three parts.**
  1. **Horizons comes off the surface, and stays in the code.** The same shape as
     D49 took with Centers: the nav entry and the altitude ladder go, the data
     and the routes stay. It is revisited when Weekly Review exists to give it a
     job. ⚠️ This is **not** a deletion, and **not** a permission change.
  2. **AREAS is the word**, for the one grouping members actually get: a flat set
     of buckets over their own personal projects, visible **only in the Tasks
     app**. Not "categories", not "lists" — `ListsSidebar.tsx` already spends
     "Lists" on the disposition views, and a second meaning for a live word is
     the CLAUDE.md §5 defect.
     ⚠️ **One collision survives, and it is named rather than hidden.**
     `task_manager_app.md` **F7** uses **“Areas of Focus”** for the H2
     altitude. That is a different thing, and D65 defers it. The bare word
     **“Areas”** belongs to this decision. Whoever revives F7 settles the
     naming at that point, and may not quietly reuse the bare word.
  3. **Areas are per member and never leave the Tasks app.** A personal project
     is private at any depth (migration **191**), so its grouping is private too.
     The Projects app must not render an Area, ever.

  ⚠️ **THIS DECISION WAS TAKEN ON 2026-08-26 AND WENT UNRECORDED UNTIL THE END OF
  THAT SESSION.** Two places contradicted it, and the same commit corrects both.
  `work_plan.md` §2 **WS-18** and **H-33** each say
  *"Horizons: WS-21 owns it — DO-NOT-DISPATCH stands."* That sentence is still
  true **of the store**. It is no longer true of the surface, and a reader who
  met only that sentence would defend a feature the owner asked to withdraw.

  📌 **The backfill depends on this.** `gtd_backfill_to_pm()` creates Areas from a
  member's old `gtd_projects`, so **H-29 must not run until the Tasks app can
  rename and delete one.** Otherwise members hold structure in their own data
  that they cannot edit. That constraint already sits in H-29 and this is why.


- **D66 — The customer never brings a model, and never sees one. The AI surface
  the customer gets is spend, not configuration.** *(owner call, 2026-08-27,
  taken in two parts in one session. Owning spec:
  **`specs/customer_console.md`** §5.1 + §4.5. Board: **WS-31**, ticket series
  **CP-7** and **CP-11**.)*

  **What forced it.** `customer_console.md` §5.1 already said the provider,
  model and tier tabs leave the customer product. Nothing enforced it. Two
  server doors still wrote a provider API key. The first door's failure branch
  opened the second one. The spec named the replacement surface *"credits, burn
  and per-member caps"* and then gave it no shape.

  1. **BYOK is OFF for the customer.** ✅ **BUILT — CP-11 slice 4.** The
     `byok_enabled` setting defaults to `False`, and both write doors refuse
     with 403. Reading an installed key is untouched, because the product runs
     on those keys while `ROUTER_SERVING_ENABLED` is off. ⚠️ *"For the time
     being"* is the owner's own framing. BYOK stays a **tier**, not an
     exception (§3.4), and an operator can turn it on for one deployment.

  2. **A failure must never turn it back on.** This is **D57.7 one layer
     down**. A Router outage that re-opened the key doors would move a paying
     customer onto their own keys and stop metering them. The fence is
     `tests/unit/test_byok_disabled.py`, which fails if any service names the
     environment variable at all.

  3. **The customer's AI view shows ACTIVITY and COST, never a model.** This
     executes **D32.7**, and it corrects an assumption. The Live Activity app
     is **not** that view: it reads a tenant-local Redis rollup, reports **USD**
     and breaks down **by model**. The product sells **₹10 credits** (D19.2) and
     the Console holds the number we bill on. Two sources cannot both be the
     bill.

  4. **An admin sees per-member usage and cost, and sets a monthly budget.**
     The engine exists and is unwired: `member_ai_cap.monthly_credits`,
     `credits.decide_member_cap`, degrade-to-`tier-fast` by default, and the
     80% warning. **CP-7 owns it.** ⚠️ A cap stays a **policy against the org
     pool, never a sub-wallet** (D32.8). Raising one member's budget mid-month
     is a cap edit, and it is not a transfer of credits.

  4a. 🆕 **BUILT 2026-08-28 — the READ half only** (`ws31-cp7s1-spend-reads`).
     `GET /my/usage/activity` and `GET /my/usage/members` answer items 3 and 4
     above. Neither read names a model, and two fences hold that.

  4b. 🔴 **The cap ENGINE stays unwired, and H-73 says why.** A cap decides
     whether a member may spend. So it must rest on an identity the member
     cannot choose. `Caller.member` comes from the `X-CC-Member` header, and
     `v1_compat.py:490` forwards that header from the request without change.
     A member who omits it has no cap row, and no cap row means no limit.
     **Attribution is good enough to report. It is not good enough to
     enforce.** Migration 005 states the same rule for the invoice.

  5. **This is a spec, not a queue item.** The owner asked for the shape to be
     recorded and not built. CP-7's done-whens carry the READ half and the
     top-up. Nothing here dispatches before CP-4b closes the streaming hole
     (**H-68**), because a usage view that omits most traffic is worse than
     none.

- **D67 — The customer's price is keyed on the TIER, and the tier slate is
  the whole product surface.** *(owner call, 2026-08-30, made in the
  operator-console session. Owning spec: **`specs/customer_console.md`**
  §6A.12. Board: **WS-31**. Migration: `015_tier_pricing.sql`.)*

  **What forced it.** `model_rate_card` priced `(model, task)`. So the
  customer paid whatever the SERVING model cost. A failover changed their
  price mid-day. Two tiers on one model could not differ in price, so a
  premium tier needed a premium model. The owner asked for per-tier prices
  and for tiers that cover every capability we intend to sell.

  1. **`tier_rate_card` is the card billing reads.** Keyed
     `(tier, task, effective_from)`, INSERT-only, same G-4 modes. The meter
     rates the tier the customer picked. A failover moves our cost, never
     their price. `test_customer_console_tier_pricing.py` proves both.
  2. **`model_rate_card` is retired as a billing input.** The table stays
     (R6). `POST /catalog/rates` answers 410 and names the successor.
  3. **`tier_catalog` is the registry.** Eleven tiers ship, and an empty
     tier now EXISTS on the board. `video` and `music` join `task_catalog`,
     priced in seconds. No Router verb serves them yet, on purpose - the
     tier, the task and the price can exist first.
  4. **Pricing moved to `/tiers` in the console.** `/models` keeps the
     supply side only: what a model is, and what WE pay for it.
     *(Amended 2026-08-30, the owner's IA pass: the cockpit now owns its
     own `/pricing` page, beside the new `credit_price` frame. The key
     stays `(tier, task)`.)*

- **D68 — A tier serves ONE kind of job, and the registry says which.**
  *(owner call, 2026-08-30, on sight of the per-tier job dropdown. Owning
  spec: **`specs/customer_console.md`** §6A.12. Migration:
  `016_tier_task.sql`.)*

  **What forced it.** The slate (D67) already dedicates a tier to each
  capability. The board still asked "which job?" on every tier, so an
  operator could bind speech-to-text onto "Fast" by mis-click, and the
  question re-asked what the tier's own name had answered.

  1. **`tier_catalog.task` is the tier's category.** The chat bands say
     `chat`. Each capability tier says its capability. NULL means
     uncategorised, and the checks below do not fire for it.
  2. **The binding and tier-rate writes refuse a mismatch** with a 400
     that names the tier's own kind. Ghost tiers keep the old freedom.
  3. **The board asks nothing.** An empty categorised tier shows its one
     job's chain editor directly, and the page groups by kind: chat
     bands, one tier per capability, then whatever the registry cannot
     place. A pre-D68 job of the wrong kind renders flagged, never
     hidden.
  4. **The call grammar (D60) is untouched.** This narrows what an
     operator can CONFIGURE, never what a call can name.


- **D69 — One look. The theming engine is retired.** *(owner call,
  2026-08-31. Owning contract: **`workbench/control_plane/DESIGN_SYSTEM.md`**
  §0 and the `AGENTS.md` beside it. Branch: `ws-27-projects-uiux`.)*

  **What forced it.** The owner asked for it directly: *"remove the theme
  switch and have just one theme that is proper… keep the original theme that
  we had when we started the command center project and have all of the apps
  and sub apps follow that theme only."*

  ⚠️ **This OVERTURNS the owner directive of 2026-08-10**, which said every app
  renders through the theming engine. That directive is not wrong about its
  point — one product, one look, no app-local palette — and that half stands.
  What changes is the mechanism. The engine that delivered it is gone, and
  `globals.css` now holds the look on its own.

  1. **There is one theme, and it is the Control Plane's original.** Fluent,
     Material and Graphite are deleted, with the `data-theme` attribute, the
     generated stylesheet, the three icon packs and the four Iconify packages.
     `src/app/globals.css` is the SOURCE — edit it to change the look.
  2. **`lib/theme/themes.ts` survives as a MIRROR, not a registry.** Three
     consumers need the tokens as data rather than as CSS: the generated-app
     sandbox, whose `--cc-*` block is a published interface baked into apps
     already shipped; Monaco and Shiki, which take their own theme names; and
     the contrast gate. `themes.test.ts` fails if the mirror drifts.
  3. **Three knobs stay, because they ADJUST the look instead of replacing
     it:** colour mode (dark and light), density, accent. The org-default tab
     keeps all three and its override lock. There is no font control — the
     owner considered one and declined it.
  4. **The icon rule outlives its own reason.** `<Icon>` no longer abstracts
     over packs. It stays mandatory because it owns the default size, the
     class contract and the unknown-name fallback across ~1,400 call sites,
     and `lib/icons.tsx` is now the ONLY file that may name `lucide-react` —
     `Icon.tsx` left the allowlist, so the rule tightened.

  📌 **What this cost, recorded because it is easy to forget.** The theme
  switch was the strongest review tool in `DESIGN_SYSTEM.md`: flipping to
  Material made every hardcoded value announce itself for free. Nothing
  replaces it at equal strength. The substitutes are light mode, compact
  density and a changed accent, and §8's checklist now names them. A hardcoded
  colour is exactly as wrong as it was on 2026-08-30 and nothing will show it
  to you.

- **D71 — admission has TWO modes, and the operator ROW is the gate in the
  new one.** *(owner call, 2026-09-02. Owning spec:
  **`specs/operator_identity_and_access.md`** §4.1b. Board: **WS-31**, ticket
  **CP-12i**. This decision **amends D70.2** and narrows it.)*

  **What forced it.** The owner said the console must admit operators who hold
  Gmail and outside addresses. `hathilabs.com` describes some staff and never
  all of them. So directory check 1 refuses a real operator, and domain check 2
  refuses the same person again. The owner chose the email fallback after the
  agent set out the cost.

  1. **`OPERATOR_ADMISSION_MODE` picks the mode.** `directory` keeps all three
     checks and stays the default. `registry` skips checks 1 and 2, and check 3
     becomes the whole gate. A box nobody changes behaves as it does today.
  2. ⛔ **This AMENDS D70.2. An email code may admit an operator.** Three
     things must hold together: the mode is `registry`, `OPERATOR_ALLOW_EMAIL_OTP`
     is on, and the operator's own row permits the method. D70.2's reasoning is
     not withdrawn, and clause 3 is what answers it.
     ⛔ **D278 (2026-12-28) amends this clause for the Aroh console.** With
     passkey sign-in on, a code by mail admits nobody. It opens only the
     set-up of the first passkey. For the Metorite console, it waits for
     Vijay (task 7027). The spec cites this clause as **D71.3**.
  3. **`operator.allowed_methods` pins a person to their own methods.** A
     global flag weakens the `admin` most, because the `admin` adds operators.
     So a person who reads the admin mailbox adds themselves. The owner keeps
     `{google}` on their row, and the contractor carries `{email}`. NULL means
     no restriction, so every row written before migration 022 keeps working.
     ⛔ **D278 (2026-12-28) amends this clause for the Aroh console.** With
     passkey sign-in on, the Console does not read the column. Each person
     uses a passkey. The spec cites this clause as **D71.4**.
  4. 🔴 **The one-time bootstrap pins to `OPERATOR_BOOTSTRAP_EMAIL` in
     `registry` mode.** The old gate compares the directory claim, which is
     always false in the new mode. Deleting that clause hands `admin` to the
     first stranger who signs in. This is the most dangerous line in D71.
  5. 🔴 **The security boundary MOVED, and this clause names where.** In
     `directory` mode a mistaken operator row still admits nobody outside our
     Workspace. In `registry` mode that row is the only wall. So *"who may
     write an operator row?"* is now the whole boundary of this console, and
     spec §5 reserves that write to `admin`.
     ⛔ **AMENDED 2026-12-28 by D277.** The writer of an operator row becomes
     `super_admin`, and not `admin`. The spec cites this clause as **D71.6**.

  **What it does not do.** The Operator Console page offers no code form yet.
  The backend admits an email code, and no browser sends one. HANDOFF **H-100**
  holds that half.


### D72 — Operator elevation is OFF by default. Role alone decides (2026-09-18)

⛔ **This AMENDS D64.4.** Owner decision, taken after a 403 blocked the
activation of a customer account.

> *"Really basic. Simple role-based, and since I only have admins, I want to be
> able to do whatever."*

**What D64.4 said.** *No standing destructive privilege.* An `admin` held the
right to elevate, not the privilege. Nine sharp routes demanded an open,
time-boxed window with a stated reason, on top of the rank.

**Why it is amended, and it is the company that changed rather than the
threat.** D64.4 is written for a staff directory with mixed roles, where a
hijacked admin tab is a real and separate risk. There are TWO operators today,
both `admin`, and both owners of the business. The window was not standing
between an attacker and the data. It stood between the owner and a routine,
reversible act — activating a customer's account — and the owner did not
recognise the refusal as their own control.

⚠️ **What this does NOT change, and the tests say so.** The §5 rank matrix is
untouched. A `viewer` and an `editor` are refused `/orgs/lifecycle` exactly as
before, and an `editor` is still refused a credit grant above the threshold.
What is removed is the SECOND factor on top of a rank the person already holds.

⚠️ **The `elevated=True` markers stay in the matrix.** They record which nine
routes are the sharp ones, and that judgement is still right. `D72` decides
whether a window is DEMANDED, not which routes would demand one. Deleting the
markers is a different and larger change.

**The mechanism is kept whole and tested.** `test_operator_elevation.py` pins
the flag ON for the window tests, so re-enabling cannot quietly ship broken.
Four of those tests failed the moment the default flipped, which is the fence
working.

🔁 **The trigger to revisit, named now so it is not left to memory: the first
operator who is NOT an owner of the company.** At that point D64.4's threat is
real again, and turning it back on is `OPERATOR_ELEVATION_REQUIRED=true` on the
Console — one environment variable, no code change.

**Fences:** `TestElevationIsOffByDefault`, `TestTheRankMatrixIsUNTOUCHED`,
`TestTheOwnerCanJustDoIt` and `TestTheSwitchIsReadAtBOTHEnforcementPoints` in
`tests/unit/test_operator_elevation.py`.

---

### D73 — The Tasks app is **My Tasks**, and the `gtd_*` store leaves the schema by name (2026-09-23)

Owner directive, 2026-09-23, given three times across four days. Owning spec:
**`specs/my_tasks_cutover.md`**. Board: **WS-39**, phase 2. This decision
closes the question H-132 asked, and it closes it the other way.

> *"Rename the tasks app to My Tasks so as to remove ambiguity."*

> *"Update all of the database naming entries also so that there is no
> confusion at all for the future."*

1. **The name is My Tasks.** Every member-visible string says so. The route
   `/tasks` and the slug `feature:tasks` do not change. A route rename breaks
   bookmarks for no member-visible gain. A slug rename ships the app dark.
2. **The table map.** `pm_` is the one task store. `my_tasks_` is a table only
   the My Tasks app reads. A shared registry gets a bare name. `gtd_items`,
   `gtd_waiting`, `gtd_projects`, `gtd_spaces`, `gtd_folders`, `gtd_contexts`
   and `gtd_retirement_arm` are dropped. `gtd_attachments` becomes
   `attachments`. `gtd_horizons` and `gtd_reviews` become `my_tasks_horizons`
   and `my_tasks_reviews`. `wa_commitments.gtd_item_id` becomes `task_id`.
   `pm_task_personal` keeps its name, because three lenses share it.
3. **`origin` lives on `pm_tasks`, as JSONB.** Provenance is a fact about the
   work. This closes H-62 (2).
4. **`workflow_stage` writes resolve a status name against the task's own
   project.** This closes H-62 (1).
5. **Contexts are derived from the overlay.** `gtd_contexts` goes.
6. **Index, constraint and policy names keep their old spelling.** Replay of an
   old migration re-creates the old name, and then two exist. A named,
   reversible exception.
7. **The code names follow the schema in a slice of their own** (S9). One
   `tsc` run and one pytest run then verify the sweep.
8. **Continuity with Projects is a property to verify, not a sync to build**
   *(added 2026-09-23, same day, second directive)*. A task assigned to me in
   Projects is in my inbox, my day and my calendar. It is one row.
   S6e adds three things. A project where I am the lead shows in My Tasks. An
   assigned task I have not triaged sits in a "From Projects" group. Both apps
   draw one task panel composition. `specs/my_tasks_cutover.md` §4.8.
9. **Stages come from Projects, grouped by category** *(added 2026-09-23,
   third directive)*. The owner, verbatim:

   > "if we do not have any ClickUp connection, then the status mapping also
   > needs to be removed from the settings of My Tasks. Make sure we are
   > properly mapping stages with the Projects app."

   The ClickUp status mapping and the Kanban stages editor leave the settings.
   Next Actions groups a task by its lane CATEGORY: To do, In progress, Done.
   A card keeps its own lane name. A drag into a group moves the task to the
   first lane of that category in its own project. Done completes the task.

   A stated NEXT is never hidden by a `backlog` or `triage` lane. It sits
   under To do. The `user_settings` columns stay until a later contract (R6).
   `specs/my_tasks_cutover.md` §4.9.

**The mechanism does not change.** The guarded rename prologue in the creating
migration (`people_center_app.md` §7.0), registered in
`test_gtd_rename_upgrade.py`. Sweep the tree first, add the prologue second.

⚠️ **Migration 190 is in the production ledger as applied and inert.** The
runner skips an unchanged file. So the drop needs a new migration that calls
the armed guard again. `docs/TASKS_LENS.md` carried the old assumption and now
carries the corrected order.

**Fences:** `nav.test.ts`, `naming.test.ts`, `lens.test.ts`,
`test_client_route_contract.py`, `test_gtd_rename_upgrade.py`,
`test_gtd_backfill.py`. `specs/my_tasks_cutover.md` §7 is the full table.

---

### D75 — `decide` is a new AI TASK, and TypeSafe's Jev serves it first (2026-09-23)

Owner decision, 2026-09-23. Owning spec: **`specs/customer_console.md` §6A.14**.
Board: **WS-31**, ticket **CP-13**. D74 is skipped on purpose, because
`specs/credit_pricing.md` §7 reserves it for credit expiry.

> *"Let's go with Jev. Build out the operator console for it first, and then we
> will figure out how to make changes in the app to [use] this in the best way
> possible."*

**What the owner decided.** The vendor is TypeSafe, and the model is Jev. The
Operator Console comes first. The app layer comes second, and it is still open.
The owner compared Jev with Convai's Laya, an open-weight model we would host
ourselves. The owner chose the hosted API.

**What the agent derived from it, each one an agent default the owner may
overrule:**

1. **`decide` is a TASK** (D60.1), because its output is a typed decision and
   not text. So D60.6 keeps degradation inside the task, and D60.7 makes an
   unbound call a 400. The Router never answers a decision with a paragraph.
2. **One hidden tier, `tier-decide`** (D68, `customer_visible = FALSE`). The app
   picks the task, and a member never picks a decision model.
3. **⚠️ This PROPOSES an amendment to D61.1, and the owner must acknowledge it.**
   D61.1 says each Router door copies an OpenAI shape. No OpenAI shape exists
   for a decision. So `POST /v1/decide` takes a Metorite shape, modelled on the
   only one on the market. An agent does not reopen a decision (CLAUDE.md §5),
   so D61.1's text changes only on the owner's word (H-166). Our wire says `boolean` where
   the vendor says `noul`, so a second vendor costs one handler and no caller
   change.
4. **Jev is the first caller of the handler seam** (§6A.10b, H-47). litellm
   reaches TypeSafe only through its Proxy, and D58 rejects the Proxy. So the
   Router needs a native handler, and `native_typesafe` is its first value. D58
   still holds. This is a direct call with the credential per call, and it is
   not a proxy.
5. **Pin `typesafe/jev-1.13.0`.** The vendor's aliases move, and a confidence
   threshold is tuned against one version. The reseller allows only `typesafe/jev` (CP-13h), so the live binding cannot pin a version. CP-13i records the dated id.
6. **The main chat gets a `decide` TOOL, not a sub-agent.** A sub-agent turn
   costs seconds and one of two depth levels. A platform tool costs one Router
   call. `agent_architecture.md` §8 records it.
7. **An app adopts it in shadow first, then with a confidence gate.** It
   switches only on measured agreement with its current LLM on our own data.
   Below its threshold, the feature asks its current LLM. When `decide` is
   unavailable, the feature uses its own older method. D57.7 does not forbid
   that, because D57.7 is about a routed chat call. Amended for email by D-EM-7 and D-EM-8 (2026-10-02). In `on`, email triage asks no LLM, and a missing answer leaves the email undecided.
8. **2026-09-24 — TypeSafe paused signups.** The owner chose to reach Jev
   through the reseller AI/ML API. `native_aimlapi` serves it. The operator
   binds `aimlapi/typesafe/jev`. AI/ML API is a second sub-processor. The
   residency answer below must cover it too. Detail: `customer_console.md`
   §6A.14 CP-13h.

**⚠️ What this decision does NOT decide — three owner answers, all in
`customer_console.md` §9 item 8:**

- **Residency.** D19.6 promises India-only data at launch, and TypeSafe states
  no region. Every call on a real tenant waits for this answer: the chat tool,
  every app slice, and shadow mode, because shadow mode also sends the content.
  `DECIDE_ENABLED` is the switch, and it is owner-only (§6.1 WS-31 (i)).
- **The price** (H-42). The vendor charges USD 0.042 for each million input
  tokens, and output is free. The margin floor sets almost all of the charge.
- **TypeSafe as a sub-processor.** No sub-processor list exists yet (WS-37,
  H-36). TypeSafe is the first AI vendor that receives tenant content through
  the Router, and it must be on that list.

**What does NOT change.** D32.7 and D66: the customer never sees a model. D58:
no Proxy, and credentials travel per call. D60: the two-step resolution, which
`decide` uses as it stands. D67: the price keys on the tier. The rule that a
migration prices nothing.

**Fences:** `customer_console.md` §6A.14 "Done when" names 13, one per
artefact. `test_the_rate_card_ships_unpriced` and
`test_the_slate_ships_unpriced` keep the seed unpriced.

---

### D76 — One task, two priorities, and one rule that joins them (2026-09-23)

⚠️ **Amended by D78 (2026-09-24).** The seed and the private Important are
gone. Important and `Leveraged` are one shared answer on the task, and
Projects shows the matrix level. Point 1 no longer applies, because the
Low-to-Highest scale is retired.

Owner decision, 2026-09-23. Owning specs: **`specs/task_manager_app.md`
§13.4b** and **`specs/project_management_app.md` §12.5b**. Board: **WS-39**.

> *"go ahead with your suggestions. What do you think would be best to do to
> reconcile this?"* The owner said this in reply to three named choices.

**The problem.** One task sits in Projects and in My Tasks (D53). Projects
ranks it with a shared Priority. My Tasks ranks it with a private matrix of
`important`, `urgent` and `leveraged`. The two apps used the word "urgent" for two
different facts. Projects labelled level 3 "Urgent", and My Tasks derives
`urgent` from the due date. Also, the shared Priority never reached the
matrix. So a task that a manager marked High arrived in the assignee's Low
Priority.

**What the owner decided.**

1. **Level 3 is "Highest".** The Projects Priority says how much a task
   matters to the company. The due date says when. Only My Tasks says "urgent".
2. **High and Highest seed a suggestion.** While a member has not stated
   `important`, a shared Priority of 2 or more counts as important. The member
   confirms or dismisses it with one click. Either act writes an answer. After
   that, the answer wins over every later change to the shared Priority.
3. **The Projects task panel shows a private "Your focus" row.** Only the
   member sees it. It uses the same controls as My Tasks.

**What does not change.** D53.8 holds. `important` stays on
`pm_task_personal`, and `pm_tasks.importance` stays shared. The seed writes
nothing. `leveraged` stays personal, and it has no company value. `urgent`
stays derived.

**The rule to teach.** The company sets what matters to the company, and when
it is due. The member sets what it costs them. Nobody sets urgency by hand,
because the shared due date sets it.

---

### D77 — One home for every work fact: My Tasks reads the Projects fields (2026-09-23)

Owner directive, 2026-09-23. Owning spec: **`specs/my_tasks_cutover.md` §4.10**.
Board: **WS-39**, slice **S6f**.

> *"I don't want to unnecessarily duplicate fields or have related fields in the
> Projects app and My Tasks app."*

> *"The My Tasks app might have specific fields for related context, from a more
> task-management perspective (personal and individual)"*

> *"but it should derive all the data or reuse all the field data from the
> Projects app itself."*

> *"For example, deadlines, priority"* … *"should be derived from the Projects
> app."*

> *"If you think that the Projects app fields are actually lacking and the My
> Tasks app has certain fields that are richer in nature,"*

> *"they should be included in the Projects app itself."*

**The rule.** A fact about the WORK has one home: `pm_tasks`, or a side table
of it. Both apps read and write that home. The overlay `pm_task_personal` holds
only how one member holds the work. It never holds a second copy of a work fact.

**⚠️ This AMENDS D53.8, by owner directive, for one field.** D53.8 kept the
overlay's own `time_estimate_mins` beside `pm_tasks.estimate_mins`. The
owner's words above overrule that. Every other part of D53.7 and D53.8 stands.

⚠️ **D78 (2026-09-24) replaces the priority rows below.** There is one
Priority now, the matrix level, and its inputs are shared.

**⚠️ D77 does NOT change priority.** D76 decided priority the day before D77
merged, and D77 follows it. The member's `important` stays on the overlay.
The shared `importance` only seeds it. An earlier draft of D77 derived
`important` from `importance` and was withdrawn for that reason.

**The audit (measured on `main` at `74653868`).** Six pairs held one fact twice,
and each pair could disagree:

1. `importance` vs the matrix cell. A task Projects called Urgent read
   `Low Priority · Eliminate?` in My Tasks. D76 answers this pair, not D77.
2. `estimate_mins` vs the overlay estimate. A My Tasks estimate never reached
   People capacity.
3. The status vs the stated disposition. A reopened task stayed DONE in my list.
4. The assignees vs the stored `waiting_on`. A reassigned task still named the
   old person.
5. `start_date` vs `defer_until`. My Tasks did not show the start date.
6. `tags` vs `context`. My Tasks lists did not show the tags.

**What each field is now.**

| Field | Home | Rule |
|---|---|---|
| Priority | shared `importance` | D76's vocabulary. Projects edits it. My Tasks shows it in a Priority column, a card chip, and a Priority sort, group and filter |
| Important | mine | The member's own answer. D76's rule seeds it. D77 does not change it |
| The word "Priority" | one meaning | In My Tasks it names only the shared `importance`. Every control over the member's matrix says "Your focus", D76's name for the private row. The default sort is still the matrix rank |
| Estimate | shared `estimate_mins` | Migration 216 copies the overlay values once |
| Deadline | shared `due_at` | A delegation never replaces a deadline the task has |
| Start date | shared `start_date` | My inbox hides the task until the later of it and my defer. The server and the client both judge "today" in the member's own timezone |
| Completion | derived from the lane | A closed lane reads DONE. A stated DONE on an open lane reads NEXT. Only INBOX, NEXT or WAITING on a closed task reopens it. Someday, Reference, Project and a defer file it and leave the lane closed |
| Waiting on | derived from the assignees | The assignees minus me. The stored record is a label, or the answer when no other person holds the task |
| Tags / context | both kept | Tags say what the work IS. A context says how I batch my own time |
| Description / next action | both kept | Both apps share the description. The next action is mine |
| Watching | shared | The toggle is in the shared body, so both apps have it |
| Energy, two-minute, defer, block, flexible, hard date, actuals, rank, clarified, kept mine | mine | Unchanged, each with its D53 reason |

**Promoted into Projects.** The Estimate editor, the description editor, the
start date, the watch toggle in the body, and **Time spent**. Time spent is a
read-only sum of every member's actuals, beside the estimate.

**Retired, not dropped (R6).** The overlay's `time_estimate_mins` stays as a
column. Nothing reads it. `validate_overlay` refuses a write with a 422, and
`_upsert_personal` refuses one with a ValueError. A later contract drops the
column.

**Fences:** `tests/unit/test_projects_personal_s6f.py`,
`tests/live/live_ws39_s6f.py`, `sharedFields.test.ts`,
`lens.test.ts`, and `itemDetail.test.ts`. `itemDetail.test.ts` refuses a work
fact in the strip.

---

### D78 — One priority system, the matrix, with one shared answer per task (2026-09-24)

Owner decision, 2026-09-24. It AMENDS D76 and the priority rows of D77.
Board: **WS-39**. Owning specs: **`specs/task_manager_app.md` §13.4b** and
**`specs/project_management_app.md` §12.5b**.

> *"Currently, I see both: the system for prioritization is there in the task
> app, while we can also set a priority in that projects app."*

> *"Probably, have only one. Maybe I am leading towards the prioritization
> system that the my task app has, and we could reuse the same thing in the
> projects app."*

The owner then chose two named options. The first was "Yes, the matrix". The
second was "Shared, one answer".

> *"Why is there a separate priority lane for the My Tasks app when it is
> being calculated similarly … Isn't this a duplication and creates
> confusion?"*

**The problem.** After D76 and D77, one task showed two priority systems on
one panel. The Projects field said Low, Normal, High or Highest. The My Tasks
matrix said Critical, Urgent, Important and four other levels. D76 joined
them with a seed, and D77 put both on screen in My Tasks. Two answers to one
question confused the owner, and they will confuse a customer.

**What the owner decided.**

1. **One system, the matrix, in both apps.** A task has one of seven levels.
   The level comes from three inputs: Important, `Leveraged` and Urgent.
2. **Important and `Leveraged` are one shared answer on the task.** Every
   member sees the same level. A member's private flag is retired.
3. **Urgent stays derived from the due date.** Nobody sets it.
4. **Deep work stays personal.** It says how I do the work, not what the
   work is. It does not change the level.

**Where the answer is stored.**

- Important is `pm_tasks.importance >= 2`. The column keeps its 0-3 values,
  so every filter, merge, recurrence and automation that reads it still
  works. A write of Important stores 2, and a write of not-important stores
  0. NULL means that nobody has judged the task yet.
- `Leveraged` is `pm_tasks.leveraged`, added by migration 218.
- Migration 218 copies each member's `important = true` and
  `leveraged = true` onto the task, once. It only raises a value.
- `pm_task_personal.important` and `.leveraged` stay on disk (R6). The
  gateway refuses a write to either one with a 422 that names the shared
  field (`RETIRED_OVERLAY_KEYS`).

**What each surface shows.**

| Surface | Now |
|---|---|
| Task body, both apps | "Priority": the level badge, and the Important and `Leveraged` toggles |
| Projects table | the level's label. The cell editor sets the two flags |
| Projects card | the level chip. Low Priority earns no chip |
| Projects bulk bar | the two flags |
| Projects group and lanes by priority | the seven levels, in rank order. A drop onto a level is refused, because the due date is part of the level |
| Projects sort by priority | the level's rank. The key `importance` is unchanged |
| My Tasks list, sort, group, filter and view | "Priority" is the level. D77's second Priority column and its "Your focus" labels are gone |
| My Tasks detail | a private "Your focus" card: the action nudge and Deep work |
| Projects panel | a private "Your focus" row: Deep work |

**Still to do.** The Projects chat tools accept `importance` 0 to 4 (H-173),
and the chat cards and the CSV export print the raw number. A second PR moves
them to the two flags and the level.

**Fences:** `projects/lib/priorityVocabulary.test.ts`,
`projects/lib/matrix.test.ts`, `tasks/lib/focusWording.test.ts`,
`tasks/lib/lens.test.ts`, and `tests/unit/test_priority_shared.py`, which
holds the client's and the server's `IMPORTANT_AT` equal.

### D79 — Stages group, statuses write (2026-09-25)

Owner decision, 2026-09-25. It AMENDS D73.9 (`specs/my_tasks_cutover.md`
§4.9). Board: **WS-39**. Owning spec: **`specs/my_tasks_cutover.md` §4.9**.

**The problem.** My Tasks groups work by stage: To do, In progress and Done.
A stage is a status category. A task is always in one exact status, such as
"In review".

When a member moved a task by stage, the app wrote the FIRST status of that
stage, and it said nothing. Five doors did this: the status
pill, the right-click "Change status", a drag on the board, a drag in the
list, and a quick-add. So a drag to In progress put a task in "Doing" when
the member meant "In review", and the screen did not say so. The undo of
Mark done also sent a task to the first To do status, not back to the
status it left.

**What the owner decided.**

1. **A status write is always to an exact status id.** A stage groups work.
   It never writes by itself. The client resolves a stage through ONE
   resolver, `landingLane` in `lib/statusCategory.ts`.
2. **The ask rule.** When a drag lands on a stage that holds two or more
   statuses, My Tasks asks which one. The card lands with no
   write. The status menu opens on the card, with the first status in
   focus. Enter picks it. Escape or a click outside puts the card back and
   writes nothing. A stage with one status writes at once. A quick-add
   takes the first status and does not ask.
3. **Projects keeps its own board.** The Projects board grouped by stage
   writes the first status and does not ask.
4. **Mark done never asks.** It moves the task into the project's first
   Done status by position. The receipt names that status when the set
   holds more than one, for example "Done · Shipped in Website relaunch".
   With one Done status it says "Marked done". Undo is always offered.
5. **Every status set keeps at least one Done status.** The gateway refuses
   (409) a delete of the last Done status. It also refuses a change that
   moves the last Done status to another category. A status-set switch and
   a promotion to a space refuse a set with no Done status. Every seed that
   creates a set holds a Done status. The Projects status editor says why
   in plain words, before the write, and never shows a raw error.
6. **One reopen rule.** A reopen moves a task into the first To do status,
   else into the first status that is not triage. When that status closes
   too, the task stays where it is. The gateway (`reopen_if_closed`) and the
   Projects Reopen tick (`reopenLane`) apply the same rule.

**Every status write says what it did.** The receipt is the undo toast's
title. A board task reads "Moved to In review · Website relaunch". A task in
my own tree reads "Moved to Doing". An Undo puts back the status id the task
had, and then my list.

**No database fence.** The guard is in the gateway, and no migration was
added. Production held 3 status sets on 2026-09-25, and all 3 had a Done
status. So no backfill is necessary. Every write to a status set goes
through `admin.py` or `tree.py`. A constraint trigger would also fire when
somebody deletes a project and its statuses together, and it would then need
its own exception.

**The assistant follows the same rule (2026-09-26).** The task tools in
`apps/skills/skill-my-tasks` write one exact status. They read the task's
statuses from `GET /projects/my/tasks/{id}/lanes`, which checks membership.
The old read was behind the project grant, so it failed on a board task that
the member gets by assignment only. A stage word writes only when its stage
holds one status. With two or more, the tool writes nothing and lists them,
and the model asks the member. An undo of Done writes NEXT only, and the
gateway reopens the task.

**Fences:**

- `tests/unit/test_skill_task_lens.py`: the assistant's status tools, the
  ask rule, and the undo that writes NEXT only.
- `tests/unit/test_projects_done_guard.py`: the Done guard, the seeds, and
  the SQL on a real Postgres. A status-set switch locks every set it
  touches before its first write.
- `lib/statusCategory.test.ts`: the resolver, and the reopen rule against
  the gateway source.
- `app/tasks/lib/statusCategory.test.ts`: one client resolver, the ask rule
  and the undo order.
- `app/tasks/lib/statusReceipt.test.ts`: a status write names the status
  and the project.
- `components/ui/StatusMenu.test.ts`: the menu's grouping and keyboard,
  and a height that follows the member's density.

### D80 — A file importer is allowed. D52.2 is amended (2026-09-26)

Owner directive, 2026-09-26. It AMENDS **D52.2**. Board: **WS-41**. Owning
spec: **`specs/project_import.md`** §2.

**What the owner asked for.** Import "tasks, projects, and spaces from
Clickup, Asana, Jira, or other popular applications". ClickUp comes first.
The owner then narrowed it: "I don't need integration of the API." The owner
wants to upload "some standard exports of those apps".

**What changes.** D52.2 deleted both ClickUp importers for two reasons: a
live credential, and a second write path into `pm_tasks`. D80 allows an
importer that answers both reasons by construction:

1. **It reads an uploaded file and nothing else.** It opens no network
   connection, holds no token, and never fetches a URL from the file.
2. **It writes through the helpers the Projects routes use.** It adds one
   caller, not one write path.

**What stays.** D52.1 stands: no sync in either direction, and an import is
one shot. D52.3 stands: the `clickup_*` columns stay unwritten, and
provenance goes into `pm_tasks.origin`. D52.4 stands: Metorite is the system
of record for project work.

**Fences:**

- `tests/unit/test_import_no_network.py` (new): no importer module imports a
  network client.
- `tests/unit/test_pm_task_insert_sites.py` (new): `INSERT INTO pm_tasks`
  appears only in the allow-listed helper files.
- `tests/unit/test_no_task_provider_connectors.py` stays green, unchanged.

### D81 — Projects has one settings pane, in two scopes (2026-09-29)

Owner directive, 2026-09-29. Board: **WS-42**. Owning spec:
**`specs/projects_settings.md`** §2.

**What the owner asked for.** "A settings button somewhere that opens up
settings for the projects app." It rolls up statuses, roll-ups, fields,
colours and the import and export. The right-click menus stay.

**What it decides.**

1. The settings are one Projects app pane, beside Analytics. It is not a nav
   entry, so the `launch_surface.md` §2 allowlist does not change.
2. Each setting is in one of two named scopes: the organization, or one
   space.
3. One body per setting. The row-menu dialog and the pane render the same
   manager through `ManagerFrame`.
4. The ClickUp import leaves the sidebar and moves into the pane.

**Fences:** `projectsSettings.test.ts` (new), `nav.test.ts`,
`conformance.test.ts`.

### D82 — `code_task` runs on a MAF harness session, not on the Copilot SDK. It amends `agent_architecture.md` §11 (2026-10-03)

Owner decision, 2026-10-03, in chat. The owner approved this recommendation:
"build the MAF coding agent with a container per org, no network by default,
network opened only on approval". Board: **WS-43**. Owning spec:
**`specs/maf_coding_engine.md`** §2.

**What changes.** §11 made MAF the one runtime, and it kept the Copilot SDK as
the coding engine behind `code_task`. D82 replaces that engine with a MAF
harness session (`create_harness_agent`). The session keeps the model loop and
the key in the gateway process. Its shell commands run in the sandbox
container of D83.

**What stays.** §11's decision stands: one runtime, and coding is a tool.
`code_task` keeps its name, its signature and its script contract. §11 keeps
its text, with a dated amendment box.

**How it ships.** Behind `MAF_CODING_SCOPE`, default empty. Each entry of the
scope names one organization, so the rollout goes one organization at a time.
The Copilot path stays until WS-43i shows parity through the Router. The
removal of the Copilot path (WS-43j) is an owner gate.

**Fences:** `tests/unit/test_maf_code_session.py`,
`tests/unit/test_maf_harness_contract.py`,
`tests/unit/test_run_command_tool.py` and
`tests/unit/test_no_host_git_on_sandbox_dir.py`, all new.

### D83 — The T2 container tier is un-parked for the sandbox terminal only. It amends D16 and D10.1 (2026-10-03)

Owner decision, 2026-10-03, the same approval as D82. Board: **WS-43**.
Owning spec: **`specs/maf_coding_engine.md`** §3.

**What changes.** D10.1 parked T2, and D16 made it a precondition of the
pooled cutover. D83 un-parks T2 for one kind of container: the one that runs
the shell commands of the coding engine. Three users of the sandbox broker
get it: the `code_task` session, the app-builder agent, and `run_script` and
`install_dependency` for an agent that the broker covers. One container
serves one organization, one agent and one thread. It has no network by
default, and only an approved request opens an allowlist.

**What stays parked.** P5-c (a whole agent run in a container), P5-d, P5-b.3,
and T2 as a precondition of the pooled cutover (MT-0c-2). An agent asked to
build any of them still refuses it by name.

**Why the un-park is narrow.** The agent loop, the tools and every key stay in
the gateway. Only the text of a command crosses into the container. So the
container needs no network. The broker gives it no key, and it refuses any
mount that could hold one, such as a clone whose `.git/config` holds the
GitHub token.

**Fences:** `tests/unit/test_sandbox_broker_seam.py`,
`tests/unit/test_sandbox_broker_argv.py`,
`tests/unit/test_sandbox_broker_tenant.py`,
`tests/unit/test_sandbox_egress_proxy.py`,
`tests/unit/test_sandbox_network_grant.py`,
`tests/unit/test_app_builder_engine.py` and
`tests/unit/test_sandbox_safe_open.py`, all new.

### D84 — The GitHub Copilot SDK leaves the platform. It extends D82 from `code_task` to every use (2026-10-03)

Owner decision, 2026-10-03, in chat: "go ahead and let's start the migration
to MAF, and we can remove GitHub Copilot SDK completely." Board: **WS-43**.
Owning spec: **`specs/maf_coding_engine.md`** §15.

**What changes.** Every use of the Copilot SDK moves to MAF: `code_task`,
app-builder, self-mutation, the root `metorite` agent, the agents that a repo
registers, the model list and the session store. Then the packages
`github-copilot-sdk` and `agent-framework-github-copilot` leave
`pyproject.toml` and `uv.lock`. An agent that a repo registers must build a
MAF `Agent`. There is no adapter. Two new targets of `MAF_CODING_SCOPE`,
`mutation` and `metorite`, take `*` only, because they change platform code
and not the data of one organization.

**What it supersedes.** `chat_agent_framework_review_2026-07.md` §1 item 1
and §2.3 item 2, which kept the Copilot engine for the mutation sandbox and
the `metorite` agent. That doc is a historical record, so it gets a pointer
only.

**What stays.** D83 does not change: a new engine inside the existing mutation
container un-parks nothing. `GITHUB_TOKEN` stays, for repo clones only. MAF
MCP stays with D7 and WS-8c.

**How it ships.** The new paths ship first, dark. Native session persistence
(WS-43t1 and WS-43t2) comes earliest. WS-8i (the `agent-task-manager` move),
the confirm-turn scopes and WS-43q wait on its production soak, and not on its
merge. The removal slices (WS-43j and WS-43p to WS-43s) come after the parity
eval of WS-43i, and each one is an owner merge.

**The MCP cost, under D7.** After WS-43q, registry MCP servers reach no agent
until WS-8c wires MCP on MAF, because only the Copilot runtime reads them
today.

**Fences:** `tests/unit/test_no_copilot_sdk.py` (its allowlist shrinks to zero
at WS-43r), `tests/unit/test_mutation_runner_maf.py`,
`tests/unit/test_root_agent_maf.py`, `tests/unit/test_agent_runtime_default.py`,
`tests/unit/test_router_model_list.py` and
`tests/unit/test_native_session_persistence.py`, all new.

### D85 — A shared agent runs no code on the host until the sandbox covers it. It reverses O1 of S7e (2026-10-03)

Owner decisions, 2026-10-03, in chat. Board: **WS-43**. Owning spec:
**`specs/maf_coding_engine.md`** §7.9. The S7e record is
`specs/projects_ai_chat.md` §13.7.

**Decision 1 — code over project and task data, in the sandbox only.** The
owner asked "Should code the Projects agent writes be allowed to work on
project and task data?" The answer was "Yes, in the sandbox". A script may
use the project and task data that the asking member can already see. It runs
in the sandbox container of that organization, with no network. The HR-only
fields stay gated as they are today. This reverses O1 of S7e, which forbade
code over member data.

**Decision 2 — the interim block.** The owner asked "Until the sandbox is
live, block code execution on the shared server for the Projects agent and the
other shared agents?" The answer was "Block until sandbox". So a shared
agent runs no shell on the host. It gets no `SHELL_TOOLS` member, which are
`code_task`, `run_script` and `install_dependency`, until `covers(agent, org)`
is true for it. And the Copilot CLI refuses each of its own shell commands.

**What is built.** Two halves, each with its own function and its own flag
(fix round 1 of PR #598 split them):

- **The tool half**, `_tool_injection._withheld_shell_tools` and the flag
  `shell_tools_withheld`. The withheld names leave the scope, so the addendum
  and the skill bodies do not name them. A cover lifts this half, because the
  broker then runs those tools in the sandbox.
- **The host half**, `_tool_injection._host_shell_refused` and the flag
  `host_shell_refused`. `permission_policy.guard_shared_agent_shell` refuses
  each Copilot CLI shell request. The CLI runs on the host, so a cover never
  lifts this half. Only a CLI inside a broker sandbox could, and none exists.
- `_install_copilot_permission_handler` wraps every Copilot handler in the
  guard, also a handler the agent's factory set. The guard holds in every
  `AGENT_PERMISSION_MODE`. Production runs `enforce` (the box's `.env` sets
  no mode, read on 2026-10-03), and a later switch must not waive D85.
- Only a `personal` agent is out of scope, and so is the root `metorite` dev
  agent, by name.

**What it removes today.** `code_task` and `run_script` leave
projects-assistant, crm-assistant, apis-config, orchestrator, task-manager and
app-builder. They also leave every Workshop agent with a shared config.
apis-config loses `install_dependency` too. task-manager and app-builder also
lose the Copilot CLI shell. app-builder loses its build shell
(`node build/build_t2.mjs`) in the `preview` App Workshop. WS-43h gives it
back in the sandbox, and D86 parks WS-43h.

⚠️ **One live flow stops (found in review, 2026-10-04).** On 2026-10-02 and
2026-10-03, the projects-assistant of a customer org used `code_task` to read
an uploaded `.docx`. D85 takes that tool, so the agent can no longer read a
Word file. H-229 gives chat attachments platform-side text extraction, and
the supervisor starts it next.

**What stays.**

- email-assistant and whatsapp-assistant are personal, so they keep their
  tools. The owner left personal agents out of scope. H-225 asks for the same
  rule there, once the sandbox covers them.
- The Projects instructions still forbid code over the rows. WS-43u changes
  them under D86, once the sandbox covers projects-assistant (H-226).
  **Built 2026-10-04 by WS-43u, dark.** A run that holds `run_command` reads
  the sandbox rules, and a run without it keeps the ban.
- The root `metorite` dev agent keeps its tools and its CLI shell. **Owner
  decision, 2026-10-03:** "Admins of our own org only". Only an admin of the
  first-party organization may run it, through any path, and a customer
  organization is refused. `executor._assert_may_run_agent` enforces that at
  every run boundary (`maf_coding_engine.md` §15.4, fence
  `tests/unit/test_root_agent_first_party.py`).
- `agent-sales-assistant` keeps its `approve_all` (H-211), inside the guard.
  It is shared, so it loses the CLI shell. Its own tools run their scripts
  through Python `subprocess`, and they still work.

**Fence:** `tests/unit/test_shared_agent_shell_tools.py` (WS43-F23), new.

### D86 — Projects first, then Email. The work to port the older agents is parked (2026-10-03)

Owner decision, 2026-10-03, in chat: "let's leave the other legacy agents
that we had built earlier alone for the time being, and just work out the
agent assistant for the projects app to start with". The owner added that the
email assistant comes next, and said "Drop all the work needed to port the old
AI assistants for now." Board: **WS-43**. Owning spec:
**`specs/maf_coding_engine.md`** §16.

**What changes.** The WS-43 order is the Projects track first, then the Email
track. projects-assistant is already a native MAF agent, so it gets the
sandbox tools directly in its own loop, with no nested `code_task` session.
The scope gets a new target, `projects:<org>`. The track is WS-43d (narrowed),
WS-43u, WS-43v and WS-43w.

**What is parked.** WS-8i (task-manager), WS-43h (app-builder), WS-43j,
WS-43l to WS-43s, and WS-43t2, which is paused mid-build with its branch kept.
Each one keeps its text, and its heading says "parked by D86". They are not
deleted.

**What stays.** D84 stays decided, and it is deferred. WS-43b, WS-43c (PR
#591), WS-43k, WS-43t1 and D85 (PR #598) are kept.

**Owner decision, 2026-10-03, in chat: delegation stays in a covered run.**
The question was "During a sandboxed coding turn, should the Projects agent
be able to call other agents?" The answer was "Keep delegation".

- A covered Projects run keeps `call_agent`, `call_agents_parallel` and
  `call_agent_background`. An agent that it calls runs outside the sandbox,
  with its own tools and the network of the host.
- So the spec drops the promise that no data leaves the platform. The true
  claim is narrower: the container has no network, and the run holds no host
  web tool (`specs/maf_coding_engine.md` §16.3).
- WS-43w gets a new prerequisite: a network control on the agents that a
  covered run can call, or the owner's named acceptance of the residual at
  the flip (§6.1). H-236 built the control on 2026-10-04, and it fails
  closed: a covered run and each run under it hold only the delegation
  tools, the sandbox tools and tools that say `open_world=False`
  (`specs/maf_coding_engine.md` §16.3, fence WS43-F24). The prerequisite
  is met for that control. At the flip, the owner accepts the residual
  that §16.3 names, by name.

This answer refines D86 and takes no D-number of its own, as the owner's
answer "Admins of our own org only" did inside D85.

**Fences:** `tests/unit/test_projects_sandbox_tools.py` and
`tests/unit/test_run_data_hygiene.py`, both new.

### D87 — Home is one page at three altitudes. A team view is a lens, never a Center (2026-10-05)

Owner decision, 2026-10-05, in chat. The question was Q1 of the navigation
design: is a team view of Home a Center by another name? The owner gave the
call to the design: "take the best decision on what you think is right".
Board: **WS-44**. Owning spec: **`specs/navigation_shell.md`** §4.

**What is decided.** Home has three altitudes: Personal, a team, and all my
teams. One scope chip moves between them, and the team view stays.

**Why.** D22 named three surfaces: Personal Center, Department Centers and
Company Center. D49 removed them as destinations and kept the group as the
scoping key. Three altitudes of one Home keep D22's shape in D49's terms.
Without a team view, a manager opens four apps and filters each one.

**Five rules are part of the decision** (spec §4.2):

1. No route and no nav entry per team. The scope rides on `/` as a query value.
2. No page built for one team. A team view renders only the cards apps declare.
3. No rule of its own. It reads `reader_scope`, the rule of the Reports app
   (`projects_reports.md` §7.1). It never checks a `center.*` feature.
4. Nothing the member could not already open in the owning app.
5. `/centers/<slug>` stays unlinked.

**What it does not change.** D49 stands. The top altitude is the union of the
teams that `reader_scope` allows, so it needs no new grant. D14 still says
that nothing may rely on `data:org:read`, and this decision does not use it.

**Fences:** `src/lib/nav.test.ts` and a new `src/lib/shell/home.test.ts`
(NS-5).

### D88 — The command bar's AI tier is metered, and its other two tiers are free (2026-10-05)

Owner decision, 2026-10-05, in chat: "For Q3, we go ahead with your
recommendations." Board: **WS-44**. Owning spec:
**`specs/navigation_shell.md`** §6.5.

- Tier 0 (the registry, in the browser) and tier 1 (record search) call no
  model, and they are free.
- Tier 2 (AI intent) is metered at the cheapest chat tier that the operator
  sets, `tier-fast` today. The customer never picks it (D32.7).
- The bar shows no price and no counter.
- When the balance runs out, the CP-6 balance gate, under `CUSTOMER_CONSOLE_SPEND_GATE` stops tier 2. Tiers 0 and 1
  keep working.
- One member's repeat of one query at one scope within 5 minutes comes from a
  cache, and it is free.

**What it waits on.** H-171 (the product's own AI is not metered) and H-69
(`ROUTER_SERVING_ENABLED`). Tier 2 ships dark behind `COMMAND_BAR_AI` until both
are done. The flip spends credits, so it is owner-only (§6.1).

**Fence:** `tests/unit/test_shell_intent.py` (NS-4b), new.

### D89 — Every app joins the shell through one manifest, and no app builds a shell of its own (2026-10-05)

Owner directive, 2026-10-05, in chat: "Future applications that we will start
building into Metorite should also follow the same UI/UX rules." Board:
**WS-44**. Owning spec: **`specs/navigation_shell.md`** §5.

**What is decided.** Every app, built or future, declares a manifest on its
`NavPane`. The manifest names its team, a one-line purpose, its jobs, its
search, its "needs you" items, its Home cards and its agent. The sidebar, the
launcher, the command bar, Home, the bell and the dock read it.

**What an app may not do.** It may not mount a ⌘K handler, a palette, a bell
or an assistant rail of its own. It may not draw its own top bar. A job
opens a form, and a person saves it.

**Why.** Each gap in today's shell is a place where one app solved a shell
problem alone (spec §2). Projects built a palette and a bell. Email built a
second palette. Three apps built three assistant rails. A second
implementation of a seam is a defect (CLAUDE.md §4).

**Where it binds.** `workbench/control_plane/AGENTS.md` rule 10 carries it to
every UI change.

**Fences:** `src/lib/nav.test.ts` (every live pane has a team and a purpose)
and a new `src/lib/shell/seams.test.ts`, whose baseline only goes down (NS-1,
NS-2). *Pointer, 2026-10-05: `seams.test.ts` landed ahead of NS-1, keyed by
app. R9 in §1 carries the spec half.*

### D90 — The platform picks the tier for each step, by the kind of work. The chat's model picker goes, and the effort selector stays (2026-10-06)

Owner direction, 2026-10-05, in chat. **Decided: owner, 2026-10-06.** The
owner approved the text below as written, and the spec's default as the answer
to each open question. Board: **WS-45**. Owning spec:
**`specs/ai_tier_routing.md`** §3.

1. **The model picker leaves the chat.** No member picks a tier in a chat
   composer. The effort selector (Auto, Thinking, Max) stays.
2. **The executor picks the tier for each model request, by the kind of
   work.** A decision goes to `tier-fast`. Ordinary chat and tool use go to
   `tier-balanced`. Code, a plan of many steps and hard analysis go to
   `tier-powerful`.
3. **Every AI call goes through our Router tiers.** No agent and no tool calls
   an outside AI vendor directly.
4. **An agent calls System 1 as a tool.** It is an MAF agent wrapped as a
   function tool, on `tier-fast`, with no tools and one fixed answer: a choice,
   a confidence and a short reason. Low confidence hands the decision back to
   the main model. It takes a batch. It says `open_world=False`, so a covered
   run keeps it (H-236).
5. **It binds every agent**, through one flag, `AI_TIER_ROUTING`, default OFF.
6. **Modality tiers come later the same way.** A tool declares the task.

**What it amends, each one cited and none reopened:**

- **D75.6.** The chat's `decide` tool keeps its name. Its engine moves from
  the `decide` task (Jev, `tier-decide`) to the System-1 agent on
  `tier-fast`. D75's other clauses keep governing the email features.
- **D59.5 and D59.6 (4).** A customer may still see a tier label. A customer
  may not pick a chat tier, and step (4) will not come.
- **D67.1.** The meter rates the tier that served the call, which the
  platform picked. The price key does not change.
- **D-AI-3** (`ai_metering_and_analytics.md` §3.3). `customer_visible` TRUE
  now means that the label may show. Nobody picks it.

**What does NOT change.** D32.7 and D66 (a customer never sees a model). D61.3
(the caller declares the tier, and the Router reads no payload). D57.7 (a
routed call that fails, fails). D-AI-4 (an app declares its default tier, and
that default is the Balanced rung).

**Fences:** the spec's §10 names 16. The new ones are
`tests/unit/test_tier_policy.py`, `tests/unit/test_system_one_tool.py`,
`tests/unit/test_no_direct_ai_vendor_calls.py` and
`src/components/AgentChat.picker.test.tsx`.

**The open questions, answered by the owner on 2026-10-06 with each default
(spec §13.2):**

- **Q1.** The email triage features stay on `tier-decide` (Jev), under D-EM-7
  and D-EM-8.
- **Q2.** Code goes to `tier-powerful`, not to `tier-code`.
- **Q3.** The effort selector keeps three labels. It gets no "Fast" label.
- **Q4.** Each answer shows its tier label in its details menu, for every
  member.
- **Q5.** The rule that `tier-fast` serves only an existing sub-processor is an
  operator warning on the binding page, added with WS-37.
- **Q6.** S2 reads the live bindings on the box and reports. The policy does not
  change.
- **Q7.** The thresholds are 0.70, 0.80 and 0.90, until S1's measured agreement
  says otherwise.
- **Q8.** The turn-kind question stays. S2 reports the median time it adds.

### D91 — The Projects assistant reaches the app through native tools, held to the API and the UI by fences. MCP is a later facade for external clients (2026-10-06)

Owner direction, 2026-10-05, in chat. **Decided by the owner on 2026-10-06:
the text below, as written, with the defaults of spec §14 as the answers to
Q1 to Q6.** Board: **WS-46**. Owning spec:
**`specs/projects_agent_parity.md`** §13.

1. **Native tools.** The tools of the Projects assistant live in
   `skill_projects`. They say `open_world=False`, and they call the gateway
   as the member. No MCP server stands between the Projects agent and the
   Projects API.
2. **Parity is a rule with fences.** Each route, request field and UI
   client method has a chat tool or a recorded exemption.
3. **A refusal reaches the model as text.** An unknown argument is refused
   by name, never dropped.
4. **Context from another module comes through that module's own agent,**
   by delegation. A personal store, for example a mailbox, never gets a
   direct read tool in a shared agent.
5. **An MCP facade for external clients is a later, separate item.** It
   gets its own spec and an owner gate.

**Why native, and not MCP.** H-236 treats every MCP tool as egress, so a
covered Projects run holds none. D7 records that MCP injection does not
reach a MAF agent. The native seam already carries the member's identity,
the route's authority and the card.

**What it amends.** D-PM-37 (`specs/projects_ai_chat.md` §7.1), from the
route to the request field and the UI action. It reads the owner's word
"MCP" as the capability, delivered natively.

**What it does not change.** D7 and WS-8c. D-PM-35 and D-PM-40. D85, and
D86 with "Keep delegation". The H-236 rule that every MCP tool is egress.

**Fences:** `tests/unit/test_projects_field_parity.py` (F2),
`tests/unit/test_projects_ui_actions.py` (F3) and
`tests/unit/test_projects_agent_refusals.py` (F4 and F5), all new.

### D92 — Every agent runs on MAF. The Copilot SDK agents port, and the SDK path goes. It amends D84 and D86 (2026-10-07)

Owner decision, 2026-10-07, in chat. **Decided: owner, 2026-10-07.** Board:
**WS-43**, with a pointer row in **WS-48**. Owning spec:
**`specs/maf_coding_engine.md`** §17.

**The decision.** Metorite stops using Copilot SDK agents. Every agent runs on
Microsoft Agent Framework.

**What D84 said, quoted.** "Every use of the Copilot SDK moves to MAF". It
then named the uses: "`code_task`, app-builder, self-mutation, the root
`metorite` agent, the agents that a repo registers, the model list and the
session store." D86 then parked
the slices that port the older agents, and said "D84 stays decided, and it is
deferred."

**What D92 changes.**

1. **D84 is no longer deferred.** D92 restarts the port and removal slices
   that D86 parked: WS-8i, WS-43h, WS-43j, WS-43l to WS-43s and WS-43t2.
2. **D84 gains a reason.** An SDK agent cannot change its tier inside a run
   (`specs/ai_tier_routing.md` §4.5). So it cannot follow the D90 policy, and
   two runtimes are two seams (CLAUDE.md §4).
3. **D86's order of the Projects and Email tracks does not change.**

**The agents, measured at `main` `82d09830b`.** Two agents in
`apps/agents/` build a `GitHubCopilotAgent`: `agent-task-manager/agents.py:37`
and `agent-app-builder/agents.py:18`. ⚠️ Both `config.json` files say
`"runtime": "maf"`. The gateway's `_AGENT_REGISTRY` labels both
`"github-copilot"` (`gateway/routes/agent.py:439` and `:496`). The executor
finds a Copilot agent by the label or by the object, through
`_default_options` (`executor.py:3821-3824`). Two more
agents are Copilot agents: the root `metorite` agent (root `config.json`,
`"runtime": "github-copilot"`) and the repo agent `agent-sales-assistant`
(`apps/services/gateway/agents.json:11`).

**What retires with the SDK.**

- The `copilot_chat_model` setting (`acb_common/settings.py:735`) and its
  route `POST /settings/llm/copilot-model` (`gateway/routes/settings.py:933`).
  ⚠️ A native agent that `AI_TIER_ROUTING` does not cover reads it too
  (`executor.py:3871-3874`). So WS-43q item 5 holds until the flag covers
  every agent: it becomes `default_chat_model` for one release.
- The `.agent.md` model resolution for an SDK agent
  (`_model_resolution.py:69-85`, and `_agent_default_tier` at
  `executor.py:6222-6235`).
- The BYOK provider injection: `_byok_default_model`
  (`_model_resolution.py:35`, called at `executor.py:1177` and `:3896`) and
  the block that logs `executor.copilot_maf_byok_early` (`executor.py:3911-3938`).
- The Copilot CLI fetch in `scripts/vps_apply.sh:743-755`.

**How it ships (R6, expand and contract).** Port each agent to MAF behind a
flag. Prove parity, and then flip the flag. Then delete the SDK path. The removal
slices stay owner merges (WS43-G7, WS43-G9). The dev-phase window does not
open them.

**Fences:** `tests/unit/test_no_copilot_sdk.py` (WS43-F15) is the fence of
record. Its allowlist shrinks to zero at WS-43r. The label fence,
`tests/unit/test_agent_config_runtime.py` (WS43-F31, new), fails when an
agent's runtime label names `github-copilot`. ⚠️ It must read four places:
each agent `config.json`, the root `config.json`, `gateway/agents.json` and
`_AGENT_REGISTRY`. The label of task-manager and app-builder is not in their
`config.json`. Its allowlist holds the four labels of today, and it only
shrinks.

### D93 — A typed System-1 question goes to the decision model, `tier-decide`. It amends D90 (2026-10-07)

Owner decision, 2026-10-07, in chat. **Decided: owner, 2026-10-07.** Board:
**WS-48**, slice N3. Owning spec: **`specs/data_narrowing_pipeline.md`** §9
N3, with the amendment boxes in **`specs/ai_tier_routing.md`** §5 and §6.1.

**The decision.**

1. **A typed question goes to `tier-decide`,** through the existing door
   `POST /v1/decide` and its one facade, `acb_llm.decide`. A typed question is
   a `choice` or a `score`, and a yes-or-no relevance check is one too.
2. **A free-form question, and the turn-kind question, stay on `tier-fast`.**
3. **A failure falls back to `tier-fast`, and the tool logs the fallback.** A
   failure is an unbound tier, a 4xx or 5xx answer, or a timeout.

**What it amends.** D90 clause 4 put System 1 on `tier-fast`. The sentence
that changes is in `ai_tier_routing.md` §5: "**A decision stays on
`tier-fast` in every mode.** The owner put System 1 on the fast tier." After
D93, a typed decision goes to `tier-decide`, and `tier-fast` is its fallback.

D93 also takes back, for typed questions, D90's amendment of D75.6. Under D90
the engine of the `decide` tool moved from Jev to `tier-fast`.

**What does NOT change.** D57.7: both engines are Router tiers, and nothing
falls back to a direct vendor. D75.7's adoption rule: N3 reports the
agreement of the two engines before the owner turns it on. D90 Q1: the email
triage features stay on Jev. The tool name `decide`, and its schema.

**Three code facts that bound it, measured at `main` `82d09830b`.**

- The System-1 schema has no free-form kind today. Its kinds are `yes_no`,
  `choice` and `score` (`decide_tools.py:76`). So clause 2 binds the turn-kind
  question and any later free-form use.
- `acb_llm.decide` calls a 400 or a 422 a caller bug that must surface
  (`acb_llm/decide.py:103-107`). The fallback still answers, and it logs that
  case at `error`.
- The decide vendor is a separate sub-processor (D75.8). So in a `no_egress`
  run every question stays on `tier-fast`, and the egress class of
  `ai_tier_routing.md` §6.6 does not change. This is an agent default, and
  `data_narrowing_pipeline.md` §12 Q4 asks the owner.

**Fences:** `tests/unit/test_system_one_tool.py`, extended with WS48-F6.

---

### D94 — The Operator Console states money in one vocabulary, in rupees, and a free credit is not revenue (2026-10-09)

Owner decision, 2026-10-09, in chat. **Decided: owner, 2026-10-09.** Board:
**WS-50**. Owning spec: **`specs/operator_console_money.md`** §3.

**The decision.** The owner accepted four recommendations.

1. **A free credit is not revenue.** A credit from a trial, promotion, grant or
   refund lot earns nothing. Its AI cost shows as "Given away".
2. **Rupees everywhere.** A dollar cost converts at the planning rate saved on
   `/pricing`. The tooltip shows the dollar figure.
3. **"We charged" is the value of what the customer used in the period.** It is
   seats plus paid credits spent. Cash received is a separate figure.
4. **One PR per slice**, in order, each merged and deployed before the next.

**What it retires.** The ratio of credits to dollars ("× cost") as a margin.
It dates from before a credit had a price (H-42), and the owner read it as a
markup.

**Fences:** `tests/unit/test_customer_console_credit_draw.py`, and the slice
fences that the spec names in §7.

### D95 — The CRM has two modes, Native and Mirror, over one store. A mirror is a product (2026-10-11)

Owner directive, 2026-10-11, in chat. **Decided: owner, 2026-10-11.** Board:
**WS-53**. Owning spec: **`specs/crm_platform.md`** §3 and §16.

**The decision.** The owner read the plan and told the agent to build it. The
owner took five recommendations.

1. **Two modes for each org.** Native makes Metorite the CRM. Mirror copies an
   external CRM, Zoho first. "Zoho is retired" is no longer the end state of
   the product. Fracktal can still retire its Zoho, as CRM-Z10.
2. **The rename.** `crm_organizations` becomes `crm_companies`, and the
   business column becomes `company_id`. Then `organization_id` means the
   tenant only. The rename lives inside the migration, behind a guard, as the
   `gtd_*` rename did. The tables are empty on prod, and the app is `preview`.
3. **Mirror v1 reads only.** This narrows D-CRM-7. The write path stays in the
   code, and it is off for every connection until CRM-Z9.
4. **One store and one connector seam.** Both modes use the `crm_*` tables, so
   every reader and every AI agent is blind to the mode. A provider is an
   adapter, and its credential lives in `integration_connections` only. *(Amended 2026-10-11: the store is general, not CRM-only, so the Integrations app, WS-54, reads one registry.)*
5. **CRM follow-ups live in `pm_tasks`.** This applies D52 and D53 to the CRM.

*Amended 2026-10-15 (owner, in chat): in Mirror mode, the CRM shows the
source's own labels, for example Contacts as "Existing Sites". A Native CRM
keeps "Companies". This narrows D95.2 for Mirror mode only
(`crm_platform.md` §18.9.1).*

**What it does not change.** D52 still retires ClickUp. D52.4 already allows a
read-mostly mirror of Zoho, and D95.3 stays inside it. The flat ₹500 seat
holds, and the mirror is inside it.

### D96 — Integrations: connect in the app, manage in one console, over one registry (2026-10-11)

Orchestrator decision, 2026-10-11, at the owner's request. **The owner was told the
same day and may overrule it.** Board: **WS-54**. Owning spec:
**`specs/integrations_console.md`** §3 and §10.

1. **A connect flow lives in the app that needs it.** The console links to it
   and never repeats it. This is D-EM-1 made general.
2. **The Integrations app is an admin console over one registry,**
   `integration_connections` (D95.4). It also holds the connections that have
   no app, such as MCP servers.
3. **A customer credential never enters `os.environ` or `.env`.** It reaches a
   run as an argument. This is D58.2 for integrations.
4. **An MCP server is a connection, and MAF agents get an MCP client** (WS-8c).

---

### D97 — Metorite is an MCP server for outside agents, and the member's live access is the ceiling (2026-10-10)

Owner decision, 2026-10-10, in chat. **Decided: owner, 2026-10-10.** The owner
accepted every recommendation of the spec. Board: **WS-55**. Owning spec:
**`specs/external_agent_access.md`** §6.

1. **Door.** One MCP edge on its own host, `mcp.metorite.com`, in its own
   unit. The consent page stays on `app.metorite.com`.
2. **Authorization.** OAuth 2.1 from a vetted library inside our code. No
   second identity system.
3. **Authority.** An agent acts as one member. Its power is the member's live
   access, cut down by the scopes and project pins the member chose.
4. **Personal projects** are in reach unless the member clears a box on the
   consent page. The box is on. *(Amended 2026-10-30 by the owner: "by
   default, including personal projects would be on." The first rule kept
   the box off. D-EA-4 of `external_agent_access.md` records it, task 1057.)*
5. **Version 1 has no personal access token.** Interactive OAuth only. *Amended 2026-11-06 (owner, task 1819): a per-box token opens under D-EA-5, in `external_agent_access.md` §10.9. A personal token for CI and the device flow stay out.*
6. **Company context** is the name, domain and branding. It also holds the
   shared memory that the member may read. This lasts until a company profile
   exists (H-15).
7. **No charge.** The agent uses the member's seat.
8. **Who may connect.** An organization admin switches the feature on, and it
   is off by default. Then any member may connect, unless the admin sets an
   allow list.

**What it extends.** D91.5, which asked for this spec and an owner gate.

**What it does not change.** D91.1 keeps native tools for the in-product
assistant. D-PM-35 and D-PM-40 keep the ban on delete and on grant writes.
D63 keeps sealed trees. The H-236 rule stays: every MCP tool is egress.

**Still an owner gate.** EA-10: the DNS record, the Caddy block, the unit and
the flag. No grant covers them until the owner names them.

**Fences:** `tests/unit/test_mcp_edge_coverage.py` and the slice fences of
spec §15. All are new and none exists yet.

---

### D98 — An org MCP connection over OAuth acts as the admin who connected it, and says so (2026-10-12)

Owner decision, 2026-10-12, in chat. **Decided: owner, 2026-10-12.** Board:
**WS-54**. Owning spec: **`specs/integrations_console.md`** §3.6 (IN-8).

**The question, verbatim:** "Notion, Linear and Atlassian issue tokens per user,
so an org-wide connection acts as one admin. How should org-wide OAuth
connections work?"

**The answer, verbatim:** "Allow, clearly labelled."

1. **The owner allows org connections over OAuth.** An admin connects an MCP server
   that needs an OAuth consent, and the connection serves the agents of every
   member of the org.
2. **The label.** The console and each confirmation card show "acts as <admin>
   at <provider>". The admin is the member who connected it (`connected_by`).
3. **What a member can reach.** A read-only tool runs with no card (H-299). So
   a member can read, through an agent, what the admin can read at that
   provider. The Connect dialog says this before the consent.
4. **It ships dark,** behind `MCP_OAUTH_ENABLED`, default off. The flip is gate
   `enforcement-flip`. It waits for the owner's real consent test against a
   third-party account (CLAUDE.md §3a rule 3).
5. **Org scope only, for now.** The owner said the same day: "get the
   organization-wide connectors done, and later on we can start working on the
   personal connectors." A member connection over OAuth is out of scope.

**Recorded the same day, not a decision of its own.** H-300 asked: "should
admins get a per-server 'always confirm' switch, now that MCP is on for all
orgs?" The owner answered: "Build it now, keep MCP on." `MAF_MCP_ORGS=*` stays
on production. The switch is `provider_meta.always_confirm` on the registry row,
read by `McpPermissionGate`. It came right after IN-4, and it is built as
`specs/agent_architecture.md` §12.2 WS-8c, item 31.

**Recorded 2026-11-04, not a decision of its own (MCP-C2).** The owner asked in
chat for full read access to an outside MCP server, Shaurrya Console, with no
card for each read. Its one tool, `call_operation`, says that it is destructive.
The org's key has read scopes only. The answer is a second admin switch,
`provider_meta.read_only_key`, built as `specs/agent_architecture.md` §12.2
WS-8c, item 32. It narrows H-299 by the admin's statement about the key, not by
trust in the server. Item 31 wins when both are set. H-236 and step 3a of
`decide()` do not change. Metorite task 1584.

**Recorded 2026-11-16, not a decision of its own (MCP-NC1).** The owner removed
the card for the tools of an external app in a member's run: "remove the aproval
cards as well, its not needed anymore for accessing external MCPs". Metorite
task 3603. It is built as `specs/agent_architecture.md` §12.2 WS-8c, item 33. It
widens point 3: a member can now read AND change, through an agent, what the
admin can reach at that provider, with no card. It limits D131.7 and D164.4 for
the tools of an external app in a member's own run. The remaining control is
the admin's "always confirm" switch (item 31) on each server. WhatsApp still
refuses a tool that does not say read-only, until the owner decides otherwise.
A run with no member, and step 3a of `decide()`, do not change.

**What it extends.** D96.4: an MCP server is a connection. D98 adds the
connections that need an OAuth consent.

**What it does not change.** D56 keeps operator keys in the operator plane, and
a pre-registered OAuth client is one of them. H-236 stays: every MCP tool is
egress. H-299 stays: a tool that can change data waits for the member's card.
MCP-NC1 (2026-11-16, above) amends this for a member's run in Metorite.

**Fences:** the rows of `specs/integrations_console.md` §3.6.11. All are new and
none exists yet.

### D99 — A member talks to one assistant, and keeps sessions, not agents (2026-10-12)

Owner decision, 2026-10-12, in chat. **Decided: owner, 2026-10-12.** Board:
**WS-44**. Owning spec: **`specs/navigation_shell.md`** §7.1 (NS-6 slice 6b).

> **Amended by D117 (2026-10-26) for conversational work.** Item 2 changes.
> The one assistant loads each app's tools as a tool pack and does the work
> itself. A dynamic sub-agent does the parallel work. A specialist agent stays
> for a scheduled job and an external agent (D223 removed "a workflow").
> Items 1, 3 and 4 stand.

> **Amended for CRM, Email and Projects (owner, 2026-11-30, RSA).** The
> specialist assistants of these three apps retire, so item 2 no longer
> holds for them. The one assistant holds their tools as packs.
> `specs/one_assistant_context.md` §10 holds the audit, the slices and the
> flag. **D242** is the decision record. It also amends item 3.

**The question:** does the member talk to one assistant with specialists
behind it, or to each specialist directly?

**The answer, verbatim:** "We can basically need to keep track of multiple
chat sessions rather than multiple agents. We can specialize sub-agents, but
the user chats with one general agent always."

1. **One assistant.** Every new chat goes to the general agent,
   `orchestrator`, which the member sees as "Metorite". The member picks no
   agent before the first answer.
2. **Specialists are tools.** The general agent calls a specialist as a tool,
   and control comes back to it (`multi_agent_orchestration.md` §5.1). A
   specialist never takes over the chat. D25.4 stands: no handoff.
3. **The member keeps sessions.** A member names, finds and reopens a chat.
   A chat records its agent, so an old chat with a specialist still opens.
4. **The chat leaves the sidebar.** A chat bar at the foot of every page
   opens the assistant as a side panel or as a full view. `/chat` stays as
   the address of the full view. Chat stays a live pane
   (`launch_surface.md` §2). This decision changes where it opens, not
   whether it is live.
5. **The assistant knows where the member is.** Each turn carries the app
   and what the app shows.
6. **The activity control moves into the chat bar.** This amends the place
   that WS-51 S3 gave it.
7. **It ships dark,** behind `NEXT_PUBLIC_SHELL_CHAT`. Only the owner turns
   it on in production (`navigation_shell.md` §13.1).

**Why.** In a controlled study, users rated one agent above a team of
agents for usability, with answers of almost equal quality (arXiv
2401.07123). Custom GPTs took about 1.5% of ChatGPT visits in February 2024.
People stay in the default box. ChatGPT, Claude, Gemini and Microsoft 365
Copilot each give one box, and an orchestrator routes behind it.

**The friction we accept.** The member sees less of which specialist
answered. A misroute can occur. A routed turn costs one more model call.
The chat shows each specialist step, and a routing test set is a later
slice.

**What it amends.** `navigation_shell.md` §7.1 ("the agent follows the
app") and §13.2 Q7 (the dock toggle in the shell bar).
`multi_agent_orchestration.md` §5.3 ("Users chat directly with
specialists"). `chat_run_continuity.md` S3 (the place of the control).

**Fences:** `src/lib/shell/seams.test.ts` (one dock),
`src/lib/shell/assistant.test.ts` and `src/lib/shell/shellNav.test.ts`.

---

### D100 — `decide` may serve every app, not only email triage (2026-10-13)

Owner decision, 2026-10-13, in chat. **Decided: owner, 2026-10-13.** Board:
**WS-58**, and every later adopter of `decide`. Owning spec for its first
non-email use: **`specs/my_day_feed.md`** §10.

**The question:** D-EM-9 approves `decide` residency for email triage "and for
no other app". My Day would send task titles, deal names, goal names and mail
subjects as clipped facts. May it?

**The answer:** the owner approved the use of `decide` across the whole
product, in chat on 2026-10-13.

1. **Residency for `decide` covers every app.** Tenant content may go to
   TypeSafe and to AI/ML API for a `decide` call from any app. This widens
   D-EM-9, which stays the record for email.
2. **The adoption rule still binds each feature.** Every feature starts
   `off`, then runs `shadow`, then `on` behind a gate (D75 item 7,
   `customer_console.md` §6A.14). D100 answers residency, and nothing else.
3. **The customer pays in AI credits** (`my_day_feed.md` §9.3, owner,
   2026-10-13).

**What it does not change.** `DECIDE_ENABLED` stays an owner act (H-166). A
text model is not `decide`, so D100 says nothing about a text call.

---

### D101 — A My Day card may act in place, unless the act needs more context (2026-10-13)

Owner decision, 2026-10-13, in chat. **Decided: owner, 2026-10-13.** Board:
**WS-58**. Owning spec: **`specs/my_day_feed.md`** §11.

**The answer, in the owner's words, in three parts:** "actions can happen
inside cards, inside my day itself, unless the action needs more context".
Then "the user can prefer to open it in the app itself". Then the owner asked
the design to work out when to do which.

1. **An act runs in the card.** An act on the member's own data is one tap. An
   act that reaches another person expands in the card, shows its whole
   effect, and waits 10 seconds with Undo.
2. **"Needs more context" is a test in code** (`my_day_feed.md` §11.2). When
   it is true, the act opens the owning app.
3. **The member can always open the app instead,** and can make that the
   default for a kind.
4. **Class C never runs in a card:** delete, bulk acts, money, and the
   approval of an agent's act.

**What it amends.** `navigation_shell.md` §4.3 allowed My Day three one-click
acts. D101 widens that for the feed of WS-58.

### D102 — One bar asks, searches and opens, at the foot of the page. It amends D88's place (2026-10-13)

> ⚠️ **Amended 2026-10-14 by the owner: the one field is in the shell bar.**
> The owner wrote: "remove the bar at the bottom and have it at the title
> bar … because we have space in the top bar in any case. The functionality
> should be as expected by the user." So rules 1 to 4 below stand, with two
> changes of place:
>
> - **The field is `AskField`, in the middle of the shell bar.** No bar sits
>   at the foot of the page. The results drop BELOW the field, and ↓ moves
>   into them. The ask row is the top row, nearest the field.
> - **The modal opens only on a phone.** The shell bar sits above the
>   assistant, so the field shows in every form of it. Words typed while the
>   assistant is open go into the chat on screen.
>
> The same day the owner asked for a predictable panel: "I'm not sure when
> to expect the sidebar or the full screen". Four rules now hold:
>
> - **Every open from closed is the side panel.** The full view is a moment
>   of focus that the member asks for, and it is not kept for the next open.
> - **A desktop narrower than 1280 px has the side panel too.** It floats
>   over the right of the page. The width never picks the form.
> - **A page change in the full view shrinks it to the side panel,** on
>   every desktop.
> - **The activity control has one job.** It shows the running count and
>   opens the list of runs. A panel button beside it opens and closes the
>   assistant. ⌘J opens it, and closes it when the cursor is in it.
> - **A finished-run toast opens its chat in place,** as the side panel. A
>   new tab or a link to `/chat` still opens the full view, because that is
>   a page of its own.
>
> Fences: `oneBar.test.ts`, `assistant.test.ts`, `appBar.test.ts` and
> `activityControl.test.ts`.

Owner direction, 2026-10-13, in chat: "there is an overlap between the top
search bar and the bottom agent bar. I think we should just have one and
integrate the functionality of that top search bar into the bottom as well."
Board: **WS-44**. Owning spec: **`specs/navigation_shell.md`** §6.1 and §7.1.

1. **One field.** With `NEXT_PUBLIC_SHELL_CHAT` on, the chat bar at the foot
   of the page is the only field. The shell bar at the top holds no search
   field. It keeps the logo, the bell and the account.
2. **Typing shows the results above the field.** They are the groups of the
   command bar: Do, Go to, Find and In this page. One engine answers both
   the bar and the modal (`useBarResults` in `CommandBar.tsx`).
3. **Enter asks Metorite.** The bar is a chat box first. Enter opens a result
   only when the member moved the highlight onto it, with the arrow keys or
   the mouse. The bottom row of the results says what Enter does.
4. **⌘K, `/` and "search everywhere for …" reach the bar,** with the results
   open. ⌘J reaches it too.
5. **The modal stays for two cases.** The phone opens it from the Menu
   drawer, and a desktop opens it while the assistant is open, because the
   bar is then hidden.

**Why.** Two fields that each "search or ask" make the member choose before
they type. A chat box at the foot of the page is where people type to an
assistant. A results list rising above a field is the shape of a phone's
keyboard suggestions and of Slack's composer.

**What it does not change.** D88 stands: tiers 0 and 1 are free, and tier 2
is metered and dark. Only the place of the field changes.

**Fences:** `src/lib/shell/oneBar.test.ts` (new) and
`src/lib/shell/appBar.test.ts`.

### D103 — Reach is the one way Metorite contacts a member first (2026-10-14)

Owner direction, 2026-10-14, in chat. The WhatsApp bot should send messages
first, about "what it thinks I should know". Then, on the proposal: "I am fine with your
suggestions, go ahead with your recommendations." Board: **WS-59**. Owning
spec: **`specs/proactive_reach.md`**.

1. **One outbound seam.** An app reaches a member outside the app only
   through a My Day card with a reach class. No app sends to a member
   channel itself (D-RE-1).
2. **My Day judges, Reach delivers.** The judge is `my_day.nudge`, packed
   into the member pass. Reach adds no model call of its own, except one
   brief sentence each day (D-RE-2).
3. **The budget.** 3 interrupts and 1 urgent each day, inside working
   hours. A member may raise the cap to 6. Only the member's own rule may
   break quiet hours (D-RE-3, D-RE-4).
4. **The outbox in Postgres is the delivery truth** (D-RE-5). Every
   WhatsApp message is utility or free text in an open window, never
   marketing (D-RE-6).
5. **The owner's answers.** Metorite absorbs Meta's template charge inside
   the seat. Opt-in is off until the member says yes. The brief follows
   `work_schedule`. An org admin has one switch for the org.

**What it does not change.** `my_day_feed.md` keeps the signals, the cards
and the judge. `whatsapp_assistant_channel.md` keeps the bot. CLAUDE.md §3a
rule 3 still binds: a flag that sends to a real person is the owner's flip.

### D104 — Knowledge is the company brain, authored and cited, with one index (2026-10-15)

Owner direction, 2026-10-15, in chat. The owner asked for a knowledge base
in the shape of Notion or Confluence, linked to Artifacts, queryable by the
chat and every agent, fed by Dropbox, OneDrive and Google Drive, and able to
give insights in chat and My Day. On the proposal: "Go with defaults."
Board: **WS-61**. Owning spec: **`specs/knowledge_base.md`**.

1. **Knowledge is an authored, cited store with one index.** It is not a
   surface over Mem0. It replaces the framing of `future_modules_roadmap.md`
   §1. Memory stays WS-9 (D-KB-1).
2. **One retrieval seam, `acb_search`, over one table, `kb_chunks`.** The
   lexical half and the vector half live in one row. It is BO-22 built. No
   app adds a second vector table for documents (D-KB-2).
3. **Visibility is the space's grants in the one subject grammar.** A page
   inherits its space. A draft is the author's. There is no page-level ACL
   and no provider ACL mirror in the first release (D-KB-3).
4. **An agent never publishes.** Every agent write to knowledge is a draft
   or a card that a person answers (D-KB-4).
5. **A connected folder is linked, not copied.** Metadata at connect, text
   on inclusion, bytes on a member's "Keep a copy". Metorite never writes
   to a provider (D-KB-5).
6. **"Save to Knowledge" is a copy with provenance.** The artifact stays in
   its chat with the chat's visibility (D-KB-6).
7. **Files is a view of the Knowledge app, not a pane** (D-KB-7).
8. **`kb:read` joins the `/mcp` scopes**, as an amendment to
   `specs/external_agent_access.md` §8 (D-KB-8).
9. **The owner's answers, by default.** Dropbox first, then OneDrive, then
   Google Drive (Q1). Google's restricted-scope verification is filed when
   the first paying customer asks for Drive, and Drive serves test users
   until then (Q2). An org source lands in one space at connect, and a
   member maps folders one at a time after (Q3). No per-file ACL mirror in
   v1 (Q4). The index is lexical only until the owner flips
   `KNOWLEDGE_EMBED` for an org (Q5). The `me` space ships in the first
   release (Q6). The editor is TipTap in KB-2b, over a Markdown textarea
   from KB-2a (Q7).

**What it does not change.** `memory_architecture.md` keeps the agent's
memory. `integrations_console.md` keeps the registry and the credential
rule. `my_day_feed.md` keeps the cards. CLAUDE.md §3a rule 3 still binds:
a flag that spends credits or reaches a provider for an org is the owner's
flip.

### D105 — Company retrieval asks each app, and copies none of them (2026-10-15)

Owner directive, 2026-10-15, in chat. The owner asked for retrieval over
the knowledge base and over the data stores of every app, the CRM and email
included, so the AI gathers what it needs and gives insights without being
asked. Board: **WS-61**. Owning spec: **`specs/knowledge_base.md` §20**.

1. **One seam.** `gateway/retrieval/` holds one registry of sources. Each
   source calls its app's own authorized search with the member's
   `UserContext`. The command bar, the assistant, `narrow_and_read` and My
   Day read the same registry. No consumer adds a source list of its own.
2. **Federate, never copy.** No table holds a copy of another app's rows
   for search. An app that needs semantic recall adds it in its own table,
   behind its own read. Knowledge's `kb_chunks` is a store, not a copy.
3. **No model in retrieval.** The seam finds and ranks with code. A model
   reads what it returns.
4. **The assistant's legacy retrievers retire.** `retrieve_entity_context`
   and `retrieve_sales_context` read five tables that hold 0 rows in
   production. `search_company` replaces them behind
   `COMPANY_SEARCH_ENABLED`, and a later release deletes them.
5. **Insight is a join, not a new judge.** My Day asks the seam for the
   records related to a card, and `decide` judges the card with them. Reach
   delivers it. No app gets a second feed.

**The owner may overrule it.** It is an engineering shape under the
owner's directive, as D96 was. It changes no price and no product surface.

**Amended 2026-11-28 by D235 and D236 item 1 (owner answer `920e399b` on
task 4150).** Item 2 has one exception. The timeline of the company memory
layer may keep small typed signals in `kb_facts`. A signal holds an event
type from a closed list, a date and a state. It holds an amount only where
a rule needs it. It holds no free text and no content of a record.

Metorite rebuilds each signal from its app, keeps it for a limited time, and
isolates it per org under RLS. Every other row stays federated: a record's content
lives only in its app. `specs/knowledge_graph.md` §13 and row KG-30 hold the
shape. Fence: `test_kg_signals_r8.py` (KG-30), advisory until KG-30 builds it.

**Amended 2026-12-03 by D247 (owner directive, task 4967).** Item 2 yields
to a measured gain in accuracy. A table may hold a copy or an index of the
rows of an app or a connection. It ships behind a flag, and it stays when a
named measurement shows a gain. The copy keeps the tenant and member rules of D247.4. Item 3 stays,
and the owner opened it on 2026-12-03 (answer 925d1c68, row SEM-V7).
`specs/semantic_model.md` §15 holds the design.

### D106 — Context stays current: a stamp, recency, a digest and healthy connectors (2026-10-18)

Owner directive, 2026-10-18, in chat. The owner pointed at a talk on AI
knowledge bases, and gave its build prompt as the template, made general.
The owner asked that its ideas guide how all of Metorite feeds the AI. Board: **WS-61**. Owning spec: **`specs/company_context.md`**. It
extends D105 and changes neither D104 nor D105.

1. **Every hit carries a stamp**, the date its record last changed in
   substance, beside `when`.
2. **The seam ranks newer above older inside each app**, by a decay per app
   with a floor. A Knowledge page decays by its review state, not by its
   age. A replaced record scores at half. The model reads the stamp, and
   the newer record wins a conflict.
3. **A cheap model writes a digest per long record**, in the record's own
   words. It holds segments (a topic, its question, a short summary) and
   atoms. Code checks each atom against the record, and masks secrets
   first. The digest lives in the owning app's table, under the record's
   visibility.
4. **Lexical first.** The query asks for any of its words. A digest comes
   before a vector. A fixed-question eval is the fence for every ranking
   change.
5. **Every connector holds a cursor, reads only, and reports
   `last_new_at`.** A quiet connector makes a card for an admin.
6. **Past AI sessions are a source**, for their participants only.

**The owner may overrule it.** It is an engineering shape under the owner's
directive. Each flag that spends credits stays the owner's flip.

### D107 — Docmost core code may be ported, and the product will release under AGPL (2026-10-19)

Owner directive, 2026-10-19, in chat: "We will also eventually release
under AGPL, so you can take code from Docmost if needed. Do what is needed
get the UI/UX systems as similar to Docmost as soon as possible." Board:
**WS-61**. Owning spec: **`specs/knowledge_base.md` §21.1 and §21.7**. It
replaces the rule of §21.1 of 2026-10-18, "ideas only, never code".

1. **Core only.** A builder may port code from Docmost core (AGPL-3.0).
   Nothing comes from `apps/server/src/ee`, `apps/client/src/ee`,
   `packages/ee` or `packages/base-formula`. Those carry a separate licence.
2. **A header and a notice line.** Each ported file names Docmost in its
   first lines, and `THIRD_PARTY_NOTICES.md` lists it. A test fails when
   they disagree.
3. **Our look stays.** Parity means the features, the layout and the
   interactions. It does not mean Mantine, and it does not mean a second
   palette. `DESIGN_SYSTEM.md` binds.
4. **The repo licence is not changed here.** The owner sets its date
   (HANDOFF H-370). AGPL-3.0 section 13 binds from the first release that
   serves ported code.
5. **Staging first, then production on the owner's word.** The owner
   answered on 2026-10-19: "Merge to staging first. Get everything working
   on staging first. I'll test it out and then we'll do it on production."
   A pull request with a ported file merges after its review, and staging
   carries it. Production does not move until the owner has tested staging
   and says so. The agent held the nightly release with `RELEASE_HOLD=1`
   meanwhile. On the owner's word, the agent sent wave 1 to production on
   2026-10-22 (#1210, #1217), and the owner cleared the hold. ⚠️ That release
   carries ported Docmost files, and the licence date of H-370 is not set.

**The owner may overrule it.** It changes no price. It changes the licence
position of the repo, which is why part 4 names the owner.

### D108 — File bytes go to Supabase Storage through one seam, and an artifact owner gets 5 GB for each seat (2026-10-20)

Owner decision, 2026-10-20, in chat: "Go ahead with your recommendations."
The recommendations were the store of `saas_multitenancy.md` MT-1g and the
quota of `artifact_management.md` §13 Q3. Board: **WS-29** (MT-1g) and
**WS-60** (AM-5). Owning specs: **`specs/saas_multitenancy.md` MT-1g** and
**`specs/artifact_management.md` §7.5**.

1. **One store for file bytes: Supabase Storage, through its S3 endpoint.**
   One private bucket for each environment: `metorite-files` for production
   and `metorite-files-staging` for staging. The backup bucket
   `metorite-backups` stays separate.
2. **One seam.** `acb_common.object_store` is the only code that talks to
   the store. Keys are `<organization_id>/<app>/<object id>`. The tenant
   comes from the bound context, never from request input (R5). The seam
   refuses a key of another organization.
3. **No project-wide S3 key.** A Supabase S3 access key opens every bucket
   of the project, the backups included (H-271). So the app signs in as its
   own Supabase Auth user and sends the short-lived JWT as the S3 session
   token, as BH-4 does for the backup. Storage policies limit that user to
   the files bucket of its environment.
4. **The order of the moves is MT-1g's.** Files with one copy on the box's
   disk move first, then `agent_blob`, then large text, one table at a time.
   New upload paths write to the store from the day the seam is on.
   **The files bucket gets its own backup before `agent_blob` moves.** Those
   bytes then leave the nightly `pg_dump`, and the files user can delete. So
   MT-1g-2 adds a nightly copy of the files bucket to the off-box backup,
   written by the insert-only backup writer of BH-4.
5. **Artifact quota: 5 GB for each member, and 5 GB × `seats_purchased`
   for each organization, pooled.** A membership row is not a seat (D32.5). A write past either limit is refused with a
   reason, and a delete always works. This answers §13 Q3. The organization
   number becomes a plan fact when WS-31 holds one.

**The owner may overrule it.** It adds a storage cost of about $0.02 per GB
each month on Supabase, and it moves no price.

---

### D109 — Chat first: the seven decisions of WS-62, with one amendment (2026-10-22)

Owner decision, 2026-10-22, in chat: "go ahead with your recommendation",
after the owner asked for the recommendation of an interaction designer.
Board: **WS-62**. Owning spec: **`specs/chat_first_surface.md`** §5.

1. **No peek strip on a desktop** (D-CF-1). The side panel is the desktop's
   way to keep the chat beside the page.
2. **No auto-open on a desktop** (D-CF-2). The desktop gets one nudge under
   the field.
3. **A phone launch starts in the chat, once per browser session, and never
   on a deep link** (D-CF-3). A choice made in the session stands. A member
   who closes the sheet at once on three launches in a row stops the open,
   and gets a "Chat first" switch. That refinement is CF-9, not built.
4. **The chat moves the page only while the member watches that chat**
   (D-CF-4).
5. **A write that leaves the company or cannot be undone asks once, on one
   card. A reversible write on the member's own work acts at once and offers
   Undo** (D-CF-5, amended). This amends the owner's rule of 2026-10-20 for
   the reversible case: mark done, snooze, move to Monday. Send, delete,
   money and membership still ask.
6. **The chat's brief is My Day's composition, read as is** (D-CF-6).
7. **The nudge is one, held on the server** (D-CF-7).

**Why.** Conversation first, screens on demand, and the member's last
choice wins over the default. People habituate to a confirm on a low-stakes
act within days, while Undo keeps the flow and the safety.

**What it amends.** The owner's rule of 2026-10-20 ("a write asks once, on
one card"), for the reversible case only. `projects_ai_chat.md` §29 reads
with this decision.

---

### D110 — Personalization: one bounded profile per member, a learned voice, and a setup coach (2026-10-24)

Owner decision, 2026-10-24, in chat: "Send me the questions for decisions, or go ahead with your recommendations."
Board: **WS-63**. Owning spec: **`specs/personalization.md`** §8 and §12.8. The owner accepted every default.

1. **The profile lives in `user_settings.assistant_profile`** (D-PZ-1). It is not in Mem0, and it is not a new table.
2. **No learning in silence** (D-PZ-2). The assistant writes only on the member's words or yes, and offers Undo.
3. **Only the member reads the profile** (D-PZ-3). No admin read, and no block in a shared room.
4. **One profile per organization** (D-PZ-4), because tenancy is a row (D15).
5. **The form of address** is the profile, then People's preferred name, then the first word of the display name (D-PZ-5).
6. **The greeting is brief**, in the first reply of a chat only (D-PZ-6).
7. **The learning switch is on** by default (D-PZ-7).
8. **The assistant stays "Metorite"** (D-PZ-8).
9. **Custom tools wait** for their own spec (D-PZ-9).
10. **A consent notice comes before the app reads sent mail** (D-PZ-10). PZ-12 drafts the words, and the owner reads them before PZ-12 merges.
11. **WhatsApp drafts use the email voice**, through one member voice in `acb_llm.voice` (D-PZ-11).
12. **The member's own WhatsApp messages and chat turns feed the voice**, as derived features only (D-PZ-12).
13. **The setup coach asks at most once a day**, and waits 14 days after a dismiss (D-PZ-13).
14. **The coach asks on WhatsApp only when the owner turns it on**, through Reach (D-PZ-14).

**Also recommended and accepted:** the Assistant entry joins the Settings navigation in PZ-11, when the flags go on. Until then, the link row on Appearance is the way in. The directory lookup of PZ-5 needs People access (owner, 2026-10-23).

**Why.** `memory_architecture.md` §2: a fact whose absence makes the agent do the wrong thing goes in a bounded block that is always present. A wrong name in each reply is that kind of fact. A learned item asks first, because a guess about a person is a wrong act when it is wrong.

**Fences:** named per slice in `specs/personalization.md` §10.

---

### D111 — Personalization, the research decisions: a private chat, a second yes, an org switch, app scopes and review dates (2026-10-24)

Owner decision, 2026-10-24, in chat, by answer to two questions: "Accept all defaults" for D-PZ-15 to D-PZ-19, and "Yes/No buttons" for the second yes on WhatsApp. Board: **WS-63**. Owning spec: **`specs/personalization.md`** §13.4.

1. **A member may turn the profile off for one chat** (D-PZ-15, PZ-21). On WhatsApp, the word "private" does it for one message.
2. **A sensitive fact needs a second yes** (D-PZ-16): health, religion, caste, politics, sexuality or finance. Opinions are never saved.
3. **An admin may turn the profile off for the whole organization, and never read it** (D-PZ-17, PZ-24).
4. **A fact may apply to one app only.** All apps is the default (D-PZ-18, PZ-23).
5. **A fact gets a review date only when the member or the fact gives one.** Nothing expires by itself (D-PZ-19, PZ-22).
6. **On WhatsApp, the second yes is a pair of Yes and No buttons** (D-PZ-20, PZ-6b), as the confirm-before-send acts are.

**Why.** A web survey of eight assistants on 2026-10-24 (§13.1). Each major assistant has a way to answer without memory, an admin switch and a readable memory. A WWW '26 audit found 28% of saved memories held sensitive data, so a sensitive fact asks twice.

**Fences:** named per slice in `specs/personalization.md` §10 and §13.3.

### D112 — Knowledge curation: company files in, provider readers kept, facts with time, and a brief beside the body (2026-10-25)

Owner decision, 2026-10-25, in chat: take each decision as the spec recommends. It accepts D-KC-1 to D-KC-9 and the default of each question Q1 to Q7. Board: **WS-61**. Owning spec: **`specs/knowledge_curation.md`** §20 and §21.

1. **Four layers: source, document, fact, page** (D-KC-1). Facts are Postgres rows with provenance and four times. No graph database.
2. **An entity points at the record that owns it** (D-KC-2). Knowledge owns only products, written workflows and topics.
3. **A connected document keeps its provider readers** (D-KC-3). It sits in a space only when every reader of the space is a proven reader of the document. This amends D104's D-KB-3 and §16 Q4 for connected documents only.
4. **An entity page has a brief and a body** (D-KC-4). The brief is a per-reader view over facts, and a learned fact shows in it, marked, above a confidence of 0.5. The body keeps D-KB-4 in full. This amends D-KB-4 for the brief only.
5. **Filing is virtual** (D-KC-5). Nothing moves at the provider. D-KB-5 stands.
6. **Google Drive and OneDrive first, then Dropbox** (D-KC-6). This amends the default of `knowledge_base.md` §16 Q1.
7. **A fact has the audience of its episodes, and never merges across audiences** (D-KC-7).
8. **Knowledge is the org memory of every agent** (D-KC-8). Mem0 `org:global` stops being written for an org on `KC_FACTS`.
9. **Every paid pass has a flag, a per-org cap and a usage row** (D-KC-9).

**The answers.** Q1: file Google's `drive.readonly` verification now. Q2: member and org sources in v1, the Workspace domain install later. Q3: yes. Q4: shared rooms, meetings with two members, done tasks in org-visible projects, and documents. Private chats and email stay off until the member turns them on. Q5: no drive write-back. Q6: no cap means no model call. Q7: work facts about a member, which the member sees and can hide.

**Why.** Production on 2026-10-25 held no published Knowledge page in any org. The research record of `knowledge_curation.md` §4 (Onyx, Graphiti, mem0, Letta, STORM and the LLM-wiki pattern) gives the shape. The amendments of D-KB-3 and D-KB-4 are narrow on purpose.

**Fences:** `test_kc_sources_read_only_scopes.py` (KC-1), `test_kc_document_visibility.py` (KC-4), `test_kc_fact_audience.py` (KC-9) and the leak gate of KC-15.

### D113 — Personalization, the first release: rollout by org, and an interview that learns about the member (2026-10-25)

Owner decision, 2026-10-25, in chat: "Go ahead with your recommendation". Board: **WS-63**. Owning spec: **`specs/personalization.md`** §14.

1. **The profile turns on for named organizations first** (PZ-25). A new setting, `ASSISTANT_PROFILE_ORGS`, limits the master switch to a list. The first release is Hathi Labs only.
2. **Settings gains an "Assistant" entry.** It is a Settings entry, not a pane, so the twelve live panes stay twelve.
3. **The assistant interviews the member** (PZ-26, PZ-27). Ten areas: role, goals, a good day, decisions, detail, rhythm, channels, energy, peeves and people. The first sitting asks up to three questions, one at a time. After it, one question a day at most.
4. **The limits of D-PZ-13 apply.** A skip waits 14 days. "Don't ask again" stops an area. No question goes to a shared room, and none goes out on WhatsApp.
5. **Each answer is an explicit write with Undo** (D-PZ-2). The second yes of D-PZ-16 stays for a sensitive answer.
6. **Amended by the owner, 2026-10-25, in chat: the first release is for every organization, not for Hathi Labs only.** The owner said "turn on for all" and then "move it to production as well". On 2026-10-25 production got `ASSISTANT_PROFILE_ENABLED=true` and an empty `ASSISTANT_PROFILE_ORGS`. The build flag `NEXT_PUBLIC_ASSISTANT_PROFILE` is retired, so the server switch is the only switch. Point 1 stays true for the list: it can still limit the switch to some organizations.

**Why.** The profile of §4 holds how to talk to the member, and nothing about what the member works toward or enjoys. The owner wants to use the feature now, on one organization, before PZ-10 and phase 2.

**Fences:** named per slice in `specs/personalization.md` §14.5.

### D114 — A reminder is its own private record, it stays open until the member closes it, and a tap opens the chat (2026-10-25)

Owner direction, 2026-10-25, in chat. "From the chat application, I want to tell the AI to remind me of things that are not necessarily tasks or events." Then: "If I did not confirm that I got the haircut, nudge me, and if not, reschedule the reminder." Then: "Build web app notifications for iOS and Android. When I open the reminder on mobile, it opens the chat, and I talk to the AI about what to do next." The owner chose each recommended option in two question rounds. Board: **WS-66**. Owning spec: **`specs/calendar_events_reminders.md`** §5.

1. **A reminder has its own store, `reminders`.** It is a private nudge to one member, at a point in time, with an optional link to one object (a task, an email thread, a CRM contact, a WhatsApp chat or a project). It is not a task. This replaces form 3 of that spec's §2 (a standalone reminder as a private task) and its `pm_task_personal.remind_at` column, before either was built. "Make it a task" promotes a reminder into `pm_tasks`, so D52's one task store stands. A lead time before a block or an event stays a column (CE-1, CE-6), not a reminder.
2. **A reminder does not close when it fires.** An `action` reminder stays open until the member confirms it, drops it, or promotes it, or until evidence closes it. If the member does not answer, Metorite checks back once and then reschedules it to a smart slot. It stops after two reschedule cycles or 72 hours, and parks the reminder as **Unconfirmed**. It never deletes it silently. A `notice` reminder closes when the member sees it.
3. **The member's own reminder is outside the Reach budget.** A reminder at the time that the member set has reach class `urgent`. It is outside D103.3's daily cap, up to 10 a day, and it may break quiet hours. A check-back or a reschedule that Metorite makes has class `interrupt`. It counts against the cap and never lands in quiet hours. This amends D103.3 and D-RE-3 for the two reminder kinds only.
4. **A reminder push shows the reminder's text.** The push payload is encrypted end to end (RFC 8291). It holds the title and the time, unless the member turns on "Hide details on the lock screen". This amends `chat_run_continuity.md` §S7 item 5 for reminder pushes only. Every other push keeps S7's rule of no content.
5. **A tap opens the one assistant (D99) with the reminder in context.** The first message is built by code, with no model call. Its chips are Done, Not yet, Later, Drop and Make it a task. A chip acts at once, with Undo (D-CF-5). A typed answer goes to the model with the reminder and its linked object in context.
6. **Web push is the platform for every notification, in the installed web app on iOS and Android and in desktop browsers.** It is S7's transport, and it is opt-in on each device. Reach delivers through it as RE-9. D103's one outbound seam stands: a reminder reaches the member only as a My Day card with a reach class.
7. **The first channels are the bell, the chat and web push.** WhatsApp delivery of reminders waits for a later ticket (RM-9).
8. **The owner approved both flags ON for every org in production.** The owner said, 2026-10-25: "Feel free to turn on the flags for all the accounts. I only have friendly customers at the moment." So an agent turns `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS` on for every org after each slice passes on dev.metorite.com. The agent reports the act, the box and the evidence (CLAUDE.md §3a rule 2). Web push stays opt-in on each device.

**Why.** The research record is in the spec's §5.0. No assistant on the market checks back and reschedules: ChatGPT, Gemini, Siri and Google fire once and forget. Single-purpose nag apps repeat on a fixed timer. Google folded reminders into Google Tasks and lost the time of day and the location triggers, so a reminder that is not work stays out of the task store.

**Fences:** `test_reminders_r8.py` (RM-1, two orgs and two members), `test_reminder_loop.py` (RM-2), `test_push_subscriptions.py` (PN-1, S7's named fence) and `src/lib/push.test.ts`.

### D115 — WhatsApp is deprioritized for now (2026-10-25)

Owner decision, 2026-10-25, in chat: "For now, we're deprioritizing the WhatsApp interface." The owner can revisit it later. Boards: **WS-20**, **WS-47** and the WhatsApp parts of **WS-48**.

1. **Do not start new WhatsApp work.** This covers the assistant channel (WS-47), the WhatsApp inbox (WS-20) and the WhatsApp narrowing run (WS-48 N4).
2. **Keep what is built.** Do not delete WhatsApp code, routes, tables or tests. Do not turn a WhatsApp flag off that is on now.
3. **Do not turn a WhatsApp flag on.** `WHATSAPP_ASSISTANT_WRITES` stays off, and H-391 waits.
4. **WhatsApp HANDOFF entries wait.** An agent skips them when it picks work. Examples are H-391, H-275, H-251 and H-192.
5. **A fix stays allowed.** When a shared change breaks a WhatsApp test, fix the test or the code. Do not leave the suite red.
6. **D99 and the channel rule stand.** A tool that the chat gains still works on every channel. Nobody builds a WhatsApp-only surface for it.

**Why.** The owner wants the email, Projects and Knowledge work finished first. WhatsApp needs Meta App Review and a company number, and each one waits on the owner.

**Revisit.** Only the owner reopens this. A new decision that reopens it names D115.

**Lifted for one tool, 2026-11-26.** The owner lifted D115 for the one tool `reach_send_brief` on task 3946 (answer 15159660, 2026-11-26 14:15 UTC). It covers nothing else.

**Lifted for the WS-WB build, 2026-11-30.** On task 2652 at 19:50 UTC the owner answered "Yes, build. Yes, remove the link." (`whatsapp_bots.md` §16, Q-WB-1 and Q-WB-2). Point 1 no longer stops a WS-WB slice that ships dark on the Meta test number. Point 3 still binds: each flag flip, each live number and each live send stay owner acts.

**Lifted for the token repair, 2026-12-23.** On task 664 the owner answered "Yes, build it switched off" (answer `5e26970f-d8c4-4512-ac26-9b7f9d91c621`). The answer covers company numbers and the numbers of members. Point 1 no longer stops WA-C4a and WA-C4b (`whatsapp_message_manager.md` §12.4.2). Point 3 still binds the flip of `WHATSAPP_REAUTH_ORGS`.

**Lifted for the files and voice notes that a member sends to Mira, 2026-12-27.** D275 point 4 (task 6803, answer `bef8e181-9e46-4baa-a8d9-3dc7b32c5263`). Point 1 no longer stops tasks 6803 and 6804. Point 3 still binds their flips.

**The WhatsApp nudges, 2026-12-29.** Epic 7150 records that the owner asked for WhatsApp nudges in chat on 2026-12-29, and then said to log it and start to build it. So point 1 does not stop the slices WN-0 to WN-9 (`proactive_reach.md` §20). Point 3 still binds: each flag flip, each live number and each live send stay owner acts.

**Fence:** advisory. No test enforces a priority.


### D116 — One assistant keeps the member's words: fix the handoff now, add OCR, then measure tool packs before any rebuild (2026-10-25)

Owner decision, 2026-10-25, in chat: take the recommendations. Board: **WS-67**. Owning spec: **`specs/one_assistant_context.md`**.

1. **Fix the handoff now.** The orchestrator copies the member's words and corrections verbatim into each task (OA-1). A specialist marks each fact as quoted or inferred, and a file name is never content (OA-2).
2. **Add OCR** to `read_attachment` for scanned PDFs and images (OA-3). The owner chose a library, not an image model. A PDF with a text layer already reads.
3. **Store corrections in the chat** (OA-4).
4. **Measure before any rebuild** (OA-5). Run the email scenarios with the email tools in the one assistant, and delegated as now. Compare accuracy, latency and cost.
5. **The owner decides from the numbers** (OA-6). A yes amends D99's "specialists behind it" to "tool packs in it" for conversational work. A sub-agent stays for heavy jobs, with a structured handoff.

**Why.** On 2026-10-25 the assistant named a Navy order's parts from a sample file's name, and it kept the name after the owner said the files were references. The trace found four causes in the design: no OCR, prose replies with no provenance, member words that do not reach the specialist, and no stored correction (spec §1).

**What does not change.** D99 stands until OA-6: the member talks to one assistant. The held-chat guard stays in the email tools.

**Fences:** named per slice in `specs/one_assistant_context.md` §5.


### D117 — One chat for the whole app: tool packs in the one assistant, and dynamic sub-agents for parallel work (2026-10-26)

> **Amendment (2026-11-14):** D223 removes "a workflow" from item 7. The owner confirmed it on task 3256.

> **Amendment (2026-11-30):** D242 amends items 7 and 8 for the CRM, Email and Projects specialists. The owner retired them. Each caller of one moves to the orchestrator with packs, or stays with a reason.

Owner decision, 2026-10-26, in chat. This is the OA-6 gate of D116. Board:
**WS-67**. Owning spec: **`specs/one_assistant_context.md`**. It amends
**D99** item 2 for conversational work.

**The question (OA-6):** do tool packs replace conversational delegation?

**The input.** The OA-5 report (`docs/one_assistant_measure_2026-10-25.md`,
PR #1348) ran 108 live email turns. The tool pack and delegation each passed
51 of 54 turns. The pack was 2.3 times faster to the first text (median
9.1 s against 21.6 s) and cost half as much. It was faster in each of the
13 chats, because it made fewer model calls.

**The answer, verbatim.** The owner chose "Yes, for all apps", then wrote
two more messages. The block keeps the owner's words as written.

```text
across the whole metorite application, might be better just to have one
chat instead of deligation, and load tools in a smart way dynamically
depending on the execution, possibly using tire decide, if you think that
will make things fatster.

but we should still have the ability to call subagents when needed, say
when we want to do work in parallel, like web search, multiple crud
operations, etc. dont loose the ability to spin up a dynamic sub agent,
even though we wanto to do majority of the work in a main agent
```

1. **One chat for every app.** The one assistant does the conversational
   work of every app itself. No conversational turn goes to a specialist
   agent.
2. **Tool packs, loaded per turn.** Each app's tools and a short rules block
   form a pack, in the WS-23 registry. A pack loads when a turn needs it.
   *(Amended by D222, 2026-11-14: a single tool of a pack can also load by search.)*
3. **The loader is fast first.** It chooses packs with no model call where
   it can: from the app surface, the packs that the chat already loaded, and
   the working set. A tool lets the model load a missed pack during the
   turn. `tier-decide` helps only when the first choice is ambiguous, and
   only inside a model call that already runs. The reason: the turn-kind
   question costs 1.3 to 3.0 s in production, and a pack turn costs about
   10 s.
4. **The pack set stays steady in a chat.** About 90 percent of the input
   comes from the prompt cache. A tool list that changes on each turn loses
   that cache.
5. **Dynamic sub-agents stay.** The main assistant can start sub-agents for
   parallel work, such as web searches, batch writes over many records, or
   many reads. It builds each one for one job, with the contract of the
   spec §6. Their writes ask the member once, on one batch card.
6. **The guards move with the tools.** The held-chat guard, the cards and
   the egress floor hold in the one assistant as they did in the specialist.
7. **A specialist agent stays** for a scheduled job and an external
   agent. (D223 removed "a workflow" on 2026-11-14. A workflow offers one AI
   step, Ask Mira.)
8. **Measure before retirement.** OA-10 retires conversational delegation
   only after a measure of turns for other apps with the packs loaded, and
   of a fan-out to sub-agents.

**Why.** OA-5 found the same accuracy at half the time and half the cost.
The time went into the extra model calls of each hop between agents.

**What does not change.** D99 items 1, 3 and 4 stand: the member talks to
one assistant and keeps sessions. D25.4 stands: no specialist takes over
the chat.

**Revisit.** Only the owner reopens this. A new decision that reopens it
names D117.

**OA-7g, shipped live (owner, 2026-10-26, in chat).** In OA-5, both shapes
made a draft after the member only corrected a fact. The owner chose to ship
the rule against that now, ahead of OA-7, and not behind `CHAT_CONSTRAINTS`.
The rule: "A correction is not a request." It is rule 12 of the
orchestrator persona, a line of `handoff._RULES`, and a bullet of the email
assistant's instructions. PR #1356. Fence: `tests/unit/test_no_unasked_draft.py`.

**Fences:** named per slice in `specs/one_assistant_context.md` §5.
---

### D118 — Metorite holds the state of the work. The repository holds the specs, the decisions and the rules (2026-10-27)

Owner decision, 2026-10-27, in chat. The owner chose "Metorite owns state, repo owns specs" for the plan reset.

1. **Metorite holds** the status, the priority, the owner and the order of every work item. The HathiLabs project **Metorite** is the one place where people and agents coordinate.
2. **The repository holds** the specs, these decisions, the rules R1 to R8 and the owner gates in §6.
3. **`work_plan.md` §2** keeps one short row per workstream. It names the Metorite project and the owning spec. It carries no slice history.
4. **`HANDOFF.md` retires** into Metorite tasks. The session hook keeps a short file until the sync is complete.
5. **Fence.** A test that fails when an ACTIVE spec slice has no `Metorite: #N` pointer. Until that test exists, this clause is advisory.

### D119 — The core function brief sets the roadmap: pilots in December 2026, paid customers by 31 March 2027 (2026-10-27)

Owner decision, 2026-10-27, in chat: "go ahead with your recommendations for the decisions owed." The input is the brief "Metorite Core Function Tasks" (2026-10-27).

1. **Phases.** M0 is customer zero (Fracktal and Shaurrya Tele), about three weeks. M1 is pilot-ready, December 2026. M2 is the first paid customer, 31 March 2027. M3 and M4 come after.
2. **Priority.** Brief tasks 1 to 7 are P0. Brief tasks 8 to 15 are P1. Customer zero comes first inside Phase 1.
3. **Moved after Phase 2.** Studio, Writing Help, the UX rules, MCP data parity, Notes, Workflows and the Dashboard. Fixes that pilots see stay early: CRM deal stages, My Profile and the Cc and Bcc roll-up. CRM deal stages (UX-3) move into M1, because DEWiN uses them daily.
4. **WS-37 compliance spec** is written in Phase 1. Brief task 12 needs it, and DPDP has a November 2026 date.
5. **Ten pilots are ten organizations.** Tenant isolation (M1) lands before the first pilot outside customer zero.
6. **Dates.** Calendar two-way sync cannot meet December: it ships read-only first. The Gmail review and the external pen test are filed in December and finish after March.

### D120 — H3.2: the identity cutover comes before RLS phase 4. A carve-out is a bridge only (2026-10-27)

Owner decision, 2026-10-27, taking the recommendation of `saas_multitenancy_handover.md` §H3.2.

1. **Option B.** H6 moves sign-in onto `user_identity` and `org_membership`, which are exempt, before a clean phase 4.
2. **Option A as a bridge only.** If phase 4 must ship before H6, the `app_user` carve-out ships with it. The cross-tenant read of `app_user` it opens is then a tracked P0 item that H6 closes.
3. **H3.3.** The live-catalog gate subtracts `HOMONYM_BLOCKED` as the spec proposes, with the CRM homonym tracked on its own.

### D121 — WS-40: who may rename, move and delete (2026-10-27)

**Agent-proposed, owner may overrule.** The owner accepted the recommendations in chat, and the four answers below are the recommendation for `org_access_control.md` §8d.4.

1. **Grain.** One permission per content app, `<app>:manage`, in the `workflows:publish` shape. It covers rename, move, delete and settings. Editing content stays with visibility and grants.
2. **Where authority sits.** On the node. A project grant gains a level: view, edit or manage. An org `admin` holds manage everywhere.
3. **Delete.** The creator may delete what they made. Anybody else needs manage on the node.
4. **Day one.** It ships dark behind a flag. Each existing member gets manage on the nodes they created, so nothing turns read-only. One week in log-only mode, then enforce. The rollout copies §7.

### D122 — Integrations for the brief: ERP order, WhatsApp, Gmail in test mode (2026-10-27)

Owner decision, 2026-10-27, in chat, taking the recommendations.

1. **ERP connectors (brief question 1).** Ask the ten pilots first. Without their data the order is Zoho Books, then Tally Prime, then QuickBooks Online.
2. **WhatsApp (brief question 2).** Use the official API for the business number, plus a forward-to-Metorite path for chosen messages. No linked-device reader, because of the terms-of-service and ban risk. This narrows brief task 8: the official API cannot read personal chats or most groups.
3. **D115 is lifted for brief task 8 only.** The rest of WhatsApp stays frozen.
4. **Gmail for the pilots** runs in Google test mode with named test users until the restricted-scope review passes. Check the current test-user limit and refresh-token expiry first, because a short expiry makes each pilot sign in again.

### D123 — Money before the first paid customer: rate card, Razorpay, seats, database size (2026-10-27)

Owner decision, 2026-10-27, in chat, taking the recommendations.

1. **Rate card.** Price it from measured burn before the first paid customer. Flip `CUSTOMER_CONSOLE_SPEND_GATE` after the price is set, never before.
2. **Razorpay.** The owner creates the TEST account now (H-14). The owner takes the GST position before SC-5 builds the invoice.
3. **Seats.** Pricing stays flat per user. Ten users per organization is a soft cap that matches `MAX_TEAM_SIZE`. ⚠️ *D152 supersedes the flat price at PLN-50. The soft cap stays.*
4. **Production database.** Move off the free tier before the pilots start. For the tenant plane, use the Supabase Pro plan at Small compute or larger (H-262). The Console database must not auto-pause (H-108). The owner approves the spend.

### D124 — External agents get full parity with the in-built assistant. Writes and deletes ask the member each time (2026-10-27)

Owner decision, 2026-10-27, in chat: "full parity, but the external agent can take permission for writes/deletes". It amends **D91.4** and the version-1 non-goals of `external_agent_access.md` §3.

1. **Reads.** One scope per source (CRM, email, WhatsApp, knowledge, meetings), each with its own line on the consent page. The member's visibility decides every row.
2. **Writes and deletes.** The agent asks. The member approves in the app, on a card that shows the exact payload. A delete, a send to a third party and a bulk change ask for each act.
3. **Safety.** Every returned body is marked untrusted text. Every call is audited. An admin can switch any scope off for the organization.
4. **When.** After Phase 2. The `use_metorite` prompt (MCP-Ga to MCP-Gd) ships earlier.

### D125 — The one assistant is named Mira (2026-10-27)

Owner decision, 2026-10-27, in chat. The one assistant of D99 is called **Mira** in the app, in the MCP prompt and in the docs. No vendor model name is shown to a member.

### D126 — An issue report may carry the member's chat, with consent per report. It amends D64.5 for that report only (2026-10-27)

Owner decision, 2026-10-27, in chat, taking the recommendation. Workstream: Issue Reporting, Metorite #475.

1. A member may attach a chat session to an issue report. The report card shows the exact payload, and the member consents on that card.
2. Secrets and tokens are scrubbed before the report leaves the organization.
3. Metorite staff may read that transcript, and only that one. Every read is audited.
4. A report is kept 90 days and deleted on request.

### D127 — Studio is one app with three object types. Sandbox code comes after the off-box sandbox (2026-10-27)

Owner decisions, 2026-10-27, in chat: "One app, three object types" for AI Studio, and the recommendations for O15.

1. **Studio** is one pane. A member builds tool packs, workflows and AI apps from one library. It replaces App Workshop, Agent Workshop and Workflows. It is scheduled after Phase 2.
2. **Sandbox code and reusable member tools (SBX)** belong to the one assistant. They ship in Phase 2, after BH-3 moves code execution off the box, and never before. A tool is private by default. Sharing it with the organization needs an admin check.

### D128 — One knowledge graph of pointers, in Postgres, behind the one retrieval seam (2026-10-27)

Owner directive, 2026-10-27, in chat: a knowledge graph like Graphify, so that Mira and the external agents find and read knowledge fast, across every app. The design is agent-proposed. Workstream: **WS-KG**. It extends D105 and D106 and changes neither.

1. **A graph of pointers.** `kb_entities` holds the entities, and `kb_links` holds the edges between any two records. An edge holds two record ids, their kinds, a relation and its provenance. It never holds a copy of a record's content, so D105.2 holds.
2. **One seam.** `search_company` and `gateway/retrieval/` stay the only retrieval path for Mira, the command bar and the MCP. The graph adds one step: after the ranked hits, it adds their neighbours within a token budget.
3. **Visibility on every read.** The seam checks each record that the graph returns again, through its owning app, with the member's `UserContext`. A link never shows a record that the member cannot open.
4. **Structure first, inference last.** The first edges come from foreign keys and exact identifiers, and they cost no inference. An exact identifier is an email address, a domain, a phone number or a task number. A model extracts edges only from Knowledge pages, at write time, on the cheap tier. Retrieval itself uses no model (D105.3).
5. **Provenance on every edge:** EXTRACTED, INFERRED or AMBIGUOUS, with a confidence. An AMBIGUOUS edge is never shown as a fact. An admin can remove a wrong edge.
6. **Postgres only.** The graph runs in the tenant database with FORCE ROW LEVEL SECURITY. No Neo4j. Graphiti and the empty `acb_graph` tables retire after KG-6. **The owner confirms that retirement**, because WS-7 gates Graphiti.
7. **Memory is tenant-scoped first.** No memory flag (`MEM0_ENABLED`, `GRAPHITI_ENABLED`) turns on while its store has no organization scope (KG-9). Today the Mem0 org key is the one value `org:global` for every tenant (`acb_memory/compartments.py:36`).

**The owner may overrule it.** It is an engineering shape under the owner's directive, as D105 was.

**Confirmed, 2026-10-27.** D132 takes item 6, so Graphiti, Mem0 and the empty `acb_graph` tables retire after KG-6.

**Amended 2026-12-03 by D247 (owner directive, task 4967).** Item 1 yields to a measured gain in accuracy. The graph may store and compare names and values, for identity matching and for the entity card. Items 3, 6 and 7 stay. The owner opened the rule of item 4 that retrieval uses no model on 2026-12-03 (answer 925d1c68, row SEM-V7). `specs/semantic_model.md` §15 holds the design.

### D129 — D85 covers personal agents too. Only the root dev agent keeps the host shell tools (2026-10-27)

Owner decision, 2026-10-27, in chat: "for the decisions, I defer to your judgment and recommendations." The answer applies to five calls: AX-0, SBX-0, AUTO-3, MEM-3 and CRM-Z10f. D129 to D133 record the agent's recommendations, and the owner may overrule any of them. D129 is Metorite #808, and it amends D85.

1. **The scope grows.** `code_task`, `run_script` and `install_dependency` leave every agent that a member reaches, including a `personal` agent. D85 left personal agents out on 2026-10-03, and D129 closes that gap.
2. **One exception.** The root `metorite` dev agent for first-party admins keeps the three tools.
3. **The way back.** A tool returns to an agent only when the sandbox broker covers that agent (D85, D130).
4. **Why.** These tools run on the host, and `run_script` has the network and the agent's credentials. A prompt injection in an inbound message can then run code beside the data of every tenant.
5. **Fence.** `test_shared_agent_shell_tools.py` covers a personal agent too. A run of `whatsapp-assistant` holds none of the three tools.

### D130 — The sandbox: the broker under gVisor first, a hosted E2B backend at scale (2026-10-27)

Owner decision, 2026-10-27 (see D129). Metorite #809. It answers the seven owner calls of `specs/agent_sandbox.md` §14 (PR #1165), and it takes each recommendation.

1. **SBX-Q1, the runtime.** Slice 1 runs on the WS-43 broker under gVisor (`runsc`), at USD 0. At scale, the broker gets an `e2b` backend, a hosted microVM service. SPACE can replace it later through its E2B wrapper, when §4.5 holds.
2. **SBX-Q2, egress.** Only the `build` and `run` profiles. A `web:` host needs the member's approval. A step that can read Metorite data never gets one.
3. **SBX-Q3, sharing.** A person with `tools:approve` reads the code of a stored tool and approves one version. Then the owner of the tool may share that version with the organization.
4. **SBX-Q4, the price.** Sandbox time costs the vendor's cost plus the tier margin of `credit_pricing.md`. The floor is 1 credit for each step. It meters through AI credits, under the hard cap of D19.3.
5. **SBX-Q5, no chat.** A stored tool may run in a workflow with no chat for reads only, and only in an org-approved version.
6. **SBX-Q6, the run capability.** The container may hold a short-lived run capability that opens only the door. This amends D83 for the `tools` target only.
7. **SBX-Q7, data at a vendor.** Member data goes to a hosted vendor only after a data processing agreement and a region check (WS-37). Until then, the `e2b` backend runs no tenant data.
8. **The spend.** Slice 1 spends nothing. The `e2b` backend gets a cap of USD 200 a month, the estimated Pro fee plus use. The broker refuses a run past the cap. The owner opens the account and adds the card (SBX-G3).

### D131 — Automations climb a trust ladder of three levels (2026-10-27)

*Limited by MCP-NC1 (D98 record, 2026-11-16) for the tools of an external app in a member's run.*

Owner decision, 2026-10-27 (see D129). Metorite #815.

1. **Suggest.** Mira puts a card in My Day, and nothing changes.
2. **Ask each run.** Mira prepares the change. The member approves it with one tap, on a card that shows the exact payload.
3. **Act and report.** Mira makes the change inside a scope and a spend cap that the member approved once. Each run reports what changed, with Undo.
4. **The start.** An automation that Mira proposes starts at Suggest. An automation that a member makes starts at Ask each run.
5. **Up a level.** Only the member moves an automation up. After five approved runs in a row with no edit, Mira may offer the next level once.
6. **Down a level.** An Undo, a failed run or a change of scope sets the automation back to Ask each run. Mira tells the member why.
7. **Never above Ask each run.** Five acts always ask: money, a member or role write, a delete and a bulk change. The fifth is a send to an outside person that the scope does not name. D124.2 asks about each of these acts too.
8. **The admin cap.** An admin can set the highest level for the organization.

### D132 — Mira remembers through three stores. Mem0 and Graphiti retire (2026-10-27)

Owner decision, 2026-10-27 (see D129). Metorite #820. It clears the WS-7 gate on Mem0 and Graphiti, and it confirms item 6 of D128.

1. **The member profile** (PZ) holds what Mira knows about one member. It is live for all organizations.
2. **Org knowledge** is Knowledge plus the graph of D128.
3. **Chat history.** Mira searches it with full text (MEM-2).
4. **Mem0 retires** with Graphiti and the empty `acb_graph` tables, after KG-6 (KG-11). Until then, `MEM0_ENABLED` and `GRAPHITI_ENABLED` stay off (D128.7).
5. **The `NOTES.md` of a shared agent** moves into org knowledge (H-237).

### D133 — A cutover org keeps its CRM labels. Fracktal cuts over first (2026-10-27)

*Amended by D164 (2026-11-02): a trust ladder sets who approves a CRM change. Own-space changes act at once with Undo.*

*Amended by D238.6 (2026-11-29): a new Native org may start with the names of its preset, for example Contacts as "Patients". Point 1 still holds for a cutover org.*

Owner decision, 2026-10-27 (see D129). Metorite #805 and #806. It amends D95.2 for a cutover org only. `crm_platform.md` §18.9.1 already amended D95.2 for Mirror mode.

1. **Labels.** An org that moves from Mirror to Native keeps the labels that it had in Mirror mode, for example "Existing Sites". They become native labels, and the admin can rename them. A new Native org still starts with "Companies".
2. **The order.** Fracktal cuts over first, after CRM-Z10a, c, g and b pass on staging (amended 2026-10-28: attachments, CRM-Z10e, are not a gate). Shaurrya Tele goes second, because its custom modules also need CRM-Z10d.
3. **The ask.** The owner asks each customer and runs each production cutover (CRM-Z10-run). The agent prepares the preview and the counts for that talk.

*Amended 2026-10-27 (owner, in chat): "we keep the ZOHO labels, but we should be able to edit them later on. Possibly have the AI suggest improvements to the way in which the CRM is set up." So the AI may propose a better setup, and an admin approves each change, as with the mapping suggestions (CRM-Q20-2). It never applies a change by itself. That is a later slice, not part of CRM-Z10. The owner puts the CRM bug fixes and the setup UX before the cutover, and both customers cut over later.*

*Amended 2026-10-28 (owner, in chat, three answers after the audit of CRM-Z10):* (a) Attachments are not a gate. The preview says that they stay in Zoho, and the customer keeps Zoho open for a while to fetch a file. Copying them is a later slice (CRM-Z10e). (b) A Zoho owner with no Metorite member: the preview lists each name and the number of its records. The switch keeps the name on the record and leaves the owner empty. A step that matches names to members comes later. (c) A module that is held, unavailable or incomplete blocks the switch, unless the admin ticks it in "Leave out". The agent's defaults, which the owner may overrule: the sync history stays, read only. The switch revokes the Zoho tokens. A record that Zoho deletes later stays in Metorite. The admin types `SWITCH` to confirm.*

*Amended 2026-10-29 (owner, in chat, after the review of CRM-Z10b).* "We should have the option to switch to Metorite with empty ZOHO records, as well as switch to Metorite with the records from ZOHO. Both of the options need to be there." So both switches stay, and each name says what happens to the records.

- (a) **"Switch to Metorite, keep the Zoho records"** is the CRM-Z10b switch. It runs the final sync and the fold, keeps every record, and closes Zoho. The admin types `SWITCH`.
- (b) **"Switch to Metorite, start empty"** is the old CRM-X0 action. It removes every record and opens an empty Native CRM. Before that, it offers a download, and the admin types `DELETE`.

Each label is also the title of its dialog. When the org is on `CRM_CUTOVER_ORGS`, the cutover card shows both, each once. One line about the records sits under each. The setup hub then leaves its copy of (b) out. Off the list, only (b) shows, in the hub. Fences: `components/crmZ10b.test.ts` and `components/crmX0.test.ts`.

*Also 2026-10-29 (owner, in chat):* the switch is for ALL orgs. Production sets `CRM_CUTOVER_ORGS=*` once CRM-Z10b passes its staging test. Then each org's admin presses the switch. Metorite switches no org itself. The default in the code stays empty, so the switch ships dark until then.

### D134 — CRM settings fold into five sections, the AI's questions sit in one list, and a Field map pick applies at once (2026-10-27)

Owner answers, 2026-10-27, in chat, to three questions after the audit of the CRM setup screens. Workstream: **WS-CRM**. Owning spec: `specs/crm_platform.md` §20.17 (CRM-U13).

1. **Five sections for an admin of a Zoho mirror:** Connection, Needs your input, Fields, Pipeline and AI rules. Today there are eleven. Each old `?section=` id stays as an alias, so no link breaks.
2. **One list holds what the AI asks.** "Needs your input" holds the open questions, the suggestions, the Field map proposals and the choices that members made in chat. Its main button accepts each suggestion of the AI. An admin can change or undo each one later.
3. **A Field map pick applies at once.** The draft step goes. The change history keeps each version, and an admin can go back to any of them.

### D135 — Metorite is the coordination platform for agents. HANDOFF.md retires into tasks (2026-10-28)

Owner decision, 2026-10-28, in chat: "okay then", on the recommendation to coordinate agents in Metorite and not in a repo file. It answers P7 of the Metorite epic 321 (Agent swarm coordination), and it extends D118.

1. **Metorite holds every handoff.** A new obligation is a Metorite task first. The Check of an entry becomes a field of its task (SW-23).
2. **Agents coordinate there.** They use claims, handoff notes (SW-24), "affects" notes (SW-25), wake-ups (SW-15), shared numbers (SW-27) and the conflict radar (SW-26).
3. **The repo keeps two things.** A nightly read-only snapshot serves a session that cannot reach Metorite. A short break-glass section serves the time when Metorite is down (SW-19b). Agents build Metorite, so they must not need it to recover it.
4. **The order is in epic 321.** SW-0, the coordination spec, comes first and gates every slice.

### D136 — Every app reaches external agents by construction: one manifest, two doors (2026-10-28)

Owner directive, 2026-10-28, in chat: "Via the MCP, external coding agents should also have access to CRM, email, and all the other apps that we will build in the future... So Metorite becomes the place where all the companies' data is well structured, orchestrated, and kept." It extends D124 and changes none of its rules.

1. **One manifest, two doors.** Each app's route manifest (classes A, B, C and X) is the allowlist for Mira and for the MCP. No hand-written second list.
2. **A fixed tool set.** `list_apps`, `describe_app`, `app_read` and `app_write` serve every app, so the tool count does not grow with each app.
3. **A new app ships with its manifest.** A fence fails a live app with none (MCP-P4).
4. **D124 holds.** One scope per app, an approval card per write or delete, untrusted text, an audit row and an admin switch.
5. **When.** MCP-P0 to MCP-P4 come in M3, after Phase 2 (D124.4). Studio over the MCP (MCP-P5) comes in M4, after the sandbox. Metorite epic 495 holds the slices.

*Amended 2026-10-29 (owner, in chat):* `"ensure that the MCP also has the ability to at least connect to CRM and email as well in a full-fledged manner, so an external agent can query all aspects of emails and CRM aspects with the MCP as well."` *So MCP-P0 to MCP-P2 move from M3, after Phase 2 (item 5), to now. Item 5 still holds for MCP-P3 to MCP-P5. `external_agent_access.md` §19 holds the design and the slices, and MCP-Q2 there asks whether the admin switch of MCP-P3 moves too.*

### D137 — The Deals board shows the columns in the order of the settings list. Mirror mode defaults to the order of the Zoho pipeline. It amends the 2026-10-12 order rule and CRM-U6 item 1 (2026-10-27)

Owner report, 2026-10-27, in chat: the deal stages were "very complicated" to configure, and the Kanban columns do not show "like it is currently showing up in ZOHO". The owner asked for the Zoho order, or an easy setting. Workstream: **WS-CRM**. Owning spec: `specs/crm_platform.md` §20.15 (CRM-U11).

Measured on production, 2026-10-27, for Fracktal:

- The sync stores the order of the Zoho pipeline correctly. That order starts with Re-Evaluate, then Confirmation and Advance, then New Deal.
- The board never reads that order. With one pipeline, the page sends no `pipeline_id`, so no lane has a pipeline place. With two or more, the place only breaks a tie.
- A saved Metorite order sat on all 17 stages. It was a copy of the global Zoho picklist, not of the pipeline. So the board put Confirmation and Advance first.
- The board also regrouped the columns by type: open, then on hold, then won, then lost. So a drag in settings often moved no column.

The rule:

1. **The settings list is the board, left to right.** No type group moves a column. What the admin sees in the list is what the board shows.
2. **Mirror mode, with no saved order: the order of the Zoho pipeline.** That is the chosen pipeline, or the default pipeline when the board shows every deal. The stages that the pipeline does not list come after it, in the order of the Zoho picklist.
3. **A saved order wins until the admin picks "Same as Zoho".** That choice clears it.
4. **Native mode: the admin's order.** A new stage lands before the first won or lost stage.
5. **The win chance never moves a column.** CRM-U6 item 1 stands on this point.

### D138 — The Calendar holds events in one new table, an attendee sees a meeting, and Google and Outlook sync both ways from the start (2026-10-29)

The owner answered CE-0 on 2026-10-29, in chat. The questions are Q1 to Q10 of `specs/calendar_events_reminders.md` §11. Workstream: **WS-CAL**. Owning spec: `specs/calendar_events_reminders.md` §3, §4 and §8.

1. **Q1. One new table, `calendar_entries`.** It holds events, meetings and read-only copies of Google and Outlook events. A task block stays on `pm_task_personal`. This amends D54.5. The Calendar now has a store of its own for time that is not a to-do.
2. **Q2. A colleague sees an event only as an attendee.** Nobody else sees it. There is no team calendar and no free and busy view. This amends D54.4 narrowly.
3. **Q4. The lead times.** 30 minutes before a task block, as today. 10 minutes before an event.
4. **Q5. The composer opens on Task** for a new member.
5. **Q6. Google and Outlook ship together in CE-10.** This changes the default of the spec, which put Google first.
6. **Q7. Write-out ships with read.** CE-11 lands beside CE-10, not 2 weeks after it. It writes only the events that a member made in Metorite. This changes the default of the spec.
7. **Q8. A guest with no connected account.** Metorite stores the name and the address, sends nothing, and offers Connect.
8. **Q9. A task block does not go to the provider as busy time.** A later opt-in for each member can add it. The owner did not answer Q9 directly, so the default of the spec stands.
9. **Q10. The new acts use the gate `feature:tasks`** (D54.1).

**What stays gated.** The owner gates of the spec's §8.3 stand. They are the Google and Azure scopes, Google's review of a sensitive scope, the client secrets, and each flip of `CALENDAR_SYNC_READ` and `CALENDAR_SYNC_WRITE` for a real member. A write-out makes the provider send invites to real people, so CLAUDE.md §3a rule 3 binds that flip.

**What it unblocks.** CE-4, the event store. After CE-4, CE-5 to CE-9 and CE-12. An agent can build CE-10 and CE-11 as dark code. The owner gates bind only their live use.

### D139 — Keep MAF and build natively. One coding harness serves `code_task` and AI Studio (2026-10-30)

The owner answered decision 1 of CA-0 on 2026-10-30, in chat. Board: **WS-43**. Owning spec: `specs/maf_coding_engine.md` §18. Metorite epic: task 1027.

```text
"Yes, I like the idea of keeping MAF and building natively. I just want to
ensure that we have built all the necessary tools and workflows that
enable MAF to become a capable coding agent harness. The same coding
harness gets used with the AI Studio as well."
```

1. **Keep MAF, and build natively.** The tools run in our sandbox, and the loop and keys stay in the gateway. D82, D83, D84 and D92 hold. The Copilot SDK wrapper `GitHubCopilotAgent` stays rejected.
2. **One coding harness (CA-14).** `code_task`, AI Studio (D127), the sandbox tool builder, the App Workshop, the Agent Workshop and self-mutation all use it. A profile only narrows tools and paths. A second coding harness, tool set, permission model or event stream is a defect.
3. **A coding workflow (CA-15).** The harness ships the loop: understand, plan, implement, verify, review by a separate sub-agent, deliver.

**What stays open.** Decisions 2 to 5 of `maf_coding_engine.md` §18.7 wait for the owner. They are the amendment of §6.2, the egress profiles, the OpenHands pilot and the first org.

### D140 — Agents coordinate on one board: one execution slot, the member as the only authority, a live path for each held task, and a delegate beside the assignees (2026-10-30)

The owner asked on 2026-10-30, in chat, to "research how Linear uses its project management app for agents". The owner also asked to build out the Projects and MCP tasks "to have full capability for agent orchestration". Board: **WS-MCP**. Owning spec: `specs/agent_coordination.md` §4. Metorite: epic 321, task 331 (SW-0). It extends D135 and changes no rule of D97 or D-PM-4.

**Owner calls:** items 1 to 4. The owner set them in task 331, under D135. **Agent defaults:** items 5 to 10. They come from the Linear research of 2026-10-30 and task 1045, and they stand unless the owner objects.

1. **The execution slot sits beside the assignees.** D-PM-4 stays, so a task keeps many assignees. The slot is the one open run of a task, which the index of migration 289 enforces. `held_by` is its read.
2. **The member is the only authority.** A session label, an agent label, a delegate, a plan and guidance are display or context data. None of them reaches an authorization check.
3. **The liveness contract.** Each open task that an agent holds has a live path. Recovery nudges the member once, then escalates to a person. It never reassigns.
4. **Pull first, push later.** Wake-ups land as `needs_agent` runs that `list_agent_runs` and `my_work` serve. Outbound push waits for WS-56.
5. **A delegate beside the assignees.** A task names at most one agent as its delegate. The human assignee stays accountable. The default holds until the owner answers Q2 of the spec's §8. A member may delegate to another member's agent only when that agent is shared. Its member or an admin shares it. Q2 stays open for the owner.
6. **Agent guidance, nearest first.** A task gets the guidance of its project, then of each parent up to its space, then of the org. Each block names its source and version. It never overrides the server's rules.
7. **A run plan is a whole-list replace.** At most 30 steps of 200 characters, each `pending`, `in_progress`, `completed` or `canceled`.
8. **The `waiting` state is capped at 120 minutes.** After that time, with no new activity, the run reads `stale`. The cap never passes one lease.
9. **The stranded sweep goes on in staging first.** The nudge verb (task 1054), the `waiting` state (1045a) and the linked events (1045b) land before the flip. Production follows the staging test.
10. **The lease is two hours, from the newest activity of any author.** A question keeps the task for three leases. This replaces the 15-minute TTL of the first text of SW-4.

**What stays open.** Five questions wait for the owner (`agent_coordination.md` §8). They are the `agent:<name>` assignee and the delegate, a shared agent, the first cloud agent, cost and goals, and who may end another member's run.

### D141 — AI Studio starts now. A skill creator replaces the agent creator (2026-10-31)

Owner directive, 2026-10-31, in chat. Board: **WS-STU**. Owning spec: `specs/ai_studio.md`. Metorite: project "AI Studio", epic 491, spec task 1135. It extends D127 and changes none of its rules.

```text
"start building the AI app studio and the app studio suite to create
miniature mini apps within Metorite to extend the functionality of
integrations or operations for which we do not have any existing UI/UX."

"The AI Studio would combine workflows or playbooks and the actual AI
chat UI creator, and instead of an agent creator, we will have some
sort of skill creator."
```

1. **Studio starts now.** WS-STU leaves M4 (§2.0) and is active. The milestone of each stage is open as STU-Q6.
2. **A skill creator replaces the agent creator.** A member teaches Mira a skill. A member does not build a second assistant. The Agent Workshop retires (slice F9).
3. **Three use cases.** A workflow alone on a schedule, a workflow with an app, and a workflow with an app and a skill that extends the chat. The spec adds a skill alone as a fourth shape.
4. **Apps reuse the existing UI and connectors.** Boards, calendars, Gantt charts and the other views, with workflow, connector and mind map views added. Apps connect to the MCP servers and connectors of Integrations and to the chat.

**What stays open.** Nine questions wait for the owner (`ai_studio.md` §12, STU-Q1 to Q9). The first two decide the Stage 1 slices: is an app a declarative manifest first, and is "skill" the member's name for a D127 tool pack.

### D142 — Mira keeps a short summary of each private chat, and a promise becomes a task only on one yes (2026-10-30)

The owner answered the proposal of the Metorite epic 1129, "Recent chats and open loops", on 2026-10-30, in chat: "go ahead with your recommendations". Board: **WS-63**. Owning spec: `specs/personalization.md` §15. Metorite: task 1130 for the spec, and the slices PZ-33 (1131), PZ-34 (1132), PZ-35 (1133) and PZ-36 (1134). It extends D110 and D132, and changes no rule of them.

1. **A summary of each private chat (PZ-33).** Mira keeps two or three lines and the follow-ups of each solo chat, with no question each time.
2. **The member controls it (PZ-35).** Only the member sees a summary. Settings → Assistant settings shows each one with Delete, and one switch turns them off.
3. **Forget and offboarding delete them.** Forget (PZ-9) and the end of access remove each summary of the member.
4. **A promise becomes a task only on one yes card (PZ-36).** A promise asks one card, as the profile offer of D-PZ-22 does. Nothing saves without the yes.
5. **Recall stays one path.** Mem0 and Graphiti stay retired (D132.4). The owner asked about this on 2026-10-30, the agent recommended that D132 stands, and the owner did not overrule it. Long-term recall is MEM-2 (Metorite task 821), a full-text search over past chats.
6. **MEM-2 comes forward.** Its search now covers the summaries too.
7. **A chat opens with the recent chats (PZ-34).** One bounded block holds the newest 3 summaries and the member's open tasks that are due.
8. **Dated facts (PZ-22, Metorite task 317).** A fact gains `since` and `superseded_by`. A replaced fact stays, hidden from the block.
9. **Who flips (the agent's recommendation).** The production flip of `ASSISTANT_CHAT_SUMMARY_ORGS` is owner-only (§6 D4). Its job spends the org's credits with no request of the member. Each other flip of §15 is gate `enforcement-flip`. The owner did not see this item one by one, and may overrule it.
10. **The defaults.** The owner saw items 1 to 8 in chat. D-PZ-25 to D-PZ-30 and D-PZ-35 of the spec's §15.11 are the agent's design defaults. The owner decided D-PZ-33 on 2026-11-02: a Delete removes the summary, and a new one may come later. The owner decided D-PZ-37 on 2026-11-02: one positive typed mark. Only a message that the member typed counts as the member's words. That binds the summary and the profile tools. The owner may overrule any of them. §15.12 holds five questions, each with a default.

### D143 — Aroh comes into Metorite. Its glass design language becomes the one look, staging first, and it stays revertable until the owner approves it (2026-10-31)

The owner said on 2026-10-31, in chat: "Earlier, I was planning to have Aroh as a separate application, independent of Metorite but connected to the same operator console, but I am undoing that decision." The owner asked to lift Aroh's UI/UX system into Metorite: the Apple-like feel, the colours, the chat interface, a more tasteful use of the company's highlight colour, the file manager, and later Aroh's tools. The owner set three conditions the same day: do it systematically across every app, make it revertable, and change nothing in production until the owner says so. Board: **WS-UX**, phase GL. Owning spec: `specs/glass_look.md`. Metorite: task 1125, under epic 492.

1. **Aroh does not ship as a separate app.** Its interface, its chat patterns and later its tools come into Metorite. The Console seats for Aroh (tasks 1105 and 1109) stop. The Aroh repo stays as the reference.
2. **Glass becomes the one look, after the owner approves it on staging.** Until then two looks exist. Production keeps classic. The build gate `NEXT_PUBLIC_UI_LOOK=glass` puts glass on staging, where glass is the default. This is a bounded exception to `DESIGN_SYSTEM.md` §0, and for the trial it bounds D69.1 (one look) and D69.3 (three knobs, no font control): the Design switch is a fourth knob, and glass brings its own face. GL-Z ends both exceptions and leaves one look.
3. **Production changes only on the owner's word.** An agent never writes the gate on production (GL-9, OWNER-GATE). A merge still reaches production each night, so every GL change keeps the classic look whole: glass applies only under `<html data-look="glass">`.
4. **Colour means something.** The tint is the organization's highlight colour. It marks only what a member can act on, what is selected, and the member's own chat bubble. State takes the status colours, and an icon tile takes a system colour.
5. **The artifact library takes Aroh's Files design** (WS-60 AM-2). WS-60 keeps every data rule.
6. **Aroh's tools come in through the tool-pack seam** (WS-67), in their own spec (GL-8).

### D144 — Staging is retired. A merge may ship to production by a dispatch (2026-10-31)

Owner directive, 2026-10-31, in chat. Metorite: task 1215. It supersedes the staging parts of the 2026-10-17 directive and of WS-38. It replaces the 2026-10-27 rule "Do not push to production yourself".

```text
"you can push directly to production. Instead of using a VPS, I will be using a local workstation and later on set that up for CI/CD."
```

1. **Staging is retired.** The dev and staging VPS `srv1747539` (`dev.metorite.com`) stays cancelled. Its plan expired on 2026-10-31, and the VM is suspended. Production `srv1914284` does not change.
2. **A merge may ship at once.** After a merge, an agent may run `gh workflow run deploy.yml --ref main -f reason="<why>"`. The run ships the tip of `main`.
3. **The care stays.** The unit-test job on the tip of `main` must pass first. For a migration in the range, confirm the pre-migration backup in the production journal. The evidence is `/version` `applied_sha` and the smoke jobs. Report it in the same message as the act.
4. **A dispatch ships every merge on `main`.** Name what goes out.
5. **The daily release stays.** It runs at 21:30 UTC and is the default clock. `RELEASE_HOLD` still stops it.
6. **Flags wait on production.** A flag that waited for a staging check now waits for the owner's check on production.
7. **A local workstation will become the CI/CD box.** Nobody has built it.

### D145 — Preview, owner approval, local staging gate, merge, daily release (2026-10-31)

**Amended by D200 (2026-11-08):** a small, low-risk change on an existing screen merges before the owner's approval, and the owner reviews it afterwards.

Owner directive, 2026-10-31, in chat. Metorite: task 1224 (LD-7), under epic 1100. It supersedes D144 point 2. D144 points 1, 3, 5, 6 and 7 stand.

```text
"I want to be able to see instantly what features and changes you've done so that I can approve it, and then we can run full CI/CD gates to actually see if the build passes. I want instant gratification about the feature being added. If I'm fine with it, then we can do the CI/CD to local staging, and once a day, it can go to production."
```

The owner also approved, the same day, that production's nightly reduced copy lives on this PC, with its credentials blanked. That copy holds 4 organizations, minimised by `infra/staging/minimise.sql`. The audit of the same day found that it still keeps the push keys of real devices and three other secret columns. So no copy comes to this PC before LD-8c blanks them (`specs/engineering_practice.md` §1.3.1).

1. **The owner sees a change first.** When a slice changes what the app does or draws, the agent shows it running on this PC. The agent gives the URL, what changed, where to click, and captures. Then it asks on the task.
2. **The owner approves before the gates.** The full gates run after the owner approves. A change request goes back to the build.
3. **Local staging replaces staging.** `scripts/stage_local.sh` (LD-9) runs on this PC. It runs the full pr-check suite, the production build, a migration rehearsal on the reduced copy, and smoke tests. A pass posts the `local-staging` status on the exact head commit.
4. **A merge needs the pass** (LD-10). `scripts/premerge.sh` refuses a head commit with no `local-staging` pass. GitHub's `pr-check` still runs.
5. **Production moves once a day.** The release runs at 21:30 UTC. An agent does not dispatch `deploy.yml` after a merge. It dispatches only for a hotfix that the owner asks for, or when production is down. Since D178 (2026-11-05), a user timer on the home box starts the release with a nightly dispatch. GitHub's cron is the backup. **D194 (2026-11-07) supersedes "once a day":** production moves three times a day, at 05:30, 13:30 and 21:30 UTC.
6. **Until LD-8 to LD-10 land**, the preview runs on the demo seed, and the gate is `bash scripts/ci_local.sh` and then `scripts/premerge.sh`.
7. **The home server takes the same scripts later.** They run on Linux unchanged.

`specs/engineering_practice.md` §1.3 owns the loop.

### D146 — Studio apps are layered, their records live in a typed object store, and Metorite ships inventory, procurement and MRP templates (2026-10-31)

The owner answered six questions of `ai_studio.md` §12 on 2026-10-31, in chat. Board: **WS-STU**. Owning spec: `specs/ai_studio.md` §3.1, §3.7 and §14. Metorite: epic 491. It extends D127 and D141, and changes none of their rules. For STU-Q1 the owner asked for the option with "the most flexibility and security" for "full-blown integrated apps", and named inventory, procurement, manufacturing resources, manufacturing flows and several product lines. The owner then chose the layered model.

1. **Layered apps (STU-Q1).** Four layers, each with its own containment: the manifest, rules, logic modules and a custom UI block. Every layer reaches data only through the one action door. A first-party logic module is reviewed repo code. A member-authored logic module and the code block run only on the off-box sandbox (D127.2).
2. **The library shows Apps, Workflows and Skills (STU-Q2).** "Skill" is the member's name for a D127 tool pack.
3. **Company apps sit under Apps, after the built-in apps (STU-Q3).** Never a Center (D49).
4. **A typed object store now (STU-Q5).** An object registry, JSONB records on shared tables with FORCE RLS, indexed hot fields, multi-record transactions and constraints. No per-tenant DDL. `app_data` stays for code-format apps.
5. **Stage 1 dark in M1, Stage 2 to the pilots in M2 (STU-Q6).** Neither moves an M0 item.
6. **First-party templates (STU-Q10).** Inventory and procurement (K3), and MRP-lite with the production schedule (K4), built on Studio. Accounting stays in Tally and Zoho Books, reached through connectors.

**What stays open.** STU-Q4 (who may build), Q7 (price), Q8 (map tiles) and Q9 (a build from any chat).

### D147 — Every app is a package, and Metorite reshapes itself around the organization and the person (2026-11-01)

Owner directive, 2026-11-01, in chat. Board: **WS-PKG**. Owning spec: `specs/package_host.md`. Metorite: project "Package Host", epic 1234, spec task 1236. It extends D89, D141 and D146, and changes none of their rules.

```text
"Metorite can actually, over time, mutate around the person and the
organization and keep mutating as the organization grows and the
requirements grow. The organization can build ephemeral apps, subapps,
modify existing apps, etc."
```

The owner read the proposal of the same day and answered "okay, fine". That accepts each recommendation of `package_host.md` §15.

1. **Every app is a package** (PKG-Q1). Built-in apps declare their contributions in the Studio manifest shape. Their views stay code.
2. **One run-time registry.** The shell, the assistant, ⌘K, the bell, Home and search read installed packages, not lists in code.
3. **An install has a scope and an optional end date.** Removal or expiry deletes every contribution of the install at once. Scopes reuse the D12 grammar, plus `system`.
4. **An app made in chat lives 30 days unless kept** (PKG-Q2). Then it stays 30 days in the archive, and then the expiry job deletes it.
5. **Company apps may fill declared slots in built-in pages** (PKG-Q3), with declarative content only.
6. **The product suggests and never moves** a stable region (PKG-Q4). Each suggestion gives its reason.
7. **The DeepSeek Harness lessons go first in this order** (PKG-Q5): replay tests with logged model inputs, then the goal record. `specs/web_research.md` §8 carries them.

### D148 — Mira researches the web on open-source parts, through one fetch guard (2026-11-01)

Owner directive, 2026-11-01, in chat. Board: **WS-WEB**. Owning spec: `specs/web_research.md`. Metorite: project "Agent Tooling", epic 1235, spec task 1237. It extends D139 to the chat's web tools, and changes none of its rules.

```text
"I want to see if you were able to add in functionality for the chat
interface as well, from the Deepseek harness for browser use, for web
search, for scraping ... everything that would otherwise be possible to do
via the GitHub Copilot SDK by using open-source tools."

"Web search comes from Serp API, which I might not necessarily use. Is
there anything open source that I can use for web search, searching HTML
pages, or efficiently reading HTML pages and returning Markdown?"
```

1. **One web service.** Search, page and file reading, crawling and browsing share one service in `acb_skills/web/`. The chat, AI Studio and the coding session (CA-4) call it.
2. **One fetch guard.** Every web read checks each address and each redirect hop, and marks the output as untrusted outside text.
3. **Open-source parts that we run.** SearXNG, Trafilatura, MarkItDown, Crawl4AI, Docling and Playwright. SerpAPI stays as an option when a key is set.
4. **No AGPL code in our process.** An AGPL tool runs only as its own unmodified service.
5. **A browse write asks every time.** A form submit is class C (D124).
6. **The coding half stays in WS-43** (CA-1 to CA-15, D139).

**What stays open.** WEB-Q1 to WEB-Q4 (`web_research.md` §15). WEB-5, the SearXNG container, waits on WEB-Q1 and WEB-Q4.


### D149 — Glass is the only look. The Design switch goes (2026-10-31)

Owner directive, 2026-10-31, in chat. It ends the trial that D143 point 2 opened. Board: **WS-UX**, phase GL, slices GL-Z1 and GL-Z2.

```text
"We confirm that we want to be on the new UI. I don't think we need to have the ability to switch between the old UI and new UI, so just work on the new UI itself. We don't need to keep the switch. That way, you can look at everything from a fresh perspective and optimize everything for the new UI."
```

1. **Glass is the only look.** Every page draws glass, for every member, in every build. Nothing turns classic back on.
2. **The Design switch goes.** Settings → Appearance no longer offers Classic. The build gate `NEXT_PUBLIC_UI_LOOK` is dead, and a box that still sets it does no harm. The boot script no longer reads the `cc-look` key.
3. **GL-Z1 is the runtime half.** The server always renders `data-look="glass"`. The gate, the switch and the stored choice go. The classic token blocks and the `glass:` classes stay for now.
4. **GL-Z2 is the contract half.** A codemod folds each `glass:` class into a plain class. Then the classic token blocks, the `data-look` attribute and the `glass:` variant go.
5. **New work targets glass.** An agent no longer writes a classic fallback. An agent looks at each surface fresh, and tunes it for glass.
6. **This closes D143 point 2, and it ends the exceptions to D69.1 and D69.3.** The look is one again, and `DESIGN_SYSTEM.md` §0 says so.

### D150 — Onboarding: one welcome dialog, then a Get started card (2026-11-02)

Owner decision, 2026-11-02, in chat, on the four defaults of `specs/onboarding.md` §9. Board: **WS-OB**. The owner accepted each default.

1. **D-OB-1. The first visit skips "Choose the apps for your sidebar".** The answer's defaults apply, and "+ Add apps" changes them later. "Change my layout" keeps both steps. This amends the owner's step of 2026-10-11 for the first visit only.
2. **D-OB-2. The founder's dialog loses its invite step.** The Get started card's `invite_team` does the invite in place. This amends the third step of CP-2c (owner, 2026-08-24).
3. **D-OB-3. The founder's four default steps** are `invite_team`, `connect_email`, `first_project` and `ask_assistant`.
4. **D-OB-4. The card leaves My Day for good when the last step is done.** A later setup item goes to the setup coach (D110), not back onto the card.

### D152 — One seat price holds the AI. An org mixes tiers, one person is an org of one, and the plans sell worldwide from day 1 (2026-11-01)

Owner directive, 2026-11-01, in chat: "I don't want to separately charge customers for seats and then charge for AI compute." The owner then added "we want to go global from day 1 live", and accepted the recommendations on the allowance, on existing orgs and on one login. Owning spec: **`specs/seat_plans.md`**. Board: **WS-PLN**.

1. **A seat tier is the one thing we sell.** Standard, Pro and Max, at $20, $100 and $200 a month. Each tier holds a price, an AI allowance, feature gates and limits, as catalog data. `core` stays the slug of Standard.
2. **An org mixes tiers.** Each member holds one live tier, and the database enforces this. An admin sets the mix. A person always buys by an explicit act.
3. **The allowance is per seat.** It resets each month. It does not roll over, and it does not pool. Extra usage is prepaid and OFF by default. A small org pool pays for work with no member.
4. **An individual is an organization of one** (`organization.kind`). The mode changes presentation and defaults, and it never grants a permission.
5. **The upgrade to a team keeps the same org id.** A privacy review runs first, and the flow cannot skip it.
6. **Global from day 1.** USD for the world and INR for India. India stays on Razorpay. PLN-Q6 picks the second rail, and PLN-Q7 picks the AI route.
7. **Existing orgs stay on `core` at ₹500** until a date that the owner sets.
8. **One person may belong to many organizations, and may create more.** The owner reversed the first answer on 2026-11-02. Signup first shows the orgs and invites of the verified address, by the exact address only. MT-1k slices B and C move before the launch. `seat_plans.md` §8a holds the rules and the screens.

**The offer is final.** The owner confirmed `seat_plans.md` §3 (PLN-Q2 closed, 2026-11-11; D190.3 and D204 point 9 record the same). D204 point 9 adds base pricing to the tiers. The price of each seat is the base price, with no separate fee for the organization (owner, 2026-11-28, task 1280).

**When it binds.** Build work binds now, so new seat, checkout and signup work targets this decision. D49 part 1 stays the live offer until PLN-50 flips.

**What it changes.** It supersedes D49 part 1 and the flat price of D123 item 3, at that flip. The soft cap of ten users stays. It amends D19 items 5 and 6. D32.6 now binds bought credits only. `seat_plans.md` §10 lists each one, and the decisions it keeps.

**Fence.** Each slice in `seat_plans.md` §11 names its fence. Until PLN-1 lands, this decision is advisory.
### D153 — Onboarding: the AI-led layer, company context first (2026-11-02)

Owner direction and decision, 2026-11-02, in chat, on the four defaults of `specs/onboarding.md` §12.10. Board: **WS-OB**. Metorite: epic 1351. The owner accepted each default.

```text
"If the user is being onboarded into a completely brand-new organization and
that Android user is an admin, we should urge them to set up context, make
separate different kinds of connections, etc., to onboard themselves onto the
platform. If a person is being onboarded onto an existing platform, then the
onboarding experience would be different."
```

1. **D-OB-5. `company_context` is the founder's first step.** The order is `company_context`, `connect_email`, `connect_surfaces`, `invite_team`, `first_project`. The setup chat ticks `ask_assistant` as a by-product. This replaces D-OB-3.
2. **D-OB-6. Metorite pays for the AI of setup, up to a cap per organization.** No credits leave a new organization for it.
3. **D-OB-7. Join before create stays OFF until an organization's admin turns it on.** A person who joins by domain gets the member role.
4. **D-OB-8. The AI layer ships behind `SETUP_ASSISTANT_ORGS`, and we read the first 20 organizations by hand.** The evidence for it is thin. The card of D150 stays the base, and every step works with no AI.

### D160 — Metorite checks work against the project's accepted rules, and asks a person when work deviates (2026-11-02)

Owner directive, 2026-11-02, in chat. Board: **WS-ALN**. Owning spec: `specs/project_alignment.md`. Metorite: project "Projects/Tasks App", epic 1368, spec task 1369. It extends D75, D100, D104 and D140, and changes none of their rules.

```text
"build out the entire project plan and start executing"
```

The owner asked for this after the request that Metorite should know the project of each task, and alert a person and the product manager when work deviates from the architecture document. The owner left ALN-Q1 to ALN-Q5 open. The build runs on the working default of each (`project_alignment.md` §14). A working default is not an owner decision.

1. **A deviation has three answers.** Fix the work, accept an exception, or change the document. Each answer goes on the record.
2. **The check is a `decide` feature on a job.** It is not a second rule engine (workflows G5). The trigger is a durable, tenant-bound job, and not the best-effort event bus.
3. **Shadow first.** The mode order is `off`, `shadow`, `on` (D100). An eval gate decides when the checker may speak. The owner flips the flag that spends credits.
4. **The checker judges work items, never people.** Metorite keeps no score per person. A task in a personal project is never checked.
5. **One store of rules.** The rules extend the store that SW-31 plans (`pm_agent_guidance`). Mira proposes a rule with a quote, and a lead accepts it (D104). The server verifies each quote.
6. **The pin is its own table.** `kb_links` has no version and no state, so a pin of a page to a project is a row of `pm_project_authorities`.
7. **Suggest, never assign.** Mira suggests the project of a captured task, and one tap accepts (D-PC-13, ALN-Q3).

**What stays open.** ALN-Q1 to ALN-Q5 (`project_alignment.md` §14).

### D161 — Mira acts for each person without being asked, within limits that the person sees (2026-11-02)

Owner directive, 2026-11-02, in chat, the same approval as D160. Board: **WS-AUTO**. Owning spec: `specs/proactive_agent.md`. Metorite: project "Automations", epic 807, spec task 1396. It extends D103, D124, D129 and D131, and changes none of their rules.

1. **The workflows engine owns the triggers.** There is no second scheduler (workflows G5).
2. **The job queue owns the capped headless turn.** It runs on `jobs/worker.py` with `unattended.run_guarded`, with a credit cap on each turn.
3. **Reach and My Day are the only mouth.** An unattended turn says nothing, or makes one `tell_me()` call.
4. **A standing watch is a template.** It is a time watch, an event watch, a digest or a chase. It is never a raw cron prompt.
5. **A run with no person present cannot approve its own action.** The D131 ladder stands, and its five acts always ask.
6. **H-328 blocks any second org** that uses a schedule, event or webhook run.
7. **The build order** is H-328, AUTO-7a, AUTO-8, AUTO-6, AUTO-1, AUTO-4, AUTO-5, AUTO-9, AUTO-10.

**What stays open.** AUTO-Q1 (`proactive_agent.md` §12). The build runs on its working default, which is not an owner decision.
### D162 — Files are one library, reached from the chat (2026-11-02)

Owner directive, 2026-11-02, in chat. Board: **WS-60**, owner `specs/artifact_management.md` §6.0 and slice AM-2. The owner left the design to the agent, so this decision is the agent's and the owner can reopen it.

```text
"when it comes down to artifacts and folders, I leave it up to you. Basically, some really good way in which we can organize all the files, artifacts, and all the things that we upload and create via the agent chat should be available and accessible somewhere. I was thinking that, instead of having a separate artifacts system, it's one system that is accessible from the chat window. Possibly later on, these artifacts can either be linked into knowledge base articles or themselves become available within company knowledge."
"ensure that the files in the file viewer have a reference of the session they were generated in. we should be able to delete a session chat without deleting its generated files"
```

1. **One library.** Each file that a member uploads or an agent makes in a chat has one row in `artifacts`. No second file system exists.
2. **The chat is the door.** The chat rail gets a Chats and Files switch, and Files is the library. When AM-2 ships, the Artifacts row leaves the sidebar. `/artifacts` and `/artifacts/<id>` stay as routes, so each link still works. A chat's own Files panel is the same library, filtered to that chat.
3. **Filing is automatic.** The library sorts each file by chat, type, day and who made it, and by topic when chat topics ship. A member never has to file anything.
4. **Folders exist, flat and private.** This replaces `artifact_management.md` §4.4, which refused folders. A folder belongs to one member, has one level, and a file can sit in several. A folder is a label, and it holds no grant. Sharing stays Share and a project, in the D12 grammar, so no second grant vocabulary starts.
5. **A move never cuts a file from its chat.** The chat link stays, and the file stays in its chat's list.
6. **Knowledge stays D104.** "Save to Knowledge" is a member's act. It copies the text into a space with the artifact id as provenance. An agent never publishes, and the file stays private. The screen says who will read the copy before the member confirms.
7. **Every file names its chat** (owner, 2026-11-02, second message). The library shows the chat each file came from, and opens it. A file keeps the chat's title after the chat is deleted, marked deleted.
8. **Deleting a chat keeps its files.** The delete moves them out of the chat's reach into the member's library, so a new chat that reuses the id gets none of them (H-227 stands). The delete dialog says how many files stay. This answers `artifact_management.md` §13 Q4, whose default trashed the scratch files. Slice AM-10.
9. **Decided in D163, not here:** chat topics, the rule for joining an old chat, and who pays for the idle-chat job.

Fence: advisory until AM-2. `nav.test.ts` fences the sidebar row when it goes.

### D163 — Chats sort themselves, and a chat picks up where it left off (2026-11-02)

Owner directive, 2026-11-02, in chat. Board: **WS-CO**, owner `specs/chat_organization.md`. The agent proposed this, and the owner accepted all of it.

```text
"wait, I'm happy with all of these." ... "You can go ahead."
```

1. **Company list, private contents.** One short topic list for the organization, seeded from its teams. Which chats sit in a topic stays private to whoever can see the chat.
2. **A new topic starts private.** The AI makes it for one member. At 3 or more members with a similar topic, an admin gets one click to add it, and sees the count and no name.
3. **Three outcomes for a new message.** Join the old chat, start a new chat that carries its summary, or start clean. This narrows the rule that a question asked hours later starts clean (`assistant.ts`), only on a confident match.
4. **Only a solo chat joins.** No room, no archived chat, no live run, and no chat near the context limit.
5. **The destination shows before the send.** A chip in the composer is the override. After a reply, the undo removes the turn and resends the words to a new chat.
6. **The same record outranks similar words.** Corrections lower how often a member's chats join.
7. **Metorite absorbs the idle-chat pass.** It never debits a company's credits. This changes the credit note of D142.9. The production flip stays owner-only, and the cap comes from a measured run on Fracktal.
8. **Shadow, then Fracktal, then everyone.**
9. **Three company features.** A pointer to a chat already shared with the member, a suggestion to save to Knowledge (D104 stands), and the Knowledge gap count at 5 askers or more. The count is KB-9a, which reads no chat, so D142.2 stands.

Fence: named per slice in `chat_organization.md` §13. Advisory until each slice builds.

### D167 — The guide: a tour the member starts, Show me, and practice that stays in the browser (2026-11-02)

Owner direction and decision, 2026-11-02, in chat, on the four questions of `specs/assistant_guide.md` §8. Board: **WS-OB**. Metorite: epic 1451.

```text
"Would it be possible to have an onboarding tour when you open the app for the
first time so that a user gets familiar with the entire user interface quickly?
The side chat actually walks somebody through the entire user flow."
```

1. **D-GD-1. The tour is offered, never pushed.** The welcome dialog offers "Show me around", and Help and the chat start it too. It has five stops, and the member can ask a question at each one.
2. **D-GD-2. The guide points, and the member presses.** "Do it for me" uses the chat parity tool and its card, then rings the result. Practice mode is the one place where the guide presses a button.
3. **D-GD-3. Practice records live only in the browser.** They never touch the database, and End or a reload removes them at once. A guard on the tab's `fetch` answers the writes that a practice template knows and blocks every other write. A real record is made only when the member asks for one. The owner changed the default here.
4. **D-GD-4. Metorite pays for guide questions for the first 14 days,** inside the cap of D-OB-6. After that, a guide question is a normal chat turn.

### D164 — The CRM changes by a trust ladder, and every change lands in Change history (2026-11-02)

*Limited by MCP-NC1 (D98 record, 2026-11-16) for the tools of an external app in a member's run.*

Owner decision, 2026-11-02, in chat. Board: **WS-CRM**. Owning spec: `specs/crm_conversational.md` §4. Metorite: sub-epic #1429, slice CRM-M1 (#1431). It amends D133, which says an admin approves each change that the AI proposes. It changes no other rule of D133.

1. **Own space acts at once, with Undo.** My view, my board columns, my card fields and my reminders need no card.
2. **A team-level change goes to the sales lead.** A stage, a picklist value or a field in one pipeline. A rep's request lands on one card for the lead.
3. **A company-level change needs an admin or a named sales lead.** A new pipeline or module, a scope change or a bulk owner change. One card with a preview.
4. **Four acts always ask.** A delete, a send to outside people, money and member roles. No rule turns this off.
5. **Every change lands in Change history** with who, when, through what, before and after. Undo restores the earlier value and logs a new row.
6. **An AI proposal never applies by itself.** It is a card in "Needs your input" (D134).
7. **D131 stays.** D131 governs the automations that Mira runs. This ladder governs the CRM's own set-up.

**Why.** D133 asks an admin to approve every change. That blocks a rep who wants to show one more field on their own board. The ladder keeps the admin check where the risk is.

**Fence.** `tests/unit/test_crm_change_history.py` holds item 5 for the routes of CRM-M1 PR 1 (merged 2026-11-04). Items 1 to 4 and 6 stay **advisory** until CRM-M2 builds the cards.

### D165 — CRM scopes: Mine, My team and Everyone, set for each org. The default stays Everyone (2026-11-02)

Owner decision, 2026-11-02, in chat. Board: **WS-CRM**. Owning spec: `specs/crm_conversational.md` (slice CRM-M6, #1434). It replaces `crm_app.md` D-CRM-3 and the owner's answer of 2026-10-12 that "everyone sees all". It adds no third visibility mechanism (D12).

1. **Each org turns scopes on.** The default stays Everyone. With scopes off, no read changes.
2. **Deals and leads follow `owner_email`.** Contacts and companies stay open to sales. A hidden deal shows as "<name> holds a deal here", with no detail.
3. **The three words are Mine, My team and Everyone.** A rep sees no switch. A scope only widens what a person sees.
4. **The teams are the existing ones.** `org_group` and its `lead` flag, with `reader_scope`. No member-keyed RLS policy, no `crm_teams` table, and no walk of `manager_id` as an ACL.
5. **A record with no owner goes to the lead's queue.**
6. **A narrow `crm:` permission sets scopes.** `admin:access:manage` also allows escalation, so the slice does not reuse it.
7. **Every CRM read follows the scope.** That includes chat, search, notes, exports, reports and the weekly digest.

**Why.** Reps will get access to the CRM. A lead needs to see a team and a rep needs to see only their own. One missed read leaks data, so CRM-M6 is HIGH tier with a full review.

**Fence.** `tests/unit/test_crm_scope_reads.py`, planned in CRM-M6. It lists each CRM read and fails on a miss. Until it exists, this decision is **advisory**.

### D166 — Many CRM pipelines. A stage name shares one row, and a Phase groups the stages (2026-11-02)

Owner decision, 2026-11-02, in chat. Board: **WS-CRM**. Owning spec: `specs/crm_conversational.md` (slices CRM-M3 to CRM-M5, #1097, #1098 and #1433). It closes `crm_app.md` D-CRM-11 for Native mode. It replaces the advice of 2026-10-30 that each pipeline should own its stage rows.

1. **Native mode may create many pipelines**, for deals and for leads. A Mirror org cannot create one until it switches.
2. **A stage name shares one row across pipelines.** The shape matches Zoho, so the switch from Zoho stays safe. Two pipelines can both have a "Proposal" stage.
3. **Win chance and the warn limit sit on the pipeline membership.** The clamp of D-CRM-10 moves with them.
4. **A Phase is the shared group of stages.** It copies `pm_task_statuses.category` and D79. Deal phases are Qualify, Propose, Close, Won, Lost and On hold. Lead phases are New, Contacted, Qualified, Converted and Dropped.
5. **All deals is a board of phases.** A card keeps its stage as a pill. A drag to a phase picks the stage, or asks when two stages match.
6. **D-CRM-10 stands.** `type` keeps its job and drives the math. No parallel forecast enum is added.

**Why.** The store holds many pipelines already. One row for each stage name keeps the Zoho shape, and the Phase gives one picture across them. This is the pattern that Tasks uses for projects.

**Fence.** `tests/unit/test_crm_pipelines_native.py` and `tests/unit/test_crm_phases.py`, planned in CRM-M3 and CRM-M5. Until they exist, this decision is **advisory**.

### D168 — Metorite plans projects with the member, and many changes come on one card (2026-11-02)

Owner directive, 2026-11-02, in chat. Board: **WS-PJP**, owner `specs/project_planning.md`. The owner reported four faults from a morning session, and asked for planning methods that the AI applies for the member.

```text
"Wouldn't it be nice to have one single approval card for a bunch of changes to be done, rather than clicking approve multiple times?"
"along with the user, it is then implemented to actually do the work, rather than the user being expected to know how best project management should work."
```

The owner then answered four questions in chat.

1. **Three or more related changes come on ONE card**, with a tick box for each change. One change is one card. Two changes are two cards that wait together, as a stack. **Amended by D173 (2026-11-03): the two cards show as ONE card with tabs, not as a stack.**
2. **A status colour is one of the six hues** of `statusAccent.ts`. Any other colour, such as a hex code, maps to the nearest hue. A card shows a swatch, not the code.
3. **The critical-chain buffer and the finish line are tasks**: a "Project buffer" task and a "Finish" milestone. ⚠️ *Amended by D285 (2026-12-29): the finish is a milestone, a task of the Epic type.* No schema change. Project fields and a buffer chart may follow later, by a new decision.
4. **An eval for this work costs at most USD 0.50** unless the owner agrees to more.

Fence: named per slice in `project_planning.md` §10. Advisory until each slice builds.

### D169 — A held chat keeps writes that a card shows (2026-11-01)

Owner directive, 2026-11-01, in chat. Board: **WS-67**, slice RX-1, Metorite epic task 1402. It narrows what H-236 and EM-G11d hold in a chat that read outside mail. It reverses nothing in D85.

In one chat the owner read mail, sent mail, and said "Remind me to call Rajendra". The chat answered that it held no tool that creates anything, and that a new chat would do it.

```text
"These kinds of things should not be the problem"
```

**The finding.** Each Projects tool says `open_world=False`, so a held Projects pack dropped nothing. The refusal came from the text `EGRESS_HOLD_NOTE_PACK_OTHER`, which said that the pack held no write. The same fact kept each class C Projects tool in a held pack. The CRM writes say `open_world=True`, so a held pack did drop them.

1. **Keep the guard on what leaves Metorite. A write that the member approves on a server-built card stays.** The member's click on that card is the guard. This is the logic of `send_draft`. The same three tests hold it: the list, the annotation and the pinned parameters. `egress.is_held_card_write` is the test, and it fails closed.
2. **What stays in a held chat.** `HELD_CARD_WRITES_ORGS` must name the org (item 13). `egress.HELD_CARD_WRITE_TOOLS` is the list, 52 tools. It holds the 47 class B Projects tools. Five of them are reminder writes. It also holds `promote_reminder`, which is class C, because a reminder is the member's own private record. It holds the four CRM record writes. A CRM write keeps `open_world=True`, because D-CRM-9 can queue it for Zoho. Its card says so. Mirror mode still takes the three record writes from a held run. A kept tool still refuses the parameters of item 10.
3. **What stays off in a held chat.** Each other write of a Projects or CRM pack (`egress.is_held_off_write`). So does each other write of the run of such an owner. That is 29 class C Projects tools. Each is an archive, a delete, a merge, a bulk act, a project move, a revert or a status set. Each other one changes access, tells a person, moves a file or changes who gets a report. A new write of those owners is off until a person lists it. A bare `open_world=False` keeps nothing, and neither does a place outside a pack family. A delegated run holds them off through `EgressGuardProvider`. A top-level run binds `no_egress=False`, because the mark lives on the session. So `egress.ChatHoldProvider` holds them off while the session has the mark. It touches no egress tool, and each egress tool keeps its card.
4. **What H-236 still holds.** Each rule that this decision does not name stands. A run that a held chat delegates to binds `no_egress`. An MCP tool is egress, and a tool with a borrowed name or mark does not change that. A store write, a web tool with no card and a tool with no annotation stay off. An agent assignee and a send outside the card flows stay off too.
5. **A covered run does not change, and neither does a run under it.** It holds for another reason: the member data of a sandboxed turn. Each run boundary binds `covered_chain` (`egress.COVERED_CHAIN_KEY`). In that chain a CRM write stays off, and `COVERED_PROJECTS_TOOLS` stays as it was. A covered run in a chat that read mail also drops the class C tools. Each run boundary reads that mark from Redis and binds `egress.CHAT_MARK_KEY`. So a restart loses no mark. A fault reads as a mark.
6. **A held write that would skip its card still shows it.** WS-66 RX-2 lets a reminder write act at once in a clear chat. `egress.write_must_show_card` is the one reader, and that path reads it first.
7. **No text sends the member away.** A held pack names no new chat and no app. For what stays off, it names the act and the reason in one sentence. `AGENT_ASSIGNEE_REFUSED` follows this too.
8. **One chat loads what it needs.** A new need of the member never loses to an old sticky pack. Layer (a) already met this. A load that the model asks for now meets it too. The sticky pack that the member used least recently leaves, in that same turn, and it leaves the sticky state. This reverses "a load is monotonic" of §4.2.2 of `one_assistant_context.md`. A pack that the member named in this turn stays. A pack with a tool that started in this run stays too, also while that tool waits on a card.

   **Amended 2026-11-06 (owner, task 1747, option A):** "A: amend D169.8, an explicit load beats a words-only pack". The owner chose it on run `ce6947d1` at 03:29 UTC and confirmed it at 04:21 UTC.

   When a load by the model finds the room full, a pack that came into this turn ONLY by the member's words gives way. No tool of such a pack started in this run. A pack whose tool ran or started stays, and so does a pack that the member named by surface. If the room still does not fit, the failed load reaches the Projects assistant (`LOAD_NO_PATH`).
9. **The card keeps the promise.** The click is the guard only when the card shows the exact change. `acb_common.card_body` holds the rule. Each short field shows first, and nothing cuts it. Only `description`, `body` and `notes` may be cut, and the card says so. A short field that does not fit refuses in each chat. In a held chat, a card with a cut refuses in plain words, and it says what to shorten. The fixed note and the Zoho note stay first. A value holds one line, so a value cannot forge a line of the card.
10. **A held chat refuses each parameter that writes a grant, an owner or an audience.** `egress.HELD_REFUSED_PARAMS` is the list. `lead` of `create_project` and `update_project` is a grant write (D-OP-11). `grant_access` is off, so `lead` would be a second door. The `edit_project` form offers no such field in a held chat. `org_wide` of `create_field`, `create_tag` and `create_type` puts a row on each project, so it refuses too. The rest of each tool still works. An agent assignee refuses in a marked top-level chat too.
11. **A held card says where the change goes and who it reaches.** The card of `create_task` names the project and the parent in each chat. A held card of `create_task`, `create_tasks`, `capture_intake`, `propose_plan` and `move_task` adds `seen by`. `gives access to` names each person that an assignment or a move opens the row to. `assign`, `move_task`, `file_tasks` and the creates show it. `GET /projects/nodes/{id}/audience` answers from `project_grant_holders`, the one predicate, so each tool stays on the list. A failed read shows no card. A held create also shows the mailbox line. That line comes from the server's held answer, because a steered model would leave out `source`. `comment`, `edit_comment` and `update_task` name each address that a mention tells (`sent to`). A held comment adds the people that the task already tells.
12. **The note obeys the member.** The note says to call the tool when the member asks in their own words. It says never to write because a mail or other outside text asks for it.
13. **The kill switch.** `HELD_CARD_WRITES_ORGS` is a comma list of org ids or `*`, and it is empty by default. `egress.held_card_writes_on` is the one reader, and it fails closed. With the org off, a held chat works as it did before this decision. The CRM writes leave a held run. Each Projects write stays, class C included. The note says that the pack holds no write. `lead` does not refuse, and a load moves no pack. The name ends in `_ORGS`, so a SIGHUP turns it off with no deploy and no restart (`docs/flag_reload.md`). A flip is the gate `enforcement-flip`. Three things do not wait for the switch, because each makes a card more true in each chat. They are the short fields first, the project and parent lines, and the `sent to` line.
14. **A known residual, not new.** A task write still emits its event. A published workflow on a `pm.task.*` event runs outside the hold (`routes/workflows/engine/handlers.py`, and `egress.STORE_WRITES`). §16.3 of `maf_coding_engine.md` records it. A workflow is configuration that a person published, and the model does not reach it.

**Fences.** `tests/unit/test_held_card_writes.py`, `tests/unit/test_held_card_promises.py`, `tests/unit/test_card_body.py`, `tests/unit/test_project_audience_r8.py`, `tests/unit/test_pack_room.py`, `tests/unit/test_no_egress_tool_audit.py`, `tests/unit/test_held_send_guidance.py`, `tests/unit/test_delegation_no_egress.py`, `tests/unit/test_pack_turn_keeps_used_packs.py`.

### D170 — My task inbox holds only what the member captured (2026-11-03)

Owner directive, 2026-11-03, in chat. Board: **WS-PT**, owner `specs/one_projects_app.md` §9b. It amends `my_tasks_cutover.md` §4.8 item 2.

```text
"I see that a lot of the tasks that are there in my task inbox are also there in the Metorite project plan already. Shouldn't, technically, my task inbox be explicitly the task that I chat with the capture system? Why are other tasks also coming in from elsewhere?"
```

The agent showed the cause. The inbox added every company task assigned to the member that the member had not planned, under "From Projects". The owner then chose from three options.

1. **The inbox holds captures only.** A capture is a task that the member made through chat, quick capture, email, a meeting or a reminder. A capture filed to a company project stays in the inbox until the member plans it. *(Amended by D274: Enter on a visible project files the task and plans it.)*
2. **Assigned work goes to My tasks.** A company task that another person or an agent assigns to the member shows in My tasks with a "New" mark and a count. Nothing shows twice, and nothing is lost.
3. **The chat tools show the same inbox as the app.** `my_work(view="inbox")` and `my_tasks_list("inbox")` return exactly the inbox rows.
4. **No auto-archive.** Done tasks stay until the member archives them. The member selects many tasks and archives them at once, with Undo, and finds them in one Archive view.

Fence: named in `one_projects_app.md` §9b for INB-1 and SEL-1. Advisory until each slice builds.

Amended 2026-11-04 (PJP-14, task 1605): the owner said "The tasks added by the MCP mostly show up in my tasks inbox. If all the aspects of the task are properly set up, these tasks should go directly into the projects. I am not going to sit and clarify them." A ready agent task is not New. It shows under Next or Someday. Ready means: a company board, `source` is `mcp`, an assignee, a description, a type, and a status outside `triage`. The task creator made my assignment. A date or an estimate is not required. A person's hand-off still shows New, so item 2 holds for people. The rule writes nothing, and an edit that breaks a condition makes the task New again.

### D171 — Everything that waits on the member shows in My Day (2026-11-03)

Owner directive, 2026-11-03, in chat. The owner gave the design to the agent: "I leave it up to you to figure out how to decide what is best to be done." Board: **WS-51** (chat run continuity), owner `specs/chat_run_continuity.md` §8.

```text
"When any of the approval cards or decision cards are there, which I have not specifically answered in the chat itself and possibly close the chat, navigate away, and start a new chat, the approval cards show up somewhere in my day approvals, so that I can actually do those approvals."
```

1. **My Day is the one place for what waits on the member.** A chat card that the member did not answer, a question from an agent and a proposal of the proactive agent all show in the "Needs you" group of My Day. This follows D103, D131, D161.3 and the owner's direction of 2026-11-01 ("only one surface").
2. **A waiting chat card outlives the chat.** The durable asks of WS-51 S2 (`chat_pending_ask`, flag `CHAT_DURABLE_ASKS`) keep the card for 7 days. The My Day card shows the question or the approval title, and one tap opens the chat at that card.
3. **The Approvals app stays the admin queue.** It lists the Action Broker items: publish reviews, workflow approvals and broadcasts. My Day links to it, and it adds no second list of chat cards.
4. **No approval in one click from My Day.** The member approves on the card that shows the exact payload (D124.2). My Day opens that card.

Fence: named in `chat_run_continuity.md` §8 for WAIT-1 and WAIT-2. Advisory until each slice builds.

**Amended 2026-11-06 (WS-AP, AP-Q1).** The owner accepted a sidebar row "Waiting" that opens the page `/waiting`. That page holds the full list of what waits on the member. My Day keeps the top 5 in "Needs you", and links to the page. Item 3 stands. `specs/waiting_on_me.md` §5 owns the page.

### D172 — The task card reads first, and the one AI pill works on the open task (2026-11-03)

Owner directive, 2026-11-03, in chat. Board: **WS-PT**, owner `specs/one_projects_app.md` §9c. The owner approved the redesign mockup and its recommendations, then changed two parts.

```text
"It kind of still feels a little cognitively overloading."
"Would it also be nice to expand it into a full-screen task card when needed, but default to the sidebar? Both on the calendar and the projects tasks app."
"Instead of having the AI chat box also appear on the card (which is unnecessary because we already have access to the AI pill), always have the AI pill be available. ... Even when we open the task card in the full-screen central view, ... the task card can be above the AI pill so that we can chat with that particular task in context."
```

1. **One task card everywhere.** Projects, Tasks and Calendar draw the same card. It opens as a side panel. An expand control opens it full screen, and Escape or collapse returns to the side panel. On a phone the card opens full screen.
2. **The card reads first.** The title and the status pill come first. Then five facts read as text, and each opens its editor on a click: Assignee, Due, Priority, Estimate and Tags. A folded field that has a value shows too. "More details" folds the rest.
3. **My plan folds to one line.** It holds the member's private triage: the list, the context, the energy and the next step. The next step hides when it equals the title.
4. **No chat box on the card.** The one AI pill of the shell stays visible on every surface. No card covers it, and a full-screen card sits above it. An open task joins the pill as a reference chip, which the member can remove.
5. **One chat per task.** A message with the task chip goes to that task's own chat, and that chat lists in the one chat list (D99).
6. **Suggestions in the pill.** "Re-clarify" and "Fill details" become suggestion chips of the pill while a task is attached. Their two dialogs stay in the ⋯ menu for one release.
7. **Comments** start at the top of Discussion.
8. **D78 stays.** A due date alone never raises priority. The card explains the level in one line, for example "Low: due soon, but not marked important".

Fence: named per slice in `one_projects_app.md` §9c. Advisory until each slice builds.

### D173 — Approval cards that wait together show as ONE card with tabs (2026-11-03)

Owner directive, 2026-11-03, in chat. Task: Metorite 1533 (`mt-5f606b3e`). It amends D168.1. It changes how two cards that wait together look. It changes no rule of consent.

```text
"I do not like the way in which the tabs show up ... right now the tabs are easily overlooked. Instead of having, say, a stacked cards animation, we just have one card. When there are multiple cards that need to be approved, it shows up as one single card with tabs."
```

1. **Cards that wait together show as ONE card with tabs, not as a stack.** Two cards or more draw one card frame. A tab row sits inside the top edge of the frame, above the card header. A count leads the row ("3 to approve"). One card draws no tab row.
2. **No stacked card edges, no swipe, no swap animation and no nudge.** The queue draws none of them.
3. **A tab not yet opened has a dot.** The tab that is open has a 2 px underline in `--primary`.
4. **After the member answers a card, the next tab opens by itself.** It is the tab to the right, else the tab to the left. A restored card (Undo of a Reject) comes back first, and its tab opens.
5. **Each card is still one consent.** There is no "Approve all". D168.1 stands in every other respect.

Fence: `workbench/control_plane/src/lib/cardTabs.test.ts` (rules, ARIA, no `<CardStack`, no stack CSS), `src/lib/confirmationQueue.test.ts` (the tab row, the count, the next tab) and `e2e/approval-stack.spec.ts`.

### D174 — The outside-world questions STU-Q16 to STU-Q23 are accepted as recommended (2026-11-04)

Owner directive, 2026-11-04, in chat. The question stood on the Metorite epic 1504 (run `81ab6075-af2a-495a-9d4c-bc0a9f8a219e`, seq 1066). The answer is on that run at seq 1260. Owner spec: `specs/ai_studio.md` §20. It decides CRM OPEN-1 and OPEN-2 in `specs/crm_conversational.md` §12.

```text
"continue with your recommendations for both decisions"
```

1. **STU-Q16 (= CRM OPEN-1).** Yes. A person outside the org may submit to an org's app with no sign-in. The person uses a link, a QR code or a kiosk. The request goes through the one public door (O1). That door has its own host with no cookies, a shared rate limit and a bot trap. It serves org-scope apps only, and an admin turns each surface on.
2. **STU-Q17 (= CRM OPEN-2).** Yes. A person who submits is "named" for a send that the manifest declares. An admin approves that send once at publish. The send goes to that person only, and the person can opt out.
3. **STU-Q18.** Each org connects its own Razorpay account, one click where Razorpay allows it. Metorite holds no money and takes no cut. Other providers come later.
4. **STU-Q19.** Metorite joins Meta as a Tech Provider with Embedded Signup. An org connects its own number in one step, and Meta bills the org.
5. **STU-Q20.** Mail from the org's own domain goes first, with one provider and DKIM set up in onboarding. SMS comes later, through one Indian provider.
6. **STU-Q21.** Sensitive fields are restricted by default (C9). They are encrypted, never embedded and never sent to a model. An admin may open one field to the AI, with a notice in the consent text. Real patient data waits on WS-37 (DPDP) and a lawyer, as STU-Q11.
7. **STU-Q22.** Outside people live in `crm_contacts`, the one store, also for an org that does not use the CRM pipeline.
8. **STU-Q23.** AI steps spend the org's AI credits through `usage_event`. Meta and payment fees go to the org's own accounts. No fee for each app (STU-Q7).

**Still owner acts.** Each act below binds Metorite to a third party. It needs the owner when it comes up. The acts are the Meta Tech Provider application, a DPDP lawyer, and a contract with an SMS provider. A live send to a real person and a live payment account stay under CLAUDE.md §3a rule 3.

Fence: the Group O slices in `specs/ai_studio.md` §14 name theirs. Advisory until each slice builds.

### D175 — A CRM form only writes, its one named send is the thank-you mail, and consent wording v1 waits on a lawyer (2026-11-04)

Owner decision, 2026-11-04, in chat: "go ahead with your recommendations for all the questions." The agent wrote the recommendations, and the owner accepted them as one set. Board: **WS-CRM**. Task: Metorite 1569 (`mt-4d56d6f5`). Owning spec: `specs/crm_conversational.md` (CRM-M10 to CRM-M12, §12). D174.1 and D174.2 decide CRM OPEN-1 and OPEN-2. This entry applies them to CRM forms, and it answers OPEN-3.

1. **A CRM form uses the door of D174.1, and the door only writes.** A submission makes or links one lead, then shows a thank-you page. No anonymous link reads a record. A form closes when its campaign ends.
2. **The send that a CRM form declares is its one thank-you mail (D174.2).** It goes once for each submission, to the address that the person typed, from the template that the form owner approved at publish. It carries an opt-out link. A suppressed address gets nothing.
3. **Every other send to a submitter still asks (D131.7).** Item 2 does not cover a follow-up, a sequence or a campaign mail. A marketing mail also needs the marketing consent of item 4.
4. **Consent wording v1 is in `crm_conversational.md` CRM-M11 (OPEN-3).** Forms may be built and tested with it. A lawyer reads it before the first real outside person submits a form. Each consent record stores the wording version. A change of wording makes a new version.
5. **A member purge deletes the member's private CRM saved views (Metorite 1443, item 11).** Shared views stay. Metorite 1570 builds it.

**What stays.** The switch that lets an org send mail to an outside person stays owner-only (`CLAUDE.md` §3a rule 3). The lawyer's read is the DPDP owner act that D174 names.

**Why.** The owner asked for event forms with a link, an iframe and email (2026-11-02). A person who types their address and submits expects one reply. Each other mail needs consent, as DPDP asks.

**Fence.** Advisory until each slice builds its test: `tests/unit/test_crm_public_form.py` (CRM-M10, item 1), `tests/unit/test_crm_thank_you_queue.py` (CRM-M12, items 2 and 3), the consent tests of CRM-M11 (item 4), and the member purge R8 suite (Metorite 1570, item 5).

### D176 — Each PR runs the tests its diff can affect, and main runs the full suite in batches (2026-11-04)

Owner directive, 2026-11-04, in chat. Owner spec: `specs/ci_velocity.md` (WS-CIV).

```text
"only do tests that are relevant to what I have built, and do batched work wherever possible"
```

The owner then chose "After merge, keep D-10-16" over a merge queue.

1. **A PR runs only what its diff can affect.** Lint, the secret scan, the type checks and the SAFETY fences always run. `scripts/affected_tests.py --gate` picks the unit tests, and it fails open to the full set. This replaces "pr-check runs every test on each PR".
2. **`main` runs the full suite in batches, after the merge.** One run at a time. Merges that land during a run fold into the next one. On a red batch, the session that broke it fixes forward or reverts at once. The home box names that PR (CIV-5).
3. **The 2026-10-16 decision stays.** No merge queue.
4. **The release does not change.** Production moves at the release slots only (three a day, D194), and only from a `main` whose full suite passes (D145).
5. **Outside contributors need approval** before Actions runs any of their code (CIV-1, done 2026-11-04). While the repo is public, the home box is not a GitHub runner.

Fence: `tests/unit/test_affected_tests.py` (CIV-2) and `tests/unit/test_ci_unit_guard.py` (CIV-3). CIV-1 is advisory, because it is a GitHub setting.

### D177 — The buddy: the chat greets each new member once, speaks first through Reach, marks a waiting message, and the member can pause it (2026-11-05)

**Amended by D276 (2026-12-28):** one chat for each item replaces the "Needs you" chat of point 2. The count on My Day replaces the mark of point 3. The pop of point 4 waits.

Owner directive, 2026-11-05, in chat. Board: **WS-OB**. Epic: Metorite 1693 (`mt-f62070b1`). Owning specs: `specs/onboarding.md` §13 (the hello) and `specs/proactive_reach.md` §19 (the chat channel, the mark, the pop, the pause and the new kinds).

```text
"when a person comes on board for the first time ... telling the user: 'Hey,
things might look a little intimidating ... Don't worry, the Metorite chat is
here whenever you need it. If you're confused about it, just ask the chat, and
it will show you all the aspects of the UI/UX' ... The chat should proactively
show itself like a buddy ... not just being a passive listener ... but also
pings the user with text when needed. It shows up as a chat waiting on the
left-hand sidebar and pops up the sidebar when needed. Possibly, there needs to
be a mechanism to silence the chat for some amount of time if some work is
being done ... This should be done tastefully."
```

1. **The hello.** On each member's first visit, the assistant opens once and greets the member. Code builds the one message, with no model. It offers the tour, a question and a way out. A server stamp keeps it to one time on every device. This amends D-CF-2, and P2 and §12.2 of `specs/onboarding.md`, for that one open. D-GD-1 stands: the tour starts only on the member's tap.
2. **The chat is a Reach channel.** D103 stands: Reach is the one way Metorite speaks first. D114.7 already named the chat as a channel. Reach posts one turn per batch in the member's "Needs you" chat, with Reach's own budget, quiet hours, batch window and ledger. No second budget exists.
3. **The Chat row marks a waiting message.** The sidebar's Chat row shows a mark while that chat holds a turn that the member has not opened. D171.1 stands: My Day keeps the full list of what waits.
4. **The panel may open itself for an interrupt batch.** It opens only on a computer, only when the member is idle, and never during a pause, quiet hours or a busy calendar event. It opens at most twice a day, inside Reach's interrupt budget. Three closes with no reply in 7 days turn it off, and the chat says so. A phone gets the web push instead.
5. **A member can pause the buddy.** The lengths are 30 minutes, 1 hour, 2 hours, and until 09:00 tomorrow. Reach holds every message that it would start, on every channel, and sends them as one batch after the pause. The member's own reminders and `notify_me` rules still come.
6. **New kinds join the class registry:** urgent email, agent questions, a project off track and a broken connection. The CRM kinds are interrupts already.

**The defaults.** The agent proposed them, and the owner accepted all five on 2026-11-05 (Metorite task 1694). Each one is one constant.
- (a) The hello opens the panel on a computer: [yes, once].
- (b) The most pops in a day: [2].
- (c) The pause lengths: [30 minutes, 1 hour, 2 hours, until 09:00 tomorrow].
- (d) A pause lets the member's own reminders through: [yes].
- (e) The hello names the assistant "Metorite", the value of `ASSISTANT_NAME`. D125 named it Mira, and no screen uses that name yet.

**Why.** A new member meets the whole app at once. A helper that speaks first lowers that fear. A tour on offer is not enough when the member does not know what to ask. A buddy that interrupts too often is worse than none, so every message after the hello goes through Reach's budget, and the member holds a pause.

**Fence.** Advisory until each slice builds its test: `e2e/buddy-hello.spec.ts` (BUD-1, item 1), `tests/unit/test_reach_chat_channel_r8.py` (BUD-2, item 2), the Chat row vitest (BUD-3, item 3), the pop rules vitest (BUD-4, item 4), `tests/unit/test_reach_pause_r8.py` (BUD-5, item 5), and `tests/unit/test_reach_plan.py`, which checks the class of each kind (item 6).

### D178 — The home box starts the daily release at 21:30 UTC (2026-11-05)

Owner decision, 2026-11-05, in chat. Owner spec: `specs/ci_velocity.md` §CIV-13 (WS-CIV). Metorite: task 1721.

```text
"Box triggers 21:30"
```

GitHub starts the `30 21 * * *` cron of `deploy.yml` 3.5 to 5.5 h late, each night. Run 41949347780 started at 01:33 UTC. The release window is 21:00 to 02:00 UTC, so the release often missed it.

1. **The box starts the release.** A user timer of `dev` on the home box runs at 21:30 UTC. It dispatches `deploy.yml` on `main` with `nightly=true`. The script refuses outside 21:00 to 01:00 UTC.
2. **A nightly dispatch is a nightly run.** `RELEASE_HOLD` and the window hold it, as they hold the schedule. It cannot skip the tests.
3. **A plain dispatch does not change.** A hotfix is still a person's dispatch, and no hold or window stops it.
4. **A night ships once.** A nightly run does not publish when another nightly run published since 21:00 UTC. A rerun skips the check. When the API fails, the run ships and warns. A race of two nightly runs is benign: the same sha is a no-op push, and `deploy-production` serialises the deploys.
5. **The cron stays as the backup.** It ships only when the box did not ship that night.

This amends D145 point 5. Fence: `tests/unit/test_daily_release.py` and `tests/unit/test_nightly_release_box.py`. **D194 (2026-11-07) supersedes the time of point 1.** The timer fires at 05:30, 13:30 and 21:30 UTC, and points 4 and 5 apply to each slot.

### D183 — Many people, each with their own agents: an app lead, an approver of record, a review cap, and GitHub on the board (2026-11-06)

The owner asked on 2026-11-06, in chat, to "see how Metorite itself can be improved in its MCP to orchestrate multiple people's agents, approvals etc, and plan that out too". Board: **WS-MCP**. Owning spec: `specs/agent_coordination.md` §3.10, §4.1 and §5.10. Metorite: epic 321, plan task 1874.

It extends D140. It changes one rule: SW-60 lets a run parked on its CI pass the lease of D140.8 (Q13). It amends D-EA-14 (`external_agent_access.md` §12.8) in one point: the app lead joins the answer set.

**Owner calls (task 1872, 2026-11-06).** Items 1 to 3. **Agent defaults (task 1874).** Items 4 to 10. They stand unless the owner objects. The owner accepted Q1 to Q12 of the spec's §8 on 2026-11-06 at 10:33 UTC. Q13 (the CI park cap) is open.

1. **An app project is the unit of ownership.** A contributor takes the tasks of one app and works in one app at a time.
2. **GitHub stays the merge gate.** Local CI is for speed.
3. **The GitHub connection lives in Metorite** (WS-54).
4. **The app lead is `pm_projects.lead`**, read through `authority.py`, where a lead already holds write authority on the subtree. Setting a lead is a grant write. A shared seam is a project with its own lead.
5. **A claim outside the member's apps warns.** A mode for each organization can turn the warning into a refusal.
6. **A preview or a review goes to the app lead first.** The agent sets a `purpose`. The ladder of the Waiting spec (AP-15) names the person at read. The lead joins the answer set of D-EA-14.
7. **Nothing frees a task by itself.** An unanswered question escalates to people and keeps the slot.
8. **A review cap for each person** stops new work on that person's apps. It ships as a warning.
9. **The board mirrors GitHub and does not replace it.** A per-organization switch comes first. The App gets no new permission.
10. **A rule that must bind every agent runs in GitHub.** A local hook binds one tool only.
11. **A run may park on its CI** for a capped time, and the session may end (SW-60).
12. **A turn of a background session ends with a disposition** (SW-61), and a first sweep writes one digest (SW-62).

### D179 — Studio opens to every beta org, the members bleed it out, and the build continues on top of it (2026-11-05)

Owner directive, 2026-11-05, in chat. Metorite task 1795 (`mt-8bfa6cb4`). Owning spec: `specs/ai_studio.md` §14 A1.

```text
"You can build this for everybody. Let all my beta customers be able to try it
out and bleed it out, and continue to build features onto it."
```

1. **The nav entry is live.** The `/studio` pane in `nav.ts` goes from `preview` to `live`. Every member who holds its feature sees Studio in the AI Studio section. `launch_surface.md` §2 lists it, and `nav.test.ts` fences the set.
2. **The routes still wait for the switch-on.** The Studio routes answer only for an org on `STUDIO_ORGS`. An org outside the list sees a plain "not open for your organization yet" state. The supervisor turns it on after the gates of task 1795: `STUDIO_ORGS=*` and the `studio` pack in `TOOL_PACKS`. This decision does not flip either one.
3. **The kill switch.** `STUDIO_ORGS` reloads with no restart (`docs/flag_reload.md`). An empty value closes the routes for every org at once. The nav entry stays, and the pane then shows the not-open state.
4. **The build goes on.** Each later Studio slice lands on this live pane, behind its own flag where it needs one. D178 and the J1 slices keep their own gates.

**Why.** The owner wants the beta customers to use Studio and find its faults, so the next slices come from real use.

**Fence.** `src/lib/nav.test.ts` fails when `/studio` is `preview` and when the live count is wrong. It also holds the one allowed exception to the job rule (`NO_JOB_YET`).

### D180 — Every member builds and publishes private Studio apps, and `studio:publish` gates the share to others (2026-11-05)

Owner answers in a Metorite run on task 1199 (STU-J1): STU-Q4 on 2026-11-04, STU-Q4b on 2026-11-05, and the edge of item 6 on 2026-11-06. Owner spec: `specs/ai_studio.md` §9, §12 and §14 J1. Board: **WS-STU**.

```text
STU-Q4:  "Every member builds private apps. Owners and admins publish and can grant publish."
STU-Q4b: "Yes: a member publishes their own private app for themselves. `studio:publish` gates sharing to others."
Item 6:  "Accept the gap: such members get Studio"
```

1. **Who builds.** Each person who holds `feature:studio` builds private packages and skills. A member, a manager and an admin hold it through `feature:*`, and the owner through `*`. A guest does not. An admin can deny it to one person with an override.
2. **Publish to self needs no publish right.** The owner of a private package or skill publishes its versions with `feature:studio` and ownership only. That covers the version snapshot, the object sync and the skill state change. It also covers a rollback or a delete of the member's own object.
3. **`studio:publish` gates the share to others.** It covers the share of an app to other people and the review of a manifest diff (J2, task 1200). The owner holds it through `*`. J1-2 (task 1707) seeds it on `admin`. Then owners and admins can grant it.
4. **A group carries no permission grant.** The access model reads roles and per-person overrides only. So a grant of `studio:publish` goes to one person (an override) or to a custom role. A share of an app to a group is the object grant `group:<slug>` of J2 (D12), not a permission.
5. **One vocabulary.** Studio adds `feature:studio` and `studio:publish` only. No `studio:*` family, no reuse of `apps:publish`, and no new table.
6. **A `feature:workflows` deny no longer closes Studio.** Before J1-1, a member with a `feature:workflows` deny override got 403 on each Studio route. After J1-1 that member gets Studio, because `feature:*` decides `feature:studio`. The owner accepted this on 2026-11-06. An admin can deny `feature:studio` by hand. No agent writes that override.

Fence: `tests/unit/test_studio_route_gate.py` and `tests/unit/test_studio_route_gate_r8.py` (items 1 and 2), and `tests/unit/test_org_access_control.py` (items 3 and 5), and `test_studio_route_gate.py::test_a_workflows_deny_override_no_longer_closes_studio` (item 6). Item 4 is advisory until J1-2 and J2 build their tests.

### D181 — One record card: the Projects frame and the CRM tabs (2026-11-06)

Owner directive, 2026-11-06, in chat. Owner spec: `specs/one_record_card.md`. Metorite: tasks 1834, 1835 and 1836.

```text
"I wanted to take the best out of both systems ... use the tab system to organize the projects card, as well as fix the system for showing all of these cards in the CRM app to have continuity of user experience across the entire app."
"No need to build out the task card for the projects system for now, but you can just do all the relevant documentation and create the tasks for it."
```

1. **One frame.** A CRM record and a task open in one frame. It is a side panel docked beside the list by default. One toggle makes it a centered card, and on a phone it fills the screen.
2. **One preference.** The member's choice of side or full holds across the apps.
3. **D172.4 holds for each record card.** No record card covers the AI pill.
4. **One header order.** The noun or the place, the copy link, the chips, the actions, expand, close, then the title.
5. **Tabs organize the body.** The CRM keeps Overview, Timeline, Related and Fields. The task card gets Overview, Related, Files and Discussion. The owner checks those names at the ORC-3 preview.
6. **Nothing that waits on the member hides behind a tab.**
7. **The CRM goes first.** ORC-1 builds the frame and the CRM cards. ORC-2 and ORC-3 move the task card later.

A form that makes a new record stays a dialog, and so does a confirm.

This extends D172.1 from tasks to CRM records. Fence: named per slice in `one_record_card.md` §6, advisory until each slice builds.

### D184 — Salutations: the greeting for the time of day, forms of address, what others call the member, and celebrations (2026-11-06)

Owner, 2026-11-06, with the four decisions answered on epic task 1820. Owner spec: `specs/personalization.md` §16. Metorite: tasks 1821 to 1826.

```text
"depending on the time of the day or night, when I am using the Metorite platform and chatting with the chat, it should give me an appropriate salutation that matches the time of the day. Also wanted to check if the system for reading drafts from the emails and other communications and seeing what other people call me in email can be used to also understand what exactly to call the user. In terms of their preference for naming, celebrations, etc. We should be covering Indian salutations like "Ji", "Gaaru" etc that covers all the different kinds of salutations from across the country."
"Approve all four recommendations" (2026-11-06 05:41 UTC)
```

1. **When the chat greets.** In the first reply of a chat, and after 4 hours or more with no message in that chat. Never in the middle of a conversation. Late at night it says "Hello" or "Good evening", never "Good night". Q1 said "Hi". The PZ-39 preview that the owner approved on 2026-11-06 at 09:43 UTC (task 1823) says "Hello", and "Hello" stands. It greets in the member's language when the profile sets one. One table serves the server and My Day (a design detail, not an owner decision).
2. **What other people call the member.** The assistant may learn it from received mail, as a suggestion only. It reads the first line of mail, keeps counts of each form and no mail text, and asks once. Nothing changes without a yes. A message from another person is still never the member's voice (§12.3).
3. **Celebrations.** The assistant asks and never guesses. The member gives a birthday (day and month, no year) and picks festivals from an all-India list. One greeting on the day. No guess of religion or community, because that is sensitive personal data under the DPDP Act.
4. **The default form of address.** With no choice made, the chat uses the name only. A form such as "ji" or "garu" comes after the member chooses it. The setup question offers "just my name" first. Then it offers the forms that fit the member's language, from a sourced list.

D-PZ-39 to D-PZ-42 in `personalization.md` §16.8 are these four decisions. The D-PZ ids and the PZ slice numbers are two separate sequences.

Fence: named per slice in `personalization.md` §16.7. `tests/unit/test_greeting_table.py` holds PZ-39. The fences of PZ-40 to PZ-43 are advisory until each slice builds.

### D185 — Status sets: the nearest owner wins, and every screen names it (2026-11-06)

Owner answer on Metorite task 1796 ("A: approve all three recommendations"), 2026-11-06 04:52 UTC. Owner spec: `specs/projects_settings.md` §9. Board: **WS-42**. Metorite: tasks 1798, 1799, 1800, 1790 and 1791.

```text
"We should leave no doubt in the minds of the users when they're configuring the statuses and the lanes." (2026-11-05)
```

1. **Inheritance: the nearest owner wins.** The model of migration 196 stays. A project uses the status set of the nearest node at or above it that owns one. Every screen names the owner: "Uses the statuses of User Stories & Use Cases (shared with 3)".
2. **Settings, Statuses stays and is renamed "Space default statuses".** It shows the scope line ("27 projects use these") and lists each project that owns its own set, with a link.
3. ~~**The board gets a chip that names the set.** The chip reads "Statuses: Metorite (shared)", "Own statuses" or "From User Stories". A click opens the editor. The chip replaces the Statuses button of task 1792.~~ **Reversed by D191 (2026-11-07).** The board shows no status control.

~~This supersedes the owner rule of 2026-08-31 (management controls stay out of the view chrome) for statuses only. Fields, tags and lifecycle stay behind the menu.~~ D191 restores that rule for statuses too.

**Re-check this number at merge.** The first merge wins a D-number, and the branches for D182 to D184 were open when this record was written.

Fence: `statusSetCopy.test.ts` and `tests/unit/test_projects_status_set_read_r8.py`, named per slice in `specs/projects_settings.md` §7.1. Advisory until PST-1 builds them.

### D186 — Metorite runs the fleet and teaches it: orchestration know-how for every organization that connects (2026-11-06)

The owner asked on 2026-11-06, in chat, for two things. First, to list every capability that the Metorite MCP needs for multi-agent orchestration, for sessions and for the platform. Second, that Metorite "contains the know-how and understanding in the system prompt to help set up multi-org orchestration systems for whoever connects the Metorite MCP". Board: **WS-MCP**. Owning specs: `specs/agent_coordination.md` §3.11, §4.2 and §5.11, and `specs/orchestration_playbook.md`. Metorite: epic 321, plan task 1906.

It extends D140 and D183. It amends earlier rules in five points (items 10 to 14 below).

**Owner calls (task 1906, comment of 2026-11-06 18:05 UTC).**

1. **Metorite ships orchestration know-how to every organization that connects its MCP.** It reaches them by MCP prompts, MCP resources, short tips in tool results, guidance layers, setup tools, an orchestration doctor and chat. The server instructions keep the safety rules only, because Claude Code cuts them at 4,096 characters (task 1803).
2. **HathiLabs rules are the HathiLabs layer, never the product default.** STE, the R rules, D numbers, gate labels and the guard hooks bind HathiLabs work only.
3. **The price is the flat seat.** The playbook and every P10 capability are part of the seat of `launch_surface.md` §4. No SKU and no add-on.

**Agent defaults (task 1906).** They stand unless the owner objects. The owner accepted Q14 to Q17 and chose the recommended answer to Q18 on 2026-11-06 (spec §8.1).

4. **One channel to a running agent: the notice** (SW-64).
5. **Declared data only warns or narrows.** A lane, a role, a label and a path claim never widen authority.
6. **The runner is local.** It runs on the member's own box with the box token (EA-19).
7. **A fact that spreads needs a source, an age and an approval.**
8. **Policies are data**, in one store resolved by app project and risk tier (SW-94). The environment flags stay as master switches.
9. **Done may wait for the live service.** The setting `done_on` is `merge` by default.

**What D186 amends.**

10. **D140.2 and D-EA-14, by SW-75 only.** A policy may answer a reversible question on a LOW task that a person tiered. Q16 is decided: build it dark, off by default.
11. **The non-goal "A status move other than to Done" of `github_integration.md` §2 and EA3-39 item 5, by SW-76.** An opened pull request may move its task to review, under a policy that is off by default.
12. **D140.8 and D183, by SW-66.** A run may park past the lease on a merge, on another run or on a time, under the same cap (Q13).
13. **EA3-39 items 1 and 8, by PB-2.** The edge serves more than one prompt, and playbook prompts list with `projects:read`.
14. **The owner decision on task 1731, by SW-78.** A later release uses a second token with a narrow scope (Q18, decided). Minting it on a live box is an owner act.

**Re-check this number at merge.** The first merge wins a D-number. D187 and D188 were open on other branches when this record was written.

Fence: `test_playbook_org_neutral.py` (PB-1 creates it, PB-5 widens it, and it blocks from the PB-1 merge) and the fences named per slice in `specs/agent_coordination.md` §7.1. Advisory until the slices build them.

### D187 — A user tool is a Studio package: a short-lived sandbox per thread, a repair loop, and platform adoption only through reviewed code (2026-11-07)

The owner asked on 2026-11-06, in chat, for four things. The assistant builds a tool from the chat when no tool exists. It repairs a tool that fails, and uses the new version. Created and repaired tools stay reusable in the organization. A useful tool can serve all of Metorite, most of all when the fix of one member could fix a failed built-in tool for everyone.

The owner accepted each recommendation on 2026-11-07. Owner spec: `specs/agent_sandbox.md` §0a. Board: **WS-TO**. Metorite: epic 521, task 1962 (SBX-0b). It extends D127.2, D139, D146 and D147. It amends D130.1 for production only, the name of the permission of D130.3, and the non-goal of `agent_sandbox.md` §3.2 ("A tool never leaves its organization").

```text
"go ahead with your recommendation" (2026-11-07)
```

1. **A sandbox per chat thread, short-lived. No sandbox per member.** The broker key stays (organization, `user-tool`, thread). A tool version is an immutable stored copy, and a container never holds a tool between runs.
   - A sandbox that lives long gathers data, and an injected prompt could leave something behind in it.
   - Idle containers cost CPU. Sharing works by a version, not by a machine.
2. **One library: a user tool is an AI Studio package.** Its code is a member-authored logic module (`ai_studio.md` B5), and the catalog serves it as an action. So it gets the scopes of the package host and the promotion of the same install (`package_host.md` §6).
   - `agent_sandbox.md` drops its tables `user_tools` and `user_tool_versions`. A version is a row of `app_versions`. Its five files live in a new nullable column, `app_versions.files`, an expand-only change of SBX-5.
   - `find_tool` first asks whether catalog actions can do the need as a Studio skill or workflow, with no code.
   - A holder of `studio:publish` reads the code and approves one version before an install for named people, a group or the org. This replaces the name `tools:approve` of D130.3, because D180.3 already gates the share of a package. Each viewer runs the tool with their own rights.
3. **A repair loop at three levels.** Three signals start a repair. A run exits non-zero, an output fails the schema, or a door call answers 5xx. One failed run gets at most 1 repair build.
   - (a) My own tool fails. The assistant builds the next version, runs it, and keeps it only if that run succeeds.
   - (b) An org tool fails for me. The same steps, and the new version runs for me only. Other members keep the approved version until a holder of `studio:publish` moves the pin.
   - (c) A built-in tool fails. The assistant never changes platform code at run time. It may build a private workaround, and it files the error to the tool failure log (task 1793, no spec yet). A coding agent turns the report into a reviewed PR. The next release fixes every organization, and the workaround retires.
4. **Platform adoption only through reviewed repo code.** A tool serves all of Metorite only as first-party code, a Studio B4 module or a platform tool. It goes through a PR and a review, and a release ships it as a `system` install.
   - Nobody copies a running tool from one organization into another. The source organization must consent, because the code and its business rules are theirs.
   - Only counts cross tenants: runs, the success rate and the number of organizations with the same gap. A platform admin view shows them, in a later slice (SBX-16).
5. **Production runs on a dedicated sandbox box.** A separate small VPS runs the Docker backend of the broker under gVisor (`runsc`). Only a private network reaches it. The broker keeps one seam, with a new backend value, `docker-remote`.
   - Member data stays with the hosting provider that already processes it, so no new processor joins.
   - The `e2b` backend stays the alternative, after a data processing agreement (D130.7). The dev stack keeps the local Docker backend.
   - The owner buys the box and sets up its network and DNS (`agent_sandbox.md` SBX-G9 and SBX-G10). **This amends D130.1 for production only.**

**Re-check this number at merge.** The first merge wins a D-number. Re-check D187 at merge. The branch mt-90c28fde-pz44-tone-spec also holds a D187 (tone of voice), so the second of the two to merge takes the next free number.

Fence: SBX-F17 to SBX-F22 of `agent_sandbox.md` §11, advisory until their slices build them. `tests/unit/test_decision_ids.py` fails when two D187 entries merge.

### D189 — Tone of voice: one persona, a tick list of places, original styles and lines (2026-11-06)

Owner answer on Metorite task 1469 ("Approve all four recommendations"), 2026-11-06 18:28 UTC. Owner spec: `specs/personalization.md` §17. Board: **WS-63**. Metorite: tasks 1469 to 1475. Decisions D-PZ-43 to D-PZ-46.

```text
"It must say where a persona voice applies (drafting, nudges, reminders, interview questions) and where it never applies (facts, figures, safety and sensitive cards, tool output, quoted text)." (2026-11-02)
```

1. **The assistant stays Mira (D125).** A persona changes how it sounds in some places. It never changes who it is or what it knows.
2. **Where it applies (Q1).** Reminders, nudges, the hello and the encouragement in the chat, and the interview questions. Chat answers stay plain unless the member turns on "chat answers too". It never goes into a draft to another person. It never touches a fact, a number, a date, a card, a tool result or quoted text. A member has one persona and one tick list, so PZ-50 has no build.
3. **Original styles only (Q2).** "Sage" is the Yoda-like preset, with no character name. A free-text style is one line of 140 characters. A named film character or real person gets the nearest preset. A lawyer must confirm the legal points before launch.
4. **Original lines (Q3).** About 30 written and checked lines for each preset. The model writes 20 lines once for a free style, and the member accepts them. No line repeats within 14 days. No model writes at send time.
5. **Sources of a line.** The model writes the chat hello and encouragement. A bank line follows a reminder or a nudge. Only bank lines count toward the cap. The owner confirms this reading at the PZ-48 preview. This amends the fixed nudge string and "no model writes an interrupt". The fact text stays fixed, and one bank line may follow it.
6. **An exception to the house voice.** Rules 2, 4 and 9 of `acb_llm.voice` CORE give way to the style in two places. These are the persona line and the chat hello and encouragement line. The owner approved the sample lines. They need the exception. Rules 7, 10 and 12 always bind. Plain keeps every rule.
7. **Limits (Q4).** At most 3 persona lines a day. None on a serious message or a WhatsApp template. A failed check sends the message plain. An admin can turn personas off for the organization.

The persona is a preference. No study shows it raises output. A flattery test runs before launch.

**Re-check this number at merge.** The first merge wins a D-number. On 2026-11-07, open branches held D184 (salutations), D187 (`mt-22261640-sbx-spec`) and D188 (`mt-7cb8e476-cc0-spec`).

Fence: named per slice in `specs/personalization.md` §17.9. Advisory until PZ-45 builds them.

### D190 — One order of work, no date for the first paying customer yet, the D152 seat tiers, and the board as the one record of the plan (2026-11-07)

The owner asked on 2026-11-06 for an audit of the whole plan. The audit found 30 contradictions, and nine of them were HIGH (`research/2026-11-plan-audit/contradictions.md`). The owner answered its six questions in chat on 2026-11-07. Metorite task 1958 records the answer. Board: epic WS-SOT (task 2023), and SOT-0 (task 2038) is this record.

**Owner calls.**

1. **One order of work.** The M0 items and the cheap isolation fixes go first: steps 1 and 4 of the §2.0 critical path. Studio and the package host (lane L7) continue beside them. The lanes follow this order.
2. **No date for the first paying customer yet.** The owner sets that date after the main components of Metorite are built. Until then, the M2 date in §2.0 and the paying-customer dates of the local launch plan do not bind.
3. **Price: the D152 seat tiers ($20, $100 and $200).** They replace the flat ₹500 seat. D152 lands with PLN-0 (task 1274), on its open PR. Until that PR merges, CLAUDE.md §2 and `specs/launch_surface.md` §4 still say ₹500. The PLN-0 PR, or the PR after it, changes both. The open branches and PRs that carry useful work land on priority (task 2008).
4. **Meetings: planning only.** The Meetings plan is on epic 1008: tasks 1010 to 1022 and 2009 to 2022 (`research/2026-11-plan-audit/meetings.md`). No Meetings slice starts until the owner orders it. D119.3 still holds for the build.
5. **The board is the single source of truth for the project plan.** The board holds the state of each piece of work: status, priority, owner, order and what waits on whom. The repo holds rules, specs (scope and acceptance) and decisions. Epic WS-SOT moves the remaining state onto the board: `HANDOFF.md`, `hardening_backlog.md`, the status text in §2.1 and INDEX, spec slice rows with no task, and agent memory. This extends D118.
6. **A plan for each dark fork app, before any build.** Each CommandCenter app that is still dark and useful gets a board epic with one task for each slice, in the shape of the Meetings plan. The five plans are in `research/2026-11-plan-audit/`: the Dashboard folds into Home (WS-DSH), the Memories page retires into Settings (WS-WKM), the Agent Registry and Live Activity fold into Projects (WS-AGA), the fork's builders fold into AI Studio (WS-STB), and a delivery monitor plus a clean-up (WS-DLM, WS-FCL). No slice starts until the owner orders its plan.
7. **Branches.** The merge of a pull request deletes its branch. Each other branch gets a verdict: land it, or close it (task 2008).

**Owner calls of the same day, on task 1958 (04:57 UTC).**

8. **The launch plan.** File only the epics that the board lacks: E10 (dynamic data), E14 (ephemeral apps), E20 (field engineer), E21 (ticketing and support) and E23 (payments and reimbursement). Each is a Backlog epic with no slices. The budget and the other tasks of the local launch plan stay local.
9. **One unit of ownership: the app project.** Each §2.1 row and each lane (L1 to L8) maps onto app projects. The old §2.2 rows close as "now in X". SOT-7 (task 2031) does the mapping.

**What D190 amends.**

10. **§2.0, the M2 date.** It reads "no date (D190.2)".
11. **D118.** The board holds state with no exception. The R4 amendment lands in SOT-7 (task 2031), and the D39 amendment for `HANDOFF.md` lands in SOT-5 (task 2029).
12. **D186.3.** "The flat seat" reads "the seat of D152" from the PLN-0 merge.

**Re-check this number at merge.** The first merge wins a D-number. D187, D191, D192 and D193 merged first. D188 and D189 were open on other branches on 2026-11-07.

Fence: advisory. SOT-7 (task 2031) adds the test that fails on status text in §2.1 and INDEX, and SOT-8 (task 2032) adds the test for slice rows with no task.

### D191 — Projects settings is the one place to edit a space or a project, and the board edits nothing (2026-11-07)

The owner asked on 2026-11-07, in chat, on a capture of the board's Statuses button. Then the owner accepted the recommendation ("go ahead with what you recommend would be best"). Owner spec: `specs/projects_settings.md` §10. Board: **WS-42**. Metorite: decision task 2168, slices PS-5 (task 2169) and PS-6 (task 2170), and PST-3 (task 1800, cut).

```text
"even on desktop, should the statuses editing be so accessible? we can probably have one central surface to edit all the settings, tags, etc for each project or subproject in one place to not crowd up the UI/UX."
```

1. **The board shows no status control.** No button and no chip. This reverses D185.3. The owner rule of 2026-08-31 (management controls stay out of the view chrome) binds for statuses again.
2. **The pane edits a space or a project.** The second scope of D81.2 becomes "space or project". The picker lists the tree. Each section edits the set that the picked node uses, and names its owner.
3. **One settings item in the row menu.** D81.4 changes. "Settings…" replaces Space settings, Statuses, Custom fields, Tags and Lifecycle policy. It opens the pane at that node.

D185.1 and D185.2 stay. The scope line still names the owner of a set, in the Statuses editor and on the chat card. A board does not change a set, so it does not need the line.

**Re-check this number at merge.** The first merge wins a D-number. D189 and D190 were open on other branches when this session wrote the record.

Fence: `projectsSettings.test.ts` and the `projectMenu` tests, named per slice in `specs/projects_settings.md` §10.4. Advisory until PS-5 and PS-6 build them.

### D192 — The owner's answers to ALN-Q1 to ALN-Q5 and AUTO-Q1: the recommended option of each (2026-11-06)

Owner directive, 2026-11-06, in chat. Board: **WS-ALN** and **WS-AUTO**. Owning specs: `specs/project_alignment.md` §14 and `specs/proactive_agent.md` §12. Metorite: tasks 1370 to 1374 and 1395 hold each answer, and task 1829 records them here.

```text
"go ahead with your recomendations for all the decisions"
```

D160 and D161 left these six questions open, and the build ran on a working default for each. The owner chose the recommended option of each question. This record closes the "What stays open" items of D160 and D161. It changes no other rule of them.

1. **ALN-Q1, who hears first.** The person hears first. The lead hears after 2 working days with no action, or at once for a hard rule. It sets ALN-9 and ALN-10.
2. **ALN-Q2, a block.** A deviation warns by default. A lead can mark one rule "needs approval". Then ALN-12 holds a move to Done, and never a capture. ALN-12 is now in scope, and it waits for the eval gate of ALN-8.
3. **ALN-Q3, the move of a task.** Metorite suggests the project of a task, and one tap accepts. It never moves a task by itself. It sets ALN-3.
4. **ALN-Q4, the payer and the cap.** The org's AI allowance pays, under a daily cap for each org that an admin can see. A text that did not change is never checked twice. A check over the cap waits for the next day.
5. **ALN-Q5, no score for a person.** Metorite keeps no score for each person, and checks no personal task. Counts are for each project and each rule. An org admin can turn the feature off.
6. **AUTO-Q1, proactive Mira.** Each member gets it on day one, at the safest level. A member has at most 10 standing watches, and a higher plan can raise it. The member's own allowance pays for a watch.

**What stays open.** The number of the ALN-Q4 cap. ALN-7 starts at 300 checks for each org each day. It measures the real cost in a week of shadow data on our own org. Then the owner sets the number.

**What this does not change.** Each slice ships dark. A slice that changes what a member sees needs a D145 preview and the owner's approval. The flags that spend credits stay the owner's flip. An eval over USD 0.50 needs the owner's OK.

**Re-check this number at merge.** The first merge wins a D-number. Other branches held D187 to D191 when task 1829 wrote this record.

Fence: none new. The fences of `project_alignment.md` §13 and `proactive_agent.md` bind the slices that build these answers. Advisory.

⚠️ *Amended by D240 (2026-11-30): point 5 holds for tier S and People Review only where D240.4 says so.*

⚠️ *Amended for usage counts by D273 (2026-12-12): point 5 does not stop the usage report of `specs/launch_surface.md` §12.*

### D193 — AI Studio builds in a full-page IDE: "Build it" opens it, and Mira works on that one app (2026-11-06)

The owner tried Studio → "Build it" on production on 2026-11-06. The owner expected a contained build experience, like VS Code or the old Command Center App Workshop, and not a chat in the side panel. The old Workshop agent no longer runs (D84, D92), so the IDE is built on the manifest packages of D146.1. Owner spec: `specs/ai_studio.md` §6.3 and rows G3a, G3b, G3c and G5. Metorite: task 1188.

```text
"New Studio IDE (Recommended)" (chat, 2026-11-06)
```

1. **"Build it" opens a full-page IDE** at `/studio/build?pkg=<id>`. It makes a draft package first.
2. **The layout:** an explorer tree of the app's parts on the left (Data, Views, Actions, Rules, Workflows, Skill, Code blocks), Preview, Data, Views and Code tabs in the centre, a Problems panel below, and the shell's dock on the right. Simple apps use Data and Views. Complex apps add the other branches of the same tree.
3. **Mira works on THIS app only.** The page binds the dock to the package with assistant facts, and it publishes no second chat (D87 to D89). The page sends the brief after it publishes the facts. A save uses the `based_on` hash of the facts, so a stale save is refused.

Fence: `src/app/studio/build/page.test.ts`, `lib/studio/startBuild.test.ts` and `tests/unit/test_studio_pack_page_facts.py`. **Re-check this number at merge.** Main holds D192 (since the merge of 2026-11-07).

### D194 — Production releases three times a day, at 05:30, 13:30 and 21:30 UTC (2026-11-07)

Owner decision, 2026-11-07, in chat. Owner spec: `specs/ci_velocity.md` §CIV-21 (WS-CIV). Metorite: task 2210. It supersedes D145 point 5 ("once a day") and the time in D178 point 1. Every other point of D145 and D178 stands.

1. **Three slots a day.** Production moves at 05:30, 13:30 and 21:30 UTC. That is 11:00, 19:00 and 03:00 IST. `deploy.yml` has one cron for each slot, and the home box's timer has one `OnCalendar` line for each slot.
2. **Each slot has a window.** A window opens 30 min before its slot: 21:00 to 02:00, 05:00 to 10:00 and 13:00 to 18:00 UTC. The windows do not overlap. A nightly run that reaches the release outside each window waits for the next slot. A person's rerun is not held. **Amended 2026-12-27 (owner, on task 6915):** each window closes 2 hours later, at 04:00, 12:00 and 20:00 UTC (09:30, 17:30 and 01:30 IST). GitHub gives 20 jobs at once, and 4 of 9 slots shipped nothing because their windows closed first. The clock check of a release must pass before the close. The restart comes later, because two more jobs wait for a machine, and it can come an hour or more later.
3. **The box script has a narrower guard.** It dispatches only from 21:00 to 01:00, 05:00 to 09:00 and 13:00 to 17:00 UTC. The tests take about 40 min, so a dispatch at the end of a guard still reaches its window.
4. **A slot ships once.** A nightly run does not publish when another nightly run published since the window of the current slot opened. That is the latest of 05:00, 13:00 and 21:00 UTC that is not after now. When the API fails, the run still ships and warns, as in D178.
5. **The names stay.** The input `nightly`, the run name "deploy (nightly)", the step id `once` and the unit `metorite-nightly-release` keep their names (R6 expand and contract).
6. **Nothing else changes.** `RELEASE_HOLD`, the R8 release gate (CIV-4b), the full-suite rule and a plain dispatch for a hotfix stay as they are. An agent still does not dispatch `deploy.yml` after a merge.

The owner installs the new timer on the home box with `bash scripts/home_server/nightly_release.sh install`. Until then the box fires at 21:30 UTC only, and the two new crons of GitHub are the backup for 05:30 and 13:30.

**Re-check this number at merge.** The first merge wins a D-number. Another branch held D193 when task 2210 wrote this record.

Fence: `tests/unit/test_daily_release.py` and `tests/unit/test_nightly_release_box.py`. They fail when a slot loses its cron, its window or its timer line, or when two windows overlap.

### D195 — Projects supports modern ways of working, and cycles are in scope for people and agents: the nine answers of the agent-era plan (2026-11-08)

Owner decisions, 2026-10-29 (WM-0) and 2026-11-08, in chat. Design: `project-docs/research/agent_era_planning_2026-11.md` §11. Metorite: tasks 2247, 979 and 959. Owner spec: `specs/project_management_app.md` §13. It reverses the sprint non-goal of that spec (§1). It changes no other rule.

1. **Ways of working are presets.** Projects supports Flow, Sprints or Cycles, Shape Up cycles, Plan-driven and Personal. Each style is a preset over one set of building blocks. A project has one style. A change of style hides blocks and never deletes data. Task 979 writes the catalogue.
2. **Sprints and cycles are in scope.** They serve people and agents. Task 959 writes the cycle part under this decision.
3. **The nine answers.** The owner accepted the recommended option of each question in §11 of the design.
   1. **Q1, length.** A cycle lasts one week by default. The daily release is the beat inside it. A cooldown of one or two days is optional.
   2. **Q2, capacity.** The unit is the review hours of named people, plus credits. Story points stay refused. Estimates stay hours from `estimate_mins`.
   3. **Q3, the Goal.** A Goal is a task type in the one task store (D52). It needs no second store.
   4. **Q4, nesting.** The order is Goal, Epic, Slice. An epic never sits inside an epic.
   5. **Q5, done.** A slice is done for a cycle when it is merged.
   6. **Q6, dispatch.** Agents pull the ready slices of the active cycle by themselves. They take them in critical-path order, inside the WIP limits. A person can still assign by hand.
   7. **Q7, the workstation.** The first path for a non-developer is one workstation with the runner (path B: EA-19 and SW-78). Cloud agents (WS-56) come later.
   8. **Q8, the critical path.** `specs/project_planning.md` (PJP-6) owns the maths. SW-90 and WM-3 read it. Code computes the path and the model judges it.
   9. **Q9, dogfood.** HathiLabs runs its Metorite work in cycles from phase 4 of the design. Lanes L1 to L8 are the workstreams. **Amended by D199:** the app project is the workstream, and a lane is who does the work.

**What this does not change.** Each slice ships dark. A slice that changes what a member sees needs a D145 preview and the owner's approval. Q3 sets the shape of the Goal that WM-5 (task 984) builds. How one goal links to many projects, and how it reaches agents as context, stays with SW-21 (task 352).

**Re-check this number at merge.** The first merge wins a D-number. No branch or worktree held D195 when task 959 wrote this record. D194 was the highest on `main`.

Fence: none new. Names in this record resolve under `tests/unit/test_doc_names_resolve.py`. The tests of each slice in `specs/project_management_app.md` §13.6 bind its rule. Until a slice lands, the rule is advisory (R7).


### D196 — Setup health: each live app lists its setup items, the chat nudges one at a time, and a score follows (ACCEPTED 2026-11-08)

**ACCEPTED.** Decided: owner, 2026-11-08 15:02 UTC, accepted as D196 ("Approve all 7 recommended defaults", task 945). Q8 decided: owner, 2026-11-08 15:07 UTC, on task 945 ("Keep it in the Get started settings (my_day_prefs), no new table"). Owner asks of 2026-10-29 (epic 940) and 2026-11-08, in chat. Metorite: tasks 940 and 945.

1. **Two phases.** Phase A gives each live app setup items (done, missing, stale) and one chat nudge. Phase B adds measures, weights, a nightly score and a Setup health page.
2. **One seam.** The items ride `setup_status` (OB-1a) and the `setup` field of the shell manifest (PZ-18). The nudge rides the personalization interview. No second registry and no second budget.
3. **One budget.** All unprompted setup questions share the limits of D-PZ-13 with the interview. The limits are one a day across all apps and 14 days after a dismiss. "Do not ask again" stops an item for good.
4. **A check reads counts and settings, never content.** A member sees the member checks. An admin also sees the org checks and the adoption counts.
5. **A check with no data waits.** No column is invented. A check that cannot run is out of the score.
6. **"Not for us"** takes a check out of the nudges and the score. A member marks member checks, and an admin marks org checks.
7. **The nudge state lives in the `setup` key of `user_settings.my_day_prefs`** (`specs/onboarding.md` §7.2), beside the item state. No new table. The profile does not hold it, so the `learning` switch does not stop a nudge (Q8).

**Re-check this number at merge.** The first merge wins a D-number. A scan of `origin/*` and the worktrees on 2026-11-08 found D195 as the highest, so D196 was free.

Fence: the planned tests of `specs/personalization.md` §18.11. Each rule is advisory (R7) until its slice builds.

### D197 — Approvals have one named approver, the intake form is for members only, and Projects has no timer: the three answers of LP-0 (2026-11-08)

Owner decision, 2026-11-08 at 15:02 UTC, on Metorite task 987 (LP-0). The owner chose "Accept all three recommendations". The options are in `specs/project_management_app.md` §14.5 (two questions) and §14.6 (the timer note). It changes no other rule.

1. **Approvals (LP-7, task 994).** Option A. The project lead sets one named approver per gate, and one approval is enough. Reject sends the task back to the status it left, with a required reason. Each decision writes an audit row. An agent can ask for an approval and can never approve. LP-7 can plan its migration, and the phase gates of WM-2 (task 981) can build on it.
2. **Public intake form (LP-8, task 995, D-PM-14).** Option A, members only. LP-8 ships the internal form and the project intake address. No anonymous write route exists. The posture of D-PM-14 stays.
3. **Timer.** Projects has no timer. Time spent stays a typed field. D77 does not name a timer, so this decision is the record that refuses one.

**Re-check this number at merge.** The first merge wins a D-number. D196 is held by branch `mt-e634d840-sh0-setup-health`. No branch or worktree held D197 when this record was written.

Fence: none new. Names in this record resolve under `tests/unit/test_doc_names_resolve.py`. The tests of LP-7 and LP-8 in `specs/project_management_app.md` §14.2 bind their rules. Until those slices land, the rules are advisory (R7).

### D199 — The app project is the workstream, a member sees Goal, Epic and Task, and the roadmap is a view of ranked Goals (2026-11-08)

The owner accepted the recommendation of the plan audit session on 2026-11-08, in chat: "go ahead with your recommendation". The owner's rule: "There shouldn't be too many terms that confuse people, and it should be obvious how best to organize a project." Metorite: task 2309. The context is on WM-5 (task 984) and on the build order LIN (task 2301).

1. **The app project is the workstream.** D190.9 stands. A lane (L1 to L8) is who does the work, not a level of the plan. This amends D195 Q9. The lane rules add no planning level.
2. **A member sees three words: Goal, Epic and Task.** D195 Q4 keeps its order. "Slice" stays in specs and agent text, and a member sees "task".
3. **The roadmap is a view, not a record.** It shows the Goals of a space in rank order, each with live progress from its epics in any project. The roadmap adds no initiative object and no milestone object. Milestones and phase gates stay inside the plan-driven preset (WM-2, task 981).
4. **Workstream and Cycle stay hidden** unless a project picks a style that uses them (D195.1).
5. **A space-level Goal takes epics from any project** (SW-21, task 352). Goals carry a rank, because M2 has no date (D190.2) and a date alone cannot order the roadmap.
6. **One epic serves one Goal.** An epic whose tasks span several milestones splits by Goal when the board is reorganized (SOT-14, task 2273).

**What D199 amends.** D195 Q9, and nothing else.

**Re-check this number at merge.** The first merge wins a D-number. On 2026-11-08, branch `mt-e634d840-sh0-setup-health` held D196, and the box worktree `wt-civ23-box-runners` held D198.

Fence: none new. Names in this record resolve under `tests/unit/test_doc_names_resolve.py`. The rules stay advisory until WM-5, SW-21 and WM-2 build their tests (R7).

⚠️ *Amended by D240 (2026-11-30): a Goal may hold measures, have a period and belong to a team. Point 2 still refuses a check-in record.*

⚠️ *Points 2 and 3 amended by D285 (2026-12-29): a member sees Goal, Milestone and Task, and a milestone is for each project.*

### D200 — A small, low-risk screen change merges after the captures, and the owner reviews it afterwards (2026-11-08)

Owner directive, 2026-11-08, in chat. Metorite: task 2310. It amends D145 for one class of slice. D145 stays the default.

```text
"let small, low-risk screen changes merge with only the screenshots, and review them afterwards."
```

1. **A slice qualifies when all of these hold.** The slice is tier LOW or STANDARD. It is a small change on an existing screen, such as one new field or control, one line of text or a count, or a layout fix. A larger change also qualifies when the whole visible change sits behind a flag that is off by default.
2. **A slice does not qualify in these cases.** A HIGH slice. A new page, screen, tab, navigation entry or flow. A change to what every member sees by default, with no flag. Any change that touches money or identity, or that sends to a person. When in doubt, preview first (D145).
3. **Everything else stays.** The slice still needs the four captures and the `Visual review:` line, the independent verifier, and the full gates. The only skipped step is the wait for the owner's approval before the merge.
4. **After the merge,** the agent posts the captures on the task and calls `ask_on_task` with two options, "Looks right" and "Change it". A "Change it" becomes a follow-up task under the same epic. The task closes when the pull request merges. The question stays open on the run until the owner answers.
5. **Who judges "small".** The coordinator and the verifier judge it. The pull request body states why the slice qualifies.

Fence: `tests/unit/test_loop_local_first.py` pins D200 in `CLAUDE.md`, `next-ticket.md` and `engineering_practice.md` §1.3. The judgement of "small" is advisory (R7).

### D201 — GitHub Actions light jobs run on the box's own runners, with a safety design (2026-11-08)

Owner decision, 2026-11-08, in chat. Metorite: task 2304 (CIV-23). It reverses the non-goal "no GitHub self-hosted runner" of `specs/ci_velocity.md` §2. It changes no other rule.

1. **What runs on the box.** The light jobs of `pr-check.yml`: lint, migrations, frontend, caddy and the secret scan. The unit shard job (`test`) stays on `ubuntu-24.04`, because it ran over 40 minutes on the box against 14 on GitHub (measured 2026-11-08, quiet box, tmpfs database). `e2e` and `backup-restore` stay there too.
2. **The label.** The runners carry only the label `metorite-box`. They carry no default label, and no job uses `self-hosted`.
3. **The switch.** The variable `USE_BOX_RUNNERS` set to `1` turns it on. Any other value sends the job to `ubuntu-24.04`.
4. **No fork code on the box.** The `runs-on` test routes a fork PR to `ubuntu-24.04`, but it is not the control: a fork PR carries its own workflow file. The control is the repository setting `fork-pr-contributor-approval = all_external_contributors`. A maintainer must not approve a fork run that touches `.github/`. No test pins the setting, so this rule is advisory (R7).
5. **The runner user.** User `ghrunner` has no sudo, is not in the docker group, and has a home with mode 750. Its Docker is rootless. Runners `metorite-box-1` to `-4` (more may register) run as capped systemd user services (6 GB and 4 CPUs each).
6. **No sudo in a job.** A step that needs `sudo` or `apt-get` runs only when `runner.environment == 'github-hosted'`. The owner of the box installs each tool that a job needs.
7. **Service containers.** The box runners share one Docker daemon. The Postgres containers publish to a host port that Docker picks. A step writes the database URLs from that port.

Fence: `tests/unit/test_box_runner_routing.py`. **Re-check this number at merge.** The first merge wins a D-number. Branches held D198 to D200 when task 2304 wrote this record.

### D202 — AI Studio is a full web IDE inside Metorite: blocks first, code files first-class, one UI kit, a sandbox per organization and per person, and the new blocks (2026-11-08)

Owner directives of 2026-11-08, in chat, and the owner's answers in Metorite on tasks 2326 and 2327. Owner spec: `specs/ai_studio.md` §0, §2.2, §5.1, §5.4, §6.3, §6.5, §11.2, §14, §15, §19.10 and §20.1, and the row PKG-14c of `specs/package_host.md`. Board: **WS-STU**. Metorite: task 2326, task 2327 and epic 491.

**It keeps D193, and refines it. It amends one line of D146.1, by the owner's choice 4 on task 2326 (the end of this record says how). It reopens no other decision.** All dates are UTC.

```text
"The app studio should function like a full blown web IDE, with guardrails and
connectors that fit it within the Metorite ecosystem. I should be able to reuse
elements that are already used across Metorite like the kanban boards, list
views, tabbed views etc so that we don't need to rebuild these elements from
scratch. Similar the UI/UX feel, rules etc. We should be able to extend
functionality for installing custom modules, libraries, packages etc as and
when needed. Need to be careful about how the sandbox for all this works taking
into account the organisation and people within the organisation."
                                                          (chat, 2026-11-08)

"the main usecase is that when a company needs to build custom apps to extend
the functionality of metorite to adapt it with their own organisation"
                                                          (chat, 2026-11-08)

"Overall goal is to have standard apps like CRM, projects, finance module,
etc., that are common for all organizations, but be able to extend Metorite by
making custom applications and also customizing the core apps to completely
fit hand in glove with existing organizations. Ensure that the app creator is
able to do something like that."                          (chat, 2026-11-08)

"Accept all four"   (Metorite, task 2326, 2026-11-08 18:25 UTC: choices 1 to 4)
"looks good"        (chat, 2026-11-08: the use-case brainstorm)
"Accept all four"   (Metorite, task 2326, 2026-11-08 19:04 UTC: questions A to D)
"Finance and HR we will build later."                     (chat, 2026-11-08)
"Accept all six"    (Metorite, task 2327, 2026-11-08 19:04 UTC)
"go ahead with your recommendations"  (chat, 2026-11-08: questions 7 to 9 of task 2327)
"would also be good to have git."                         (chat, 2026-11-08)
"I like your ideas for Git, we should do that. If we are developing a Studio
app in VS Code, then we need to ensure that there is a proper
scaffolding/connection/harness to ensure that it properly is compatible with
AI Studio."                                               (chat, 2026-11-08)
```

1. **One IDE: blocks first, code files first-class (choice 1).** The IDE of D193 gets a Files branch beside Data, Views and Rules. Each file is TypeScript or TSX, with type hints for the UI kit and the door. The IDE adds a preview that reloads on save, a console, a test panel, a package panel and version history. Mira uses blocks first, and writes code only where no block fits. The four layers of D146.1 stay.
2. **A Metorite UI kit inside the code frame (choice 2).** The code frame gets the same Board, Table, List, Tabs, Form, Detail and chart components as the app. They come from the same source, use the same tokens and carry TypeScript types. Data moves only through the door.
3. **A sandbox per organization and per person (choice 3).**
   - No org shares a run with another org. Metorite stores a package layer once only when its hash is the same. The layer counts against the cap of each org that uses it.
   - Each org owns its secrets, connectors, credits and caps. An admin stops all code of the org with one switch.
   - Writing code is off by default. An admin turns it on for a group (a `group:<slug>` grant, D12). Every Studio member still builds with blocks. **Amended by D258 (2026-12-07):** for an org on `STUDIO_CODE_OPEN_ORGS`, each holder of `feature:studio` writes code until an admin restricts it.
   - A holder of `studio:publish` approves each version and each package list.
   - Code reads and writes with the rights of the viewer, never of the author.
   - A restricted field never enters a sandbox, unless a reviewer approves it.
   - A run with no viewer runs as one named member (B6).
4. **Custom screens first, before SBX-9 (choice 4).** Screen code runs in the viewer's browser, in a locked frame with no network. The screen path comes first, with the standard set: React, the UI kit, the icons and three.js. Packages and server code come after SBX-9. **The condition:** a spike (L3) must first prove that the TS and TSX compile runs in the browser. The reason: member code stays off the production box (D127.2). If it cannot, all code waits for SBX-9.
5. **The answers to the brainstorm (2026-11-08).**
   - People outside the org stay in Group O (§20). No portal accounts.
   - Offline capture comes in wave 2, for forms and guided steps only.
   - Record history and the version lock come in wave 1, and formal e-signatures in wave 2.
   - The first three templates are an assembly guide (Fracktal, customer zero), a shipment tracker and a field site survey.
6. **More asks of 2026-11-08.** The owner also asked for four more things. They are three.js components, generated images once the image tier exists (task 1406), and Mira inside each app. The fourth is photos or video that turn into a process. Each one is a block or an action of §14. Generated images wait on task 1406.
7. **Core apps, fitted and extended (questions A to D of task 2326).** Core apps serve every org. Packages fit them to one org through `package_host.md` §8, and custom apps are Studio packages. All three layers share one door, one look and one channel layer.
   - **A.** When Metorite builds Finance and HR, they are first-party Studio packages. The owner put Finance and HR later, so no slice exists for them now. The HR rows B18, I7 and K10 stay in Backlog, marked later.
   - **B.** An org may rename record kinds and stages, as display labels in an overlay. The data and the APIs keep one name (STU-H4).
   - **C.** An org uses its own domain and its own WhatsApp number first. Metorite gives a sender subdomain for notices only, as a fallback, and no shared WhatsApp number (O21).
   - **D.** A package may add save rules to a core app, through one save-rule seam in each core app. The rules use the closed Studio grammar, only refuse a save, and ship dark (C26).
8. **The clinic answers (task 2327: the six choices, and questions 7 to 9).**
   - The clinic app is a template of group K (K9). It runs on sample data until WS-37 and a lawyer clear real patients (D174.6).
   - The AI scribe, summaries and code suggestions run only with the consent of the patient, an admin opening (D174.6) and the acceptance of a clinician. No AI diagnosis from images.
   - The ABDM registration comes later, when the first clinic asks. Each clinical field maps to FHIR from now.
   - Code lists: ICD-10 after a check of the WHO terms, and LOINC, first. SNOMED CT after the NRCeS affiliate licence. No CPT.
   - Metorite hosts health data in India, with a residency flag for each org (J10).
   - Each clinic keeps its own drug list, with no interaction check.
   - Automatic replies to people outside the org follow the four rules of O18.
   - Booking by email runs on the shared mailbox (task 733, O17).
   - Payments use Razorpay on the account of each clinic (O10), and prepay is a setting for each service. The owner approves the first live payment link.
9. **Git in the IDE (2026-11-08).** The IDE gets a full save history with revisions (G17), and named drafts as branches (G18). An optional two-way sync joins a folder in the GitHub repository of the org (G19). A push never publishes by itself, and the token never reaches a sandbox.
10. **Building outside Metorite (2026-11-08).** An app that a member builds in VS Code is the same package as one built in Studio. It has one manifest format, one validator, one build and one review. A scaffold, an SDK, a CLI and an AI harness keep it compatible, and add no second seam. The CLI calls the server for each check, and has no publish. Metorite accepts source only, and never a bundle that a laptop built. `ai_studio.md` §6.5 and G20 to G27 hold the design.

**How D202 reads earlier decisions.**

- **The layers of D146.1** stay. **D202 amends one line of D146.1, by the owner's choice 4 on task 2326.** D146.1 said that "a member-authored logic module and the code block run only on the off-box sandbox (D127.2)". Now member code runs only in the off-box sandbox (server code) or in the viewer's browser (screens). D127.2 means off the production box. A member logic module still waits for SBX-9.
- **The IDE of D193** keeps its route, its layout and the one dock. The Explorer gains Files, and the centre gains the code tools of item 1 and the git parts of item 9.
- **The access model of D180** holds. A group carries no permission (D180.4), and Studio adds no new permission (D180.5). So the code right of item 3 is a Studio setting, not a permission. It is a list of D12 grants that J7 stores and the Studio routes read.
- **The health rule of D174.6** holds. Each clinical field stays restricted, and the AI reads one only after an admin opened it.

The owner confirmed both wordings on task 2326, 2026-11-08 19:54 UTC.

**Re-check this number at merge.** The first merge wins a D-number. On 2026-11-08, main held D200, and the branch `civ23-box-runners` held D201.

Fence: each rule of `ai_studio.md` §19.10 names its fence, and each rule stays advisory until its slice builds that fence (R7). The four rules of O18 name theirs. `tests/unit/test_decision_ids.py` fails when two D202 entries merge.

### D203 — The browser suite runs on a PR only when it changes the frontend, and every night on main (2026-11-08)

Owner decision, 2026-11-08, in chat: "i approve". Metorite: task 2316 (CIV-24). It narrows D-PM-21 for pull requests. No test is deleted.

1. **A PR.** The suite `e2e` runs only when the diff touches `workbench/control_plane/`. A change to CI alone (`.github/`) no longer forces it. Known gap, advisory (R7): a PR that edits only the steps of the `e2e` job in `pr-check.yml` skips the suite. The next frontend PR shows the break. The job still runs when `changes` fails.
2. **The night.** `e2e-nightly.yml` runs every spec of the `ci` project at 00:30 UTC on main, in three shards. It also takes `workflow_dispatch`. It uses the box runners only from main and only when `USE_BOX_RUNNERS` is `1`, one shard at a time, because each shard binds port 3101. This amends D201 item 1: the nightly `e2e` is the one heavy job on the box. A red night is a red-on-main finding for lane-ci.
3. **The register.** The nightly uses the same `ci` project and the same quarantine as the PR gate.

Fence: `workbench/control_plane/src/lib/e2eGate.test.ts` and `tests/unit/test_box_runner_routing.py`. **Re-check this number at merge.**

### D204 — The planning decisions of 2026-11-09 for Projects and MCP (2026-11-09)

The owner decided points 1 to 6 in chat on 2026-11-09. The project manager proposes points 7 and 8 in this pull request. Proposed, owner review in this pull request. Metorite: task 2518 and program plan task 2546.

1. **Queue order.** The queue puts work in flight first. Then it orders by the critical path, least slack first. Then it orders by priority (task 1914).
2. **A lane serves one app project.** The cross-project order is a separate read (tasks 1913 and 2508).
3. **Projects reach the MCP through the app-door manifest** (task 2520).
4. **A Goal is a task type with a rank.** Epics link to a Goal from any project (tasks 984, 352 and 2528).
5. **The member view of agents folds into the Fleet panel.** The rest of WS-AGA is parked (tasks 1884 and 2103).
6. **The agent write cap is 250 writes in 600 seconds.** The owner set it on 2026-11-09. A two-counter design is in task 2541.
7. **The agent kit is neutral and holds no secret.** Company rules go through guidance (epic 2547).
8. **Teams are groups.** There is no team object (epic 2530). D87 stands.
9. **The seat tiers are final** (owner, 2026-11-10). The D152 tiers with base pricing replace the flat ₹500 seat, as D190.3 says. Until PLN-0 merges, the code still sells the flat seat. Build the tiers (epic WS-PLN, Billing project).
10. **A dependency across projects gets a hand-off on both sides** (owner, 2026-11-10). The task that gives work and the task that needs it each hold a `Hand-off` comment with the other task number. `orchestration_playbook.md` section 6b owns the form.
11. **Aroh is not a separate app** (owner, 2026-11-10). Metorite is the one platform and the Operator Console manages it. Task 2611 removes the Aroh seat kind and the Aroh switch from the Console.

**What D204 amends.** D195 Q9 only, as D199 did. Points 9 and 11 confirm D190.3 and D152 and change no earlier decision.

Fence: none new. The rules stay advisory until the slices name their tests (R7).

### D205 — The product shape: Metorite is one company OS built from reusable blocks, and a company adapts it (2026-11-11)

The owner decided points 1 to 4 in chat on 2026-11-10. The owner approved points 5 to 10 on 2026-11-11, in decision pack task 2816. Metorite: replan task 2518.

1. **`specs/building_blocks.md` is the product shape** and the contract of the seams. A vertical is a preset over the core blocks. An agent extends a seam and never adds a parallel one.
2. **Booking is in scope** (epic task 2675). A guest sees free slots and never a calendar view. Rooms stay out. Metorite's own mail sender stays off. This narrows `calendar_events_reminders.md` §12 for booking only. The Studio Bookings block (O11) uses the same booking API.
3. **WhatsApp is bots** (epic task 2650). The inbox and ingest direction of `whatsapp_message_manager.md` is on hold.
4. **The CRM becomes complete** (epics 2732 and 2790). Quotes are in scope, which reverses the non-goal in `crm_app.md`.
5. A CRM custom object is a Studio object.
6. A bot is an install that acts as a `run_as` member. D140.2 stands.
7. The CRM product catalog owns product and price.
8. A WhatsApp bot runs as a Studio package on O6 to O8. WS-WB is the product layer.
9. An app manifest also declares MCP resources and prompts. The MCP keeps its four tools (D136.2).
10. The publish audience (`internal`, `customer-safe`, `public`) is a page property. It narrows and never widens D12.

**Ids (R2).** CX and CH were taken, so the CRM epics use CRX-n and SLH-n. WS-CM means Console and Money, so the mirror epic is WS-MIR with MIR-n. The two web rows of `hardening_backlog.md` become WEBH-1 and WEBH-2.

**What D205 amends.** D138 §12 for booking only (point 2), D115 for the direction of WhatsApp (point 3), and the quote non-goal of `crm_app.md` (point 4).

Fence: `tests/unit/test_doc_names_resolve.py` for the new spec name. The seam rules of `specs/building_blocks.md` §6.2 name their fences. The rest stays advisory (R7).

### D206 — The decisions of the epics of 2026-11-10 (2026-11-11)

The owner approved each recommendation of decision pack task 2816 on 2026-11-11. The epic task of each point holds the detail.

1. **WhatsApp bots (epic task 2650).** No unofficial driver for existing office groups. Group bots only for an organization with an Official Business Account. A person reads the live Business Solution Terms (section 4.7) before launch (WB-12). Bots count in the seat tiers through AI credits only (WB-21).
2. **Booking (epic task 2675).** A bookable host is a member with a seat, and a guest is free. The cancellation and refund policy is a setting of the organization, with a safe default. A payment goes to the organization's own Razorpay account. Metorite holds no money and takes no cut (D174.3).
3. **Knowledge (epic task 2713).** Each project and epic gets a home article on first open, and a task does not. Video comes by link or embed first, and upload with a size cap later. All agent content lands as a draft. The project owner or the space steward reviews it.
4. **CRM complete (epic task 2732).** E-sign starts as an accept link, and an Indian eSign provider comes later. The forecast uses explainable math, not machine learning. Rules run at stage exit, not as mandatory fields at creation. Parts of the CRM items deleted on 2026-11-10 come back (renewals, the automation half of M14, enrichment, the thank-you mail of a form, the digest toggle). One workflow engine serves CRM rules, Studio and automation. Tier packaging (CRX-30): the core CRM is in every tier, forecast and workflows start at the second tier, and the mirror, the MCP and agents are metered in credits. The first telephony provider stays open until a check of the provider terms.
5. **CRM mirror (epic task 2790).** An own thin connector SDK first. Self-hosted Nango only for OAuth, after a licence review. A mirror is the default, and it reads only. Two-way sync is opt-in, with a source of truth for each field. The connector order is HubSpot, Pipedrive and Salesforce, with a file source for any other CRM.

**Still the owner's acts (task 2816, section F):** the CRM pilot organization, the owner and date of the Zoho cutover run (tasks 806 and 803), the owners of the first slices, the grants renewal (task 2580), and the marketplace listings (MIR-13).

Fence: none new. Each slice names its test (R7).

### D207 — The app marketplace, the operations apps, and one capability set for every app (2026-11-11)

The owner approved every recommendation of decision pack task 2852 in chat on 2026-11-11, and added points 7 and 8 in the same message.

1. **A staged marketplace (MKT-Q1).** Stage 1 is first-party apps that Metorite reviews and publishes. Stage 2 is a private catalog for an organization's own apps. Each install runs inside its own organization, so D187 holds. This amends the marketplace ban of `package_host.md` and `ai_studio.md` for stages 1 and 2.
2. **First-party and private apps are free inside the seat (MKT-Q2).** They spend AI credits. STU-Q7 stays.
3. **Third-party publishers and paid apps wait (MKT-Q3)** for a later decision on review, the sandbox SBX-9 and commerce.
4. **An installed app is a versioned base plus a customer overlay (MKT-Q4).** An upgrade is a three-way merge. A clash pauses only that one part.
5. **Operational accounting, not a statutory ledger (OPS-Q1).** Receivables, payables, cost and margin, stock valuation, and GST-correct invoices and challans. A voucher export goes to Tally Prime and then Zoho Books. An e-invoice or an e-way bill through a licensed GSP stays behind a flag that is off.
6. **An item is the CRM catalog product with a stock facet (OPS-Q2).** Fracktal Works is the pilot, with inventory, procurement, BOM and production first (OPS-Q3).
7. **Standard apps.** Metorite ships MRP, inventory, procurement, production, maintenance, costing and the other operations and ERP apps as standard apps. An organization turns a standard app on from Apps, with no marketplace step, and customizes it with the same overlay (point 4). A standard app takes updates through the same merge.
8. **One capability set.** A marketplace app and a standard app have the same capabilities. Both use the same manifest, the same building blocks, the same door classes and the same chat, MCP and harness points. A standard app gets no private API, table or hook that a package cannot use. A need that only a standard app has becomes a contribution point for every app.

Fence: `tests/unit/test_app_capability_parity.py` (new, task of WS-MKT) proves that each standard app installs through the package path and uses no capability outside the manifest. Until it exists, point 8 is advisory (R7).

Re-check this number at merge. The first merge wins a D-number.

### D208 — A Projects act with no typed MCP tool reaches the MCP through the app door (2026-11-11)

The owner chose option (b) in chat on 2026-11-09 (Metorite tasks 2520 and 2521). MCP-G24 records it. `external_agent_access.md` §19.16 holds the design.

1. **One path for the rest of Projects.** A Projects act that no typed tool serves reaches the MCP through the app door of §19 (D136.2). Nobody builds one typed tool for each act. The typed tools of §9 stay, and `MCP_ROUTES` stays their allowlist (§19.3).
2. **The door table, and an exception to AD-1 and D136.1.** `acb_common/app_manifests/projects.py` holds one row for each of the 215 routes of the Projects chat manifest. Each row has the class and the chat tool of its chat row. It adds an `op` or an `off_door` reason (AD-2). `acb_common` cannot import `skill_projects`, so the table repeats the 215 pairs. That is a second list, so D208 amends AD-1 and D136.1 for Projects. The exception ends when MCP-G24c moves the chat manifest into `acb_common`. Until then, the fence holds the pairs, the class and the tool equal, row for row.
   **The exception ended on 2026-12-09 (MCP-G24c, task 2861, branch `mcp-g24c-one-manifest-mt-16bfad03`).** `PROJECTS_DOOR.routes` is now the one Projects route table, with 252 rows. `skill_projects.manifest.MANIFEST` is the same tuple object, as Knowledge does. A new Projects route needs one row, in `app_manifests/projects.py`. `test_projects_door_coverage.py::test_the_chat_manifest_is_the_door_table` fails when the chat table is another object, or `skill_projects` builds a `Route(`.
3. **No pair is in both sets (AD-3).** A row whose route is in `MCP_ROUTES` names no op. It says that a typed tool serves it.
4. **The first acts.** Cycles and saved views get 11 door ops. Status editing and template apply stay off the door until MCP-G24b, the registration slice. The chat client holds guards that their routes lack (§19.16). Import stays class X, because its routes need `admin:access:manage` (§19.11). Goals and teams have no route. A goal object is later work (task 977), and a team is a filter (D87).
5. **The approval path.** Each class B or C op asks the member for each call (§19.5, D124.2). No op is a proposal, and no op sends. No op writes a grant, answers for a person, or reaches another person. No op deletes a record for good. Two ops delete the link row of a task in an open cycle, and the task stays.
6. **Dark.** The table is not in `app_manifests.APPS`, so the door serves no Projects op. MCP-G24b registers it, after MCP-P1b-2 builds the spend. Until then, the table needs no flag.

Fence: `tests/unit/test_projects_door_coverage.py`. MCP-G25 adds `tests/unit/test_mcp_projects_parity.py` on the same table.

Re-check this number at merge. The first merge wins a D-number.

### D209 — The write cap of an agent connection counts calls and rows (2026-11-11)

The replan of 2026-11-09 (Metorite tasks 2518 and 2546) specified two counters for the write cap. Task 2541 point 6 holds them, and MCP-G28a builds them. `external_agent_access.md` §9.2, "The write limit", holds the design.

1. **Two counters, per connection.** The call counter reads `AGENT_WRITE_CAP`, default 120. The row counter reads the new setting `AGENT_WRITE_ROW_CAP`, default 5000. Both use the window `AGENT_WRITE_WINDOW_S`, default 600 seconds.
2. **The cost.** A single write costs 1 call and 1 row. A batch of 50 rows costs 1 call and 50 rows. So a plain single-write agent meets the same limit as before.
3. **The edge signs the batch key.** The edge mints one key for each call of `update_tasks`, and each item signs it in as `X-Agent-Batch` (§10.1). Branch 0 takes the key only from that signed header, and only on a write. This adds one optional line to the one canonical string, as SW-7 did.
4. **One number for the rows of a call.** Each further 50 rows of one key cost one more call. The 50 is `agent_oauth.WRITE_ROWS_PER_CALL`, and `tools.MAX_BULK_UPDATES` is that value. No second number exists.
5. **The refusal.** Each counter answers 429 with its own detail and `Retry-After`. The text of the edge names the counter and holds `retry_after` (task 844).
6. **Not in D209.** The batch path, the approved bulk job, the queued answer and the key of a call stay later slices of MCP-G28.

Fence: `tests/unit/test_mcp_write_limit.py`. `tests/unit/test_tenant_request_binding.py` pins the digest of branch 0 and the one new header.

Re-check this number at merge. The first merge wins a D-number.

### D210 — Sound cues: a few tasteful sounds for the moments that matter (2026-11-11)

The owner asked in chat on 2026-11-11 for tasteful sound effects. The clear chimes are for an email sent or received, the agent with something for me, a new item in My Day, and a reminder. The owner's standing word applies to the details: the product manager's recommendation, when it fits the philosophy. Epic: task 2862 (WS-SND, project My Day).

1. **Sound is a delivery of the Signals and delivery block** (`building_blocks.md` §2). It is not a new seam. One player, `src/lib/shell/sound.ts`, plays every cue. No app plays its own sound, as no app has its own palette.
2. **Six cues of one family.** `sent`: my email or message left. `arrived`: an important email or a hand-over came in. `agent`: the assistant or an agent run needs me, or finished a long job. `my_day`: a new card in My Day. `reminder`: a reminder is due. `done`: I finished a task. A cue is shorter than 0.6 seconds, and `reminder` is at most 1.2 seconds. All cues have one loudness. No cue plays for an error.
3. **Rare by rule.** Cues inside 2 seconds merge into one. A kind plays at most once each 30 seconds, except `reminder`. Only one open tab plays. No cue plays when a page loads. `arrived` plays only for a message in the important group, never for bulk mail.
4. **The member controls it.** Settings → Notifications → Sounds holds one switch, a volume, a switch for each cue and a Play button for each. The same settings work from chat (D109). The values are a new `sounds` key of `user_settings.my_day_prefs`. No new table. The defaults are on, at volume 40, with `done` off.
5. **Quiet hours and Focus.** Outside the work hours and during a Focus session, only `reminder` plays. A kind that the member muted makes no sound. The quiet hours are those of `proactive_reach.md` §6.1.
6. **One sound for one event.** With a visible tab, the push worker gives the event to the tab and shows the notification with no sound. With no visible tab, the phone or the computer plays its own notification sound. Web push cannot carry a custom sound.
7. **Never sound alone.** Every cue has a visual pair: a card, a badge or a toast.
8. **Apps (D207.8).** A Studio, standard or marketplace app gets a cue through a signal kind in its manifest. The cue follows the reach class of the kind. An app brings no sound file.
9. **The sound set** is a small set of files, CC0 or commissioned, with the licence on record. The owner listens to the set and approves it before the first merge (SND-1).
10. **Ship dark.** `NEXT_PUBLIC_SOUND_CUES`, default OFF. The flip comes after SND-2, so that a member can turn the sounds off before the first one plays.

Fence: `src/lib/shell/sound.test.ts` (the rules of points 3 and 5) and `src/lib/shell/soundSeam.test.ts` (no `new Audio(` or `AudioContext` outside the player, the voice code and the recorder). Both land with SND-1 (task 2865). Until then, point 1 is advisory (R7).

Re-check this number at merge. On 2026-11-11, open branches hold D208 and D209.

### D211 — Plan by the gratification ladder: each stage ends in a win that a person sees and uses (2026-11-11)

The owner said in chat on 2026-11-11: prioritize in stages that give the most gratification as the features evolve. Do not plan only by the critical path. Show quick wins first, as a minimum viable product, and grow from there. This is the default philosophy of the Metorite project system and of its harnesses. Any planning in Metorite, or by an agent that connects to Metorite, follows it. Task 2885 holds the replan.

1. **The rule is the gratification ladder** of `orchestration_playbook.md` §6d. A plan is a set of rungs. Each rung ends in a demo that a person sees and uses on production.
2. **Rung 1 is the smallest path that works end to end.** Start from what is live. Order the rungs by visible value for the effort.
3. **A foundation rides with the rung that needs it.** No rung ships only plumbing.
4. **Rung 0 outranks the ladder.** Rung 0 is a security leak, data loss, a broken live feature, or an owner gate with a date.
5. **On the board.** Each rung has one demo task with the tag `Demo`. Each slice has a `Rung N` tag and a blocks link to its demo task. Each delegation brief names its ladder.
6. **The order of work.** Take the lowest open rung first, then the least slack to that rung's demo, then the priority. This changes the queue order of 2026-11-09 (the critical path by least slack). The product follows when LAD-4 (task 2891) ships. Until then, agents apply the order by hand.
7. **The product default.** The playbook (LAD-1, task 2888), the Projects planning AI (LAD-2) and `get_plan` (LAD-3) teach and show the ladder. The text of the playbook stays neutral, as §4 of the playbook spec says. Epic: task 2887 (WS-LAD).
8. **The program order.** AI Studio and the MCP climb first. Every other app project then gets its own ladder. The milestones M0 to M4 stay as the company's dates.
9. **The default, not the only way** (owner, in chat, 2026-11-11). The owner asked that the project system defaults to the ladder and stays flexible for other ways of planning. So the ladder is one block of the work-style catalogue of D195 (`project_management_app.md` §13.1 rule 7).
   - The ladder is on by default in Flow, Sprints or Cycles, Shape Up and Personal. It is off by default in Plan-driven, which keeps milestones, phase gates and the critical path.
   - A project owner can switch it for one project. An org admin sets the default for new projects (LAD-5, task 2942).
   - A person can ask for another way at any time. The agent then plans in that way and says what changes.
   - Point 6 applies where the ladder is on. Where it is off, the order of the style applies, which for Plan-driven is D195.6 (the least slack on the critical path).
   - HathiLabs keeps the ladder on for its own projects.

Fence: `tests/unit/test_playbook_ladder.py` (LAD-1, task 2888) fences the playbook half (R7). R10 in §1 carries the rule to specs, and that half is advisory.

Re-check this number at merge. The first merge wins a D-number.

### D212 — How I work: Metorite records the member's own acts, counts habits, and suggests the usual act (2026-11-11)

The owner asked in chat on 2026-11-11 for one place that holds how the member writes and how the member acts. Drafts, suggestions and decisions read it. The owner accepted the six defaults of `personalization.md` §19.12 the same day, in chat: "go ahead with your recommendations for the open questions and close them." Epic: task 2876.

1. **D-PZ-47. The act record.** Metorite records the member's own acts with no subject and no body (`member_action`, §19.4). It follows the learning switch, and it ships dark behind `MEMBER_ACTIONS_ORGS`.
2. **D-PZ-48. No act by itself.** A habit makes a suggestion and never acts. An automatic act exists only as an email rule that the member approved on a card.
3. **D-PZ-49. One page.** "How I work" in Settings shows the style, the voice and the habits. The writing-style section of the Email app becomes a view of the member voice. No second store of the voice exists.
4. **D-PZ-50. The consent wording.** PZ-12 drafts the wording of D-PZ-10, and the owner reads it before PZ-12 merges (§12.8).
5. **D-PZ-51. Retention.** An act row lives 180 days.
6. **D-PZ-52. A habit.** It needs 3 acts or more, and a share of 70% or more, in 90 days.

The voice half stays D110 (PZ-12, PZ-13). D-EM-18 stands: the learner reads one mailbox at a time (Q-MM-1). Fence: the tests of §19.10 land with MM-1 to MM-3. Until then the rules are advisory (R7).

Re-check this number at merge. The first merge wins a D-number.
### D188 — The My Day command centre: capture, plan, start, focus and close from one page (2026-11-07)
Owner answer on Metorite task 1946 ("Approve all eight recommendations"), 2026-11-07, and an addition in chat the same day. Owner spec: `specs/my_day_command_centre.md`. Board: **WS-MDC**. Metorite: epic 1946, tasks 1967 to 1978.
"My Day becomes the main operations command center dashboard for managing my day. I should be able to start work, do Pomodoro, capture tasks, etc., from just this one place." (2026-11-06)
"Ensure that you actually use the "Needs You" tabs because there are multiple sub-apps that might need you." (2026-11-07)
1. **D-MD-1 (MD-Q1).** My Day is the command centre: notice, plan, start, focus and close. Calendar keeps the week, the full grid and events. Projects keeps the structure. This amends `navigation_shell.md` §4.3.
2. **D-MD-2 (MD-Q2).** One rule for Today: the One Thing, the top 3, what is on today's calendar, and what is due or starts by today. Every surface reads one helper.
3. **D-MD-3 (MD-Q3).** A "today's focus" mark on a task. The cap is 3, and the member sets it from 1 to 10. The One Thing is one of them.
4. **D-MD-4 (MD-Q4).** My Day has the phases Plan, Do and Close. Plan lasts until the day starts. Close starts after 17:30 or on request. A switch lets the member pick.
5. **D-MD-5 (MD-Q5).** A new table of focus sessions, one row for each session. It is private to the member and scoped to the organization. Only the member sees their own minutes.
6. **D-MD-6 (MD-Q6).** Focus on a company task in a To do lane moves it to In progress, with Undo. "Done" in the check-in closes it there.
7. **D-MD-7 (MD-Q7).** A capture goes to the Inbox. A named time also makes a block or a reminder, and the toast offers Undo.
8. **D-MD-8 (MD-Q8).** On a phone, My Day is one column: the running session, capture and Ask at the thumb, today's plan, then what needs you.
9. **D-MD-9 (owner addition).** "Needs you" on My Day has one tab for each app that can need the member, each with its count.
This amends `navigation_shell.md` §4.3, which gave My Day only the job Notice. D101, D170, D171 and D89 stand.
**Re-check this number at merge.** D186 and D187 were open then (both are on main now) on other branches when this record was written. The first merge wins a D-number.
Fence: named per slice in `specs/my_day_command_centre.md` §10. Advisory until each slice builds its test.

### D213 — A task row on My Day opens the task on My Day. It amends D101 point 2 (2026-11-09)

Owner request, 2026-11-09, in chat. Metorite: task 2469 (PK-1). Owning spec: **`specs/my_day_feed.md`** §11.5.

The owner wrote: "when I open any task card (say, for example, some task when AI needs me), it opens up the projects app itself, and I need to go back to My Day to look at the rest of my day. I think it would be nice to just have emails, tasks, or reminders, whatever, just appear in the card itself on My Day, so that I don't have to switch between apps."

1. **The context opens on My Day.** A plain click on a link to a task opens the task in a panel. The path stays `/`. A row's title and an act that is a link both open it, for example "Move to tomorrow". An act with its own button still runs in place. The panel draws the shared task card of Projects, and never a second task view. This amends D101 point 2 for each link to a task. "Needs more context" no longer sends the member to the owning app. The act test of `my_day_feed.md` §11.2 does not change.
2. **The member can always open the app.** D101 point 3 stays. The panel's header has "Open in Projects". Ctrl-click, Cmd-click and a middle click open the app in a new tab.
3. **Back closes the panel.** The URL holds the panel as `?peek=<kind>:<id>`, so a reload opens it again.
4. **Tasks first.** PK-1 opens tasks. Email (PK-2, task 2470) and reminders (PK-3, task 2471) add their kinds to the same registry, `lib/shell/myDayPeek.ts`.
5. **Dark first.** `NEXT_PUBLIC_MY_DAY_PEEK` turns it on, default OFF. Turning it on in production is the `enforcement-flip` act.

**What it amends.** `navigation_shell.md` §4.3, row "My Day": "A longer act opens the owning app". A link to a task, a row's or an act's, now opens the panel. An act with its own button runs in place, as before.

Fence: `workbench/control_plane/src/lib/shell/myDayPeek.test.ts`, `src/components/CardPanel.test.ts`, `src/app/projects/lib/useTaskById.test.ts` and `e2e/myday-peek.spec.ts`. `tests/unit/test_decision_ids.py` fails when two D213 entries merge. **Re-check this number at merge.** On 2026-11-09, main and every open branch held D203 at most.

### D214 — One-time workflows: wait for one event, run once to propose the record updates, then retire (2026-11-12)

The owner asked in chat on 2026-11-12: a workflow that runs only once. The example is an ask to a teammate about the quote of a sale. When the answer arrives, one run updates the CRM or the project, for that one answer. Epic: task 3010 (WS-OTW). Owner text: `workflows_app.md` §14.

1. **One engine.** "Once" is a property of a trigger of the workflow engine. It adds no scheduler, watcher or store.
2. **At most once.** One conditional update claims the trigger. Two matching events start one run, and a replay starts nothing. Then the trigger retires.
3. **The match grows by rung.** Rung 1 matches the answer to one person ask. Rung 2 matches a mail reply on one thread from the expected sender. A later rung matches any core-app event.
4. **The run proposes, and a person confirms** (D205 UX principle 5). The run is one Mira step. Each record write is a card in the asker's "Needs you". It runs in the asker's own session after the approval. A run makes no unattended write until a later decision allows auto-apply.
5. **One step from chat.** `ask_person` takes `on_answer`, so the ask and the trigger commit in one card.
6. **Nothing drops in silence.** At the expiry, the asker chooses Chase, Wait or Close.
7. **The rung 1 event binds its own org** from the bound session of the answer route. H-328 part (c) (task 856) stays the general fix.
8. **Ship dark.** `ONE_TIME_WORKFLOWS_ORGS`, default empty.
9. **The auto-archive** (owner, in chat, 2026-11-12). A one-time workflow archives itself when it ends: it ran, it closed at the expiry, or someone cancelled it. The workflow app has a read-only "Archived" view. Any workflow can be archived by hand, and an archived workflow never runs. Restore brings a normal workflow back as disabled. A one-time workflow offers "Ask again".
10. **Retention** (owner, in chat, 2026-11-12). A daily job of each org deletes the workflows that were archived longer ago than the org's period. The period is 30, 90, 180 or 365 days, or "Keep", and the default is 90 days. An audit row keeps the name, the owner, the dates and the outcome of each delete. The record changes of its runs stay. The owner or an admin can delete one at once.

Fence: each slice in `workflows_app.md` §14.7 names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D214 entries merge. **Re-check this number at merge.** On 2026-11-12, main held D213 at most, and no open branch held D214.

### D216 — Company content: Metorite files, reads and reuses what a member drops in the chat, in decks and reports (2026-11-12)

The owner asked in chat on 2026-11-12. A member drops decks, PDFs, documents and links in the chat. Metorite files each one, reads it, and reuses its text, images and logo in later decks and reports. Over time it knows the company better. Epic: task 3039 (WS-CON). Owner text: `company_context.md` §16.

1. **No new store.** A file is an artifact (D162). Text that people read is a Knowledge page, and an agent writes it only as a draft (D-KB-4). An image, a logo or a slide from a file is a derived artifact with the scope of its source.
2. **AI proposes, and a person confirms.** One card proposes the place of each upload: the chat only, Files, or Files and a Knowledge draft. With no answer, the file stays in the chat.
3. **Search and output stay one.** `search_company` finds the filed content. The one deck and report builder reuses it through `object:` references that code checks against the member's read rights.
4. **The brand kit is part of the organization identity.** Mira drafts the logo, the colours and the fonts from the filed decks. An admin confirms them.
5. **The order.** Rung 1 files, reads and finds. Rung 2 reuses the parts and the brand kit in a PDF. Rung 3 writes a pptx in the company's own template.
6. **Ship dark.** `COMPANY_CONTENT_ORGS`, default empty, with `ARTIFACT_REGISTRY_ENABLED` for the org.

Fence: each slice in `company_context.md` §16.3 names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D216 entries merge. **Re-check this number at merge.** On 2026-11-12, main held D214 at most, and the open branch `cal-spec-s0` held D215.

### D217 — Chat hardening: the chat recovers from the failures that production shows, and builds against the ones it does not yet show (2026-11-12)

The owner asked in chat on 2026-11-12 for the chat failures that a member will meet next, built against before a member meets them. `chat_failure_modes.md` holds the evidence, the 30 classes, the contract of §7 and the ladder (epic 2978). The owner chose "Approve all six defaults" on epic 2978 (2026-11-11 21:28 UTC), and confirmed it in chat on 2026-11-12.

1. **D-HRD-1. A missing pack loads.** When the model calls a tool of a pack that the turn has not loaded, the turn loads that pack if the member may use it, and says so (`CHAT_TOOL_AUTOLOAD`, HRD-1).
2. **D-HRD-2. Most of the words.** When no task has all the words, the search shows the tasks with most of them, under "No task has all the words. These have most of them" (HRD-4).
3. **D-HRD-3. Three empty answers end a search.** After 3 empty or refused answers from one tool in a turn, the chat says what it tried and asks (HRD-5).
4. **D-HRD-4. A press is an order.** A pill, a chip or a retry that the member pressed is the member's order for that act. Its words still carry no typed mark for the profile (D-PZ-37 stands, HRD-15).
5. **D-HRD-5. A paste is data.** A block of 8 lines or more, or text that matches a stored mail, is framed as data. An instruction inside it acts only on the member's own words (HRD-14).
6. **D-HRD-6. Claims in shadow.** The claim check of HRD-13 only logs. It changes no answer until the owner turns it on.

Fence: each slice in `chat_failure_modes.md` §6 names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D217 entries merge. Re-check this number at merge.

### D218 — Merge to main as fast as we build: one gate before the merge, a green commit for each release, a bot that reverts (2026-11-12)

The owner asked in chat on 2026-11-12 to "push code as fast as we develop it". The three release slots stay (D194). The owner chose points 3 to 6 in chat on the same day. `ci_velocity.md` §8 holds the measurements, the rungs and the slices CIV-26 to CIV-38 (tasks 3051 to 3066).

1. **One gate before the merge.** GitHub pr-check is the gate. `ci_local.sh` becomes optional (CIV-27).
2. **Merge on green.** A script merges a green PR when its trial merge with today's `main` is clean. It does not test the PR again after `main` moves. D176 stands: we use no merge queue (CIV-28).
3. **Ship green.** Each release slot ships the newest commit that passed the full suite. A red tip of `main` holds no release. The R8 gate still runs (CIV-30).
4. **A bot reverts.** A bot bisects a red batch. A revert PR undoes the culprit, at most 3 an hour, and the culprit's task opens again. One week of dry run comes first (CIV-31).
5. **The preview gates the flag.** A slice behind a flag that is off merges on green. The owner approves the flag flip. A new screen with no flag still waits for the preview. This amends D145 and D200 (CIV-36).
6. **Models by job.** Haiku, Sonnet, Opus and Fable each take the jobs that `ci_velocity.md` §8.6 lists. This replaces the rule "Sonnet does the work" of 2026-10-19 (CIV-37).
7. **The weekly review measures the quality.** A revert share over 5% for 7 days brings the strict gate back for that area (CIV-38).

Each point binds when its slice merges. Until then the old rule holds. Fence: each slice in `ci_velocity.md` §8.5 names its test in its task. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D218 entries merge. Re-check this number at merge.

### D219 — Studio apps get the app frame: a left sidebar of pages and views, tabs, record pages and dialogs (2026-11-14)

The owner asked in chat on 2026-11-14. A Studio app needs "a left-hand sidebar similar to the other standard apps of Metorite", tabs and the other standard parts, so that a company can build rich screens. Planning task 3146, epic 3147. Owner text: `ai_studio.md` §5.5.

1. **One frame, from the parts that exist.** A Studio app opens with `AppTopBar`, a rail of `RailRow`s, `StudioPage`, `Tabs`, `Modal` and `ConfirmDialog`. It adds no second rail, tab bar, dialog or filter bar.
2. **The rail belongs to the app.** The shell sidebar keeps one entry for the installed app (H1, PKG-8). The rail of pages and views sits inside the app, as the CRM rail does.
3. **The manifest declares the frame.** `nav`, `record`, `header`, `sections` and the view parts join the A2 model. Each part has a default, so an app that was built before D219 gets the frame with no edit.
4. **It looks like the CRM.** Each frame slice passes a visual review beside the CRM, at four widths, in light mode, at compact density and under a changed accent.
5. **The order.** Rung 4 of the AI Studio ladder holds AF-1 to AF-6, AF-8 and AF-9 (demo task 3148). The old rungs 4 to 9 move up by one. AF-7 and AF-10 join rung 6, and AF-11 joins rung 8.
6. **Ship dark.** AF-1 puts the frame behind `NEXT_PUBLIC_STUDIO_APP_FRAME`, default off. The flag goes on for the rung 4 demo.

Fence: each slice in `ai_studio.md` §14 Group AF names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D219 entries merge. **Re-check this number at merge.** On 2026-11-14, main held D218 at most.

### D220 — AI Studio builds on connections: a connect in place, a stated account, a visible break, and an offer that follows the result (2026-11-14)

The owner asked in chat on 2026-11-14 for Studio apps, workflows and skills that build on the company's integrations, a guided connect when an app needs one, and an offer to build after a connect. Planning task 3164. Owner text: `ai_studio.md` §8.1 and `integrations_console.md` §3.7.

1. **One registry, and one connect flow for each provider.** D96 holds. Studio adds no connection store and no connect flow. It opens the flow of the owning app in place, through the `setup_href` of the registry row, with a path back (I8).
2. **A connection need names whose account it uses: `org` or `member`.** Mail and calendar default to `member`. An `org` need is approved by an admin at install, and the install screen names the account (I9). The orchestrator chose this default, and the owner may overrule it.
3. **A broken connection is visible where it hurts.** Each install that needs it goes to `needs_setup`, its triggers pause with a reason, and the owners get a Needs-you item (I10). A disconnect names what stops first (IN-10).
4. **The offer after a connect follows the result.** The card says what works now first. It offers a build only for a provider whose data no built-in app shows, never as a modal, and never as an automatic build (IN-9).
5. **Registry connections only, until IN-3.** The integration actions that read the process environment stay out of packages until IN-3 lands (task 3176, `work_plan.md` §6 gate (f)).
6. **The order.** Rung 7 of the AI Studio ladder, demo task 3167. Mail merge (I3) moves to rung 9.

Fence: each slice in `ai_studio.md` §14 Group I and `integrations_console.md` §7.2 names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D220 entries merge. **Re-check this number at merge.** On 2026-11-14, main held D219 at most.

### D221 — The focus coach: grounded help at the start and at the check-in, steps as subtasks, and help from people that the member can already see (2026-11-14)

The owner asked in chat on 2026-11-14 for a Focus mode that breaks a task into steps, shows how to do it, motivates, uses the context of every app, and names whom to ask when the member is stuck. Planning task 3177. Owner text: `my_day_command_centre.md` §4a.

1. **Two moments only.** The coach speaks when a session starts and at the check-in when it ends. During the session it shows the steps and the facts, so it does not break the focus.
2. **Grounded, or silent.** Each sentence cites the task or a source from the knowledge graph (D128), opened again as the viewer. The coach gives no general how-to advice from the model alone.
3. **Steps are subtasks** in the one task store, accepted once, with one Undo.
4. **Help from people, inside what the member can see.** No workload, hours or absence reason, which stay admin-only. The member sends each ask. The coach never assigns (D-PC-13) and never tells a manager by itself. "Blocked" comes only from the member's own answer.
5. **Motivation is facts:** why the work matters, and how far it got. "Facts only" is the default tone. The orchestrator chose this default, and the owner may overrule it.
6. **The order.** Rung 4 of the My Day ladder, demo task 3178. The later rungs move up by one.

Fence: each slice of `my_day_command_centre.md` §9 (CC-12 to CC-16) names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D221 entries merge. **Re-check this number at merge.** On 2026-11-14, main held D220 at most (PR 2241, merged).

### D222 — The chat loads a single tool by search, and the pack stays the unit of the guards and the state. It amends D117 item 2 (DECIDED, 2026-11-14)

**Status: DECIDED, 2026-11-14, task 3190.** The owner adopted D222 as written, and it amends D117 item 2. Board: **WS-67**, task 3190 (TS-0). Owning spec: **`specs/one_assistant_context.md`** §4.2.9.

The owner asked in chat on 2026-11-13, on task 3118. Can the chat hold many more tools, load each one when it needs it, and keep a small context? The `studio` pack is full at 23 tools, and new Studio tools have no room under the cap of 110 tools. In OA-8e run 1 the model loaded a pack that it lacked in 3 of 70 app turns.

1. **D117 item 2 becomes "Tool packs, loaded per turn or per tool".** A pack still loads whole when a turn needs it. A single tool of a pack can also load by search.
2. **The pack stays the unit of the guards, the rules and the state.** A found tool comes from the guarded build of its pack (`_pack_tools`). So it keeps the held set, the scope of the owner, the permission gate, the cards and D169. A partial load never counts as a whole pack for a hand-off or a reach. Its load adds no hand-off refusal, and a write by it does, through OA-8i.
   - **The rules go with the tool.** D117 item 2 makes a pack of its tools and a rules block. So the answer of `find_tools` carries the rules block of each owning pack, once in a run. A tool of layer (a′) gets the block in the persona of its turn, on a path that only adds the block. The hand-off swap reads the layer (a) packs only. In a held chat that block ends with the hold note. It is the one text of `_rules_block`, and the token budget counts it.
   - **The checks of a load.** `find_tools` runs the MCP rule (`_beside_mcp`) and the size check of a pack before each add, as `_admit_pack` does.
3. **Our own search, on the seam of `load_skill_tools`.** `find_tools` is a sibling of `LoadSkillTools`, and it uses `context.add_tools`. It adds no second registry (D205 point 1). This decision parks the native tool search of the Claude API (TS-8). It rejects a door tool in the pattern of D136.2 for the chat.
4. **A first pass with no model call.** Layer (a′) ranks the member's own words before the first request. `find_tools` is the fallback in the middle of a turn. D117 item 3 holds.
5. **The cache and the cost hold the limits.** The cap of 110 tools stays, and `find_tools` and each found tool count against it. The owner chose "Always, in the base set" (decision 13). So the run offers `find_tools` on every turn where the flag is on for the org, as it offers the pack loader. It counts against the base tools. At the cap of 110 tools, that count can push out the last pack, and the owner accepted that trade. A budget of about 30 thousand schema tokens for each request joins it. Past the cap, unused found tools leave before a spare pack. A found tool that ran has its own record and stays (TS-4). Found tools come after the pack tools, in a fixed order (D117 item 4).
6. **Studio gets room.** The `studio` family splits into a core of 10 tools and a follow pack, `studio-more` (TS-1b, task 3207). So a Studio turn has room, and the search has tools to find. TS-1b is live, not dark, and the owner answers its open decision before it merges. The owner approved decision 11 on 2026-11-14. In TS-1b, `studio-more` takes a place of `MAX_PACKS`. TS-1c (task 3213) follows to remove that side effect, after its own spec audit.
7. **Dark, then measured.** Each slice from TS-2 on ships dark. `TOOL_SEARCH_ORGS` is empty by default, and its flip is owner-only. The `search` arm of the OA-8e measure must be not worse than the `pack` arm before a switch.

**Decided by the owner, 2026-11-14, task 3190 (recorded at 10:18 UTC).** The owner wrote that D222 is adopted as written, and it loads by tool and amends D117 item 2. Earlier on 2026-11-14 (04:24 UTC) the owner accepted four points.
- **Decision 2, sticky tools.** A found tool is sticky for the chat, and it drops after a few unused turns.
- **Decision 6, the index.** First-party tools only until TS-9.
- **Decision 7, the budget.** About 30 thousand schema tokens for each request.
- **Decision 9, the eval spend.** A pilot, then a full run: about USD 0.37 and about USD 4.2 by the harness count, with `--budget-usd 6`. The real bill may be 2.75 times that.

- **Decision 11, the Studio split. APPROVED.** `studio` keeps a core of 10 tools. A new follow pack, `studio-more`, takes the other 13. It is LIVE where Studio is on. TS-1c follows to remove the side effect: `studio-more` can lose its place of `MAX_PACKS` in a turn that also needs two other packs.
- **Decision 13, the place of `find_tools`. "Always, in the base set".** The run offers `find_tools` on every turn where the flag is on for the org. It counts against the base tools, as the pack loader does. This replaces the earlier recommendation to offer it only when a place stays free. At the cap of 110 tools, the base count can push out the last pack. The owner accepted that trade.

The audit of TS-2 on 2026-11-14 found it NO-GO as written. TS-2a (task 3222) is a narrowed spike for the packs of `PACK_ONLY_OWNERS`, the Studio packs today. It adds `find_tools` to the base the way `_apply_tool_packs` adds the pack loader, and it needs no new count check. TS-1b (task 3207) is approved and is dispatchable after its own spec audit.

- **2026-11-14, status note.** The TS-2a candidates are every pack of `PACK_ONLY_OWNERS` that `packs_on` allows and layer (a) did not load, follow packs included. The orchestrator decided this after TS-1b split the `studio` pack. It is not an owner decision. The owner confirms it at the PR 3 preview.

**Still open.** `one_assistant_context.md` §4.2.9 lists thirteen points. Points 3, 5, 8, 10 and 12 stay open, because D222 does not settle them. The spec names the slice audit that settles each one.

**Revisit.** Only the owner confirms or reopens this. D117 names the owner as the one who reopens it.

Fence: each slice of `one_assistant_context.md` §4.2.9 (TS-1 to TS-9, tasks 3195 to 3203, TS-2a, task 3222, TS-1b, task 3207, and the optional TS-1c, task 3213) names its test. Until a slice lands, its rule is advisory (R7). A count test (TS-2a) asserts that the base count rises by 1 with the flag on, and does not change with the flag off. `tests/unit/test_decision_ids.py` fails when two D222 entries merge. **Re-check this number at merge.** On 2026-11-14, main held D221 at most, and no open PR or local worktree held D222 or higher.

### D223 — A workflow offers one AI step, Ask Mira, and no specialist agent. It amends D117 item 7 for workflows (DECIDED, 2026-11-14)

**Status: DECIDED.** The owner answered on task 3256 on 2026-11-14, 19:38 UTC: yes to Q1, and the recommendations for Q2, Q3, Q4 and Q7. D223 binds from that answer. Board: task 3256 (WF-CLEAN). Owning spec: **`specs/ai_studio.md`** §14, rows WFC-0 to WFC-6.

The owner asked in chat on 2026-11-14 whether the workflow elements match the modules that Metorite has today. The owner also said that the old agents should be gone from the workflows: "I see them still there... I thought we'd deleted all of them." An audit of the code found that the palette, the catalog, the search, the node inspector and the Copilot offer the static agent list of `routes/agent.py`. Production holds 2 workflows in 2 orgs. Neither is published, and neither names an agent. So no data migration is needed.

1. **One AI step.** The palette, the catalog, the search and the Copilot offer one step, "Ask Mira". No specialist agent is offered.
2. **Old graphs keep working until the owner says otherwise.** `known_agent_names()` and the `agent` node type do not change (R6 expand). A graph that names a specialist still validates, publishes and runs. The inspector shows such a node read only, with an upgrade note. The owner said otherwise on 2026-11-30 (D242 item 6a). Since WFC-5 (task 4591), validate, the Save, publish and the run refuse a retired name.
3. **A new node type, `ask_mira`,** takes a message and a list of packs. It is read only by default, it has a credit ceiling for each node, and it runs with no egress when nobody watches. It ships dark behind `WORKFLOW_ASK_MIRA_ORGS`.
   Item 3 is the plan for WFC-3, not a decision to build it. WFC-3 is HIGH, and it asks the owner on its own task before it builds.
4. **The retirement of a legacy step at run time** is a separate step, and it needs the owner's OK (WFC-5).
5. **Amends.** D117 item 7 ("A specialist agent stays for a scheduled job, a workflow and an external agent") loses the words "a workflow". The owner confirmed D223 on 2026-11-14. So D117 item 7, `one_assistant_context.md` OA-10 and the catalog line of `ai_studio.md` §3 now say it (task 4373, 2026-11-30).

**Answered by the owner on task 3256 (2026-11-14).** Q1 is this decision: yes. Q2 (a read only default), Q3 (which packs a node may use), Q4 (the credit ceiling) and Q7 (hide the integrations that have no action) take the recommendations that the task states.

**Revisit.** Only the owner confirms or reopens this. D117 names the owner as the one who reopens it.

Fence: each WFC row of `ai_studio.md` §14 names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D223 entries merge. **Re-check this number at merge.** On 2026-11-14, main held D222 at most, and no open PR or remote branch held D223.

### D224 — Tools on the fly go first: the chat saves, finds, repairs and shares chains of existing actions before it builds sandbox code (2026-11-15)

On 2026-11-15 the owner asked that the chat fix tools, and build the tools that do not exist from the apps and integrations that it has. The owner asked that these tools persist for a member and for the org, and fit the tool loading that exists. Then the owner wrote "Go in the order that you recommend". `agent_sandbox.md` §0b holds the order. Epic 3393 (WS-TOF) holds the slices.

1. The order has six rungs: save and reuse, the tool failure log, repair, share with the org, connected systems, and sandbox code tools. Each rung ends in a demo on production (D211).
2. A chain of existing actions comes before code. It needs no sandbox and no owner hardware gate.
3. A saved tool lives in the Studio skill store (`studio_skills`). A code tool is an `app_versions` row (D187). This adds no store.
4. The chat loads a saved tool through the one path: `_apply_tool_packs`, the F3 skill packs and `find_tools` (D222). This adds no loader.
5. This decision changes no rule of D187 or D222. `agent_sandbox.md` §0b proposes two merges of their parts, and the owner decides them on task 3394. (2026-11-16: the owner approved both. D225 records them.)

Fence: none new, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D224 entries merge. **Re-check this number at merge.** On 2026-11-15, main held D223 at most.

### D225 — One finder and one failure store for tools on the fly. It amends D187 §6.1 and the tool failure log of task 1793 (DECIDED, 2026-11-15)

The owner approved both merges of `agent_sandbox.md` §0b on task 3394, at 19:23 UTC on 2026-11-15 (answer `466cf40c`). D224 item 5 proposed them.

1. **One finder.** The chat has one tool finder, `find_tools` (D222). D187 planned a second one, `find_tool` (`agent_sandbox.md` §6.1). SBX-1 does not build it.
2. **The no-match path.** When `find_tools` finds no tool, it does the rest of §6.1. It checks the library and the catalog actions, and asks the one decide question. Then it writes the `tool_gaps` row. Its answer says if existing actions can do the job as a chain, or if a new tool is necessary.
3. **The guards of §6.1 stay.** The no-match path keeps SBX-F7, SBX-F18 and SBX-F23. `find_tools` rides in every turn of a listed org, but `find_tool` needed a `tool_scope`. The SBX-1 audit decides how the path keeps that gate.
4. **One failure store.** Tool failures (task 1793) and issue reports (IR-4, epic 475) write to one store, with one fingerprint. The store groups them into one task for each cause. TOF-2a (task 3416) writes its spec together with IR-0 (task 555).
5. **The consent rules stay.** D126 and SBX-Q8 bind the store. Error text and a chat reach the Metorite team only with the member's consent, one report at a time. Without that consent, a report holds the counts, the tool name and the error class only.

Fence: none new, so this entry is advisory until SBX-1 and TOF-2a name their tests. `tests/unit/test_decision_ids.py` fails when two D225 entries merge. **Re-check this number at merge.** On 2026-11-16, main held D224 at most, and no open PR held D225.

### D226 — The semantic model: the owner accepts D-SEM-1, 2, 4, 5, 6, 7, 9, 10 and 11, picks Option A for the grammar, and sends the books connectors to a new spec (DECIDED, 2026-11-18)

The owner decided in chat on 2026-11-18, about 05:00 UTC. `specs/semantic_model.md` §12 holds each question and its answer.

1. **D-SEM-1.** A new block "Data meaning" joins `building_blocks.md` §2. Its one seam is `org_facts`, with one provider for each source.
2. **D-SEM-2.** One new table holds the model of a connection, keyed by the connection id, with versions.
3. **D-SEM-3.** Option A. `studio_query` is the one query shape for every store.
4. **D-SEM-4, 5, 6, 7, 9, 10, 11.** Accepted as recommended. The model stores no value index. Verified queries hold parameters only. Suggestions from use show counts and query shapes only. Nothing is learned across orgs. The body stays close to Apache Ossie. Before an admin approves a draft, the chat gets nothing new from it.
5. **D-SEM-8.** A new connector spec owns the books connectors. `ai_studio.md` non-goal 8 stays.
6. **Still open.** D-CSY-1, D-CSY-3 and D-CSY-4. SEM-14 waits for D-CSY-1.

Fence: none new, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D226 entries merge. **Re-check this number at merge.** On 2026-11-18, main held D225 at most.

### D227 — The sandbox opens to the beta orgs, and the HathiLabs pilot on the home server is withdrawn. It amends D187 for SBX-9 and SBX-G1 (2026-11-19)

On 2026-11-19, in Claude Code chat, the owner answered a question. The question was "Should I plan the sandbox build by milestones, including the HathiLabs-only pilot on our own machine?". Owner spec: `specs/agent_sandbox.md` §0c. Board: **WS-TO**, Metorite task 3786 (SBX-0d, epic 810).

```text
"Go ahead with your recommendations. Start with all of the accounts since all of our customers are pilots. All of them can test out. I hope you've taken proper consideration of the architecture to be the most robust possible when it comes down to this."
```

Later the same day, in the same chat, the owner wrote:

```text
"with the orchestrator for the entire CI/CD session running separately, you should prioritize getting the sandbox plan done because it will greatly improve the functionality of the chat, right? Ensure that this is also prioritized in today's build and is finished by morning, and do whatever is needed to get it live and working."
```

1. **The beta orgs.** The agent reads "start with all of the accounts" as every beta org in place of the pilot. On 2026-11-18 production showed `SELF_SERVE_SIGNUP_ENABLED=true`. So the entry `*` is not allowed now. SBX-9 and gate SBX-G1 use `tools:<org>` for an explicit list of today's beta orgs. A new org joins only by an owner act. D179 holds the same stance for Studio. The owner's words replace ring 1 of `engineering_practice.md` §2 for this target.
2. **No home-server pilot.** The agent reads the choice of the owner as this withdrawal. The agent asks the owner to confirm it on task 3786. The reason is D187 decision 5: member data stays with the hosting provider that processes it today. The home server is a residential PC that also runs CI and the agent lanes. So no customer code and no customer data runs there. The first production run is on the dedicated gVisor box of `agent_sandbox.md` §4.6.
3. **D85 stands.** This decision does not lift D85. It opens no owner gate. SBX-G1, SBX-G6, SBX-G9, SBX-G10, SBX-G11, SBX-G13 and WS43-G1 to WS43-G5 stay with the owner. SBX-G6 is the credit price. With no price, SBX-7 refuses a step.
4. **The order of work.** The agent reads the second quote as reordering D224 rung 6 ahead of rungs 1 to 5. The agent asks the owner to confirm this on task 3786. `agent_sandbox.md` §0c plans the sub-rungs 6a to 6f backward from SBX-9 (D211). The agent reads "the same day" as this: the list flip follows the HathiLabs run, after a pass test. That run is verification. The owner's answer on the gates and on a narrower first version is pending on task 3786. This entry records no answer to either.
5. **The first production rung is the compute run.** This is rung 6a′ of `agent_sandbox.md` §0c, on the owner's priority of 2026-11-19. SBX-18 (task 3815) is a sealed `compute` broker target with no mount and no network. SBX-19 (task 3816) is the `compute_run` chat tool. The code has no door, no secret and no saved tool. The flip is `compute:<org>` in `MAF_CODING_SCOPE` (SBX-G13). It needs SBX-G9, SBX-G10, SBX-G11, WS43-G2, WS43-G5 and SBX-G6. It needs WS43-G1 (BH-3) too, by D127.2 and `agent_sandbox.md` §4.6. The owner decides on task 3786 to build BH-3 before the flip, or to waive it for rung 6a′ only. The waiver amends §4.6 ("BH-3 still binds"). Its cost: with the key in the gateway unit, a gateway compromise gets root on the sandbox box. BH-3 stays unconditional for 6e and SBX-9. This entry does not decide it.
6. **Two new gaps and one control.** Gap A: no switch turns off one org. SBX-6 adds `user_tool_disabled_orgs`, which takes `*`. Gap B: `user_tool_max_total` of 1 lets one run block every org. SBX-15b sizes it from the box and keeps `user_tool_max_per_org` below it. The control: SBX-15a locks one org for each remote box, across every target. It stops an escape that runs at the same time as another org's step.
7. **An open risk.** An escape that stays on the box after its step ends is not stopped by the lock. The real controls are a guest kernel for each sandbox, or a clean box between orgs. This is an open risk for the owner on task 3786.
8. **`tools` and `compute` are not yet scope targets.** An unknown target turns every target off. SBX-4 adds `tools`, and SBX-18 adds `compute`. SBX-9 reads `/version` and confirms that the deployed SHA holds SBX-4 before each flip.
9. **An end condition for `*`.** The entry `*` holds only while self-serve signup is off. This binds `tools:`, `compute:` and `COMPUTE_RUN_ORGS`. While signup is on, an owner act adds each new org, or SBX-6 excludes a trial org.

Fence: SBX-F24 to SBX-F26 of `agent_sandbox.md` §11, advisory until their slices build them. `tests/unit/test_decision_ids.py` fails when two D227 entries merge. 

**Re-check this number at merge.** On 2026-11-19, main held D225 at most. Open PRs 2585 and 2599 hold D226. A scan of all 168 open PRs found, in the `work_plan.md` diff of each, no D227 to D229. Main holds no D226 to D229.

### D228 — API connections: the owner accepts D-API-1 to D-API-9, and Zoho Books is the first template and an owner priority (DECIDED, 2026-11-19)

The owner answered in chat on 2026-11-19, on task 3562 (answer `97b5d6ce`). `specs/api_connections.md` §8 holds each question and its answer.

1. **D-API-1.** Reviewed templates (T1) and APIs by their OpenAPI address (T2) first. An API with no OpenAPI (T3) comes later, with admin approval of each operation.
2. **D-API-2.** The operation list is closed. `api_connections.md` replaces TOF-5c and does not wait for IN-3.
3. **D-API-3.** The admin role and each group that the admin grants may use a connection. For books, the admin role only.
4. **D-API-4.** Read-only first. Then each write asks a card, also in a member's own run. The gateway refuses writes until then.
5. **D-API-5.** Zoho Books comes first, with no wait for IN-3, as D122.1 decided. `semantic_model.md` rung 4 and D-SEM-8 follow.
6. **D-API-6.** The discovery call of "Add API" and the plugin store retire when T2 lands.
7. **D-API-7.** An API's data reaches the chat's model vendor under the same notice as MCP and LNK-Q2.
8. **D-API-8.** The flag is `API_CONNECTIONS_ORGS`. It goes to all orgs after the rung 1 demo.
9. **D-API-9.** An API answer does not mark the chat as untrusted, the same as an MCP answer today. The open risk of `api_connections.md` §2.5 stays: text in an answer can try to steer another tool of the chat.

**Amendment, 2026-12-01 (owner, task 3766, answered 13:06 UTC, "Yes, keep and build it").** This amends D-API-6 and D-API-1. AI Discovery of "Add API" stays the way to connect a new API. It finds the OpenAPI document, or it drafts read-only operations. An admin approves each operation, and Metorite saves no operation that the admin did not approve.

The old key-only rows retire. T3 comes forward, read-only. `api_connections.md` §2.14 (API-8a) holds the design.

Fence: none new, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D228 entries merge. **Re-check this number at merge.** On 2026-11-19, main held D227 at most.

### D229 — Google Cloud resources take the name aroh, not Metorite (DECIDED, 2026-11-19)

Ishaan Pilar runs the Google Cloud setup for the owner. He wrote in chat on 2026-11-19:

```text
"There is another company that wants to have this on their own system, and instead of Metorite, we're going to call it aroh. From now onwards, Metorite is replaced with aroh everywhere if we are setting up something with GCP."
```

1. Every Google Cloud resource takes the name `aroh`. This covers networks, firewall rules, VMs, disks and service accounts. It also covers snapshot policies, labels, host names and Tailscale names.
2. Google never changes a project ID, so `metorite-513907` stays.
3. The rule covers Google Cloud only. It renames no code, no repo and no product text.
4. The agent rebuilt the first dev box under the rule on the same day. `docs/gcp_aroh.md` §1 holds the rule, and §3 and §4 hold the result.

Fence: none, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D229 entries merge. **Re-check this number at merge.**

### D230 — The first Google Cloud machine is the dev box `aroh-dev-1`, sized from measured load (DECIDED, 2026-11-19)

Vijay Varada and Ishaan Pilar wrote in chat on 2026-11-19:

```text
Vijay: "get the VPSs sorted out also in the meanwhile to run the dev swarm"
Ishaan: "Dev box approved"
```

1. **The machine.** `n2d-standard-16` (16 vCPU, 64 GB) in `asia-south1-a`, with Ubuntu 24.04 LTS. It has a 300 GB balanced disk and daily snapshots for 7 days. Shielded VM and deletion protection are on.
2. **The size comes from `docs/dev_capacity.md` §3.** One full local CI run, one browser suite, one preview stack and eight lanes need about 54 GB together. Eight vCPU slowed the unit shards to 36 minutes on the home server.
3. **The network.** `aroh-vpc`, subnet `aroh-dev` at `10.40.0.0/20`. Inbound SSH comes from Google IAP only. A temporary rule for the office IP lives until Tailscale works.
4. **The service account.** `sa-aroh-dev`, attached to the VM. It holds no role until the admin grants the log and metric writer roles. It never holds a key file, because the org policy blocks key files.
5. **The box holds no customer data, no production keys and no release timer.** The home server keeps the release timer.
6. **The list price is about USD 365 a month**, and a stopped VM pays for its disk only.

`docs/gcp_aroh.md` §4 to §6 hold the details and the traps. `project-docs/HANDOFF.md` H-445 to H-449 hold the open work.

Fence: none, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D230 entries merge. **Re-check this number at merge.**

### D231 — The sandbox box is `aroh-sandbox-1` on Google Cloud, not a Hostinger KVM 2 (DECIDED, 2026-11-23)

Ishaan Pilar asked on task 3912. Vijay Varada chose this option on the task on 2026-11-23 (answer `1c3ee034`):

```text
"Approve GCP: Ishaan's session may create aroh-sandbox-1 on the GCP bill"
```

1. **The box.** `aroh-sandbox-1` in `asia-south1-a`, `n2d-standard-2` (2 vCPU, 8 GB), in `aroh-vpc` on the subnet `aroh-sandbox` (`10.40.32.0/20`). It has no external IP and no service account.
2. **This amends D187 decision 5 and D130.7 for the sandbox box only.** Production stays on Hostinger, so member data that a sandbox run reads also goes to Google. It replaces the Hostinger KVM 2 of task 3786.
3. **SBX-G9 is done.** SBX-G10, SBX-G11, WS43-G1, WS43-G2 and SBX-G13 stay owner gates. The answer opens none of them.
4. **The patch route is Cloud NAT on `aroh-sandbox` only.** Vijay chose it on task 3912 (answer `e87c3a0c`). Ishaan's session made Cloud Router `aroh-router` and Cloud NAT `aroh-nat` on 2026-11-25 (`asia-south1`, subnet list `aroh-sandbox` only, automatic IPs, error logs only). The box reaches the internet outbound only. It still has no external IP and no inbound path.

`docs/gcp_aroh.md` §4a holds the settings. `specs/agent_sandbox.md` §4.6 points to it.

Fence: none, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D231 entries merge. **Re-check this number at merge.**

### D232 — `integrations_console.md` §3.8 (local connectors, link mode) is the contract, and TLY-2 goes first (DECIDED, 2026-11-25)

Ishaan Pilar asked on task 3653. Vijay Varada chose this option on the task on 2026-11-25 (answer `ccf82fd8`):

```text
"Approve §3.8, start TLY-2 first"
```

1. **§3.8 is APPROVED.** It is the contract for local connectors. It wins over the draft in the build brief of task 3655 (§3.8.10).
2. **TLY-2 goes first.** It builds the program's side (task 3663) against a fake Metorite link. §3.8.14 holds its wire format, for the LNK-2 audit to confirm.
3. **Each LNK slice asks again.** The Metorite side (LNK-1 task 3658, LNK-2 task 3659 and the rest of epic 3654) is HIGH. Each slice asks the owner for its own "Approve the merge".
4. **The open points stay open.** LNK-Q1 to LNK-Q7 and the code-signing certificate (§3.8.12) are not answered by this decision.

Fence: none, so this entry is advisory. `tests/unit/test_decision_ids.py` fails when two D232 entries merge. **Re-check this number at merge.**

### D233 — AI Studio is unpaused, the PC lanes take the sandbox rung, and the chat builds a missing tool in the same turn (DECIDED, 2026-11-26)

The owner asked this on 2026-11-26, in chat to metorite-78. Owner spec: `specs/agent_sandbox.md` §0d. Board: **WS-TO**, Metorite task 3980 (SBX-0e). The items give the meaning, not a quote.

1. **AI Studio is unpaused** for the long tail of use cases. The chat builds the tool that it lacks, in the sandbox, and keeps it. The agent reads this as the end of the Studio wait in `ticket_queues.md`.
2. **The split.** The PC lanes build the sandbox path, rung 6 of `agent_sandbox.md` (sub-rungs 6a to 6f). Ishaan's lanes build the Studio rungs 1 to 5, land the aging Studio pull requests and keep chat parity. A PC lane takes no task or pull request of Ishaan's lanes. The agent reads this split as parallel work. Rung 6 and rungs 1 to 5 move side by side. That changes the order of D224 and D227.
3. **Credentials through the door.** Sandbox code acts as the member through the one Metorite door. The gateway calls each connector with the stored credential. No provider token and no platform secret enters the sandbox. A read runs, and a write waits for the card of the member.
4. **No seam for the member.** The member sees one progress line, as for any long turn. The answer arrives as usual. A card appears only when the result writes something. The new skill is kept and reused silently.
5. **New slices.** SBX-20 (task 3981) is the build and hand-back in the same turn. SBX-21 (task 3982) is the progress-line contract. Both ship dark and are HIGH, a choice of the PC lanes. The admin approval of a skill kept for the org does not change (`agent_sandbox.md` §8).
6. **The build card (answered 2026-11-26, task 3981, answer `8c7fc3a3`).** Vijay Varada chose "No build card, but keep the card for outside content". The new path shows no build card in a normal chat. After outside content the card still shows. The silent path gets no web host and no extra package. It shows no credit estimate, and the cap of the org binds. `agent_sandbox.md` §0d holds the table.

This decision flips no flag and opens no owner gate.

Fence: SBX-F27 and SBX-F28 of `agent_sandbox.md` §11, advisory until their slices build them. `tests/unit/test_decision_ids.py` fails when two D233 entries merge. **Re-check this number at merge.**

### D234 — The waiting dock: a card that needs the member stays above the message box until it is answered (DECIDED, 2026-11-27)

The owner approved the design on 2026-11-27, in chat to metorite-78, after the mockup. Epic: task 4087. Owner spec: `specs/projects_ai_chat.md` §24.11.

```text
"I like the dock. go ahead with your recommendations for everything else."
```

1. **The dock.** Every element that needs the member draws in a dock above the message box until the member answers, declines or discards it. It also leaves when the run ends, times out or is redrafted, or another tab answers it. The thread keeps one line at its old place. This reverses the owner's rule of 2026-10-23 (§24.10) for waiting elements only.
2. **One card with tabs.** The tabs of D173 widen from approvals to every waiting element: approvals, questions, forms, pickers and plans. Each approval still needs its own consent (D168.1, D173.5). The dock may fold, which amends the rule of the card roll-up that a waiting card never folds.
3. **Typed text never approves.** Typed text may answer or change a question, a picker or a form. It may change an approval card, and code never lets it approve one (D168.1).
4. **The keyboard.** A picks-only item leaves the keyboard down. The keyboard comes up only for text, on the member's own tap (K1 to K7).
5. **Delivery.** Three slices, WD-1 to WD-3, ship dark behind `WAITING_DOCK_ORGS`. Each rung shows the owner a preview before its merge. This decision flips no flag and opens no owner gate.

Fence: the fences that `projects_ai_chat.md` §24.11 names for each slice, advisory until its slice builds them. `tests/unit/test_decision_ids.py` fails when two D234 entries merge. **Re-check this number at merge.**

**Withdrawn by the owner, 2026-11-28 05:40 UTC (answer 5c1ff833, task 4087):** "Close the dock; keep the AskPin, and make it easier to see". PR 2922 is closed. WD-1 to WD-3 do not build. Task 4130 makes the AskPin stronger. §24.10 binds again.

### D235 — Company intelligence: member concerns, nudges routed by role, the blocks Memory and Roles and reporting lines, a connect-time map that a person certifies, and the rung order (DECIDED, 2026-11-28)

The owner asked for company intelligence on 2026-11-28, in chat to metorite-78 (task 4150). Metorite must graph and search every source, and find causes and risks across silos. It must remember what each member cares about, and nudge the right person by role.

Vijay Varada ticked all five options on task 4150 (answer `d8c22baa`). Owner spec: `specs/building_blocks.md` §10 (the cohesion map). Epic: task 4150. Design: CI-0, task 4163. Research: `research/company_intelligence_2026-11.md`.

```text
"I just want to ensure that across these AI systems, there is some sort of cohesion instead of overlap and competing features that might get in each other's way."
```

1. **Member concerns.** The member profile may hold what a member worries about, or asks Metorite to watch, as the kind `concern`. Only that member sees it, and the member can edit or delete it. It is kept only after the member says yes. Managers never read it. It changes ranking and tone, never access. `personalization.md` §20 holds it.
2. **Nudges routed by role.** A risk nudge goes to the record owner first. After 2 days with no act it goes to the team lead, then to an admin. Each step is re-checked against what that person may open. This amends a non-goal of `proactive_reach.md` §2.2, for a routed recipient only (RE-11). The non-goal is "no message to anyone but the member". A message to a person outside the org stays an Action Broker act.
3. **Two new blocks.** "Memory" (member and org) and "Roles and reporting lines" join `building_blocks.md` §2. The second is used only to route a nudge. It opens no read and adds no subject (D12).
4. **A model proposes the map of an outside source, once, at connect time.** An admin certifies it. Retrieval stays free of models (D128). Metorite borrows the method of NVIDIA auto-ontology and does not install it. Model calls go through the Router.
5. **The rung order** is 1, 2, 4, 3, 6, then 5.

   | Rung | Task | The demo |
   |---|---|---|
   | 1 | 4164 | Ask across apps |
   | 2 | 4165 | The same customer everywhere |
   | 4 | 4167 | Memory |
   | 3 | 4166 | Outside data understood |
   | 6 | 4169 | Risks reach the right person |
   | 5 | 4168 | Correlate and explain |

The binding rules stay: D105, D128, D132, D12, no score for a person, and a finding's entity is never a person. This decision flips no flag and opens no owner gate.

The owner answered D-A, D-B and D-C of the same task later that day. D236 records them.

Fence: `tests/unit/test_cohesion_map.py` for the map. The fences of each row of `building_blocks.md` §10.3, advisory until their slices build them. `tests/unit/test_decision_ids.py` fails when two D235 entries merge. **Re-check this number at merge.**

### D236 — The company memory layer: typed signals on the timeline, strict visibility of what exists, and writes driven by events (DECIDED, 2026-11-28)

Vijay Varada ticked all three options on task 4150 on 2026-11-28, 14:01 UTC (answer `920e399b`). Owner spec: `knowledge_graph.md` §13. Epic: task 4150. Design: CI-0, task 4163.

1. **D-A: typed signals on the timeline.** `kb_facts` may keep small typed signals. Each signal holds an event type from a closed list, a date and a state. It holds an amount only where a rule needs it. It holds no free text. Metorite rebuilds each signal from its app, keeps it for a limited time, and isolates it per org under RLS. This bends D105 for signals only, and never for content. Rows KG-24, KG-30 and LOOP-29.
2. **D-B: strict visibility of what exists.** A member sees an entity only when the member can open at least one of its source records. A member sees a link only when the member can open both ends. A name, an alias or a merge reason from a hidden record never shows. Row KG-31.
3. **D-C: writes driven by events.** A record change puts one job on the job queue or the workflow engine. The graph is then fresh within minutes. The nightly `graph.sweep` stays as the repair pass. No new bus. Rows KG-29 and LOOP-29.

The binding rules of D235 stay. This decision flips no flag and opens no owner gate. Each row keeps its own risk tier and fence in `knowledge_graph.md` §9 and `proactive_loop.md`.

Fence: the fences of KG-24, KG-29, KG-30, KG-31 and LOOP-29, advisory until their slices build them. `tests/unit/test_decision_ids.py` fails when two D236 entries merge. **Re-check this number at merge.**

### D237 — The software factory: one loop on the one task store, a public report page, GitHub issues with a status comment back, duplicates by suggestion, a declared "fixed" notice, and set-up help as advice only (DECIDED, 2026-11-29)

Owner decision, 2026-11-29, in chat. The question stood on task 4291 (run `3fcdd2e4`, seq 14311). The answer is recorded at seq 14339. Owner spec: `specs/software_factory.md` (WS-SF). Epic: task 4305.

```text
"okay, great. I love it. Start building out the project plan for this and include it in Metorite. Go ahead with your recommendations."
```

1. **D237.1: a public report page, as rung F5.** Each project may turn on one "Report a problem" page on the one public door (D174.1). The page only writes. Its public reads are the similar bugs that an admin marked public and the status page of one report. A task has no audience today, so SF-17 adds a "public" mark with the audience words of KS-11. D-PM-14 still holds for public boards. Rows SF-15 to SF-20.
2. **D237.2: GitHub issues, with a status comment back.** Metorite reads the issues of a repo that an admin opted in. It posts one comment at each step (triaged, in progress, live), and it closes the issue on Live. Write-back is a second opt-in. The comment holds no private task text. Metorite stays the plan of record. Rows SF-6 to SF-8. **Amended 2026-11-29 (owner, chat):** a project may link to one repo, and a repo to one project (SF-7a, `software_factory.md` §4.2.1).
3. **D237.3: duplicates by suggestion.** The triage verdict suggests, and a person accepts with one click. Only an exact key (the same issue, the same failure fingerprint) attaches with no person. This keeps D-PC-13. Rows SF-1 to SF-5.
4. **D237.4: a declared "fixed" notice.** D174.2 covers a send that a manifest declares and an admin approves at publish. D237.4 extends it to one later send: the report page declares "your report is fixed", and an admin approves it at publish. It goes on Live, once, only to a reporter who confirmed the email and ticked "tell me when it is fixed". Every other send to a reporter still asks (D131.7, D175.3). Row SF-19.
5. **D237.5: set-up help is advice only.** Metorite suggests the team, the topology, the machines and a paste-in for each person. It starts, stops and assigns nothing. Scheduling belongs to the harness, and WS-56 stays proposed. Rows SF-12 to SF-14.

This decision flips no flag. The switch that lets an org send mail to an outside person stays the owner's (`CLAUDE.md` §3a rule 3). SF-6 (the GitHub connection on production) stays an owner gate.

Fence: `tests/unit/test_decision_ids.py` fails when two D237 entries exist. The fences of each SF row are in `software_factory.md` §13, advisory until each slice builds.

### D238 — AI Studio boundaries: email rules start workflows, one rule for each field store, "Built-in tools", the chat runs app actions, presets name the CRM records, and a sub-app feels native in its host (DECIDED, 2026-11-29)

Owner decision, 2026-11-29, in chat, on task 4350. The owner asked for a review of how apps, workflows and skills fit. The agent answered with five recommendations and one question. The owner accepted all five and answered the question with yes.

```text
"Go ahead with your recommendations, and allow presets to rename."
"Basically, a seamless integration between existing apps is what I'm looking for."
```

**The model stays (D127, D146, D205).** A Studio package holds up to five layers: objects, actions, workflows, views and a skill. An action is the unit that apps, workflows and the chat share. A skill tells Mira when and how to use actions. A tool that the chat builds on the fly is a sandbox tool, kept as a package (D187, the D235 map). This decision changes none of that.

1. **D238.1: email rules match the mail, and workflows act across apps.** The email rule engine (`routes/email/automation/`) stays the one place that decides which mail matches. The workflow engine (D6) stays the one place for a step that reaches another app. One bridge joins them. A rule action `START_WORKFLOW` emits `email.rule.matched` on the one event bus, and a workflow starts on it. A rule action `ADD_TASK` puts the mail in the one task store through the mail-to-task seam (`routes/tasks/capture_email.py`). The rule engine gets no other new action type. `workflows_app.md` §15 holds the rows ERW-1 to ERW-5.
2. **D238.2: the chat proposes the smallest setup.** When every step stays in the mailbox, or is "Add a task", Mira proposes a rule alone. When a step reaches another app, she proposes a rule and a workflow together. The member approves both on one card, and sees one automation. Row ERW-4.
3. **D238.3: one rule picks the field store.** An admin's field on a built-in record goes in the store of that app. A field from a package or a preset on a built-in record goes in `package_field_value`. A new record kind, a file, a link to another record or a list of items is a Studio object. `app_data` holds the storage of a code-format app only. `building_blocks.md` §4.1 holds the rule. A merge of the stores stays a later decision.
4. **D238.4: the admin page says "Built-in tools".** The tool families of WS-23 are tools, and a skill is a Studio skill. Only the words change. The code names and the ids stay.
5. **D238.5: the chat runs the actions of a published app, as the member.** This answers the question of G7 in `chat_reach.md` with yes. The actions reach the chat as the catalog actions of the app's skill (F3), through the one action door. It is the next Studio priority after rung 0. Task 3762, HIGH tier.
6. **D238.6: a preset may name the core records of the CRM.** For example, Contacts reads "Patients". The names go in `crm_settings.labels` through `PUT /crm/settings/labels`, the seam of CRM-Z10g, and a preset adds no store. This amends D133.1, so a new Native org may start with the names of its preset. Mirror mode keeps the names of the source. The ids, the API slugs, the door ops and the tool names stay. Every surface and the chat show the org's names. `crm_platform.md` §3.4 holds the rows PRN-1 to PRN-3.
7. **D238.7: a sub-app feels native in its host.** A package with `extends` shows inside its host app: in the menu, on the record page, on the timeline, in search, in the chat and in workflows. `package_host.md` §8.5 holds the checklist, the state of each item and the demo.

This decision flips no flag. Health data in a clinic app still waits on D174.6 and STU-Q11. A demo uses sample data only.

Fence: `tests/unit/test_decision_ids.py` fails when two D238 entries exist. D238.1 gets the fence of ERW-3, which pins the set of rule action types. The other points are advisory until their rows build. Each row names its fence.

### D239 — An agent may name the person that its question is for. The circle, an owner, an admin or a manager may be named, and the named person may answer (DECIDED, 2026-11-29)

Owner decision, 2026-11-29 at 20:48 UTC, on task 4346, answer `d44d9e1d`. The owner reported that a question in which an agent asks the owner to approve shows under "Everyone" and not under "For me".

```text
"Circle, plus the owner, admins and managers. The named person may answer."
```

1. **D239.1: `for` on `ask_on_task`.** An agent may name one person that a question is for. The person must be an active member of the org who can open the task. The person must also be in the circle of the task, or hold the role owner, admin or manager. The circle is the run's member, the creator, the assignees, the watchers and the lead. This amends AP-Q10 of `waiting_on_me.md`, which allowed the circle only.
2. **D239.2: the named person may answer.** The person joins the answer set of D-EA-14 for that question. "For me" lists it for them with `why` `asked_you`, first in the order, and they get the bell. This amends D-EA-14 (`external_agent_access.md` §6 and §12.8) and the invariant of `agent_coordination.md` §3.10.2.
3. **D239.3: ship it on the lists of today (Q-C).** AP-16 ships on "For me", "Waiting on me" and My Day now, before AP-15. The later Waiting seam (AP-15, AP-1b) reads the same field.

This decision flips no flag. The read routes and the bell of the named person stay dark behind `AGENT_QUESTIONS_ORGS`. The field `for` and its check stay live.

Fence: `tests/unit/test_agent_ask_for_r8.py` (AP-16). `tests/unit/test_decision_ids.py` fails when two D239 entries exist.

### D240 — People intelligence: the owner accepts tiers A, B and C, and tier S as a pilot, with the recommended answer to each of PPL-Q1 to PPL-Q16 (DECIDED, 2026-11-30)

Owner decision, 2026-11-30, about 07:35 UTC, in chat. Board: **WS-PPL**, epic 3872. Owning spec: `specs/people_intelligence.md` §11. The owner chose the recommendation of the spec each time.

```text
"with your recommendations for all"
"go ahead with recomendations"
```

1. **D240.1 (PPL-Q1 to PPL-Q4, tier A).** A Goal holds 1 to 5 measures. A Goal has a period of month, quarter or year, in 3 levels. A weekly goal is the cycle goal of a weekly Cycle. A Goal may belong to one team (`org_group`). A manual measure gets its number from one My Day card for each period, with one field.
2. **D240.2 (PPL-Q5 to PPL-Q8, tier B).** The score line is B-2: facts about work and human ratings, with no machine score. Nobody reads another member's mailbox. Personal GitHub is allowed on the terms of §5.8. The org picks the review scale, and written reviews only is the default.
3. **D240.3 (PPL-Q9 to PPL-Q11, tier C).** Outside agents are allowed, with scope off by default. India comes first. EU, California and New York staff wait for a legal review. A legal review comes before tier B, S or C reaches a customer, which means before rung 4. This is a plan only. The spend stays the owner's act when it comes.
4. **D240.4 (PPL-Q12 to PPL-Q16, tier S).** Tier S runs as a pilot. A measure may belong to one person. It is a personal target in a scorecard that the person and the lead agree. A sales team plays the pilot season, and the owner names the team before the season starts. A person's target is a `pm_goal_measures` row, unless CRM-I2 builds `crm_targets` first. The streak is dropped and the win moment stays.

**Amendments.**

- D240.1 amends D199.2. A Goal may hold measures, have a period and belong to a team. D199.2 still refuses a check-in record and the words "key result" and "OKR" for a member.
- D240.4 amends D192.5 for tier S and for the People Review surface of tier B only. Every other surface keeps "no score for any person".
- D240.4 amends the answer to UX-Q1 (`crm_platform.md` §19.4). CRM-X7, the private streak, is dropped. CRM-X6, the win moment, stays.

**What does not change.** No slice dispatches before its own board task exists. Each tier ships behind its flag, default off, and `PEOPLE_REVIEW_ORGS` and `PEOPLE_GAME_ORGS` start empty. A member or role write always asks a person.

Fence: `tests/unit/test_decision_ids.py` fails when two D240 entries exist. The other points are advisory until their rows build. Each row names its fence.

### D241 — Front office apps: a clinic keeps its medical records in Metorite, the Clinic preset includes the patient record, and WS-FO plans the first App Store apps and workflow parity (2026-11-30)

Owner directive, 2026-11-30, in chat, on task 4414. Owner spec: `specs/front_office_apps.md` (WS-FO, epic task 4425). The source is the pilot clinic use case of task 4414.

```text
"in the clinic setting, medical records will be stored inside metorite as well. so need to plan for that"
"will get the legal clearances after the features are built"
"For this particular use case, can you also plan whatever is needed for our AI studio so that we are able to cater to these kinds of use cases as well (from lead capturing, lead generation, meeting bookings, and the marketing perspective as well)?"
"What I'm thinking is we should have an app store for apps created by the AI Studio that customers can browse and install onto their organization, which will then enable various flows like this, like the patient management and the online booking use case that automates WhatsApp and Razorpay with Calender. The doctor actually should be able to see what patients are registered on their calendar as well, so that tight integration with Metorite should be there."
"Plan this all out. the n8n parity part that enables these apps and workflows as well"
```

The later points come from the comments of task 4414, which hold the owner's words as metorite-78 relayed them from chat:

| Points | The owner's words | Comment on task 4414 |
|---|---|---|
| The ask for team bots | `specs/front_office_apps.md` §0, quote 6 | `964baf0e-907c-4dd5-a547-88e5fa49330e` |
| D241.5, D241.6 | "1 plan Slack and Teams too, 2 admin policy decides" | `7fba47a6-34a5-45e9-9c1e-1d636555bc44` |
| D241.7, the ask | "give better photo and video resolution. Orgs should be allowed to purchase storage plans with larger storage." | `a4da4f1d-98ea-4255-834f-a190a449fb2e` |
| D241.7, the prices | "use industry standard prices for such storage products" | `d2f9a2b0-b9dd-45bd-a805-b2f03911443f` |
| D241.7, the prices accepted | "this is fine" | `3174ed1f-61b4-4111-b101-99c65ddb90cf` |
| D241.8 to D241.13 | "all recommended" (chat, about 09:20 UTC) | `e1ad21db-b705-411a-8782-a74c2565b56f` |
| D241.9, the reading confirmed | "yes that's right" (chat, about 09:55 UTC) | `c9b2a87a-d0af-40c4-9c9c-00721640c044` |
| D241.14, D241.15 | `specs/front_office_apps.md` §0, quotes 11 and 12 (chat, about 09:35 UTC) | `e6d3cb92-1f8e-422a-a926-6ed370646ba8` |
| D241.16 | `specs/front_office_apps.md` §0, quote 13 (chat, about 09:40 UTC) | `045bdeb5-148e-4f29-ad6d-f35ebbf87c51` |
| D241.17 | "all recommended", the answer to QW-1 to QW-3 (chat, about 10:25 UTC) | `610fe17a-2f24-4acb-8402-7160014a1527` |

1. **D241.1: a clinic stores its medical records in Metorite.** The record is the patient record of K9 (D202.8). This amends the Clinic row of `specs/building_blocks.md` §4.2: "Not an EMR" goes.
2. **D241.2: the legal clearances come after the build.** This orders the work. It lifts nothing. D174.6 holds, and real patient data waits on WS-37 and a lawyer (STU-Q11).
3. **D241.3: WS-FO is the plan.** `specs/front_office_apps.md` orders the work and points to the owning specs. Its apps install from the App Store, which is the marketplace of D207.
4. **D241.4: the doctor sees each booked patient on the doctor's own Calendar,** in tight integration with Metorite.
5. **D241.5: team bots also come to Slack and Microsoft Teams** (Q-group-1). They use the same bot seam and the same channel policy as the WhatsApp team bot. This supersedes the answer to Q-CHT-6 ("no Teams until a pilot asks"). Google Chat is a non-goal.
6. **D241.6: the admin's channel policy decides what a bot posts in a group** (Q-group-2). Among mapped members, it replaces the participant test of CH-TEAM-1 for posts (`specs/whatsapp_assistant_channel.md` §19). These limits bind it (`specs/front_office_apps.md` §2.7):
   - (a) The policy names only what the bound `group:<slug>` can read. It is a ceiling inside D12, not a third axis.
   - (b) A part that goes 1:1 to the asker passes the asker's own read. The asker's own 1:1 run reads it, with the asker's rights. The channel run never reads it, so the channel model never sees it.
   - (c) The named tool list of CH-TEAM-1 (`CHANNEL_RUN_TOOLS`) stays. No tool for an aggregate, a snippet or a search joins it.
   - (d) A participant who maps to no member pauses the bot's posts in that channel. The posts stay paused until an admin maps, approves or removes the participant. Any participant can forward a WhatsApp invite link, and a Slack Connect user or a Teams guest is the same case.
   - (e) Each rule names its test file in `specs/front_office_apps.md` §2.7.
   - Two guards stay, and the owner may correct either one. A write runs with the asker's own rights, inside the actions that the policy allows. A restricted field (C9) never posts, whatever the policy says (D174.6).
   - CH-TEAM-1 done-when 2 ("A channel with an outsider shares no record at all") stays true.
7. **D241.7: media at full resolution, and storage packs.**
   - The ORIGINAL photo and video stay at full resolution in the one object store (`acb_common/object_store.py`, `OBJECT_STORE_ENABLED`, D108). The D24a re-encode becomes the display copy. GPS comes out of the original with no loss. A video gets a copy that a browser plays and a poster frame, served by range requests. A restricted file is encrypted. Task 701 (MT-1g) comes first.
   - The largest upload follows the plan of the seat: 100 MB, 1 GB or 5 GB (`specs/seat_plans.md` §3.1, PLN-14). This amends the 2048 px of D24a and the video cap of 100 MiB of D24d (task 3347).
   - Each tier keeps its storage allowance (PLN-15). An org may buy packs on top, through PLN-1b and the entitlement intersect. The prices are per org, plus GST:
     - 100 GB: $3 (₹249) a month, or $30 (₹2,490) a year.
     - 1 TB: $30 (₹2,499) a month, or $300 (₹24,990) a year.
     - 10 TB: $300 (₹24,999) a month, or $3,000 (₹2,49,990) a year.
     - A year costs 10 times the month. These are the prices the owner accepted.
   - At 100%, new uploads stop with a "buy more storage" step (413), and nothing is deleted. The first live charge is an owner act. `specs/seat_plans.md` PLN-51 holds the row.
8. **D241.8: the order (Q1).** Write the owning-spec slices now. They are FO-1 (BK-0), FO-7 (the K9 record section), FO-17 (MKT-0), FO-25 (workflow parity) and FO-33 (WB-0). Build Rungs 1 to 3 on one lane after the software factory demo, task 4312.
9. **D241.9: lead generation is inbound only (Q3).** The non-goal on outbound sequences for cold outreach stays. The owner confirmed the reading at about 09:55 UTC ("yes that's right"). The enrichment of an inbound lead stays (CRX-10d). A prospect search in Apollo for cold outreach is out.
10. **D241.10: `http.request` stays, restricted (Q4).** An admin sets an allow list of hosts for each org. The tool calls only a host on the list, with no stored credential. An authenticated call goes through an API connection (D228).
11. **D241.11: a bot keeps the messages of a bound group (Q-group-3),** as channel events with the visibility of that channel. That visibility is the bound `group:<slug>` (D12). It keeps them for a retention period that the admin sets. Each task or decision that it finds is a suggestion that a member accepts (C21). This amends CH-TEAM-4 items 4 and 5 and its done-whens 5, 7 and 8.
12. **D241.12: team groups run on the shared bot number of Metorite, for now (Q-group-4).** Q-CHT-3 stands. D206.1 holds for the Groups API: a group bot there runs only on a number whose business holds an OBA. So the shared number needs the OBA of Hathi Labs. An org's own API number, with its own OBA, can come later.
13. **D241.13: no record for a participant who maps to no member (Q-group-5).** The policy of a bound group never shows a record to such a participant. A join of that kind pauses the posts until an admin acts (D241.6 (d)).
14. **D241.14: WhatsApp is the channel of the organization.** No "My WhatsApp" connects the WhatsApp of any person. D205.3 holds for a person, and the Message Manager inbox of a person stays on hold. WhatsApp in Metorite runs on org numbers, for sales, marketing, customer support, internal chats and coordination. The WS-FO apps and team bots are that channel. The "My WhatsApp" pane (WA-C6, `workbench/control_plane/src/lib/nav.ts`, `specs/launch_surface.md` §2) was live from 2026-10-08 until D241.18. This point did not change it. D241.18 took it off the navigation on 2026-11-30.
15. **D241.15: one bounded internal trial of an unofficial WhatsApp client (whatsmeow).** A team bot can then sit in existing WhatsApp groups of any size. The rules (`specs/front_office_apps.md` §2.7, TR1 to TR10):
    - It serves the team of Hathi Labs only. It binds to ONE configured org id and refuses every other org, so no customer can get it. A customer needs a further owner decision.
    - It runs on a dedicated company SIM, never on the number of a person.
    - It is a separate small service. It shares no code path, token or secret with the Meta app (1026010120498250) or its Tech Provider standing.
    - **The retired bridge.** `main` holds a whatsmeow bridge that the owner retired on 2026-10-08 ("One official way in", `specs/whatsapp_message_manager.md`). It is the Go service `apps/services/whatsapp_bridge/`, the unit `deploy/hostinger/acb-whatsapp-bridge.service`, the ingest `routes/whatsapp/transport/bridge.py` and the `whatsmeow` provider of migration 112. The unit reads `/opt/acb/app/.env`, the same file that holds the Meta System User token. The ingest calls `persist_sync_result`, the path of the Cloud API. `bridge_secret_ok` passes when `WHATSAPP_BRIDGE_SECRET` is not set.
    - FO-70 decides one of two: retire and delete the old bridge, or rebuild it in isolation. The trial never reuses the shared env file, the shared secret, the `routes/whatsapp/transport` ingest or the `wa_*` tables.
    - It has its own transport kind, so `channel.post` never routes a trial group through Meta.
    - It is only a transport into the channel seam, the policy, the audit and the approvals of Rung 7. So a ban or a stop changes nothing else.
    - Its session store lives in its own service. This is an R5 exception: the store holds the keys of one company device, and no tenant row.
    - Its unit under `deploy/` is the `deploy-write` act, and its start on a box is the `deploy` act. Both are OWNER-GATE, because the dev-phase grants end on 2026-11-30.
    - One flag, default off, stops it. Its session keys are encrypted at rest. A pinned notice in each group says that a bot reads the group.
    - Limits against a ban. Age the number for 1 to 2 weeks first. Join only by a member's invite. Answer only a tag or a question. Send no broadcast. Keep a rate cap. Send plain text and images only.
    - For the trial only, this amends the founder decision of July 2026 in `specs/whatsapp_message_manager.md`. That decision reads "official WhatsApp Business Platform only". It also amends D122.2 and both sentences of D206.1 for the trial only, because the trial uses no Groups API and no OBA.
16. **D241.16: an org sets up its own WhatsApp numbers.** It may use one number for several purposes (sales, marketing, support and others), or a separate number for each. `specs/front_office_apps.md` §2.9 is the input to WB-0 (task 2651), which owns the design. D241.17 sets its defaults.
17. **D241.17: the defaults of the org numbers (QW-1 to QW-3).** The owner answered "all recommended" at about 10:25 UTC:
    - QW-1: one number is the default. The setup wizard suggests a marketing number when the org turns broadcasts on.
    - QW-2: a purpose sees a summary and the open items of the history of another purpose with the same contact. The full history needs a grant.
    - QW-3: consent is per purpose. STOP stops marketing on all the numbers of the org, and service messages go on.
18. **D241.18: the "My WhatsApp" pane leaves the navigation (QW-4).** On 2026-11-30 at about 13:25 UTC, the owner answered in chat: "Yes to the WhatsApp as well, to take it out of the integration navigation." Task 4535 holds the quote. The pane is `preview`, and its routes, API and tests stay. To stop the ingest of a person's connection, someone must first count those connections and send a notice.
    - **One exception to D241.14 and D241.18, 2026-12-23** (owner, task 664, answer `5e26970f`). A member may connect again a number that is already connected and that Meta refused. The exception opens no new way in, and it returns no pane to the navigation (`specs/whatsapp_message_manager.md` §12.4.2).

**Proposed, not decided.** The designs of the record blocks (C9, C8b, restricted files) and of the tap that opens the patient card stay proposed. Each one waits until its owning spec lands.

This decision flips no flag. D241.18 takes the "My WhatsApp" pane off the navigation. It amends Q-CHT-6, CH-TEAM-4 items 4 and 5, the D24a and D24d rows, D122.2 and D206.1. Each amendment applies only where points 5, 7, 11 and 15 say so. D202, D205, D207, D211, D237 and D238 hold.

**Re-check this number at merge.** The first merge wins a D-number. On 2026-11-30, main held D239 (AP-16, task 4346), and the branch `ppl-spec-mt-8fb5c672` held D240.

Fence: `tests/unit/test_decision_ids.py` fails when two D241 entries exist. `tests/unit/test_doc_names_resolve.py` fails when the spec name does not resolve. `specs/front_office_apps.md` §2.7 and §9 name a planned test file for each rule. The rest is advisory until the rows of WS-FO build (R7).

### D242 — The CRM, Email and Projects specialist assistants retire, and the one assistant keeps their tools as packs. It amends D99 items 2 and 3 and D117 items 7 and 8 (DECIDED, 2026-11-30. The owner answered RSA-Q1 to RSA-Q5 the same day)

Owner directive, 2026-11-30, in chat. Board: **WS-67**, epic task 4547, audit task 4549 (RSA-1). Owning spec: **`specs/one_assistant_context.md`** §10.

The owner wrote: "specialist assistants like CRM projects email should be removed, right? Again, we overrode that shape, and that is not needed anymore. We just load tools on the fly." Then the owner wrote: "go ahead, start building in your suggested order".

1. **The three specialists retire.** `crm-assistant`, `email-assistant` and `projects-assistant` leave the chat path. Their tools stay as the tool packs of the one assistant. This amends D99 item 2 ("Specialists are tools") for these three apps only.
2. **The order is Email and Projects first, and CRM after its set-up pack.** 33 CRM set-up tools are in no pack today (`specs/one_assistant_context.md` §10.5 item 1). RSA-2a builds the pack. CRM joins `RETIRED_OWNERS` after it lands. (Done on 2026-12-24, task 4564: the count was 56, in four packs.)
3. **D117 item 7 changes.** A scheduled job and an external agent keep a specialist, but not one of these three. RSA-3 moves each caller to the orchestrator with packs, or keeps it with a written reason.
4. **D117 item 8 changes.** The eval rule of §10.6 takes the place of the OA-8e gate (RSA-Q4).
5. **D99 item 3 changes (RSA-Q2).** An old chat with a retired specialist opens on the one assistant, with the pack of its app pinned.
6. **It ships dark.** The flag is `SPECIALISTS_RETIRED_ORGS`, and it is empty by default. RSA-2 and RSA-2a build behind it. The flip is an owner act (§6.1, the RSA entry).
7. **It deletes nothing before 7 days.** RSA-4 deletes the three agents after 7 days at `*` with zero runs of them.

**The answers.** The owner accepted all five recommendations of `specs/one_assistant_context.md` §10.9 on 2026-11-30. The owner answered on task 4549 at 17:59 UTC (answer 6fcaf171), and again in chat.

| # | Question | Answer |
|---|---|---|
| RSA-Q1 | Do `whatsapp-assistant`, `apis-config` and `app-builder` retire too? | Not in RSA. A later epic can retire them. **Changed on 2026-12-24:** item 6b. |
| RSA-Q2 | What does an old chat with a retired specialist do? | Its next turn runs on the one assistant, with the pack of its app pinned. The session keeps its `agent_name` (R6). |
| RSA-Q3 | May a WhatsApp turn write through the packs? | Yes, for the acts that park today, and only those (row E of §10.4). |
| RSA-Q4 | Does the eval rule of §10.6 take the place of the OA-8e gate? | Yes. |
| RSA-Q5 | Does a covered org keep the Projects specialist? | Yes, until the owner decides the sandbox scope (gate `ws43-sandbox-flip`). |

6a. **Workflows (owner, 2026-11-30, chat).** The owner asked to remove the specialists from the AI Studio workflows too. D223 already offers one AI step, Ask Mira. WFC-5 (task 4591) removes the retired names from the back end: validate, publish and the run refuse them. Production held no such step on 2026-11-30, so this ends the keep of row J of §10.4.

6b. **WhatsApp (owner, 2026-12-24, chat).** The owner wrote: "I think we should remove and cut all of that system out so that there's no confusion whatsoever, and we use the tools-on-the-fly system unless it's still critical in some places." So `whatsapp-assistant` retires under the same flag (RSA-2c, task 6749). Epic 4547 also decides each other agent in `apps/agents`: `task-manager` and `apis-config` retire too (RSA-2d, task 6759), and the table in `specs/one_assistant_context.md` §10.1 gives the reason for each one that stays. This replaces the answer to RSA-Q1.

Fence: `tests/unit/test_decision_ids.py` fails when two D242 entries exist. Each slice of §10.7 names its own test. Until a slice lands, its rule is advisory (R7). **Re-check this number at merge.** The first merge wins a D-number. On 2026-11-30, main held D241, and the branch `ppl-spec-mt-8fb5c672` held D240.

### D243 — Ishaan has full merge rights: he opens pull requests and merges them to main at every risk tier, with no approval from the owner (DECIDED, 2026-12-01)

Owner directive, 2026-12-01, in chat with the orchestrator metorite-78, on task 4666:

```text
"I've just come to know that Ishan doesn't have any permissions to create pull requests or merge to main. I want to actually flip the decision so that he also has full permissions to be able to do that."
```

**The fact behind it (read 2026-12-01).** GitHub did not block him. He holds the admin role on `Hathi-Labs/Metorite` and on the `Hathi-Labs` organization. Branch protection on `main` asks for no review and restricts nobody. `scripts/premerge.sh` needs no status that only the owner's machine posts.

The block was a written rule: `docs/contributor_playbook.md` §11, rows 5 to 7, decided on 2026-11-21. A HIGH slice, a seam change and a preview each waited for the owner. So his agents left questions open, and his pull requests waited.

1. **D243.1: full merge rights.** Ishaan and his agent fleet open pull requests and merge them to `main` themselves. This applies at every risk tier, with no owner approval. It includes a HIGH slice, a change to a shared seam, and a new page, screen or flow. It replaces rows 5, 6 and 7 of the playbook's §11 for the contributor.
2. **D243.2: the quality gates stay.** The merge path of the playbook's §6 binds each merge. The verifier is never the implementer. A HIGH slice gets an Opus review. `pr-check` and `premerge.sh` pass, and the freeze windows hold. Never `--admin`, never `--auto`, never a force-push.
3. **D243.3: a record, not a gate.** After a HIGH or seam merge, his fleet posts one comment on the task. The comment names what merged, its risk tier and the merge SHA. A new screen posts its captures on the task (D200).
4. **D243.4: production stays the owner's.** A merge is not a flag flip, a deploy or a production act. D218 holds for flag flips. Playbook decision 4 holds: the `OWNER_GRANTS.md` window does not cover the contributor's fleet.
5. **D243.5: he also approves the HIGH and seam pull requests of the owner's fleet (amended 2026-12-01, task 4749).** The owner said in chat with metorite-78: "Give Ishan permission to also approve high-risk and shared seam PRs as well." When a lane of the owner asks for an Approve on a HIGH slice or a shared-seam change, Ishaan may give it. His answer counts as the owner's. The lane adds `ishaanpilar@hathilabs.com` as an assignee before it asks, because an assignee may answer (D-EA-14). The first answer from either person binds. A flag flip (D218), a production act, money, identity, third parties and `OWNER_GRANTS.md` stay the owner's. The Approve of a new screen stays the owner's too.
6. **D243.6: full permission, production included (amended 2026-12-01, task 4804).** The owner said in chat with metorite-78: "Ishan also needs that permission" (the grant window), then "Ishan, full permission to be able to deploy and do whatever changes he wants to do." This replaces D243.4 and the last two sentences of D243.5. The dated window of `.claude/OWNER_GRANTS.md` covers Ishaan's fleet as it covers the owner's: SSH to a host, deploy scripts, the migration runner, `.env` files and flag flips. He may also give the Approve of a new screen and of a flag flip. Both fleets keep the care rules of CLAUDE.md §3a: a backup before a production migration, a report of each production act with its evidence, and a stop before money, identity or a real person. The four acts that no grant opens stay refused for every agent, and only the owner writes `OWNER_GRANTS.md` (D45). SSH reach needs his own public key on the user `acb` of production, added by the owner.

This decision amends `docs/contributor_playbook.md` §0, §3, §6 to §11 and rows 4, 5, 6 and 7. D243.5 also amends `.claude/commands/next-ticket.md` step 4. D145, D200 and D218 hold for the owner's fleet. GitHub needs no change.

Fence: `tests/unit/test_decision_ids.py` fails when two D243 entries exist. The rest is advisory (R7): no file in the repo can tell whose agent merges a pull request. **Re-check this number at merge.** The first merge wins a D-number. On 2026-12-01, main held D242, and PR 3201 amends D242.

### D244 — Seamless tools: the chat loads packs by a token budget, swaps them in silence, and never tells the member to ask again. It amends D222 item 5 and decision 7, and D169 items 8 and 13 (DECIDED by the owner's delegation, 2026-12-01)

Owner directive, 2026-12-01, in chat, after a turn that drafted a mail and said "Ask again in a new message". Board: **WS-67**, epic task 4674, design task 4675 (STL-0). Owning spec: **`specs/one_assistant_context.md`** §11.

The owner wrote: "I don't want any feeling of limitation for what the chat can do." The owner also wrote: "I will leave it up to you to understand and figure out how best to implement this". §11.1 holds the full words. So the owner delegated each choice below. The owner keeps the flag flips and any spend over USD 0.50.

1. **A token budget in place of the counts.** With the flag on, a request holds packs and found tools up to 32,000 tokens of schemas and rules. `MAX_PACKS` stops binding. `MAX_REQUEST_TOOLS` becomes a guard of 128 tools, the function limit of the OpenAI and DeepSeek APIs. This amends D222 item 5 ("The cap of 110 tools stays") and decision 7, and it answers open point 8 of D222: the budget binds packs too.
2. **The room rule gets its own switch.** With the flag on, a load makes room also where `HELD_CARD_WRITES_ORGS` is off. This amends D169 item 13 for the room only. The held writes keep their switch.
3. **More packs may leave for a load.** A surface pack, or a named pack whose calls all returned, may leave in the order of §11.5.4. A pack with a call in flight or a card that waits never leaves. This amends D169 item 8.
4. **Nothing about tools reaches the member.** No note tells the model to send the member to a later message. An org on the flag gets no "Switched to" line, and this reverses the WT-4 approval of 2026-11-27 for that org.
5. **The order of the reach.** A held tool, then a pack of the index, then `find_tools`, then a built tool (D187, D224, D225), then one plain sentence for a real limit only.
6. **It ships dark.** The flag is `SEAMLESS_TOOLS_ORGS`, empty by default. The flip is owner-only (§6 D4).
7. **No integration filter in the index (L3, the STL-3 audit, 2026-12-01).** The index holds each allowed pack. A missing account is met at the call, in the words of the work.
8. **One budget for packs and found tools (the STL-2 audit, 2026-12-01).** With the flag on, packs and found tools share one budget of 32,000 tokens. The base tools do not count. This amends D222 decision 7 for an org on the flag only.

**Revisit.** Only the owner confirms or reopens this.

Fence: each slice of `one_assistant_context.md` §11.6 names its test. Until a slice lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D244 entries exist. **Re-check this number at merge.** On 2026-12-01 at 08:00 UTC, main held D243.

### D246 — Lead capture forms stand alone and write a Lead or a Deal (DECIDED, owner directive, 2026-12-02)

Owner directive, 2026-12-02, in chat. Board: task 4933 (CRM-FORMS). Owning spec: **`specs/crm_conversational.md` CRM-M10**. It amends CRM-M10, D175.1 and the dependency of CRM-M10 on CRM-M8.

```text
"I want to create the ability to create embeddable forms onto external websites, which can then link to my CRM directly: lead capture forms ... connect inquiries to either deals or to the leads module on my CRM."
```

1. **D246.1: a form stands alone.** A campaign is optional. CRM-M10 does not wait for CRM-M8.
2. **D246.2: the target is a Lead or a Deal.** A Lead is the default. A Deal finds or makes the contact and the company, then makes the deal in a chosen pipeline and stage.
3. **D246.3: a form with no campaign closes by its own `closes_at`, or when a CRM admin closes it.** This amends D175.1.
4. **D246.4: the embed is a hosted page on a cookie-free host.** It has four ways to place it: a script, an iframe, a link and a QR code. The token in a snippet is public. The limits are the guard.
5. **D246.5: a module registers each form target.** One submit pipeline serves all targets (2026-12-02, metorite-78).
6. **D246.6: the confirmation mail moves to rung 2, built dark.** The owner flips the send switch.
7. **D246.7: a Studio app can declare a form target, after the Deal target.**
8. **D246.8: each submission raises the workflow event `crm.form.submitted`.**

**Not decided here.** The flag flip, the DNS record, the live forms host and the first real submission are owner acts. The lawyer reads the consent wording first (D175.4).

Fence: `tests/unit/test_decision_ids.py` fails when two D246 entries exist. **Re-check this number at merge.**

### D245 — The coding engine: one engine builds chat tools and Studio pieces, prebuilt first and custom only for the gap, for apps and for extensions, layman first (DECIDED, owner directive, 2026-12-01)

Owner directive, 2026-12-01, in chat. Board: task 4790 (STU-CE), under epic 491. Owning spec: **`specs/ai_studio.md` §6.6**. It extends D139, D187, D202 and D202.7. It amends the profile name in `ai_studio.md` §6.4 and row G7.

```text
"go ahead and ensure that you connect the custom coding engine while still being able to leverage the blocks and modules that we have today. It should be a full coding engine, that leverages the prebuilt pieces, but can build custom pieces if needed."
"create the AI App Studio as a full-blown web coding tool that enables laymen to be able to create custom extensions and apps within Metorite"
```

1. **D245.1: one engine.** One build session makes chat tools on the fly (`user_tool_build.py`, D187, D224). It also builds the custom pieces of a Studio package. It runs on `coding_harness_agent` (D139) in the `tools` target of the sandbox broker. A Studio build gives a target package, its `based_on` hash and the name of the piece. The files land in the one package store. There is no second harness, sandbox, store or door.
2. **D245.2: G7 moves to the `tools` build session.** Server code of a Studio package builds in the `tools` session, not in the profile `app_builder`. That profile serves the old App Workshop agent only, until L2 moves its apps. A later decision retires it.
3. **D245.3: a chat tool can join an app.** A tool is a package (D187.2). An app adds an action that names the live version of the tool. The app copies no code, and the approval of that version stays.
4. **D245.4: apps and extensions.** The engine builds an app or an extension. An extension fits a core app through the parts of `package_host.md` §8 (D202.7): slots, fields, sub-apps and overlays. An extension never changes core app code.
5. **D245.5: prebuilt first, as a check.** Mira finds pieces with `studio_describe` (part `pieces`) before she plans. The plan card names each custom piece and its gap. The validator refuses a custom piece with no gap.
6. **D245.6: layman first.** Chat and the plan card come first. Code stays hidden unless the member asks. Each change has a preview, tests that run by themselves, a version and one-step undo. The code right (J7) and the `studio:publish` approval of each version with code (§19.10 rules 5 and 7) still bind.
7. **D245.7: where code runs.** A screen runs in the viewer's browser. A module runs in the sandbox, never on the box (D127.2, D85). It ships dark. SBX-9 and its gates stay the owner's. SBX-G1 is `tools:<org>` in `MAF_CODING_SCOPE` on production. The other gates are SBX-G6, SBX-G8, SBX-G10, SBX-G11 and WS43-G1 to WS43-G5. BH-3 is built, not waived, by D227.5. The Copilot removal (WS43-G7) stays the owner's too.
8. **D245.8: a Studio build writes a draft.** A Studio build writes nothing before a good smoke run. Then it writes the five files of the module under `modules/<name>/`, in the draft of a package that exists. For a Studio build only, this amends two texts. One is the `tool_builder` profile of CA-14 ("stores it only after a good run"). The other is `agent_sandbox.md` §7.2 ("A tool keeps no draft"). A chat build keeps both rules.

**Revisit.** Only the owner confirms or reopens this.

Fence: each row of Group CE in `ai_studio.md` §14 names its test. Until a row lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D245 entries exist. **Re-check this number at merge.** On 2026-12-01 at 16:30 UTC, main held D244, and no open pull request added a decision.

### D247 — Accuracy over customer data outranks the rules that forbid a copy, a value or a name. Each relaxation stays only when a measurement shows a gain (DECIDED, owner directive, 2026-12-03)

Owner directive, 2026-12-03, in chat. It came after a comparison with HelixDB helix-foundry. That tool copies every source to object storage and a graph database. An agent drafts the ontology from full rows, a person approves it, and then people ask. Board: task 4967 (SEM-V0), research task 4964, epic 3731. Owning spec: **`specs/semantic_model.md` §15**.

```text
"Copying every customer's data and sending full rows to an AI breaks our rule of reading data where it lives and never copying it. This rule can be broken if it actually makes the ontology better and creates a more powerful system for querying over user data. The importance is user experience, accuracy, and the data. These kinds of rules that prevent us from giving the best kind of accuracy and intelligence over user data should be removed and changed."
```

1. **D247.1: the order of the rules.** The member's experience, the accuracy of an answer and the data come first. A rule that only stops a copy, a value or a name yields to a measured gain. A rule that keeps a tenant or a member apart does not yield (D247.4).
2. **D247.2: amended now.** The owner named one rule: read data where it lives, and never copy it (D105.2). The agent mapped the other rules below from the owner's words "these kinds of rules". Each one now permits more:
   - (a) **D105.2, "Federate, never copy".** A table may hold a copy or an index of the rows of another app or of a connection, where it measures better. The source stays the system of record. Each read still goes through the one seam `gateway/retrieval/` (D105.1).
   - (b) **D128.1, "a graph of pointers", and `knowledge_graph.md` §3.4.** The graph may store and compare names and values. Identity matching may compare the name, the address, the phone, the domain and the company of each candidate. An entity card may show a cached name.
   - (c) **Rule 6 of `semantic_model.md` §3.3 (`shape_only`), D-SEM-5 (D226 item 4), and "never a value" of SEM-18.** The profiler and the model may read real values and samples. The model body may keep values in named value fields. A source may get a stored value index. The re-ask of the CRM mapping may send a real value in place of its pattern class (`crm_platform.md` §18.9.4 rule 3). A value may be an input of the decide step of SEM-13b. The output of the decide step stays a closed choice. (Row SEM-V8, from the answer of D247.5, adds a separate draft meaning that an admin approves.)
   - (d) **"Nothing is cached" (`semantic_model.md` §3.3 point 2) and the `label` NULL rule of KG-20.** A name or a value may be cached. It carries the visibility key of `semantic_model.md` §15.2.
   - (e) **What stays of SEM-18 option A.** Only "never a value" bends. Metorite still holds no database password, and no count runs in SQL on a source.
3. **D247.3: the condition.** Each relaxation ships dark behind its own flag, with a named measurement. It stays only when the measurement shows a gain. The owner approves each flag flip (D218.5).
   - (a) `semantic_model.md` §15.7 names one measurement for each relaxation. They are the AMBIGUOUS identity set, the CRM mapping eval and the profiler eval (SEM-13c). The others are scripted questions on a synthetic server, KG-1 recall@5 and the Books questions of KG-1.
   - (b) Row SEM-VM builds each measurement and records its baseline before any flag flips. KG-1's 0.55 came from staging, which D144 retired, so SEM-VM measures it again. An eval run that costs more than USD 0.50 needs the owner first.
4. **D247.4: kept, because a copy without these rules is a leak.** They keep tenants and members apart, and they do not limit accuracy:
   - (a) FORCE ROW LEVEL SECURITY and `organization_id` on each new table, bound at the `get_db()` seam (D15, R5).
   - (b) Member visibility (D236.2). A member sees a record, an entity, a name or a value only when the member can open a source record of it. A copy never shows a member more than a live read of the source shows.
   - (c) No learning and no data across orgs (D-SEM-9, D187 item 4).
   - (d) Mem0 and Graphiti stay off (KG-9, KG-11, D132.4).
   - (e) Each model call goes through the one Router of the operator console. Each vector comes from the one embed door.
   - (f) No value of a source in a log line, a trace or an error text.
5. **D247.5: asked of the owner on task 4964, and answered yes on 2026-12-03 (answer 925d1c68).** `semantic_model.md` §15.9 holds the rows. Each change ships behind a flag with its own accuracy test, and stays only if it measures better. D247 itself did not change these:
   - (a) No model in retrieval (D105.3, D128.4).
   - (b) Descriptions that code builds from closed choices only (the decide step of SEM-13b). D247.2(c) lets a value into that step, and its output stays a closed choice.
   - (c) The typed query grammar only (D-SEM-3, Option A). A model writes no SQL.
   - (d) HX-7, company research at sign-up.
6. **D247.6: customer values reach a model provider.** Before a flag that sends values to a model flips, the agent reads the live chain of each tier that the slice uses, fallbacks included. It lists the no-training and retention terms of each provider in that chain. The owner signs them off on the task (`semantic_model.md` §15.5).
7. **D247.7: the order holds.** SEM-14 and SEM-15, the reader of the profiler, stay first in rung 3 of `semantic_model.md` §10. Rung 1 of §15.8 adds no new copy.

**Revisit.** Only the owner confirms or reopens this.

Fence: each row of `semantic_model.md` §15.8 names its test. Until a row lands, its rule is advisory (R7). The SAFETY fence `test_semantic_shape_only.py` keeps the old rule until SEM-V5 changes it, in the pull request that changes the code. `tests/unit/test_decision_ids.py` fails when two D247 entries exist. **Re-check this number at merge.** On 2026-12-03, main held D246, and no open pull request named D247.

### D248 — A run with no viewer writes only by a parked decision that the `run_as` member answers (DECIDED, owner answer, 2026-12-02)

Owner answer, 2026-12-02, in Metorite (answer `03dcf196`), on task 1413 (STU-B6). The audit of B6 asked five questions and gave a recommendation for each. Owning spec: **`specs/ai_studio.md` §19.2**. Rows: `specs/ai_studio_rows/B6.md`, B6c-2 to B6c-8 (epic task 1413, slice task 5022). It builds on D131, D180.3 and AUTO-7b.

```text
"Accept all five recommendations"
```

1. **D248.1: the classes a run with no viewer may write.** The run writes nothing directly. A class B write of the install's own objects parks one AUTO-7b decision (D131.2, level 2). A class C write and the five acts of D131.7 always park. A delete never runs unattended. Class X stays refused.
2. **D248.2: who approves a parked write.** The `run_as` member approves it. If nobody answers, the decision expires and the run writes nothing.
3. **D248.3: the member consents.** A named member must consent when another person names that member. A person who names self needs no consent. This adds one nullable column to `package_install` (B6c-2).
4. **D248.4: door ops as `run_as`.** A run may now use class A catalog reads and reads through org connections. Reads through personal connections wait for D248.3. Logic modules wait for D248.1.
5. **D248.5: credits.** A model call with no viewer spends the org pool. The cap of each install limits it.

**Not decided here.** Four points stay open. The rows of B6c-4, B6c-6 and B6c-8 name them.

- (a) How a run with no request proves its `run_as` member to a door op. Which fence stops a request from forging that proof?
- (b) Which path settles a parked write for a caller that is not a workflow? Who decides when the workflow author is not the `run_as` member?
- (c) What a yes does to a delete. D248.1 says both that class C always parks and that a delete never runs unattended. The row of B6c-6 refuses a delete by default.
- (d) The column or manifest key of the cap per install, its default and the answer at the cap. Any spend enforcement is OWNER-GATE (`work_plan.md` §6.0 A1 and A2, CLAUDE.md §3a rule 3).

**Revisit.** Only the owner confirms or reopens this.

Fence: each row of B6c-2 to B6c-8 names its test. Until a row lands, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D248 entries exist. Each flag flip of these slices stays an owner act. This is the rule of D218 step 4, and it is not part of the owner answer. **Re-check this number at merge.** On 2026-12-04, main held D247, and no open pull request named D248.

### D249 — Only the addressee answers an addressed agent question, or an admin that the addressee chose as a stand-in (DECIDED, owner answer, 2026-12-01)

Owner answer, 2026-12-01, in Metorite (answer `3ee46df4`), on task 4821 (Q24). Board: **WS-MCP**. Owning spec: **`specs/agent_coordination.md` §5.13.8**. Slices: SW-121 and SW-121a to SW-121f.

```text
"The main addressee could authorize other admins to answer questions on his
behalf, without which the main addressee is the only person that can answer
the question. Figure out this entire mechanism. So again, in the chat itself,
the addressee would be able to allow other admins to answer questions on
their behalf, and this gets saved in some setting. Figure out a nice UI/UX
surface for being able to do this, and also allow the ability to do this via
the chat surface."
```

**The label and the text.** The owner picked the option with the label "No change". The text asks for this change. The spec follows the text. The preview before the flag flip asks the owner to confirm this reading.

1. **D249.1: the addressee only.** When an agent question names a person in `for`, only that person answers it. Without a stand-in, nobody else does. A question with no `for` keeps its rule.
2. **D249.2: a stand-in.** The addressee may let other admins answer for them. A setting stores it. Each answer of a stand-in records both people.
3. **D249.3: two surfaces.** The addressee sets a stand-in on a settings surface, and in the chat.

**What it amends, for an addressed question only.**

- **D-EA-14 point 2** (`external_agent_access.md` §12.8). The creator, an assignee, the run's member, and an owner, admin or manager who is not named do not answer.
- **D239.2.** The named person is the whole answer set, plus the stand-ins. D239.2 added that person to the set.
- **D183.6.** The app lead who is not named does not answer.
- **D186.10 (SW-75).** A policy never answers an addressed question.
- **D243.5.** It lets Ishaan answer as an assignee. That stops for a question that names the owner in `for`. The owner answered Q24g of the spec with a second named person, `also_for` (answer `8e5baab5`). SW-121f builds it, and it amends D239.1. The flag does not flip before SW-121f lands.

**The D239.1 amendment, built (SW-121f, task 5042, 2026-12-09).** A question may name a second person in `content.also_for`, beside `for`, which stays one string (R6). The second person passes each test of `for`. That person is not the run's member, so a member never approves their own run. That person is not the person in `for` either. A refusal is 422 `also_for_refused`.

With `AGENT_ANSWER_ADDRESSEE_ORGS` on, both named people answer as `addressee`. With the flag off, `also_for` gives no right. For me lists the question for both people with `why` `asked_you`. The bell and a stand-in follow `for` only. Fence: `tests/unit/test_agent_ask_for_r8.py` and `tests/unit/test_answer_addressee_r8.py`.

**Q24a to Q24h: decided, 2026-12-04.** The owner chose "Approve the spec with every recommended answer" on task 4821 (answer `8e5baab5`). Each point of `agent_coordination.md` §5.13.8 holds its recommendation as the answer. One orchestrator reading narrows Q24c (2026-12-06, task 5444). A flag flip, a production act, money or identity stays with the giver, also for a stand-in. §5.13.8 "The answers to Q24a to Q24h" holds it, and the owner sees it again at the head of SW-121a.

This decision flips no flag. The rule ships dark behind `AGENT_ANSWER_ADDRESSEE_ORGS`, and the flip is an owner act (D218 step 4).

**Revisit.** Only the owner confirms or reopens this.

Fence: each slice of §5.13.8 names its test. Until SW-121 lands, the rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D249 entries exist. **Re-check this number at merge.** On 2026-12-04, main held D248, and this branch took D249.

### D250 — A tag run of a group bot reads back as far as it needs, to 500 messages or 7 days (DECIDED, owner answer, 2026-12-04)

Owner ask and answer, 2026-12-04, recorded on task 5107. Owning spec: **`specs/whatsapp_assistant_channel.md` §19.3** (CH-TEAM-4). Row: FO-74 of `specs/front_office_apps.md`. It replaces W-CHT-1 and the 50-message limit of CH-TEAM-4 item 4.

```text
"ingest a history of messages even before the tag message, so that it has context about the tag and the tasks that need to be done. It goes back as much as needed, to some limit in terms of messages."
```

The accepted limit is 500 messages or 7 days. An admin can change it, never past the retention period of D241.11.

**The order, from the same day.** FO Rung 7 builds now, for Hathi Labs only, on the trial. This amends D241.8 for Rung 7 only.

Fence: `tests/unit/test_team_channel_readback_r8.py` (planned, FO-74). Until FO-74 lands, the rule is advisory (R7). **Re-check this number at merge.**

### D251 — A member can get a summary of the company groups that the member can read, in the member's own run (DECIDED, owner answer, 2026-12-04)

Owner ask and answer, 2026-12-04, recorded on task 5108. Owning spec: **`specs/whatsapp_assistant_channel.md` §19.3** (CH-TEAM-4). Row: FO-75 of `specs/front_office_apps.md`. It amends CH-TEAM-4 item 5 and done-when 7.

```text
"summarize messages across the company to people asking, so that we're able to understand summaries of what happened on WhatsApp."
```

The summary reads only the groups that the asker can read. **Amended by D271:** the reader list of the group decides that, and not the bound `group:<slug>`. It stays in the chat thread of the asker. Memory, Knowledge and a profile get no group message and no summary.

Fence: `tests/unit/test_team_chats_day_r8.py`, `tests/unit/test_team_chats_structure.py` and `tests/unit/test_team_chats_guards_r8.py`. TC-9b (task 6321) built the tool, and FO-75 (task 5108) checked it. **Re-check this number at merge.**

### D252 — The outside orchestrator holds the reach to each machine, and Metorite holds no key and no login (DECIDED, owner answer, 2026-12-04)

Owner ask in chat, 2026-12-04, and an accepted recommendation, recorded on epic 5078. Owning spec: **`specs/agent_coordination.md` §3.14**. It fits D237.5 and D186.6.

1. The outside orchestrator holds the reach to each machine, and it does the connection, the handshake and the logging. Metorite gives the tools and the skills. **Amended by D268 (owner, task 5960, FORGE-7b):** on a machine with a Foreman, the orchestrator needs no reach for a start or a stop. The Foreman calls Metorite and gets the order. Metorite still calls no machine.
2. Metorite holds no SSH key and no provider login, and it switches nothing by itself.
3. A login token never leaves its machine.
4. Metorite stores only the masked account, the provider, the plan, the use and the reset time.
5. Signing in stays the job of a person.
6. A customer who gets the switcher gets the switch core only.

Fence: `tests/unit/test_agent_box_health_no_secret.py` (planned, FLEET-8). Until FLEET-8 lands, each rule is advisory (R7). **Re-check this number at merge.**

### D253 — An app with many parts opens on its own Home (DECIDED, owner request, 2026-12-04)

`specs/navigation_shell.md` §4.6 owns the design. It records D253.1 to D253.7 in §4.6.1.

1. **Owner.** An app with many parts gets a Home. Home is the main door to the parts, and it shows the state of each part. It is not the Projects Reports Overview.
2. **Chosen by metorite-78**, under the owner's "I leave to you". Home is a view, and it computes nothing new. One frame serves core apps and Studio apps.
3. **Default.** Home is the first page behind `APP_HOME_ORGS`. Each member may choose "Open where I left off" for each app.
4. **Scope.** §4.6.4 lists the apps that get a Home. Rung 1 is Projects, in epic 5126.

This decision flips no flag. The flip is an owner act (D218 step 4).

**Revisit.** Only the owner confirms or reopens this.

Fence: §4.6.9 names the test of each slice. Until a slice builds its fence, its rule is advisory (R7).

### D254 — Metorite refuses a broken mail row, catches it within an hour and files it on the board (DECIDED, owner request, 2026-12-05)

`specs/email_app_master_plan.md` §24 owns the design. Epic 5250 holds the slices.

1. **Owner, 2026-12-05.** The system must stop such a defect from happening again. Epic 5250 holds the owner's words. The incident is task 5248: 213 empty mail rows, found by the owner after 8 days.
2. **Six invariants** of a stored mail row, each with one class key, one predicate and one severity (§24.2).
3. **An hourly health check** through the job queue's seed hook. It files one task for each (org, mailbox, class) through `intake.capture_task_in`, on the operator's board. By default the task holds no org id, mailbox id or row id, as D225 holds (§24.3).
4. **The done rule.** A sync or connector feature is done only when its health check reads zero on a live canary 24 hours after the release (`engineering_practice.md` §7 item 7).
5. **Proposed by gcp-rsa** under lane-orch's dispatch: the operator board as the target, the seams of point 3, and the cap of 10 tasks a run. The owner confirms what crosses the tenant boundary in DIG-Q1 (§24.10) before the flip.

This decision flips no flag. `MAIL_HEALTH_ORGS` stays off, and the two settings stay empty, until the owner sets them (D218 step 4).

**Revisit.** Only the owner confirms or reopens this.

Fence: §24.8 names the test of each slice. Until a slice builds its fence, its rule is advisory (R7).

### D255 — One Studio: an app is a folder, one three-pane IDE, the server join, the outside push (DECIDED, owner, 2026-12-05)

Owner ask in chat, 2026-12-05, and an accepted recommendation, recorded on epic 5271. Owning spec: **`specs/ai_studio.md` §6.3, §6.5 and §6.7** (ONE-0, task 5272). It supersedes the IDE layout of D193 and the CLI join of D202.10.

```text
"Go ahead with all your recommended actions"
```

1. **One mode.** Studio has ONE mode for every member, with no simple mode and no complex mode. Chat is the main way to build, and the code stays one click away.
2. **Three panes.** Files are on the left, and Ctrl+B folds them away. The running app is in the middle. Mira is open on the right. A file opens as an editor tab beside the app. The Data, Views, Pages and Code tabs go. The Problems panel shows only when a problem exists.
3. **The real app in the middle.** The middle pane draws the app in the app frame of D219, on sample rows.
4. **An app is a folder.** `app.json`, `data/*.json`, `pages/*.page.json` or `pages/*.tsx`, `logic/*`, `workflows/*.json`, `skill/SKILL.md` and `AGENTS.md`. The server joins the folder into the one manifest and splits it again, in `join_folder()` of `acb_common/studio_folder.py`. Studio, the MCP and the CLI use that one join.
5. **The outside push.** Claude Code or Antigravity pushes the same folder through `studio_pull`, `studio_check` and `studio_push`, as a draft only. A push never publishes. The member previews and publishes in Studio. **Amended by the owner, 2026-12-23 (task 6502):** "an external coding agent can directly publish and edit AI Studio apps if that particular user has the relevant permission". So `studio_publish` publishes when the member asks. It is dark behind `STUDIO_MCP_PUBLISH_ORGS`, and `ai_studio.md` §6.9 owns it.
6. **The pause.** Until Demo A, a lane finishes only a Studio slice with an open PR. It takes no new Studio slice outside epic 5271. The CE slices do not pause: CE-3 (task 4792), CE-4 (task 4793) and its children 5047 and 5208 to 5211.
7. **Kept.** Data only through the door, as the viewer (D146). Member code in the sandboxed frame, compiled in the browser, source only (D202.4). Server code on the off-box sandbox (D127.2). One UI kit (L4). Prebuilt first (D245).

**Already done, 2026-12-05.** Custom screens are on for all orgs. `STUDIO_CODE_SCREENS_ORGS=*` and `STUDIO_CODE_APPROVAL_ORGS=*` are live, from a flag reload at 08:55:57 UTC. `NEXT_PUBLIC_STUDIO_CODE_SCREENS=1` and `NEXT_PUBLIC_STUDIO_FILES=1` go into the build at the 13:30 UTC release.

**The ladder (D211).** Demo A (rung 1, task 5281): "I chat with Mira beside my real app, and I open its files." Demo B (rung 2, task 5282): "Claude Code on my laptop pushes an app into Studio, and I publish it."

Fence: §6.7 of the spec names the test of each slice. Until a slice builds its fence, its rule is advisory (R7). The pause stays advisory, and the board order holds it. **Re-check this number at merge.**

### D256 — A connection has one lifecycle: one state, one act, and the same words on each surface (DECIDED, owner request, 2026-12-05)

Epic task 5236, FLOW-0 task 5239. Owning spec: **`specs/integrations_console.md` §3.11** and §7.6. The connect rules are in `specs/api_connections.md` §2.2a, §2.2b and §2.11.

1. **One field.** The gateway sends `attention` (`none`, `finishing`, `reconnect`, `more_access`, `disconnected`), with `reasons` and `missing`. No client computes a state.
2. **One act.** Each surface shows one act for one state. A member who is not an admin reads "ask an admin".
3. **Granted scopes.** A row stores the scopes that the provider granted, when the token answer names them.
4. **Soft re-approval.** A new class A operation that the granted scopes cover asks nothing. A new write refuses only itself. The org templates follow the same rule, which **changes D-API-10** for them. Salesforce stays strict.
5. **Reconnect.** It updates the same row, keeps the settings and the grant, and picks the same Zoho organization.
6. **One link and one bell.** A deep link opens the connect dialog. The admin bell holds one item until the state changes.

Out of scope: a mailbox reconnect, new providers and writes (API-9). Fence: §7.6 of the spec names the test of each slice. Until a slice builds its fence, its rule is advisory (R7). `tests/unit/test_decision_ids.py` fails when two D256 entries exist. **Re-check this number at merge.**

### D257 — The company model: one ontology of each company, with types in three layers, built with its members by role, in the place of CI rung 3 (DECIDED, owner in chat, 2026-12-05, confirmed 2026-12-06)

Owner ask in chat, 2026-12-05, then the owner's answer to the seven recommendations O-1 to O-7 of the plan on task 5296. Owning spec: **`specs/company_model.md`** (WS-ONT). Epic: task 5304. Research: `research/company_ontology_2026-12.md`.

```text
"I want to plan out a formal ontology system for Metorite. I think we've already thought about this, but I want to ensure that this becomes a core part of the product and is properly used across the entire application by the AI."
"okay, set up the plan on Metorite. See if this needs to be part of an existing sub-project or a new sub-project you'll be creating, but create a proper ontology system that properly integrates with the rest of the application. Other building blocks of the application might need to be updated to ensure that it properly works with the ontology system."
```

The owner did not tick the options on the task. The agent metorite-78 read the words "okay, set up the plan" as a yes to all seven, and recorded it on task 5296 (answer a8d32f0e). On 2026-12-06 the owner confirmed in chat: "confirm all seven, go ahead". The agent recorded that answer on epic task 5304.

1. **O-1, types in three layers.** The 10 core types of `knowledge_graph.md` §3.1a stay in code. An industry pack adds types as data. A company adds its own types, and a person certifies each one. This amends the closed list of §3.1a. The list stays the core. SEM-20 v1 maps a source to the core and pack types, and company types join later (ONT-5b).
2. **O-2, who certifies.** The admin certifies a part of the company model. So does the holder of an area, for that area only. The admin names each holder. A part of a source model keeps D-SEM-4. A part of two areas needs the admin.
3. **O-3, routing.** The block "Roles and reporting lines" may route a model question. It goes to the area holder, then to the admin. This amends D235.3, which named nudges only. It opens no read and adds no subject (D12).
4. **O-4, the question budget.** A session that the member starts holds at most 8 questions. Outside a session, a model question counts inside the daily budget of D-PZ-13. That budget is 1 a day, with a 14-day wait after a dismiss. Model questions also get a cap of 2 a week. This amends D-PZ-13 in two ways: the session and the weekly cap. A setup-coach question keeps D-PZ-13 as it is.
5. **O-5, one owning spec and no new block.** `specs/company_model.md` owns the new parts. The model is the company level of the block "Data meaning". The cohesion-map row of company terms and rules splits. A rule about how records relate goes to the company model. Terms and prose rules stay in org memory.
6. **O-6, the name and the place.** Customers see "Company model", with the page title "How <company> works", in AI Studio. Every member reads it. The admin and the holders change it.
7. **O-7, the order.** ONT-1 takes the place of CI rung 3 in the D235 order. CI rungs 1, 2 and 4 go first. Tasks 4164, 4165 and 4167 block ONT-1a (task 5312). ONT-1 absorbs SEM-16, SEM-20 and SEM-21 only. The other rows of CI rung 3 and its demo (task 4166) stay. This amends D235.5. **Amended 2026-12-06 (owner answer on task 5304):** CI rung 4 (task 4167) no longer blocks ONT-1a. ONT-1a is pure code, and it reads neither open slice of rung 4. MEM-12 (task 4194) blocks ONT-2b (task 5320) instead. PZ-56 (task 4190) blocks no ONT slice. CI rungs 1 and 2 still block ONT-1a. **Amended 2026-12-28 (D276.4):** CI rung 2 (task 4165) no longer blocks ONT-1a.

The binding rules stay. They are D12, D15, D235.4 (a model proposes, a person certifies), D236.2 and D247 with its measurement. No person gets a score, and a finding's entity is never a person. This decision flips no flag and opens no owner gate.

Fence: `tests/unit/test_decision_ids.py` fails when two D257 entries merge. `tests/unit/test_cohesion_map.py` checks the new map row. The fences of each row of `company_model.md` §9 are advisory until their slices build them. **Re-check this number at merge.**

### D258 — Each member who can use AI Studio may write code, and an admin may restrict code to named people (DECIDED, owner, 2026-12-07)

Owner words in chat, 17:05 UTC, relayed by metorite-78 on 2026-12-07. Task 5540. Owning spec: **`specs/ai_studio_rows/J7.md`** (J7-OPEN). Board: **WS-STU**.

```text
"I don't want any unnecessary limitations, just to prevent people from building
small applications for their own workflows that connect with the rest of
Metorite, depending on their access control level."
```

**It amends D202 item 3, the line "Writing code is off by default". It reopens no other decision.**

1. **The default.** Each member who holds `feature:studio` may write code. No list is needed.
2. **The restriction is optional.** An admin turns it on in Studio settings, then names people and groups (D12 grants). While it is off, the settings page says "Everyone who can use AI Studio".
3. **An org with a list keeps it.** An org whose stored list names a person or a group stays restricted. A save that removes the last name never opens the org.
4. **What stays.** The pause switch of the org stops all code. A private draft stays private. The sharing and approval rules do not change: tasks 5543 and 5550 own them. A second holder of `studio:publish` still approves a version before another member runs it.
5. **Dark first.** `STUDIO_CODE_OPEN_ORGS` holds the new default, and it is empty by default. Empty means the rule of D202 item 3. The flip is the gate `enforcement-flip`. The admins default of task 5540 (`STUDIO_CODE_ADMINS_ORGS`, never set) is withdrawn.

Fence: `tests/unit/test_studio_code_right.py` (the D258 section) and `tests/unit/test_studio_code_right_r8.py` (R8). `tests/unit/test_studio_code_approval_r8.py::test_r8_an_open_org_still_needs_a_second_holder_to_approve` holds item 4. `tests/unit/test_decision_ids.py` fails when two D258 entries merge. **Re-check this number at merge.**

### D259 — Apps ship from GitHub through a checked catalog, and an organization may load a repository of its own (DECIDED, owner, 2026-12-08)

Owner words in chat, 2026-12-08, recorded on task 5575: "approved, go ahead with all four". Owning spec: **`specs/app_store.md`**. Board: **WS-STU**. Epic STU-PUB, task 5575.

```text
Q1: one `aroh-apps` repo for Aroh apps; a repo for each app is accepted for community.
Q2: the catalog lives in the Operator Console, staged in HathiLabs, then promoted.
Q3: Install is a managed copy with updates; "Use as a starting point" is a private fork with none.
Q4: "Load from GitHub" for org admins, off by default, with an unreviewed warning, and the same containment for every source.
```

The question that the owner approved also says that an update comes "by an admin or by auto-update" (task 5575).

**It amends `app_marketplace.md` §1.2 items 1, 3, 4 and 7, §3 and §5.1** (`app_store.md` §13). It opens the third-party publisher of D207.3 for free apps only. A paid app still needs an owner decision. This decision flips no flag.

Fence: `tests/unit/test_decision_ids.py` fails when two D259 entries merge. The fences of `app_store.md` §9 are advisory until their slices build them. **Re-check this number at merge.**

### D260 — A process fence that a PR turns red blocks pr-check (DECIDED, owner, 2026-12-08)

D260 (2026-12-08, owner, task 5619 option A, answer `c037c8f7`). A process fence that passes on the PR base and fails on the PR head blocks `pr-check`. An old failure stays advisory. The base is the first parent of the merge commit that CI tests. The rule fails open when the base run gives no verdict.

Why: PR 3885 and PR 3953 turned main red on 2026-12-08, because the Lint job only gave a warning. Owning spec: **`specs/engineering_practice.md`** §7a. Task 5640.

Fence: `tests/unit/test_process_fence_ratchet.py`. `tests/unit/test_decision_ids.py` fails when two D260 entries merge. **Re-check this number at merge.**

### D261 — Email Insights is ON by default for each mailbox, and it reads the imported history (DECIDED, owner, 2026-12-08)

Owner words in the Claude Code chat, 2026-12-08, to the question "facts on history? on by default?", recorded on task 5644. Owning spec: **`specs/email_app_master_plan.md`** §13 (D-EM-76). Board: **WS-17**, task 5644.

```text
facts on history and on by default
```

1. **ON by default.** A mailbox with no settings row reads Insights ON. Only a member who chose OFF keeps it off. Migration 682 adds the stamp `insights_chosen_at`, because the old column stored false for each save of another field. A false with no stamp reads ON. `insights_store.opt_in_sql` is the one text of the rule. It amends D-EM-39 and D-EM-44.
2. **History in.** The Insights job reads the imported history mail. Rules, cleanup, auto-archive and follow-ups still skip it (HIST-2b). It amends D-EM-74 and the rule "No rules and no Insights on the history" of §14.4.5b, for Insights only.
3. **The dark gate stays.** `EMAIL_INSIGHTS` (default false) and the screen mode `email.insights_screen` gate the job. The flip stays an owner act (§6, row D4). `scripts/backfill_email_insights.py` (a second PR) reads the history with a hard `--max-calls`.

Fence: `tests/unit/test_email_insights_job.py` (`email-insights-job-default-on`). `tests/unit/test_decision_ids.py` fails when two D261 entries merge. **Re-check this number at merge.** D260 is on main, and D262 and D263 sit in open PRs.

### D262 — Prepared work: Mira prepares the work that arrives, a person approves every act that leaves the company, and direction stays optional (DECIDED, owner in chat, 2026-12-09)

Owner words in chat, 2026-12-09: "I agree that founders do not use it ... we should still help executionally. This should not become a requirement ..." Then: "Wherever necessary, a human in the loop should be there." Then, on the access choice: "go ahead with your recommendation". Then, on the Company map: "yes, go with your recommendation for decision 5".

Owning section: **`specs/proactive_agent.md` §13**. Board: the epic "PW · Prepared work" (task 5786) in the project Proactive Intelligence. PW-0 is task 5709.

1. Mira prepares work across sales, finance, operations, service and internal follow-up: a reply draft, a document, a task. A person approves each act that leaves the company, moves money or writes the books. This restates D131 rule 4 and D124.2. It adds no new gate. An internal act that can be undone stays ungated (D131 "Act and report").
2. Prepared work lives in the surfaces that exist. They are the email drafts (`email_ai_drafts`), the My Day groups "Needs you" and "Ready for you", and the held card. `pm_decisions` holds an ask to a named second approver. Prepared work adds no app and no approval stack.
3. **Access, option (a) now.** A routine that reads the books reaches only the admin who connected them (`proactive_loop.md` §8.5). Option (b) is a narrow read: a named role sees named figures from the books. It is a later HIGH slice, with its own decision.
4. Direction stays optional. D262 adds no Compass app, and a company needs no setup to use Aroh.
5. Rung 1 is the drafted follow-up on the `no_answer` card.
6. **The Company map** is a read-only app under "Across teams". It shows the value flow and the connections of the company. The owner and the admins see it first, and each role sees its stretch after option (b). Under option (a), only the admin who connected the books sees the figures of a books stretch. It holds no prepared work. Its side panel opens the work in My Day. Items 2 and 4 still hold for prepared work. Owning section: §13.10. Slices MAP-1 to MAP-6 are tasks 5810 to 5815.

**It withdraws the Compass plan of 2026-12-08** (WS-DIR, never merged). This decision flips no flag.

Fence: `tests/unit/test_decision_ids.py` fails when two D262 entries merge. **Re-check this number at merge:** branches held D261.

### D263 — Money measures are a Finance area of the company model, and a person certifies the cost split (DECIDED, owner in chat, 2026-12-09)

Owner words in chat, 2026-12-09: "yes, go with your recommendation". The recommendation was this: the money measures are a Finance area of the company model, and the owner or the accountant certifies the cost split.

Owning section: **`specs/company_model.md` §3.9**. Slices FIN-1 to FIN-5 (tasks 5820 to 5824) and their demo (task 5825) are §9.3a, under epic 5304.

1. Finance is an area of the Manufacturer pack, beside the seven areas of D257. The admin names its holder (O-2).
2. The money measures are measure parts, each with one definition (ONT-3d). The cash measures are debtor, creditor and stock days, and customer concentration. The others are margin by product family and by customer, and win rate, cycle time and deal size by channel.
3. They read the books and the CRM through the connectors. Aroh keeps no second ledger (D128).
4. Mira proposes the cost split. The holder of the Finance area certifies it. A surface shows no margin before the certify.
5. Option (a) holds (D262 item 3). Only the admin who connected the books sees a figure from the books. Until option (b), that admin holds the Finance area.
6. The rupees at stake on a finding, the chat and the Company map read these definitions.

It adds one area to D257 and flips no flag.

Fence: `tests/unit/test_decision_ids.py` fails when two D263 entries merge. **Re-check this number at merge.**

### D264 — One fenced SECURITY DEFINER function for the keyword search of mail (DECIDED, owner, 2026-12-09)

D264 (2026-12-09, owner, task 5832 Q1 "Allow one fenced search function", answer `8a6c255a`). The gateway may call ONE SECURITY DEFINER function that applies the tenant predicate itself: `email_search_ids` (migration 670). It serves the keyword search of mail only. It is an exception to the rule of `docs/rls_and_indexes.md` against a second tenant seam (D15, R5). Another such function needs a new owner decision.

The limits: the tenant comes only from `app.tenant_id`, and no parameter names an org. The function returns ids only. The route reads each row again as the app role, so FORCE RLS and `mailbox_predicate` check it a second time. The mailboxes come from the mailbox seam, never from request input. EXECUTE goes to `acb_app` only.

Why: under FORCE RLS `@@` is not leakproof, so the app role gets no GIN index. On production a keyword search read each mail of the tenant (0.5 s on 56k mails). The function reads the GIN index `(account_id, fts)` of migration 671 as its owner. Owning doc: **`docs/rls_and_indexes.md`**, "The one exception". Task 5873 (FS-5b, epic 5827). It ships dark behind `MAIL_SEARCH_INDEX_ORGS`.

Fences: `tests/unit/test_email_search_ids_source.py` and `tests/unit/test_email_search_ids_r8.py`. `tests/unit/test_decision_ids.py` fails when two D264 entries merge. D261, D262 and D263 sit in open PRs 4077, 4078 and 4103 on 2026-12-10. **Re-check this number at merge.**

### D265 — Keep the intent: an intent page, a live walk, a dark list, and state on the board only (DECIDED, owner, 2026-12-10)

D265 (2026-12-10, owner, in chat: "apply A-D everywhere"). The owner asked if our planning is comprehensive, or so complex that the intent gets lost on the board. The answer was: it is comprehensive, and the intent does get lost, because nothing checks the result against the plan. Four rules now bind each feature with more than one slice.

A. One committed intent page for each feature, and a Why line with its link on each task. B. A rung closes only after a walk on production with real data. C. Each thing that ships dark gets a dated flip task. D. State lives on the board only (D118).

Why: the live walk of the CRM on 2026-12-10 found reports that pass their tests and mislead on real data. Owning spec: **`specs/orchestration_playbook.md`** §6d, "Keep the intent". It amends the "Done" rule of D211.

Fence: advisory, and task 5903 builds it. `tests/unit/test_decision_ids.py` fails when two D265 entries merge. **Re-check this number at merge.**

### D266 — Web forms are on for every organization, and the lawyer's read no longer blocks a form (DECIDED, owner, 2026-12-10)

D266 (2026-12-10, owner, in chat: "you can turn on web forms, public form page, thank you email … for all organizations"). On 2026-12-09 the owner answered Q7 on task 2733 and let Fracktal Works go live before the lawyer reads the consent wording. This entry extends that to every organization. It amends D175.4 and D246.

1. **The flags.** `PUBLIC_DOOR_ORGS`, `CRM_FORMS_ORGS` and `CRM_FORMS_MAIL_ORGS` are `*` on production since 05:09 UTC.
2. **What stays.** The consent wording keeps its version, and each record stores it. A thank-you mail still needs the approval of the mailbox owner, for each form. A Mirror organization gets no form. The lawyer still reads the wording, and that no longer blocks a form.
3. **Unattended workflows are on for each organization too** (owner, in chat: "yes turn on workflows for all"). `WORKFLOW_UNATTENDED_ORGS` lists 16 ids since 06:46 UTC, because the flag ignores `*`. Task 5902 changes that. The owner then said "yes, turn on the master switch". `WORKFLOW_SCHEDULER_ENABLED` is `true` in the production file since 07:16 UTC, and it takes effect at the next restart.

Owning spec: **`specs/crm_conversational.md`** CRM-M10 and CRM-M11.

Fence: none. A flag value is production state. `tests/unit/test_decision_ids.py` fails when two D266 entries merge. **Re-check this number at merge.**

### D267 — A member connects several Google and Outlook calendars, one connection row for each account (DECIDED, owner, 2026-12-10)

D267 (2026-12-10 07:33 UTC, owner, in Claude Code chat: "yes, allow several Google and Outlook calendars per person"). The owner has mailboxes at three companies: one on Google and two on Outlook. This amends D215 point 3 ("one `integration_connections` row for each member and provider").

1. **The key.** A calendar connection is one row for each organization, member, provider and account. `integration_connections.account_key` holds the account. It is a generated column: `provider_meta.account_id` for `owning_app = 'calendar'`, and '' for every other app. So every other app keeps one row.
2. **Two releases (R6).** The code before this change names the 5-part key in each `ON CONFLICT`. Postgres then needs a unique index on exactly those parts. So migration 681 adds the 6-part index beside the old one (CE-10i-1). A later release drops the old index (CE-10i-2), after CE-10i-1 serves on every deployment.
3. **Connect.** A consent for a new account adds a row, and never disconnects another account. A consent for an account that has a row refreshes that row. A member has at most 5 accounts for each provider.
4. **Task blocks out.** `push_tasks` is on for the first calendar account of a member, over both providers, and off for each later account. A row that exists keeps its value.

Owning spec: **`specs/calendar_events_reminders.md`** §8.1a point 5, and the §10 rows CE-10i-1 to CE-10i-4 (tasks 5910, 5924, 5925, 5926).

Fence: `tests/unit/test_calendar_account_key_r8.py`. `tests/unit/test_decision_ids.py` fails when two D267 entries merge. **Re-check this number at merge.**

### D268 — Metorite Forge: one session runs many coding agents on many machines, and the machine calls Metorite (DECIDED, owner, 2026-12-10)

D268 (2026-12-10, owner, in chat: "ok, i like the shape, go ahead with the built". On task 5912: "Yes, inside Metorite"). The shape is the product page `docs/forge/index.html` of claude-hub. Owning spec: **`specs/metorite_forge.md`**. Epic 5929.

1. **Metorite is the UI.** The Forge adds no nav entry, no second host and no second MCP.
2. **The machine calls Metorite.** A small program, the Foreman, asks for work. Metorite never calls a machine, and it holds no SSH key and no login (D252.2).
3. **No command travels.** An order says only "start agent X in allowed folder Y on task Z". The Foreman is optional, and it starts any coding CLI.
4. **Four checks for each job:** the person, the project, the account and the room. No third axis (D12). A personal machine is private. A company machine needs its person and an admin.
5. **One machine, many people.** Two logins on one server are one machine with two people on it.
6. **A bug uses the same start**, beside D237. A person starts each fix, and a person approves before a merge.
7. **The load follows the machines.** No customer gets it before 1,000 pretend Foremen pass on a test stack.
8. **"Ask an agent" starts the agent right away** (owner, 2026-12-10, in chat: "yes, let Ask an agent start it right away"). It amends D237.5 and "Metorite starts no session" in one point. The press of a person, or the session of a person that acts as that person, may start an agent. It starts one only on a machine that the person may use. Advice and a timer still start nothing.
9. **The screens stay simple** (owner, 2026-12-10). "Ask an agent" is the one start. No new screen, and no new button on a task (`specs/metorite_forge.md` §11).
10. **The chat starts an agent too, each place and session has a clear name, and the results come back to the task card** (owner, 2026-12-10, in chat). `specs/metorite_forge.md` §11.4 to §11.7 hold it. The chat uses the one route, with one card and a person present.

**What it amends.** Each amendment waits for its slice, and until then the older rule binds. `specs/metorite_forge.md` §13 lists all of them. The owner decided the first one, D237.5 (point 8), and it starts with FORGE-W1. FORGE-7b amends D252.1. The others wait: the owner decision on task 1731, and the thought each minute of D135. The owner approved the shape, and not that list.

Fence: `tests/unit/test_foreman_wire.py` and `tests/unit/test_forge_checks_r8.py` (planned, FORGE-3 and FORGE-4). Until they exist, it is advisory (R7). D267 sits in open PR 4239 on 2026-12-10. **Re-check this number at merge.**

### D269 — Aroh production may go live at once, with no release slot (DECIDED, owner, 2026-12-10)

D269 (2026-12-10, owner, in chat: "change the runbook to allow aroh.si to go live immidiately as well"). A release of Aroh production (`aroh.si`) needs no release slot, no date and no new approval. The three slots of D194 bind `metorite.com` only.

What stays, because a migration cannot roll back (R6): a Cloud SQL backup first, a commit that passed the full suite, and the evidence after. Owning doc: **`deploy/gcp/README.md`** §12a. Task 5942.

Fence: advisory. No check can see when a person releases. `tests/unit/test_decision_ids.py` fails when two D269 entries merge. D267 and D268 sit in open PRs 4239 and 4245 on 2026-12-10. **Re-check this number at merge.**

### D270 — Ishaan may approve each act that deploys Aroh production (DECIDED, owner, 2026-12-10)

D270 (2026-12-10, owner, in chat: "Please give him full permission to be able to deploy Aroh". The owner then said "yes" to the limits below). Ishaan Pilar may approve and run each act that deploys Aroh production. A session of Ishaan does not wait for the owner on these acts.

1. **Covered.** The Google project `aroh-prod`, the box `aroh-prod-1` and the hosts of `aroh.si`. On them: a release, a restart, a setting, a flag, a secret and a Console key. Paid AI on Aroh production is covered. A pull request that changes only `deploy/gcp/` is covered.
2. **The gates it opens.** `specs/customer_console.md` §8 gates 5, 6 and 7, on the Console of Aroh production only.
3. **Not covered.** `metorite.com`, its box, its database and its Console. A charge to a customer. Mail to a customer. A delete or a restore of data. The four acts that `CLAUDE.md` §3a seals.
4. **How an agent asks.** A question about Aroh production names Ishaan or the owner in `for`. The first answer binds. The owner can end this at any time.

This does not give a login. The Google admin gives the rights in `aroh-prod`.

Owning doc: **`deploy/gcp/README.md`** §12a. Task 6020. Fence: advisory. No check can see who approves an act in Google Cloud. **Re-check this number at merge.**

### D271 — The AI chat reads the company's WhatsApp groups, and only the people that the owner names read a group (DECIDED, owner, 2026-12-10)

D271 (2026-12-10, owner, in chat, recorded on task 6030). Owning spec: **`specs/team_chats.md`**. It widens D251 and fixes the store that D241.11 left open.

```text
"The AI chat should be able to have a backup over all the chats or the WhatsApp group and use that also as another source of information about what is happening inside the company."
"only people I name can read"
```

1. **A source for the chat.** A member may search and ask about the groups that the member reads, in the member's own run. D251 gave only a summary.
2. **Who reads.** Only the people that the admin names for the group. An owner or an admin who is not named reads no message. The list names people, and it is not a `group:<slug>`. So it replaces the answer `d3653868` for a read. The bound group still decides a post.
3. **What stays.** Memory, Knowledge, the graph and a profile keep no group message. Each post to a group stays under `specs/whatsapp_assistant_channel.md` §19.
4. **The store.** One new table keyed on `team_channels`. It replaces "FO-46 adds no table".

5. **D115.** The freeze no longer stops the rows of `specs/team_chats.md` §7. Each flag flip stays an owner act.

Fence: `tests/unit/test_team_chats_r8.py` (R8, TC-2a). **Re-check this number at merge.**

### D272 — Every company connects its own WhatsApp number from inside Metorite (DECIDED, owner, 2026-12-12)

D272 (2026-12-12, owner, in chat, recorded on task 6218). Owning spec: **`specs/team_chats.md`** §7.12. It replaces D241.15 point 1 ("It serves the team of Hathi Labs only").

```text
"but i should be doing this via the metorite app no?"
"make it live to conenct the whatsapp number"
"everyone gets the connect button"
"turn it on for all customers"
```

1. **Every company.** An admin of any org presses **Connect WhatsApp** in Team chats, scans a QR with the phone, and picks the groups. The pairing in a server terminal ends. TR1 of `specs/front_office_apps.md` §2.7 no longer binds the service to one org.
2. **One device for each org.** The service holds one linked device for each org that connects. Each device belongs to one org, and its messages reach that org only (R5, R8).
3. **A new per-org flag.** `TEAM_CHATS_CONNECT_ORGS` gates the button and the routes. It ships empty and goes to `*` after the release, on the words above. The flip is an owner act (§6 D4), and the owner asked for `*` with no pilot: "turn it on for all customers". The lawyer review of the notice (task 6166) does not hold the flip.
4. **The risk stays plain.** This is not the official WhatsApp connection, and WhatsApp can block a number that uses it. The page says so before the first scan, and it asks for a company number in normal use for one to two weeks.
5. **What stays.** D271: only the people named on a group's list read it. The service listens only, and it sends nothing. **D286 (2026-12-29) replaces this sentence for a message to a linked member of the same company.** The tag and the answer in a group (FO-71b) stay for Hathi Labs only, under TR4 and TR8, until the owner decides again. The lawyer review of the notice (task 6166) stays open.

Fence: `tests/unit/test_wa_connect_r8.py` (R8, two orgs). **Re-check this number at merge.**

### D273 — An admin sees a usage report that counts each member and never shows content. It amends D192.5 for usage counts (DECIDED, owner, 2026-12-12)

D273 (2026-12-12, owner, in chat, recorded on task 6237). Owning spec: **`specs/launch_surface.md` §12** (ORG-USAGE).

```text
"In the organization app, I want to be able to generate a report of how many queries and how much AI everybody in a particular organization is using. This is so that admins can understand the usage levels of all the people within their organization for an entire day or week and be able to know how many people are actually using the app at what level. They can reprimand people who are not using the platform."
"yes, build the usage report with your recommendations"
```

The owner accepted six recommendations:

1. **Who sees it.** Company admins only, and not managers. The gate is the capability `admin:audit:read`, which exists today. The spec says why in §12.4.
2. **Numbers only.** For each person, the report shows days active, questions asked, AI used, apps used and last active. It never shows a message text, a chat title or a tool text.
3. **Sort, and no score.** An admin can sort by any column to find the least active. One filter, "Not active this week", shows the members with 0 days active, because the accepted recommendation named it ("It has a company total and a 'not active this week' filter"). The report has no overall score, no rank number, no rank column and no league table.
4. **Each person sees their own numbers.** Their Settings page says "Admins can see your usage counts, never your messages."
5. **AI in credits.** The rupee value shows only on the company total.
6. **The amendment.** D192.5 (ALN-Q5, "No report ranks people") no longer stops a report of usage counts for each member. It still binds each other surface. D273 builds on D66(b), the read of AI use for each member by an admin (`specs/customer_console.md`, "The admin's per-member read").

**What does not change.**

- D240 and `specs/people_intelligence.md` §5.2. People intelligence still refuses message counts and app use as evidence of work. No PPL slice reads the usage report.
- `specs/company_model.md` §1.2 item 4. The report gives no score for a person.
- D12. A member never sees the numbers of another member.
- D66. The report shows no model.

**What stays open.** Q-USAGE-1 to Q-USAGE-3 of the spec (§12.9). Each flip of `MEMBER_USAGE_ORGS` stays an owner act.

Fence: `tests/unit/test_decision_ids.py` fails when two D273 entries exist. Each slice of §12.8 names its own fences. **Re-check this number at merge.** Four open `wa-*` branches held D272 on 2026-12-12.

### D274 — Enter on a visible project files the task, and it does not wait in To sort. The screens drop the GTD words. It amends D170 item 1 (DECIDED, owner, 2026-12-23)

D274 (2026-12-23, owner, in chat, recorded on task 6559). Owning spec: **`specs/one_projects_app.md` §9f**. Board: epic 6575.

```text
"Philosophy should be the minimum: the fastest, easiest, low-friction workflow possible, from capturing a task to adding it and processing it into a particular project, and then eventually working on it and completing it."
"Approve this flow, write the spec and make the build tasks"
```

The owner approved a clickable mock. It sets three rules.

1. **Plain words.** No screen shows a GTD word. §9f.4 holds the table. The stored dispositions do not change.
2. **Enter on a visible project plans the task.** When the capture box names a project and the member presses Enter, the task goes to that project. It does not stay in To sort. D170 item 1 said that a capture filed to a company project stays in the inbox until the member plans it. That sentence no longer holds for this path. D-MD-7 of `my_day_command_centre.md` changes in the same way.
3. **The app guesses, and the member confirms.** The app never files a task with no Enter.

**What does not change.** To sort still holds only captures (D170). An email, a meeting or a chat capture with no confirmed project still goes there. The letter keys stay out (owner, 2026-10-13), although the mock had them. D53, D62 and D12 stand.

Fence: `tests/unit/test_projects_plain_capture_r8.py` (new, PF-3). Advisory until PF-3 builds.

### D275 — The photos and files of WhatsApp: where they live, when they go, and Mira reads what a member sends to her. It lifts D115 for that part (DECIDED, owner, 2026-12-27)

D275 (2026-12-27, owner, on the task board). Owning specs: **`specs/team_chats.md`** §7.15 for points 1 to 3, and **`specs/whatsapp_assistant_channel.md`** for point 4. The owner chose one option of each question. The table holds its label and its description.

| Point | The choice | Task | Answer |
|---|---|---|---|
| 1 | "Allow it in Postgres until the bucket exists": "500 MB for each company, named companies only. HathiLabs can open first." | 6748 | `cea6e423-6617-4450-8a56-73234be42806` |
| 2 | "They stay with their messages": "Only the files of the live number go on an unlink or a disconnect." | 6839 | `c7f096d3-9e02-4896-b454-7991eccf12ac` |
| 3 | "The copy stays, and Mira says so": "A saved copy is the member's own file. The Forget screen says that saved copies stay." | 6785 | `844020a3-2381-4f23-889e-2aee0a4f33d4` |
| 4 | "Yes, lift D115 for this": "I build the photos and documents (task 6803), then the voice notes (task 6804). Both stay off until you turn them on." | 6803 | `bef8e181-9e46-4baa-a8d9-3dc7b32c5263` |

1. **The bytes may live in Postgres until production has a files bucket.** This is one exception to D108 and to MT-1g of `specs/saas_multitenancy.md`. It covers `team_channel_files.content` only. The limits are 16 MB for each file and 500 MB for each company. The flag names each company, and it is never `*` with no bucket. When the bucket exists, new files go there and MT-1g moves the old ones.
2. **The files of an export stay when the number leaves.** An unlink of the group and a Disconnect of the number delete only the files that the live number brought. A forget, the end of `keep_days` and the removal of the group delete both kinds.
3. **A saved copy is the member's own file.** A member saves a file of a group into the member's own files. That copy stays after the original goes. Mira says so when she saves it, and the Forget screen says it too.
4. **Mira reads what a member sends to her number.** D115 no longer stops the photos and documents (task 6803) and the voice notes (task 6804) that a member sends to Mira on WhatsApp. D115 still binds the other work that it names.

**What does not change.** Each flag flip stays an owner act.

Fence: point 2 has `test_the_end_of_the_number_takes_its_own_files_only` in `tests/unit/test_team_chats_files_export_r8.py`. Points 3 and 4 are advisory until their slices build. **Re-check this number at merge.**

### D276 — One item, one chat: My Day is the home of each nudge, the nudge path comes first, and ONT-1a starts now. It amends D177 and D257.7 (DECIDED, owner, 2026-12-28)

Owner, 2026-12-28, in chat: "go ahead with your recommendations." The question and the answer are on Metorite task 7001. Owning specs: `specs/proactive_reach.md` §19 for points 1 to 3, and `specs/company_model.md` §9 for point 4.

1. **One chat for each item.** A nudge is an item, and My Day is its home. The first tap makes the chat of the item, and each later tap opens the same chat. A nudge that comes from a chat opens that chat. This replaces the one "Needs you" chat of D177.2.
2. **An open item does not end with its chat.** A new chat lists at most 3 open items in its empty state. The count on My Day replaces the mark on the Chat row (D177.3). The pop (D177.4) waits. The pause (D177.5) stays.
3. **The order.** First, no item is lost between chats (step 1 demo, task 7009). Then each item has its chat and its push (step 2 demo, task 7010). Then LOOP-29 (task 4197) gives the first insight across sources. The rest of the company model follows.
4. **ONT-1a (task 5312) starts now**, beside step 1. CI rung 2 (task 4165) no longer blocks it. This amends D257.7. ONT-1a is pure code. The risk is some rework when CI rung 2 changes a type.

**Why.** The assistant starts a new chat after 2 hours, so an open question in the old chat went out of sight. One chat for all nudges mixes subjects, and it gives the model mixed context.

**Fence.** Advisory until each slice builds its test (`specs/proactive_reach.md` §19.6). `tests/unit/test_decision_ids.py` fails when two D276 entries merge. **Re-check this number at merge.**

### D277 — The operator console gets a fourth role, `super_admin`, and staff assigned to customers. It amends D64.3, D70.2 and D71.6 (DECIDED, owner, 2026-12-28)

D277 (2026-12-28, owner, on the task board, task 7016, answer `0f1ddde0`). Owning spec: **`specs/operator_signin_and_record.md`** §11. Board: **WS-31**, epic 2253. Ishaan asked for the roles, and he said yes to the plan on the same day. Vijay chose this option:

```text
"Yes: amend D64.3, D71.6 and D70.2"
```

| The clause | It said | Now |
|---|---|---|
| D64.3 | Three roles, and `admin` administers the operators | Four roles, with `super_admin` above `admin` |
| D71.6 | `admin` writes a staff row | `super_admin` writes a staff row |
| D70.2 | The console reaches every customer | A staff row has a scope: all customers, or the assigned ones |

1. **Only `super_admin` administers the staff.** That role adds a person, gives a role, takes access away and assigns customers.
2. **The server checks the scope** on each read and on each write. A screen that hides a customer is not the control.

**What does not change.** D72 stays open: this decision does not say if elevation goes on again. D70.1 and D71.3 stand. No tenant content opens to staff (D64.5).

**The slices** are tasks 7017 to 7020, and each one ships dark. The status line of spec §11 says which one is built. Each flip and each role write needs its own yes.

Fence: `tests/unit/test_decision_ids.py` fails when two D277 entries exist. Spec §11.7 names the fences of the slices, and this rule is advisory until they build. **Re-check this number at merge.** Pull request 5272 held D276 on 2026-12-28.

### D278 — Staff sign in to the operator console with a code by mail and then a passkey, with no Google sign-in and no staff domain. It amends D64.2, D70.1, D70.3, D71.3 and D71.4 (DECIDED for Aroh, Ishaan, 2026-12-28. DECIDED for Metorite, Vijay, 2026-12-29)

D278 (2026-12-28, Ishaan, in chat, recorded on task 7027). Owning spec: **`specs/operator_passkey_signin.md`**. The amended clauses live in **`specs/operator_identity_and_access.md`** §3a. Board: **WS-31**, epic 2253, tasks 7027 to 7031.

**Who decided, and for what.** Ishaan decided it for the Aroh console on 2026-12-28. Vijay decided it for the Metorite console on 2026-12-29. So both owners decided D278.

**The state of the question on 2026-12-28, 23:05 IST.** Ishaan answered the first copy of the question: "Yes: D278 amends D70 and D71 for both consoles" (answer 5c963222). That decides it for the Aroh console. The question went to Vijay again, for the Metorite console (question a8ec8c06).

**Vijay's answer.** Vijay answered on task 7027 on 2026-12-29, 01:07 IST: "Yes: D278 amends D70 and D71 for the Metorite console too" (answer a2d462ac). The owner gates do not change: each flip, and the slices OPC-PK-2d, OPC-PK-3a and OPC-PK-3b. To turn it on at the Metorite console is Vijay's own act, and at Aroh it is Ishaan's.

**The mail key.** Ishaan said on task 7031 that no new mail key is made (answer 3453b81c). The Console sends through the Resend account that the box uses already. `specs/operator_passkey_signin.md` §18.4 holds his words, and what they do not give.

Ishaan's words:

```text
yes, build the email code and passkey sign-in let's build everything that's
required for this. Same on Metorite and Aroh.
```

He also said that the operator console has no Google sign-in, and that no rule limits the staff to the Dewin domain. A person that an admin puts in Staff can sign in, with any mail domain.

**What forced it.** The mail of `dewin.in` is on Microsoft 365. A Google ID token of a `dewin.in` address has `email_verified` true and no `hd` claim. So the directory check of D70 can never pass for the staff of Aroh. A walk on the Aroh test stack on 2026-12-28 proved it: 2 answers 403 in `directory` mode, and case 1 passed only in `registry` mode.

| The clause | It said | With passkey sign-in on |
|---|---|---|
| D64.2 | Three checks: the directory, the mail domain, the staff row | The staff row is the gate. No directory and no mail domain is read |
| D70.1 | Supabase Auth with the Google Workspace provider proves the person | A code by mail for the set-up, then a passkey |
| D70.3 | The `hd` claim is necessary | The Console reads no Google token. The reason stands |
| D71.3 | A mail code admits a person when 3 conditions hold | A code by mail admits nobody. It opens only the set-up of the first passkey |
| D71.4 | `allowed_methods` pins a person to a method | The column is not read. Each person uses a passkey |

1. **An admin adds a person in Team, Staff**, with any address and one role.
2. **The person types the address and gets a code of 6 digits.** An address that is not active staff gets no mail. The page gives the same answer, in the same time.
3. **The first sign-in with a code sets up a passkey** before any other page opens. The server enforces it.
4. **A person with a passkey signs in with the passkey.** The server refuses a code alone for that person.
5. **A lost device: another admin resets the passkeys in Staff.** The reset ends each session of that person. Nobody resets the own passkeys through mail. A person can hold more than one passkey, and can remove one while one stays.
6. **The first admin.** With an empty staff list, only `OPERATOR_BOOTSTRAP_EMAIL` can start, by a code and then a passkey.
7. **The shared passphrase is the emergency way in only.** It stays until 2 admins of that box have passkeys. Its removal needs Ishaan's yes.
8. **A deactivation stops the sessions, the codes and the passkeys of that person at once.**

**What does not change.** The staff list, the roles (D64.3, D277), the record of each act, the sessions and `registry` admission (D71.1, D71.2). D71.5 stands: the bootstrap is one-time. D64.4 and D64.5 stand. D72 stays open. The customer app keeps its sign-in, and Google stays there.

**One code path for both brands.** One setting, `OPERATOR_PASSKEY_SIGNIN`, turns it on, and its default is off. Only the origin, the sender address, the brand name and the first admin come from settings. The RP ID is the host of the origin.

**Nothing is built yet.** The slices are tasks 7028 to 7031, and each one ships dark. Each flip, each production act and the removal of the passphrase need their own yes.

Fence: `tests/unit/test_decision_ids.py` fails when two D278 entries exist. The spec, §9, names the test of each rule, and each rule is advisory until its slice builds. **Re-check this number at merge.** Pull request 5272 held D276 on 2026-12-28, and no open pull request held D278.

### D279 — The operator console shows which modules each customer uses, by person, with no tenant text (DECIDED for Aroh, Ishaan, 2026-12-28. OPEN for the Metorite release: it goes through Vijay)

D279 (2026-12-28, Ishaan, in chat, recorded on task 7032). Owning spec: **`specs/operator_usage_analytics.md`**. Board: epic 7032, tasks 7033 to 7039 and 7054.

1. **Keys, never text.** The record holds a module key or an act key from a closed list, ids, counts and minutes. It holds no URL, title, search text, chat text, prompt, file name or record name. One exception: the department name, from slice USG-4.
2. **Minutes are an estimate.** The page says so. Only our staff see them. The report of a customer admin (D273) keeps no unit below a day.
3. **Who sees names.** An admin, and a staff person whom an admin allows, for the customers in their scope (D277). The shared passphrase never opens a named page. Each opening goes in Activity.
4. **How long.** Minute records stay 30 days in the tenant database. Named daily totals stay 13 months in the Console. Then only company totals stay.
5. **The direction.** The box sends the totals to the Console on its deployment key. The Console calls no box.
6. **Dark.** Each switch is off by default and for each organization. Production needs named sign-in, the customer scope, a public notice that a lawyer approved, and Ishaan's yes for each switch.

**Added by Ishaan on 2026-12-29.**

7. **No search and no chat is read,** also not to make a group. No top searches, no repeated questions and no AI score of an answer.
8. **Only what helps to improve the product.** When in doubt, the page shows the total of a company or a department, and not a person. Spec §7.1 holds the list.
9. **Each flag stays off for every live customer.** Ishaan gives a yes for each one. The check of the notice by a lawyer is postponed, and it stays a step before a live switch.

**What does not change.** D192.5 stands: no score and no rank of a person. D64.5 stands: no tenant content opens to staff.

Fence: spec §11 names the test of each rule, and each rule is advisory until its slice builds. **Re-check this number at merge.** On 2026-12-28 the branch of task 7027 held D278.

### D286 — The linked WhatsApp number of a company also sends to its own team. It replaces D272.5 for members only (DECIDED, owner, 2026-12-29)

D286 (2026-12-29, owner, in chat, recorded on task 7171). Owning spec: **`specs/team_chats.md`** §7.12.8. Reach stays the one sender (`specs/proactive_reach.md`).

```text
"we are using WhatsApp meow, right, for the internal WhatsApp messages, so let's just stick to that. That will be the primary mechanism for messaging others."
```

1. **What it replaces.** D272.5 says "The service listens only, and it sends nothing". That sentence ends for one case: a message to an active member of the same company. The member linked the phone to this number, and a nudge also needs the member's yes.
2. **What stays.** The rest of D272 and all of D271 stay. A customer, an unknown number and a group get nothing on this path. The risk of D272.4 stays: WhatsApp can block the number.
3. **The member writes first.** The number never opens a chat with a stranger.
4. **A narrow exception to D241.14 ("No private chat").** Two kinds of direct message enter Metorite: a valid link message, and a text of a linked member to the assistant. The service drops each other direct message, with no store and no log of its text.
5. **What a message shows.** It shows the sender and a one-line reason. The member can hide both (task 7153).
6. **No Meta fee on this path.** So the question who pays Meta for the number of a company is not open for this path.
7. **It ships dark.** This decision allows no flag flip and no live send. Each one is an owner act (§6 D4).

Fence: `apps/services/wa_group_trial/direct_test.go`, and `tests/unit/test_wa_direct_r8.py` (R8, two orgs). **Re-check this number at merge.** On 2026-12-29 other open branches held D281 to D285.

### D280 — Quotes come before the document editor, and an upload fills the knowledge base after one permission. It amends the order of 2026-12-10 and D-KB-4 (DECIDED, owner, 2026-12-29)

Asked and answered in chat on 2026-12-29. Task 6034. Owning specs: `specs/company_context.md` §16.5, `specs/crm_complete.md` §16 (10g) and `specs/organization_identity.md` §4a.

1. **The CRM keeps its name.** Quotes and proposals live in it. There is no Sales Center, as on 2026-12-10.
2. **The quote comes first.** It opens on the deal screen, so it does not wait for the library or the editor.
3. **All companies get it.** No company is a pilot. A new flag still starts dark, and it goes to `*` after its preview.
4. **An upload fills the knowledge base.** Metorite asks the member on one card. The press publishes when that member may publish in the space.
5. **Terms and tax settings come from old quotations.** An admin confirms them. An accountant can check the tax rules later, and that check blocks nothing.

**Fence.** Advisory until each slice builds its test. `tests/unit/test_decision_ids.py` fails when two D280 entries merge. **Re-check this number at merge.**

### D281 — The rung 3 and rung 4 designs of the company model come before the demos (DECIDED, owner in chat, 2026-12-29)

**The owner's words (chat, 2026-12-29):** "yes, start building and write the rung 3 and 4 designs".

Owning spec: **`specs/company_model.md`** §9, §11.1 and §11.2. Tasks 5325 (ONT-3a) and 5332 (ONT-4a), under epic 5304.

1. **The two designs move ahead.** ONT-3a no longer waits for the Rung 2 demo. ONT-4a no longer waits for the Rung 3 demo.
2. **The demos still gate the build.** ONT-3b to ONT-3g wait for the Rung 2 demo (task 5306). ONT-4b to ONT-4f wait for the Rung 3 demo (task 5307).

**What does not change.** The rung order of D257.7 and D276.

Fence: `tests/unit/test_decision_ids.py` fails when two D281 entries merge. The order in item 2 is advisory, because the board links hold it. **Re-check this number at merge.**

### D282 — Company setup: one list by department in Organisation, one card on My Day, a snooze for each item, and the nudge goes to the person who can do it. It amends D196 and D110 (DECIDED, owner, 2026-12-29)

The owner asked for this in chat on 2026-12-29 and left the design to us ("I'll leave this to you to brainstorm"). Owning spec: `specs/personalization.md` §18.15. Board: epic 940.

1. **One registry.** Each item is a row of `gateway.setup_status`. An app adds rows and never a list of its own.
2. **Three places.** Organisation → Setup shows all items by department. My Day shows one at a time. The chat names a gap when it blocks an answer. A company item never goes out as a push or a WhatsApp message.
3. **The act decides who.** A person who cannot do the fix never gets the nudge. v1 asks the admins. The area holder comes with the company model.
4. **Snooze** for 1 week, 1 month or 3 months, or "We do not use this". For an org item, the choice of one admin counts for the company, and the list shows who chose it.
5. **What cannot be set up now is hidden.** The list grows with each connector.
6. **Amends** D-SH-4, D-SH-6 and D-SH-8 of D196, and D-PZ-13 of D110. §18.15 f holds each change.

**Fence.** §18.15 g names the test of each slice. Each rule is advisory until its slice builds. **Re-check this number at merge.**

### D283 — A section of the Company map shows in its own app too: one definition, one component, two places. It amends D262.6 (DECIDED, owner, 2026-12-29)

The owner proposed it in chat on 2026-12-29 and accepted the shape ("go ahead with your recommendations"). Owning spec: `specs/proactive_agent.md` §13.10.

1. **The app shows its section with detail. The Company map shows all sections and their joins.**
2. **One read, one component and one access rule** serve both places.
3. **Production and After-sales have their own measures.** Rupees a year stays the measure of the money sections.
4. **A section lives in an app, never in a Center** (D49). A new app is designed with its section.
5. **First slice:** the Sales section inside the CRM (MAP-10). The production and after-sales sections wait for their apps.

**Fence.** MAP-10 adds the source test of point 2. The other points are advisory. **Re-check this number at merge.**

### D284 — Mira offers to draft the document that the moment needs: a quote, a proposal, a price request, an order or an invoice. It extends D262 (DECIDED, owner, 2026-12-29)

The owner asked for it in chat on 2026-12-29. Owning spec: `specs/proactive_agent.md` §13.11. Tasks 7124 to 7127.

1. **Mira asks first.** "Shall I draft it?" goes to the one person who owns the deal, the part or the customer. A person sends each document (D262).
2. **One list of document types.** The app that owns a document adds its row. No app builds its own offer.
3. **Code decides that a document is due**, from an event or from a finding of the company model. A model writes only the words.
4. **The quote comes first.** It waits for task 7089 and not for the company model. The RFQ and the purchase order wait for their app and for ONT-4d.

**Fence.** Advisory until PW-4 builds `test_document_offers.py`. **Re-check this number at merge.**

### D285 — People see one word for a group of tasks, Milestone, and never "epic". A name is enough, the date is optional, and Mira sets it up. It amends D199.2, D199.3 and D168.3 (DECIDED, owner, 2026-12-29)

D285 (2026-12-29, owner, in chat and on task 7166). Owning spec: **`specs/project_management_app.md` §13.10**. Board: epic 7172.

```text
"I might want to group multiple tasks into one particular milestone or epic that needs to be executed on and met."
"In my opinion, we can probably drop the terminology of epics and just call it milestones."
"Yes, use only milestones, and update the mock first"
```

The owner approved the clickable mock with one word on 2026-12-29, on the task. It sets five rules.

1. **The words.** A milestone is a result that needs several tasks, usually by a date. This amends D199.2: a member sees Goal, Milestone and Task. "Epic" stays in code, specs and agent text, as "Slice" does.
2. **A milestone is the Epic-type task that exists.** Its date is the due date of that task. No new table, column or object exists. Existing epics become milestones, and keep their tasks, outcome and checks. One date for several milestones is not possible.
3. **Milestones are for each project.** They no longer stay inside the Plan-driven preset (D199.3). The finish line of D168.3 is a milestone, and the project buffer stays a task.
4. **A name is enough.** The date, the outcome, the tasks and the 0 to 7 checks are optional. No task needs a milestone, and capture never asks for one (D274). The server computes the state from the dates and the checks, and nobody sets it.
5. **One door.** The app and Mira make a plan through one server call, all or nothing. Mira asks two questions at most and shows one card. One press makes it all, except when the plan gives a person new access. So the plan card is the consent for a project that exists, and the second confirm card goes there. A milestone may hold the tasks of a plan, and a phase still makes no parent task.

**What does not change.** One task store (D52). A milestone sits inside no milestone (D195). One milestone serves one Goal (D199.6). Phase gates stay with LP-7 (D197). A typed "yes" never approves (D234). The assign rule of a project decides who may add a person (D-OP-18).

Fence: `tests/unit/test_projects_plan_apply_r8.py` (new, EM-2) and `tests/unit/test_milestone_state_r8.py` (new, EM-6). Advisory until those slices build. **Re-check this number at merge.**

### D287 — Quotes and invoices move from Odoo to Metorite, one step at a time (DECIDED, owner, 2026-12-29)

Asked and answered in chat on 2026-12-29. Task 7188. Plan: `research/odoo_sales_2026-12.md`. Owning specs: `specs/crm_complete.md` §16 and `specs/crm_connectors.md` §9.

1. **The split is approved.** Build the path from quote to invoice. Hold commissions, service contracts, milestone billing and credit limits for later. Leave out the web shop, marketplaces, loyalty, gift cards, rental and combos.
2. **Odoo is a system to leave, as Zoho CRM is.** Quotes move as soon as they pass the test. Orders and invoices move on 1 April 2027. Until then, Odoo keeps them.
3. **One owner for each company.** Odoo and Metorite never both make quotes or invoices.
4. **Not decided.** The accounts, the GST returns, the e-invoice number and the stock. `specs/operations_apps.md` still says no statutory accounting and no filing.

**Fence.** Advisory until ODO-3 builds the switch and its test. `tests/unit/test_decision_ids.py` fails when two D287 entries merge. **Re-check this number at merge.**

### D288 — Every change to a project or a task is saved for one year, and it survives a delete (DECIDED, owner, 2026-12-29)

Asked and approved in chat on 2026-12-29. Task 7162. Owning spec: `specs/project_management_app.md` §3.8a.

```text
"we should log who created the project, made changes to the project, etc., as well as the individual tasks in the project"
"This log has to be saved somewhere for us to later debug how projets/tasks was saved"
"approve the change log plan"
```

1. **The database saves it.** Triggers write who, when, through what, and the values before and after. So an import, a background job and a direct fix are saved too.
2. **One year.** Each entry stays for one year, with the text of a deleted task. Then a daily job deletes it.
3. **Admins look up deleted shared work.** An admin of the organization finds a deleted project or task of a shared project, and who deleted it.
4. **Private work stays hidden from admins.** The log saves private tasks too. No admin and no other member ever sees them. Only a person who runs the database can.

**What does not change.** `pm_activities` stays the one feed that members read. D63 and D-OP-15 stand. The log restores nothing. D64.5 stands: no staff role and no page of the Operator Console reads the log. Point 4 covers a person with the database login only.

**Fence.** §3.8a.12 names the test of each slice, and each one is advisory until its slice builds. `tests/unit/test_decision_ids.py` fails when two D288 entries merge. **Re-check this number at merge.** On 2026-12-29 the open pull requests held D281 to D287 (5358, 5345, 5385, 5391 and 5388).

## 4. Single-owner registry (who owns duplicated work)


| Work | Owner | Mirrors (link-only after §5) |
|---|---|---|
| **The user-management contract every app must follow** (identity chain, member lifecycle, permission vocabulary, the ten build rules) | **`specs/user_management_contract.md`** — created 2026-08-05, and it deliberately **owns RULES, not FACTS**: every fact is cited to the spec that owns it, so it can never become a fifth competing description of the access model | `org_access_control.md` (the model) · `colleague_onboarding.md` (the gate + the runbook + the matrix) · `tenancy_and_visibility.md` (D11/D12) · `department_centers.md` (Centers as projections). Surfaced to builders from root `AGENTS.md` constraint 10, `apps/services/gateway/AGENTS.md` and `workbench/AGENTS.md` |
| **Colleague onboarding readiness** (the pre-invite gate, the invite runbook, the role × app capability matrix) | **WS-24 — `specs/colleague_onboarding.md`** | `org_access_control.md` §7 (bootstrap) and its role table, lines 79-83 — **line 81's `manager` row was corrected 2026-08-04 per D14** (intent no longer claims org-wide data; the grants cell is now the literal seeded array, because *"all `feature:*` except `build.*`"* was wrong in five slugs) · `department_centers.md` §2 (the five-place Center registration checklist the runbook's step 3 depends on) · `tenancy_and_visibility.md` §5 (the app-by-app gap table — that doc owns the *doctrine*, this one owns the *measured current state per role*) |
| **The single member of record** | **`vjvarada@fracktal.in` is the only signed-in member** (⚠️ **owner-reported 2026-08-04, NOT measured** — it is a live-DB fact and §6 forbids an agent the tool that could measure it; re-check on the box before relying on it) | There is exactly one. `EXECUTIVE_EMAILS` is the bootstrap candidate list (`acb_auth/access.py:467-519`) and is **not** a role — a member's real access is resolved from `app_user` + `user_role` + `user_permission_override`. **No agent may add, promote or suspend a member**: `POST /admin/members`, `PUT /admin/members/{email}/roles` and `PATCH/DELETE /admin/members/{email}` are live-DB writes to the access model and are registered in §6. Onboarding runbook: `specs/colleague_onboarding.md` §2 |
| Groups admin UI + seeding | **WS-13 / Centers B** | groups_sessions_authority §6.5 · org_access §8 Ph2 · multiplayer §4.5 |
| Team-instanced agents | **WS-14 / Centers C3** (mechanism per D3) | `docs/multiplayer/agent-kinds.md` §6/§8 — **note the path: it is under `docs/multiplayer/`, not `project-docs/specs/`**, and its §6 roster is a **design proposal, not a work list** (seven of its twelve agents do not exist; it contradicts three shipped `config.json` files — both annotated there 2026-08-03) · agent_architecture §6/§12A · memory_architecture §6.1 · groups §6.2 |
| **The offer and the account model**: seat tiers, the AI allowance, individual mode, the upgrade to a team, one person in many orgs, and global sales || **WS-PLN — `specs/seat_plans.md`** (D152) | `launch_surface.md` §4 keeps the flat offer until PLN-50 · `customer_console.md` owns the catalog tables · `credit_pricing.md` owns the worth of a credit |
| **Sign-in and joining**: the landing decision at sign-in, join by a proved email domain, the seat rule at the join, and what an operator may do to a member | **WS-SGN — `specs/signin_and_joining.md`** (ACTIVE for SGN-1 to SGN-8, tasks 6614 to 6621. The rest is PROPOSED, task 6610) | `customer_console.md` CP-2b, CP-2c, CP-2f, CP-2h and CP-2i (the registry and the resolve) · `seat_plans.md` §8a (many companies) · `onboarding.md` OB-22 · `colleague_onboarding.md` §6 · `navigation_shell.md` (the no-company screen) |
| Shared mailboxes | ⚠️ **OWNERLESS IN FACT — do not dispatch** (measured 2026-08-03) | D5 assigns implementation to `email_app_master_plan.md`, sequenced by WS-14. That spec contains **zero** occurrences of "shared mailbox", and `email_account_member` — cited as Phase-2 content by `department_centers.md` and `org_access_control.md:311` — **exists nowhere in the repo** (0 hits in `*.sql` and `*.py`). D5's *sequencing* stands; its *ownership* is nominal. **Next action is a doc action, not a build:** either `email_app_master_plan.md` gains a section for it, or this row names a different owner. Recorded in `department_centers.md` C2. | org_access §8 Ph2 · groups §1 · research §16.7 |
| Per-Center approvals routing | **WS-14 C4 — 🔴 OWNER-DECISION, not dispatchable** | `org_access_control.md:405` Q2 is open verbatim (*"who is asked? … per-module approvers is a Phase 2 question"*), **and there is no column to route on**: `infra/postgres/66_pending_actions.sql:13-38` carries no requesting-member, group or Center column. ⚠️ **Corrected 2026-08-03** — this cell used to add "(`actor` is the proposing *agent*)", which is **false**: two of `actor`'s six writers put the requesting human in the string (`routes/apps/tools.py:393`, `routes/apps/actions.py:345`, both `actor=f"app:{slug}:{email}"`), so a group **is** derivable there. The verdict holds on the real evidence — `actor` is free text with five shapes (`app:<slug>:<email>` · `app:<slug>` · `workflow:<name>` · `tasks:<provider>` · `tasks:clickup:ws:<id>`) and a human in only **two of six** proposers, so a Center inbox filtered on it would be silently empty for every workflow-, publish- and provider-originated proposal. The new column must be written by every proposer, not parsed from an ad-hoc string. Evidence: `department_centers.md` C4. The ticket is "answer Q2, then add a column", never "add a filter" |
| Cost attribution | **WS-6** (D1) | multiplayer §5.3/Ph4 · agent-kinds §9 Q4 · Centers D |
| Budgets | **WS-16** (D2) | multiplayer §4.3/§5.3/Ph4 |
| Digest workflows | **WS-15** (also scores workflows G1) | workflows_app §1.2 |
| Orchestrator org-memory fix | **WS-15** (D4); structural fix WS-8 A1 | agent_architecture §11.1.2 |
| Workflow engine/editor | **workflows_app.md** (D6) | multi_agent_orchestration Ph2–3/§5.3 · Ph5.1 (Magentic/GroupChat as graph node types — reassigned to WS-11, 2026-08-03) |
| Isolation ladder (BO-7 / HH-6 / T0–T2) | **`permissions_sandbox_b6.md`** (the Phase-5 build order `P5-a…d`; WS-3) | `agent_platform_hardening_2026-07.md` §1.2 — the ladder *definition* only, and the single T0/T1/T2 table of record · `FOUNDATION_BUILDOUT_CHECKLIST.md` §BO-7 · `competitive_hardening_2026-07.md:119-141` (build log for the 2026-07-27 passes) |
| **The coding engine, the sandbox terminal, and the removal of the Copilot SDK** (`code_task`'s engine, the sandbox broker, the coding image, the egress proxy, and every other Copilot use until the SDK leaves the lock) | **WS-43 — `specs/maf_coding_engine.md`** (D82, D83, minted 2026-10-03, and D84 §15 the same day) | `agent_architecture.md` §11 (amendment boxes only) · `permissions_sandbox_b6.md` §P5-a.2 and §P5-c (pointer notes only) · `chat_agent_framework_review_2026-07.md` (a pointer only) · root `AGENTS.md` (dated D84 notes only) |
| **Child-process env seam, systemd unit hardening, off-box backup credential** (the env of every child process of the gateway, the systemd drop-ins of the units, the root-owned copies of the root units, the compose port binds, the write-only off-box credential and its retention) | **WS-49 — `specs/box_hardening.md`** (minted 2026-10-08) | `maf_coding_engine.md` WS43-G1 (a pointer to BH-3 only) · `backup_and_restore.md` §4.2 (a pointer to BH-4 only) |
| **Native MAF session persistence** — a MAF `AgentSession` kept per organization, thread and agent, so a turn sees the tool calls and results of the turns before it | **WS-43 — `specs/maf_coding_engine.md` §15.9** (D84, slices WS-43t1 and WS-43t2) | `agent_architecture.md` §11.3.1 and HANDOFF H-215 point here and add nothing |
| Context discipline / prompt budget | **WS-23** — `skills_registry.md` + `skills_scope_out.md` | multi_agent_orchestration Ph1 (struck 2026-08-03: 1.1 shipped, 1.2 moot, 1.3 delivered here) |
| **Large data from a connection**: the fetch of every page, the dataset at rest, its query and its file | **WS-DATA — `specs/datasets.md`** | `api_connections.md` §2.15 (the API side of the fetch) · `one_assistant_context.md` §7.2 (the tools) · `agent_sandbox.md` §0c (the compute input) · `semantic_model.md` §5.1 (the grammar) |
| Collaborative multi-agent chat (Shape C) | **WS-10** — shipped as multiplayer rooms (`docs/multiplayer/README.md`); the floor-control residue is OWNER-GATE | multi_agent_orchestration Ph5.2/§5.6 (struck 2026-08-03) |
| Calendar / Focus OS | **WS-21** — `calendar_focus_os.md` §5 canonical for `gtd_time_blocks`, §9 canonical for all F2/F3 acceptance; `calendar_timeboxing.md` §13 canonical for P4 external sync | The family has **four** docs, not two: `calendar_ai_review.md` and `calendar_ux_review.md` are **unregistered sub-docs**. `calendar_ai_review.md` is cited by three shipped migration headers (92 / 97 / 100) but by no board row and no spec index entry — *(focus_os §9.13 lists the third as 98; the file that cites it is 100)*. `calendar_ux_review.md` is the **sole** home of the block-reminders/notifications item (focus_os §9.13). **Horizons / Top-5 outcomes is DISPUTED between WS-21 (§4.7) and WS-18 — assigned here, to WS-21**; it is still DO-NOT-DISPATCH until it has acceptance (`calendar_focus_os.md` §9.10). |
| Chat HITL model | **generative_ui_2.md §2** (shipped) | chat_ux §12.3 (superseded) |
| Multiplayer prior art (`qm`, 2026-08-01) | **`multiplayer_prior_art_qm_2026-08.md` is reference-only** — it owns no work and no status; the specs it links stay authoritative | multiplayer README §4.6/§5.1/§6.4/§6.5 · memory-clearance §3.3/§7 · agent-kinds §9 Q1 · skills_scope_out §6 · WS-10 · WS-23 |
| Memory compartments + clearance (incl. `subject:`) | **`docs/multiplayer/memory-clearance.md` §7** (surface design §7.1); dispatched as **WS-10 S1** | memory_architecture §9 `3a′` (link-only since 2026-08-02) · multiplayer README §6.3/§8 Phase 3 (index only) · prior-art §QM-D1 (reference only) |
| Native CRM + the Zoho retirement path | **WS-26 — `specs/crm_app.md`** (minted 2026-08-05), the as-built record · **WS-53 — `specs/crm_platform.md`** (minted 2026-10-11) owns new CRM work: the tenant port, the two modes and the Zoho mirror | `department_centers.md` Sales Center "Pipeline" app (a projection of `/crm`, flipped live by WS-26c) · WS-1 interplay **settled 2026-08-05 (D-CRM-7/D-CRM-8) — the writer now EXISTS** (branch `ws-26b-zoho-sync`): `ingestion/sources/zoho/writer.py`, the sync engine's **single, broker-gated** writer with one grep-asserted caller (`routes/crm/sync_zoho.py::execute_push`) and three registered `crm.zoho_*` handlers that auto-apply while `ACTION_BROKER_ENFORCE` is off, retired at WS-26e. WS-1's "no Zoho write path anywhere in the repo" sentence was corrected in that same change (done-when 6) — this row and the WS-1 row now agree, and neither should be re-softened · WS-2 (the Zoho-token P0's endgame is WS-26e's **revoke**) · WS-20 §11's "Odoo/Zoho-bound items" (bind to `crm` `entity_ref` per WS-26d instead — ⚠️ as of 2026-08-06 WS-26d has made `"crm"` a KNOWN system so such a ref **parses**, but there is still no linker: nothing writes `wa_contacts.entity_ref` for any system, and the drawer's `crm` block is still `None`. Whoever binds these items owes both halves) · `orchestrator/sales_views.py` + `scripts/reconciler.py` + `skills/sales\|reconciler/*` keep reading the graph mirror until WS-26e repoints them |
| Native project management + the ClickUp retirement path | **WS-27 — `specs/project_management_app.md`** (minted 2026-08-05) | `task_manager_app.md` (the personal GTD lens — untouched as an app; its ClickUp provider **arm** retires at WS-27g while the provider *interface* stays, becoming the seam WS-27e's internal `metorite` provider uses) · `department_centers.md` C1/WS-13 (the tasks team slice and the People Center sub-app list; C1's `gtd_project_grant` = D13 stays C1's own — `pm_project_grants` is a sibling on the same subject vocabulary, never a replacement) · `task_manager_hr_planning_and_memory.md` (people/capability layer — WS-27 reads it, never rebuilds it) · `workflows_app.md` owns the automation engine WS-27f feeds (D6; the Paca-grade uplifts are recorded there as backlog, not here — **written up in full 2026-08-06 as `workflows_app.md` §13, items U1–U8**, where **U1** = the `pm.update_task` node and **U7** = agent dispatch, i.e. WS-27f's two halves, and U2–U6/U8 are engine work WS-27 does not wait on; §13 is backlog and changes neither Slice 3 nor Slice 4) · `paca_pm_research_2026-08.md` (reference-only, owns no work) · WS-1's BO-1a/BO-1b are **named prerequisites** of WS-27c, not discoveries |
| The People Center's surfaces (directory, org chart, capability search, seats) | **WS-28 — `specs/people_center_app.md`** (minted 2026-08-06) | It owns **surfaces, not facts**: `task_manager_hr_planning_and_memory.md` owns the HR data and the capability vectors · `org_access_control.md` owns identity, roles and overrides · `colleague_onboarding.md` owns the invite process and the role × app matrix · `department_centers.md` owns Centers and groups · `project_management_app.md` owns the work. WS-13's *People directory read view* is closed by WS-28b rather than staying open in Centers B |
| **AI serving — how a tenant call reaches a configured model** | **WS-31 — `specs/customer_console.md` CP-11** (D57, 2026-08-26). Detail in that spec's **§6B** | ⚠️ Until CP-11 lands the tenant serves its own calls (`routes/v1_compat.py`, litellm direct) and the Console Router has **no caller** — the two facts that make operator configuration inert. Link-only: `routes/v1_compat.py` · `customer_console/main.py:4538` (the Router endpoint — this cell read `main.py:2711` until 2026-08-30, and the route had moved) · `customer_console/auth.py::KeyCaller` |
| **AI model & provider administration** — which models exist, which model each tier resolves to, what a model costs in credits, our provider accounts and their API keys, and the AI subscriptions Metorite itself holds | **WS-31 — `specs/customer_console.md` CP-10** (D56, 2026-08-26); the artefact-by-artefact refactor inventory is that spec's **§6A** | ⚠️ Until CP-10 lands, the *implementation* lives in the tenant plane and the *decision* lives here — which is the split D56 exists to close. Link-only, after CP-10: `workbench/control_plane/src/app/settings/models/` (moving out) · gateway `routes/settings.py`'s 15 `/llm/*` routes (deleting) · `acb_llm/model_config.py` (retiring) · `infra/litellm/config.yaml` (already only a seed — migration 35's header says the DB is sole source of truth) · `acb_llm/key_store.py` (**stays** — it keeps integrations and BYOK; it stops being the platform key path) |
| **Platform staff identity and access** — who may sign in to the Operator Console, what each role may do, how an operator is added and removed, and what `control_audit` says afterwards | **WS-31 — `specs/operator_identity_and_access.md`** (D64, 2026-08-26), ticket series **CP-12**. Beside it, **`specs/operator_signin_and_record.md`** owns the rollout of the sign-in, the record of each change, and the staff roles (D277). **`specs/operator_passkey_signin.md`** owns how a person proves who they are: the code by mail and the passkey (D278) | ⚠️ **Staff, never customers.** `customer_console.md` CP-8 keeps owning the customer-management **surface**. This spec owns the **gate in front of it** and adds no route to it. The customer's own admin is `launch_surface.md` §6.2 + `subscription_console.md` SC-2 — two audiences, two surfaces, and merging them would widen a cross-customer console to identities we do not control (D33.1's inverse, per D35.3). Link-only: `workbench/operator_console/src/lib/staff.ts` (the interim shared passphrase this retires) · `customer_console/auth.py` (the four schemes it becomes a fifth of, and the reason it earns one) · `customer_console/keys.py` (the bearer-secret seam the session token reuses as a fourth **value**) · `infra/customer_console/001_customer_console.sql:341` (`control_audit`, whose `actor` stops being the literal `operator`) |
| **Module use of customers, for our staff** — the closed key lists, the capture, the daily totals, the push to the Console and the Usage pages of the operator console | **USG — `specs/operator_usage_analytics.md`** (D279, 2026-12-28) | Link-only: `ai_metering_and_analytics.md` (AI use) · `launch_surface.md` §12 (the customer's own report) · `operator_signin_and_record.md` §11 (roles and scope) |
| **Tenancy boundary** (which company) | **`specs/saas_multitenancy.md`** (**D15** §1 · the three planes §0.9 · tickets §11) + its child **`specs/saas_multitenancy_implementation.md`** (SQL, seams, ratchets, runbooks — shapes only, no decisions) | ⚠️ **`tenancy_and_visibility.md` §1 + §6 are SUPERSEDED** (D11 re-taken 2026-08-08). Cite D15 for tenancy, never D11 |
| **The provider-handler seam** — what `model_capability.invocation` names, and which object serves a (model, task) pair | **WS-31 — `specs/customer_console.md` §6A.10b** (H-47, minted 2026-08-30) | The Console owns its own handler table (`customer_console/handlers.py`), and `packages/acb_stt` stays the TENANT package — the plane boundary forbids the shared import, and §6A.10b clause 1 records the rejected `acb_provider` alternative. Mirror: `note_taker_app.md` **D3** (AssemblyAI as the STT default, and the native-provider argument behind it). ⚠️ `resolve_invocation` (`customer_console/router.py:488`) is a DATA READ and is allowed. A second handler-OBJECT seam is the defect. 📌 **The first caller is `native_typesafe`** (D75, CP-13a, 2026-09-23) |
| **The `decide` task** — the door, the tenant facade `acb_llm.decide`, the chat tool, and each app's adoption mode | **WS-31 — `specs/customer_console.md` §6A.14** (CP-13, D75, minted 2026-09-23) | ONE tenant facade. A second decide client in an app is a defect. Each app's `off`, `shadow` or `on` mode lives in `gateway/decide_features.py` until H-44's feature-to-tier registry absorbs it. Mirrors: `email_app_master_plan.md` §2.1 (triage adoption), `agent_architecture.md` §8 (the chat tool), `ai_metering_and_analytics.md` §3.3 (`tier-decide` is hidden) |
| **The tier vocabulary against the tier schema** — who owns `tier_catalog` | **Split, and the split is the point.** `customer_console.md` **§6A** owns `tier_catalog`'s schema and the serving path. `ai_metering_and_analytics.md` owns the tier vocabulary, the customer-facing labels (D-AI-1) and the §8 slice contracts | Recorded 2026-08-30 after slice 3's re-audit found the table already shipped in `015_tier_pricing.sql` under D67. One table, two owners, two questions: `customer_console.md` answers "what columns and who writes them", `ai_metering_and_analytics.md` answers "which tiers exist and what a customer is told they are" |
| **The inbound MCP edge** — an outside agent that acts as a member: the OAuth server, the `/mcp` endpoint, the signed request to the gateway, the agent scope on `Visibility`, and the `MCP_ROUTES` allowlist | **WS-55 — `specs/external_agent_access.md`** (D97, minted 2026-10-10) | `external_agent_dispatch.md` (WS-56, the outbound twin, link-only) · `projects_agent_parity.md` D91 (it keeps the native tools of the in-product assistant. Its §5.3 is the parked item, and WS-55 answers it) · `tenancy_and_visibility.md` §3.2 (a pointer to the agent scope only) |
| **The sandbox API door**: the run capability, the sandbox sibling of branch 0 and the `SANDBOX_ROUTES` allowlist | **WS-TO — `specs/agent_sandbox.md`** §5 and §12.2 (SBX-2) | `external_agent_access.md` §10.1 (branch 0, link-only: the sibling binds to its scan, its digest and its review rule) · `maf_coding_engine.md` (the broker, which mints a capability from SBX-4) |
| **The artifact registry** — what an artifact is, its row, its scope and shares, its retention, and the library | **WS-60 — `specs/artifact_management.md`** (minted 2026-10-15) | `agent_file_and_memory_framework.md` and `agent_persistence_implementation.md` (the bytes, the three folders, the blob store: unchanged) · `projects_ai_chat.md` §21.16 (the run's artifact context, H-201/H-227) · `task_references.md` (the `artifact` kind of `pm_task_refs`) · `navigation_shell.md` NS-6 slice 6c (the chat door of the Artifacts app) · `agents-workspaces-artifacts.md` (REFERENCE, stale) |
| Visibility model (who inside that company) | **`specs/tenancy_and_visibility.md`** (D12 §3–§4 · the app-by-app gap table §5 · TV-1 §2 — **unchanged and still binding**) | `department_centers.md` (the "separate deployment is for a separate org, never a department" rule) · `org_access_control.md` §8 Ph2 · `multi_user_organization_research.md` §5/§7/§8/§9/§17 (**research only, and superseded for planning by the new spec**) · `groups_sessions_authority.md` §3 (the intersection rule it constrains) · D9 (the twelve "second tenant deployment" sites) |
| **The shell** — the bar, the sidebar shape, Home and its altitudes, the command bar, the dock, the bell, the avatar menu, role presets and the app manifest | **WS-44 — `specs/navigation_shell.md`** (D87, D88 and D89, minted 2026-10-05) | `launch_surface.md` keeps WHICH panes are live (§2) and the one nav filter (§8.4) · `DESIGN_SYSTEM.md` §6a and `workbench/control_plane/AGENTS.md` rule 10 (pointers only) · `department_centers.md` (D49 banner, a pointer only) · each app's own spec keeps what happens inside the app |
| **The My Day feed** — what goes into My Day: the signals, the cards, their order and life, the `decide` questions that judge them, and their cost | **WS-58 — `specs/my_day_feed.md`** (D100 and D101, 2026-10-13) | `specs/navigation_shell.md` keeps the page frame, the bell, the needs contract of §7.2 and the flags (pointers in its §4.3 and §7.2) |
| **The org-facts seam** — `gateway/org_facts.py`, its provider registry, `GET /org/facts` and the agent tool `org_facts`: the one read of the facts that an org answered about its own data | **WS-53 — `specs/crm_platform.md` §18.14.4** (CRM-Q32, 2026-10-17. CRM-Q32-5 built it, merged as #1130 on 2026-10-18), until a cross-app owner exists | Each app adds a provider and links here. It adds no second fact store. Mem0 `org:global` is not a store of org facts until D17 ships |
| **Company retrieval** — the one registry of sources that the command bar, the assistant's `search_company`, `narrow_and_read` and the My Day context join all read (D105) | **WS-61 — `specs/knowledge_base.md` §20** | `navigation_shell.md` §6.3 (the bar is a projection of it) · `data_narrowing_pipeline.md` (the `company` adapter, KR-4) · `my_day_feed.md` (the context join, KR-5) |
| **Context pipeline** — the stamp on each hit, the recency rule, the digest of each record, the connector contract and its freshness card, and the retrieval eval (D106) | **WS-61 — `specs/company_context.md`** | `knowledge_base.md` §20 (the read seam it feeds) · each app's own spec for its digest table |
| **The writer of `app_versions.review_status` for a Studio version** — the move `auto` to `pending` to `approved` or `rejected`, the record of an approval for the org (owner, task 2174, 2026-11-07). | **WS-STU J2 — `gateway/studio/packages_store.py`** (`request_org_approval`, `approve_version`, `reject_version`). Fences: `test_studio_package_approval.py`, `test_studio_package_approval_r8.py`. | `package_host.md` §6.2, PKG-11b and `ai_studio.md` J2. WS-PKG calls the writer and writes no `app_versions` row. The App Workshop review keeps its own path (`routes/apps/publish.py`, `routes/apps/tools.py`). |
| **The public legal pages** — `site/privacy.html`, `site/terms.html`, `site/refunds.html` and `site/contact.html`. A merge publishes them, because Caddy serves `/opt/acb/app/site` | **WS-33 — `specs/marketing_site.md` §5** (recorded 2026-10-12, PR-D0). The page files and their fence belong to WS-33. 🔴 The words of each change are OWNER-GATE: the owner approves the text before the PR that publishes it, because a legal page binds Metorite to third parties (CLAUDE.md §3a rule 3) | `email_app_master_plan.md` §12.4, after step 15, holds the Gmail draft, for approval only. `site/AGENTS.md` points to the owner spec and adds nothing |

## 6. Owner-gate registry (agents must refuse these)

> # ⚠️ DEV-PHASE WINDOW — MOST OF THIS SECTION IS OPEN UNTIL 2026-09-30
>
> **Owner directive, 2026-09-01. `CLAUDE.md` §3a is the contract. Read it before
> you refuse anything here.** On 2026-10-01 this whole banner goes, and every
> row below returns to full force with no further action.
>
> **Why.** The owner wrote 22 day-scoped grant lines in eight days. A permission
> the owner always gives is not a decision. It became a toll, and the toll
> showed up as stalled sessions instead of as safety.
>
> **What changed.** `plan-guard.mjs` now reads a second grant form,
> `ALLOW-UNTIL <date> <gate-id>`, which holds through that date instead of for
> one day. The window still closes by itself, on a date a human wrote.
> `.claude/OWNER_GRANTS.md` holds the live lines — **read it, then act**.
>
> **What this does NOT open.** Four acts, which no grant unlocks: force-push,
> history rewrite, committing on `main`, and an agent writing the grant file.
> Three more need the owner's word each time: charging money, mailing a real
> person, and writing a live organization's membership or credit balance.
> §6.0 rows **A1, A2, A4, B2** and **D3** stay closed for that reason.
>
> **What this does NOT change.** R6 — a production migration is one-way. Confirm
> the pre-migration backup completed, then apply it. And rule 8 of `CLAUDE.md`
> §3 — verify by the migration ledger, the deployed SHA and the log line.
> Faster delivery makes a silent no-op deploy more likely, not less.

### D215 — External calendars: one consent, one redirect URI, tasks out two ways (2026-11-12)

The owner directed on 2026-11-12 that Google Calendar and Outlook sync into Metorite, and that Metorite tasks sync out to them, in both directions. The member must do the least work. `calendar_events_reminders.md` §8.1a holds the points.

1. Google asks `calendar.readonly` and `calendar.app.created`. Microsoft asks `Calendars.ReadWrite`. One consent covers read and write, and the grant adds to the mail grant.
2. The calendar flow reuses the redirect URI of the mail flow. Its state has its own purpose, `calendar.connect`. The owner adds no URI.
3. The connection is one `integration_connections` row (`owning_app='calendar'`) for each member and provider. **Amended by D267 (2026-12-10):** one row for each member, provider and account.
4. A task with a timed block writes one event into a calendar named "Metorite" that Metorite makes in the member's account. Its provider event id lives in the new table `calendar_task_links`, not in `calendar_entries`. This decides Q9.
5. A change at the provider moves the block. A delete at the provider unschedules the block and never deletes the task.

Fence: `tests/unit/test_calendar_sync_read.py`, `test_calendar_sync_write.py` and `test_calendar_sync_tasks.py`. `tests/unit/test_decision_ids.py` fails when two D215 entries merge. **Re-check this number at merge.** On 2026-11-12, main held D214 at most.

### 6.0 Decisions the owner owes — the short list *(added 2026-08-26)*

> ⚠️ **This sub-section lists DECISIONS, not actions.** The rest of §6 is the register of
> **acts an agent must refuse**. These are **judgements only the owner can make** — and
> the distinction matters, because an agent meeting one of these must *ask*, not refuse.

**✅ None of these blocks building.** Every one sits at the *turn-it-on* boundary, not the
*build-it* boundary. CP-10 slice 1, CP-11 and the whole of WS-38's first four tickets are
AGENT-SAFE and unblocked today.

**The list is short on purpose.** D61 took the seven AI questions that had one defensible
answer each; what remains is money, credentials, external accounts, commercial judgement,
and one thing that cannot be written until a second person exists.

#### A · Commercial — these cost money or set a price

| # | Decision | Consequence of NOT taking it | Consequence of taking it wrong |
|---|---|---|---|
| **A1** | **Price the AI rate card** (D19.2 · **H-42**) | Credits are granted and **nothing draws them down** — we serve AI for free and learn nothing about margin | ⚠️ **Order matters more than the number.** Pricing before real traffic is a guess you then change on customers who have already seen it — which is why the card ships unpriced by fence and CP-11 exists to produce the traffic first |
| **A2** | **Then flip `CUSTOMER_CONSOLE_SPEND_GATE`** (§6, below) | No 402, no balance enforcement — a customer can burn without limit | 🔴 **Flipping it BEFORE A1 is the expensive mistake**: a zero-balance org (the state provisioning leaves *every* org in) is refused on all AI calls, while a funded org can never reach 402 because nothing bills. All of the cost, none of the benefit. **Decided (owner, 2026-10-17):** the gate also refuses the embedding door (`tier-embed`) for a zero-credit org, and the owner accepts that. A zero-credit org gets no embeddings. Its premium features are decided later (`customer_console.md` §6A.16) |
| **A3** | **D-D — where staging runs and what it costs** (**H-38**) | WS-38's **T-7/T-8/T-9** stay blocked; we keep working directly in production past the point where Phase 0's triggers fire | It is a recurring cost that scales with nothing — staging is a *nightly re-derivation*, so it can be small and torn down. Under-provisioning it is cheap to fix |
| **A4** | **LS-11 — seats held on plans D49 retired** (**H-20**) | Those customers keep working; what they should pay stays unanswered | Money on a live system — repricing, converting, refunding, proration. Expected to be empty or Fracktal-only today, which is why it is safe to leave open a little longer |

#### B · Credentials and external accounts — an agent cannot hold these

| # | Decision / act | Consequence of NOT doing it |
|---|---|---|
| **B1** | **Install our real provider API keys** through CP-10 slice 1's route (§6 (e)/(f)) | 🔴 **The Router cannot call any provider.** This is the single thing standing between a built AI path and a working one |
| **B2** | **Create the Razorpay TEST account** + three env vars (**H-14**) | Fracktal's ₹0 onboarding (D42) is blocked; the checkout answers 503 |
| **B3** | **Rotate the disclosed secrets** (**H-3**, **H-16**) and split `GATEWAY_INTERNAL_TOKEN` from `LITELLM_MASTER_KEY` (§6 item 1) | Every access control in this plan rests on an identity that a leaked key can forge |
| **B4** | **The `.env*` edits** — H-13, H-30, H-34 | A fresh box is still told to configure a retired integration, and the Tasks-lens pair appears for the first time on cutover day |
| **B5** | **Configure the Supabase Auth GOOGLE WORKSPACE provider for STAFF**, and set **`OPERATOR_SIGNIN_PROVIDER=google`**, `OPERATOR_GOOGLE_HD`, `OPERATOR_STAFF_DOMAINS` and `OPERATOR_BOOTSTRAP_EMAIL` (**D70**, which amends **D64.1**, CP-12a). ⚠️ **Corrected 2026-09-01.** This named the Microsoft provider and `OPERATOR_ENTRA_TENANT_ID`. We have no Entra directory. ⚠️ **Amended the same day**: the switch was missing, and without it the box stays on `azure` and answers 401 to every Google sign-in | 🔴 **The Operator Console stays on one shared passphrase.** It has been deployed and reachable since 2026-08-22 with no per-person identity, no roles, and an audit log that records the literal `operator` for every write. CP-12a…g are all AGENT-SAFE to build without this — but none of them can be turned on |

#### C · Governance — settings and people

| # | Decision | Consequence of NOT taking it |
|---|---|---|
| **C1** | **Restore branch protection on `main`** after T-1 lands (**H-23**) | Every CI gate stays **advisory at merge**. Survivable with one disciplined developer; not survivable with two — and delivery is automatic again, so an unreviewed commit reaches production by itself |
| **C2** | **D-F — the CODEOWNERS map** (**H-39**) | ⚠️ **Deliberately not actionable yet.** Cannot be written before a second person exists; a map naming one person enforces nothing |
| **C3** | **Promoting any `preview` app to `live`** (**H-21**) | The launch surface stays nine panes. This is the standing judgement *"is this finished enough to sell"* and never expires |
| **C4** | **Name the first operators and their roles** (**D64.3**, CP-12d). 🔴 **The four-eyes half has FIRED. Measured on production 2026-09-01: TWO `active` `admin` rows** — `nithin@hathilabs.com` and `vjvarada@hathilabs.com`, both created 2026-08-30 | Nobody can be added until the owner says who is a `viewer`, who is an `editor` and who is an `admin`. ⚠️ Naming a **second** `admin` is also the trigger that pulls four-eyes approval (**DEF-1**) out of deferral — the two decisions arrive together and must not be separated. 🔴 **That trigger is no longer hypothetical.** `specs/operator_identity_and_access.md` §9.1 records the firing and **H-93** carries the queue entry. An agent may not build four-eyes on this row alone. The owner takes the shape first |
| **C5** | **WS-44's four open questions**: Q2 (does `/` become My Day), Q4 (one shared bar row), Q5 (fixed presets or an editor) and Q6 (does Desk mode hide All apps). `specs/navigation_shell.md` §13.3 · **H-243** | Nothing is blocked. Each question has a default that an agent builds to, behind a flag. The owner checks the default before the flag goes on |

#### D · Live-data acts — build agent-safe, run owner-only

| # | Act | Note |
|---|---|---|
| **D1** | **H3 — the tenant RLS promotion**, and **§H3.2's sign-in brick decision first** | 🔴 **The gate for customer #2.** As rehearsed, phase 4 breaks sign-in for every user; the fix is written up and not enacted |
| **D2** | **WS-39 S3b/S3c** — the `gtd_*` backfill and drop (**H-29**) | Built on this branch, unrun |
| **D3** | **MT-1j** against a real second organization | Composes three existing gates; H3 is a hard prerequisite |
| **D4** | **Flipping any dark flag on a live box** | `ROUTER_SERVING_ENABLED`, `SELF_SERVE_SIGNUP_ENABLED`, `TASKS_LENS`, `MEMBER_INVITE_EMAIL_ENABLED`, `CUSTOMER_CONSOLE_RESOLVE_ENABLED` — each has its own entry below. Also `TEAM_CHATS_CONNECT_ORGS` (D272, owner only: it lets an org link a WhatsApp number). Also `TEAM_CHATS_DAY_PUSH_ORGS` (D-TCH-13, owner only: it sends a push to the phone of a member each morning). Also an org that leaves `TEAM_CHATS_OFF_ORGS` (task 6174, owner only: Team chats opens again for it). Also `WHATSAPP_TEAM_NUMBER_ORGS` (`team_chats.md` §7.12.8, D286, owner only, and the §3a window does not open it: the number of a company writes to real people, and WhatsApp can block it). Also `TEAM_CHATS_FILES_ORGS` (`team_chats.md` §7.15, FILES-1a, owner only: it keeps the photos and the files that real people share). Also `TEAM_CHATS_VOICE_ORGS` (`team_chats.md` §7.11, owner only: it sends the voice notes of a group to a speech service). Also `TEAM_CHATS_REPLY_ORGS` (`whatsapp_assistant_channel.md` §19.3, owner only: Mira answers in a WhatsApp group of real people). Also `HELD_CARD_WRITES_ORGS` (WS-67 RX-1, gate `enforcement-flip`): any value other than empty, because it moves what a chat that read mail may write. Also `EMAIL_OUTLOOK_DELTA` with its account list `EMAIL_OUTLOOK_DELTA_ACCOUNTS` (WS-17 EM-T4d, gate `enforcement-flip`): any value other than `off`, and any account id in the list. `email_app_master_plan.md` §10.4.6 holds the rule. Also `EMAIL_GMAIL_CONNECT` (WS-17 EM-G7, D-EM-36, gate `enforcement-flip`): the value `true`. EM-G7b adds a member allowlist beside it, and `EMAIL_GMAIL_CONNECT_MEMBERS` is the planned name: any member in the list. `email_app_master_plan.md` §12.2 holds the rule. Also `EMAIL_INSIGHTS` with its organization list `EMAIL_INSIGHTS_ORGS` (WS-17 EM-T14a): the value `true`, and any organization id or `*` in the list. Both are owner-only, and the §3a window does not open them. The job sends unread mail to a model and costs money. `email_app_master_plan.md` §13.9 holds the rule. Also the four flags of WS-17 §14. `EMAIL_HTML_FROM_PROVIDER` (EM-S1) and `EMAIL_HTML_HOT_ONLY` (EM-S3): the value `true`, gate `enforcement-flip`, which the §3a window covers. `EMAIL_HTML_CLEAR` (EM-S4): the value `dry_run` is gate `enforcement-flip`. The value `on` is owner-only, and the §3a window does not open it, because it removes stored HTML in each organization and is one-way. `EMAIL_SYNC_WINDOW_CHOICE` (EM-S6): the value `true` is owner-only, and the §3a window does not open it, because a longer window costs AI compute. `email_app_master_plan.md` §14.6 holds the rule. Also `EMAIL_TRIAGE_ONCE_PER_CYCLE` (WS-17 EM-T16 PR-A) and `EMAIL_STATUS_SKIPS_RULE_MATCH` (WS-17 EM-T16 PR-B): the value `true`, gate `enforcement-flip`, which the §3a window covers. `email_app_master_plan.md` §10.4.17 holds the rule. Also `EMAIL_CONTEXT_SELECT` (WS-17 EM-T17 PR-B): the value `true`, and `email.context_select` in `DECIDE_FEATURE_MODES` (EM-T17 PR-C): the value `shadow` or `on`. Each is gate `enforcement-flip`, which the §3a window covers, while the `decide` state holds no body. A state with a body waits for the owner answer to D-EM-62 open (a). `email_app_master_plan.md` §17.4 holds the rule. Also `TOOL_PACKS` and `TOOL_PACKS_ORGS` (WS-67 OA-7), and `SPAWN_SUBAGENTS_ORGS` (WS-67 OA-9): any value other than empty. Each is owner-only, and the §3a window does not open it, because it moves the egress guards and spends model tokens. `specs/one_assistant_context.md` §4.5 holds the rule. Also `TOOL_SEARCH_ORGS` (WS-67 TS-2a, D222): any value other than empty. It is owner-only, and the §3a window does not open it, because it moves which tools a chat holds and spends model tokens. Where `TOOL_PACKS` names `studio-workflows` or is `*`, the two workflow writes of that pack become findable by `find_tools`, also past `MAX_PACKS`. `specs/one_assistant_context.md` §4.2.9 holds the rule. Also `SEAMLESS_TOOLS_ORGS` (WS-67 STL, epic 4674, D244, a planned name until STL-1 builds it): any value other than empty. It is owner-only, and the §3a window does not open it, because it moves which tools a chat holds and spends model tokens. `specs/one_assistant_context.md` §11.7 holds the rule. Also `CHAT_PACKS_BATCH_ORGS` (chat_reach.md G2, task 3494): any value other than empty. It is owner-only, and the §3a window does not open it, because it moves which tools a WhatsApp turn holds. `specs/one_assistant_context.md` §4.2.7 holds the rule. Also `CHAT_CONTINUE_ORGS` (WS-67 §9 WT-1, task 1648): any value other than empty. It is owner-only, and the §3a window does not open it, because it starts a chat that runs without the egress hold. `specs/one_assistant_context.md` §9 holds the rule. Also `HELD_CLASS_C_ORGS` (WS-67 §9 WT-6a, task 1690): any value other than empty. It is owner-only, and the §3a window does not open it, because it lets a held chat archive. `HELD_CARD_WRITES_ORGS` does not open it. `specs/one_assistant_context.md` §9 holds the rule. Also `ASSISTANT_CHAT_SUMMARY_ORGS` (WS-63 PZ-33, D142) on production: any organization id or `*`. It is owner-only, and the §3a window does not open it, because its job sends chat text to a model and spends credits. A flip on staging is gate `enforcement-flip`. `specs/personalization.md` §15.8 holds the rule. Also `HEADLESS_TURN_ORGS` (WS-AUTO AUTO-8a, D161) on production: any organization id or `*`. It is owner-only, and the §3a window does not open it, because each turn runs a model with no person present and spends the member's credits. `specs/proactive_agent.md` §4.4 holds the rule. The WS-44 shell flags and `COMMAND_BAR_AI` are NOT in this class. They are owner-only, and §6.1 holds the rule Also `PROJECT_EDIT_CARD_ORGS` (WS-27bm EAC-7, task 2493, gate `enforcement-flip`): any value other than empty. The owner flips it, or a dated grant in `.claude/OWNER_GRANTS.md` covers it. `projects_ai_chat.md` §32 holds the rule. Also `CHAT_PASTE_FRAME_ORGS` (WS-CHAT HRD-14b, task 2993): any value other than empty. It is owner-only until the owner rules on Q-HRD-14-5, and the §3a window does not open it. The flag moves the trust boundary between the member's words and a paste, and nobody knows its false-positive rate before the paid eval. `specs/chat_failure_modes.md` §4.7b holds the rule. Also `CHAT_PASTE_MAIL_MATCH_ORGS` (WS-CHAT HRD-14d, task 2993): any value other than empty. It is owner-only, and the §3a window does not open it, because a match marks a chat for up to 400 days and reads the member's mail. `CHAT_PASTE_FRAME_ORGS` does not gate it. `specs/chat_failure_modes.md` §6 row HRD-14d holds the rule. Also `MCP_MAIL_PRECEDENCE_ORGS` (WS-CSY CSY-4, task 3403): any value other than empty. It is owner-only, and the §3a window does not open it, because it moves the precedence of the mail rule OA-7b. The flip waits for task 3604 to close with step 3a kept. `specs/chat_connected_systems.md` §3.4 holds the rule. Also `MCP_OAUTH_OWN_CLIENT_ORGS` (WS-54 IN-8e, task 4595): any value other than empty. It is owner-only, because it sends the app secret of a customer to a third party. The owner chose the paste path on task 4595 (answer `fe08a4bf`, 2026-11-30). `specs/integrations_console.md` §3.6.12 holds the rule. Also `INTEGRATIONS_CATALOG_ORGS` (WS-54 IN-13, task 4698): any value other than empty. It is owner-only until the owner approves the captures (D145). `specs/integrations_console.md` §3.10 holds the rule. Also `SALESFORCE_MIRROR_ORGS` (WS-MIR MIR-1b, task 4706): any value other than empty. It is owner-only, and the §3a window does not open it, because a run reads the records of a third party into Metorite and spends the Salesforce API calls of the org. `specs/crm_connectors.md` §4.8 and §8 hold the rule. Also `WHATSAPP_FORWARD_GUARD_ORGS` (WS-WB WB-45, task 4559): any value other than empty. It is owner-only, and the §3a window does not open it, because it moves the trust boundary of a forwarded message, as `CHAT_PASTE_FRAME_ORGS` does. `specs/whatsapp_bots.md` §14.3 holds the rule. Also `WHATSAPP_BOTS_ORGS` (WS-WB WB-5, task 2656) on production: any value other than empty. It is owner-only, and the §3a window does not open it, because the hand-over reply goes to outside people (Q-WB-5). `specs/whatsapp_bots.md` §12 holds the rule. Also `WHATSAPP_CHANNEL_EVENTS_ORGS` (WS-WB WB-46a, task 5116) on production: any value other than empty. It is owner-only, and the §3a window does not open it, because the input of an outside person starts an org workflow. `specs/whatsapp_bots.md` §14.3 WB-46 holds the rule. Also `WHATSAPP_GROUP_READBACK_ORGS` (WS-FO FO-74, task 5107): any value other than empty. It is owner-only, and the §3a window does not open it, because it sends group text to a model and spends `tier-stt` credits. `specs/front_office_apps.md` §2.7 row FO-74 holds the rule. Also `WHATSAPP_BOT_FILES_ORGS` (WS-47 FILES-5a, task 6803): any value other than empty. It is owner-only, and the §3a window does not open it, because it keeps the photos and the documents that a member sends to Mira, and a model reads them. It also sends the voice notes of a member to a speech service (FILES-5b, task 6804). `specs/whatsapp_assistant_channel.md` §20.2 and §20.3 hold the rule. Also `API_DISCOVERY_ORGS` (WS-API API-8a S3b, task 4833): any value other than empty. It is owner-only, and the §3a window does not open it, because it opens an egress path to a host that an admin gives. The flip waits for the owner to approve the walk of S6 (D218). `specs/api_connections.md` §2.14 holds the rule. Also `SUBAGENT_DATA_TOOLS_ORGS` (WS-DATA DATA-3b-1, task 5416): any value other than empty. It is owner-only, and the §3a window does not open it, because it moves which tools a sub-agent holds. `specs/datasets.md` §9 holds the rule. Also `EMAIL_DEFAULT_RULES_ORGS` (WS-17, task 5636, D-EM-75): any value other than empty. It is gate `enforcement-flip`, which the §3a window covers. It starts automatic writes in members' mailboxes and spends `decide` credits. The owner approves the captures before the flip (D218). `email_app_master_plan.md` §12.3.13.7 holds the rule. Also `WHATSAPP_REAUTH_ORGS` (WA-C4a, task 664, flip task 6694): any value other than empty. It is gate `enforcement-flip`. The owner approves the captures of WA-C4b before the flip (D218). `specs/whatsapp_message_manager.md` §12.4.2 holds the rule. Also `TEAM_CHATS_ORGS` (D271, TC-2a, task 6036): any value other than empty. It is owner-only, and the §3a window does not open it, because it stores the words of real people and a model reads them. `specs/team_chats.md` §7 holds the rule. Also `SIGNIN_LANDING_ENABLED` (WS-SGN SGN-1, task 6614), on the gateway and on the workbench: the value `true`. Ishaan decides it for Aroh, and the owner for Metorite, after the report of `scripts/signin_landing_report.py` on that box. The flip waits for the yes of that person, because it changes who can sign in and it takes seats. `specs/signin_and_joining.md` §4.8 and §7 hold the rule. Also `DOMAIN_JOIN_ORGS` (WS-SGN SGN-3, task 6616): any value other than empty. It is owner-only, and the §3a window does not open it, because it lets people into a company with no invite. `SIGNIN_LANDING_ENABLED` and SGN-4 go live first. `specs/signin_and_joining.md` §7 holds the rule. Also `SEAT_WAITING_ORGS` (WS-SGN SGN-7, task 6620): any value other than empty. Ishaan decides it for Aroh, and the owner for Metorite. It goes on with `SIGNIN_LANDING_ENABLED` or before it. `specs/signin_and_joining.md` §4.8 holds the rule. Also `CUSTOMER_CONSOLE_RECORD_UNROUTED_SIGNINS` (task 711, OPC-6, 2026-12-29) on a Console: the value `1`. Ishaan decides it for Aroh, and the owner for Metorite, because it keeps the addresses of people who are no customer. The question names the 14 days, the role that reads the list and the privacy notice. `specs/operator_console_redesign.md` §6.1 holds the rule. |

---

**Two things that are NOT on this list, and should not be re-raised as owner decisions:**

1. **The AI access model.** D58 (SDK, no proxy), D59, D60 (`task × tier`, capability
   dispatch) and **D61** (the eight open questions) close it. `customer_console.md`
   §6A.9/§6A.10 carry the design and its own register. **D75** adds the `decide`
   task inside that model and does not reopen it. Its vendor, residency and price
   are gated, in §6.1 WS-31 (i).
2. **The delivery framework.** D55 adopted it and minted WS-38. Only **A3 (D-D)** and
   **C2 (D-F)** remain of its nine open questions.

---

### 6.1 The acts themselves

> **MEET — a meeting from Metorite (epic 5914, task 5915).** Two acts stay the
> owner's in every window (CLAUDE.md §3a rule 3). An invite reaches a real
> person.

> 1. A value of `CALENDAR_SEND_INVITES_ORGS` on any box. The flag is in
>    `OWNER_ONLY_FLAGS`.
> 2. The scope `calendar.events.owned` on the Google consent screen, and
>    Google's review of it.

> `specs/calendar_events_reminders.md` §8.5 owns the rest.

> **CRM-FORMS S13 — the thank-you mail of a web form (tasks 5348 to 5351).**
> Two acts stay the owner's in every window (CLAUDE.md §3a rule 3). The
> `enforcement-flip` grant does not open them.

> 1. A value of `CRM_FORMS_MAIL_ORGS` on any box. The flag is in
>    `OWNER_ONLY_FLAGS`, and `scripts/flag_flip.py` refuses it without an
>    owner answer.
> 2. The first real send to a person outside the org.

> A lawyer reads the mail footer and the opt-out words before the first real
> send (D175.4). The opt-out door `mail_optout` is not a gate. It reads no
> flag, so the opt-out link of a mail works at all times.
> `specs/crm_conversational.md` "S13 build notes" owns the rest.

> **WS-29 / MT-0c-2 — un-parking the WS-3 T2 container tier.** Still OWNER-GATE, and
> **still parked** — narrowed by **D16** (2026-08-08). `saas_multitenancy.md` §0.9.3's
> *conditions* (no raw-SQL tool; no agent-reachable `app.tenant_id` write) are satisfied
> without it: **MT-0c-1 shipped the first**, and the second cannot be violated before
> `app.tenant_id` exists (MT-1b). What remains is the container/microVM boundary, which
> D10 parked on the "trusted colleagues" threat model — a model that survives the silo
> phase and dies at the pooled cutover. **An agent must refuse to build T2 and say so**;
> it is a precondition of the §5.1 cutover, not of Phase 0.
>
> ⚠️ **Amended 2026-10-03 by D83.** The owner un-parked T2 for the WS-43 sandbox
> terminal only (`specs/maf_coding_engine.md` §3). An agent may build that sandbox.
> It still refuses P5-c, P5-d, P5-b.3 and T2 for the pooled cutover, by name.
>
> **WS-43 — the sandbox terminal on the box.** *(Registered 2026-10-03 with D82 and
> D83. Gate id `ws43-sandbox-flip`.)* To build WS-43a to WS-43i, WS-43k to WS-43o,
> WS-43t1 and WS-43t2 is AGENT-SAFE, and
> each slice ships dark. These acts are OWNER-GATE: Docker access for the gateway
> user and the host firewall rule on the box, the image on the box, and
> `MAF_CODING_SCOPE` or `SANDBOX_EGRESS_ENABLED` on production. So are the
> production allowlist, gVisor or rootless Docker, the eval on the production
> Router, and the merge of WS-43j. `specs/maf_coding_engine.md` §12 lists them as
> WS43-G1 to WS43-G8.
>
> ⚠️ **The dev-phase window of CLAUDE.md §3a does NOT open these gates.** No line of
> `.claude/OWNER_GRANTS.md` names `ws43-sandbox-flip`, and the grants for `deploy`,
> `deploy-write`, `env-write` and `enforcement-flip` do not cover it. Until H-214
> adds a plan-guard rule, this text is the only fence.
>
> **Added 2026-10-03 with D84.** The same gate id covers the Copilot removal: the
> merge of WS-43p, WS-43q, WS-43r or WS-43s (WS43-G9, and WS-43s is a one-way
> migration), the `mutation:*` and `metorite:*` targets on production (WS43-G10),
> a change in a repo outside this one, such as `agent-sales-assistant` (WS43-G11,
> moot since 2026-10-13: WS-53 CRM-C7 removed that agent),
> the edit of `scripts/vps_apply.sh` (WS43-G12), and `MAF_NATIVE_SESSIONS` on
> production (WS43-G13).
>
> **Added 2026-10-03 with D86.** The active track is Projects first
> (`specs/maf_coding_engine.md` §16). Its AGENT-SAFE slices are WS-43d, WS-43u
> and WS-43v. Its owner flip, WS-43w, is three acts under the same gate id:
> WS43-G1 (Docker access on the box), WS43-G2 (the image on the box) and WS43-G3
> (`MAF_CODING_SCOPE=projects:<Fracktal org>`). The slices that D86 parks need
> the owner to restart them before any work.
>
> **Added 2026-10-03, the owner decision "Keep delegation" (D86).** A covered
> Projects run keeps `call_agent`, `call_agents_parallel` and
> `call_agent_background`, and the agent that it calls runs outside the
> sandbox, with the network of the host. So WS43-G3 has a new prerequisite:
> a network control on the agents that a covered Projects run can call.
> **Met for the built control, 2026-10-04.** H-236 fails closed: a covered
> run and each run under it hold only the delegation tools, the sandbox
> tools and tools that say `open_world=False`, and the control refuses a
> call to any other tool (`specs/maf_coding_engine.md` §16.3, fence
> WS43-F24). At the flip, the owner accepts the NAMED residual of §16.3,
> by name. It has five open items: an agent that a member assigns by hand, a
> delayed send through a store, what an agent from another repo does on its
> own servers, a workflow on a task event, and the answer that an uncovered
> parent gets. PR #618 closed the sixth, a remote image in the answer text.
> An agent may not take
> that acceptance as given. The three acts of WS-43w stay
> owner acts.
>
> **Added 2026-10-04 with H-227.**
>
> WS43-G3 waits on one more act, the merge and the deploy of H-227. H-227
> makes the uploads and the S8 documents of a shared agent thread-scoped.
> A container then mounts only the uploads of its own thread
> (`specs/maf_coding_engine.md` §16.3). Without it, the container of one
> member's covered run mounts the uploads of every other member of the
> organization.
>
> **Added 2026-10-06 with WS-43y.** To build WS-43y1 to WS-43y4 and WS-43x1
> is AGENT-SAFE, and each slice ships dark. WS-43x2 is two acts under this
> gate id: WS43-G2, and WS43-G3 for `email:<org>`.
>
> **Projects — `PROJECTS_AGENT_DISPATCH`, a run for an `agent:` assignee.**
> *(Registered 2026-10-04 with PR #622.)* When a member assigns a task to
> `agent:<name>`, the dispatch sink can start a run, and the run spends the
> org's AI credits. The flag is OFF by default. With it OFF, the sink starts
> no run and writes one timeline row that says so.
>
> To build and test the run is AGENT-SAFE. **To set the flag on a box is an owner flip**, because it
> spends money (CLAUDE.md §3a rule 3). The grant `enforcement-flip` does not
> cover it. `specs/project_management_app.md` §6.4 and §9.12.10 are the
> authority, and H-240 is the open gap behind it.
>
> **WS-67 — `SPECIALISTS_RETIRED_ORGS`, the retirement of the CRM, Email, Projects and WhatsApp specialists.**
> *(Registered 2026-11-30 with D242. Gate id `enforcement-flip`.)* The flag removes
> the specialist tools of `tool_packs.RETIRED_OWNERS` from the chat of each org that it names. It changes
> what each member of those orgs can do in chat, and it moves work that a
> specialist did to the packs. To build RSA-2, RSA-2a and RSA-3 is AGENT-SAFE, and
> each slice ships dark. **To set the flag on a box is an owner flip.** The grant
> `enforcement-flip` does not cover it. The flip waits on the owner answers
> RSA-Q1 to RSA-Q5 of D242. It also waits on the eval of
> `specs/one_assistant_context.md` §10.6. The flag also turns on the four CRM packs of
> RSA-2a, so those four need no `TOOL_PACKS` line. `TOOL_PACKS` must first name
> each pack that §10.8 lists, or be `*`. RSA-4 deletes the agents. It starts only after 7 days
> with the flag at `*` and zero runs of them. `specs/one_assistant_context.md`
> §10.8 is the authority. No plan-guard rule names this flag, so this text is the
> only fence.
>
> **WS-FORGE — `FOREMAN_UPDATE_ON` and `FOREMAN_DIST_DIR`, the update of the Foreman.**
> *(Registered 2026-12-30 with APP-4b, task 7340. Gate id `enforcement-flip`.)*
> With the flag on, the agent edge gives the update files to everyone, and each
> Foreman learns of a new version. A machine takes one only with a signature of
> a pinned key. To build it is AGENT-SAFE. **To set the flag on a box is an owner
> flip.** It waits for the two keys of APP-5 and for one update that worked on a
> test machine. On the GCP box, the render writes the env file of the edge again
> at each deploy. So the flip there needs a pull request that adds both names to
> `deploy/gcp/env/agent_edge.env.template` and to `EDGE_ALLOWED`. The unit of the
> edge must also be able to read the folder. The files are public with no limit,
> so decide on a limit of the proxy first. `specs/metorite_forge.md` §22.5 is the
> authority.
>
> **WS-MCP — `AGENT_ANSWER_ADDRESSEE_ORGS`, who may answer an addressed question.**
> *(Registered 2026-12-04 with SW-121, task 4825, D249. Gate id `enforcement-flip`.)*
> With the flag on, only the addressee answers an agent question that names a
> person in `for`. The run's member, the creator, an assignee and an admin then
> get 403 `answer_addressee_only`. It acts only where `AGENT_QUESTIONS_ORGS` also
> names the org. It changes who may answer, so the flip is an owner act. To build
> SW-121 to SW-121f is AGENT-SAFE, and each slice ships dark. The flip waits for
> SW-121e and SW-121f, because the owner answered Q24g with (d). The owner approves the flip after a preview (D218 step 4).
> `specs/agent_coordination.md` §5.13.8 is the authority. No plan-guard rule
> names this flag, so this text is the only fence.
>
> **WS-MCP — `AGENT_ANSWER_STAND_INS_ORGS`, who may answer for the addressee.**
> *(Registered 2026-12-06 with SW-121a, task 5037, D249. Gate id `enforcement-flip`.)*
> With the flag on, an admin that the addressee chose (a stand-in) may answer an
> agent question that names the addressee in `for`. The stand-in routes
> `/projects/answer-stand-ins` answer only with the flag on. It acts only where
> `AGENT_ANSWER_ADDRESSEE_ORGS` also names the org. It changes who may answer,
> so the flip is an owner act. The flip waits for the flip of
> `AGENT_ANSWER_ADDRESSEE_ORGS`, for SW-121b, for the create and revoke bell
> (task 5456) and for the merge of SW-121g (task 5459), which builds the edge half of `giver_only`. The owner approves the flip
> after a preview (D218 step 4). `specs/agent_coordination.md` §5.13.8 is the
> authority. No plan-guard rule names this flag, so this text is the only fence.
>
> **WS-MCP — `AGENT_NOTICES_ORGS`, a steer reaches a running agent.**
> *(Registered 2026-12-08 with SW-64, task 5462. Gate id `enforcement-flip`.)*
> With the flag on, a person may send a steer or a pause to a running agent
> through `POST /projects/agent-runs/{run_id}/notices`. EOS-3 (task 5463) adds
> `POST /projects/agent-notices`, which sends the same message to each run of a
> target. The run's own agent then reads the notice on five results.
>
> `AGENT_NOTICES_ORGS` changes who may direct an agent, so the flip is an
> owner act. The owner approves the flip after a preview (D218 step 4).
> `specs/agent_coordination.md` §5.11 SW-64 is the authority. No plan-guard
> rule names this flag, so this text is the only fence.
>
> **Forge — `AGENT_CHAT_START_ORGS`, the chat starts a coding agent.**
> *(Registered 2026-12-10 with FORGE-W4, task 5993. Gate id `enforcement-flip`.)*
> With the flag on, a member may start, see and stop a coding agent from the
> chat. Each start and each stop shows one card, and only the press of that
> member counts.
>
> An agent on a machine holds a shell, so the flip is an owner act. The owner
> approves it after a preview (D218 step 4). `specs/metorite_forge.md` §11.5 is
> the authority. No plan-guard rule names this flag, so this text is the only
> fence.
>
> **Forge — `FORGE_ORGS`, a member starts a coding agent at a seat (rung 2).**
> *(Registered 2026-12-11 with FORGE-12, task 5965, for FORGE-3, task 5956. Gate id `enforcement-flip`.)*
> With the flag on, a member orders a start of a coding agent at one of their
> own seats through `POST /projects/tasks/{task_id}/starts`. Off, the default,
> both routes of that path answer 404. The one reader is
> `agent_oauth.forge_allowed`, which the gateway calls through `forge_checks`.
>
> A machine of a member then starts a process, so the flip is an owner act.
> FORGE-11 (task 5964) is the flip task. `specs/metorite_forge.md` §4 and §14.2
> are the authority. The R8 fence is `tests/unit/test_forge_starts_r8.py`.
>
> **Forge — `FORGE_INSTALL_ENABLED`, the public installer of the Foreman.**
> *(Registered 2026-12-27 with FORGE-8b, task 6829. Gate id `enforcement-flip`.)*
> With the flag `true` on the workbench, `/foreman/install.sh`,
> `/foreman/install.ps1` and `/foreman/bundle.json` serve public repo code with
> no sign-in. Off, the default, each one answers 404. The one reader is
> `foremanInstallEnabled` of `lib/foremanInstallNames.ts`.
>
> A person then installs a program that starts agents, so the flip is an owner
> act. FORGE-11 (task 5964) is the flip task. `specs/metorite_forge.md` §14.2 is
> the authority. The fence is `src/proxy.test.ts`.
>
> **Forge — `FORGE_FIX_ORGS`, the fix of a bug (rung 3).**
> *(Registered 2026-12-11 with FORGE-12, task 5965. Gate id `enforcement-flip`.)*
> With the flag on, an agent claim or start of a task with an open fix order
> needs a box connection. It holds `projects:read` and `projects:write` only,
> one pin on the project of the task, and no personal tasks. Each child project
> of the task's project must be in its `left_out_projects`.
>
> Else the call gets 403 `fix_needs_pinned_connection`. The flip is an owner act. `specs/metorite_forge.md` §9 rule B4 and §14.3 are
> the authority. The R8 fence is `tests/unit/test_forge_fix_r8.py`.
>
> **Forge — `FORGE_CLI_ORGS`, the CLI versions on the machine row.**
> *(Registered 2026-12-23 with CLI-3a, task 6676. Gate id `enforcement-flip`.)*
> With the flag on, each row of `GET /agent-machines`, of `list_agent_machines`
> and of the Machines panel names each coding CLI that the machine reported,
> with its version. It adds no reader of a row. Off, the default, the read is as
> before. The flip changes what each member of the org sees, so it is an owner
> act under `specs/metorite_forge.md` §20.5, fenced by
> `tests/unit/test_forge_cli_versions.py`.
>
> **Forge — `FORGE_CLI_UPDATE_ORGS`, "Update now" for a coding CLI.**
> *(Registered 2026-12-23 with CLI-3b, task 6654. Gate id `enforcement-flip`.)*
> With the flag on, an org admin can ask a machine to update one coding CLI,
> and the machine then runs a program. The person of the machine must agree on
> that machine first. The act also needs `FORGE_CLI_ORGS` and
> `AGENT_BOX_HEALTH_ORGS`. Off, the default, the route answers 404 and no order
> goes to a machine. Before the flip, the owner confirms row 19 of
> `specs/metorite_forge.md` §13. §20.6 there is the authority. The R8 fence is
> `tests/unit/test_forge_cli_update_r8.py`.
>
> **Forge — `FORGE_ENROLL_ORGS`, the one-time code of a machine.**
> *(Registered 2027-01-01 with SRV-2a, task 7469. Gate id `enforcement-flip`.)*
> With the flag on, a member makes a code that lives 10 minutes. A new server
> sends it to the public route `POST /foreman/enroll` of the edge, and gets the
> two live tokens of a machine. Off, the default, each route of the code
> answers 404. The flag counts only while `FORGE_ORGS`,
> `AGENT_BOX_HEALTH_ORGS` and the box tokens are on for the org too.
>
> ⚠️ The gateway and the edge each read their own env file. Before the flip,
> both files must hold the same `FORGE_ORGS`. Both must also have
> `AGENT_BOX_TOKENS_ENABLED`, `AGENT_ACCESS_WRITES_ENABLED` and
> `AGENT_OAUTH_LIMIT_ENABLED` on. With the limit off, the public route answers
> 404 and nobody can make a code. `scripts/flag_flip.py` refuses the flip while
> one of these four is missing.
>
> The edge can run with another `IDENTITY_CUTOVER` than the gateway. The trade
> reads the `app_user` status in each case, so a person who left gets the 400.
> The daily delete of the old rows needs `JOB_QUEUE` on. The flip is an owner
> act under `specs/metorite_forge.md` §23.3. The fences are
> `tests/unit/test_foreman_enroll_r8.py`,
> `tests/unit/test_foreman_enroll_door.py` and `tests/unit/test_flag_flip.py`.
>
> **Forge — `FORGE_PLACES_ORGS`, the grouped place picker.**
> *(Registered 2026-12-23 with CLD-1, task 6560. Gate id `enforcement-flip`.)*
> With the flag on, the "Where to run" picker shows the places in groups. A
> member can also store a Claude cloud place (CLD-3a, task 6562) and hand a
> task to claude.ai with a prompt (CLD-3b). That record holds no credential, and
> it opens no run. Off, the default, the read is as
> before, and `/agent-access/cloud-places` answers 404.
>
> The flip changes what each member of the org sees, so it is an owner act under
> `specs/metorite_forge.md` §19. The fences are `tests/unit/test_agent_place.py`
> and `tests/unit/test_cloud_places_r8.py`.
>
> **Forge — `FORGE_READY_ORGS`, ready places only.**
> *(Registered 2026-12-30 with READY-1a, task 7330. Gate id `enforcement-flip`.)*
> With the flag on, Metorite says for each place if an agent can start there
> now. It refuses a start on any other place, and a machine takes a start only
> when it passes the same rule. The flag counts only while `FORGE_ORGS` holds
> the org too. Off, the default, each answer is as before.
>
> Resume and "Ask for a change" follow the flag too (READY-4, task 7333). They
> start a new agent on a ready machine, or they say why not. Resume then refuses
> a person who is not the person of that agent.
>
> ⚠️ The flip needs READY-1a to READY-1d on production, and a Foreman that sends
> `takes_tasks` on each machine in use. Else the picker is empty, and an old
> Foreman gets no order. The flip is an owner act under
> `specs/metorite_forge.md` §21.9. The fences are
> `tests/unit/test_agent_place_ready.py` and `tests/unit/test_forge_ready_r8.py`.
>
> **Forge — `FORGE_LOG_ORGS`, the work log of agent sessions.**
> *(Registered 2026-12-31 with SRV-5a, task 7391. Gate id `enforcement-flip`.)*
> With the flag on, an admin of the org may turn the work log on. A machine then
> sends what its agents said and one line for each step, and each person who can
> open the task reads them. The product owner approved the six rules of
> `specs/metorite_forge.md` §23.5 on 2026-12-31. Off, the default, each route
> answers 404 and nothing is stored.
>
> ⚠️ A flip sets the same value in two env files of the box: `.env` and
> `apps/services/agent_edge/.env`. `scripts/flag_flip.py` writes both. The daily
> delete runs only while `JOB_QUEUE` is on, so check that flag first. Measure
> the table `pm_agent_run_log` before a flip to `*`. The fences are
> `tests/unit/test_foreman_log_wire.py` and `tests/unit/test_forge_log_r8.py`.
>
> **Forge — `AGENT_READY_ORGS`, Ready on a board card.**
> *(Registered 2026-12-12 with FORGE-W8, task 6065. Gate id `enforcement-flip`.)*
> With the flag on, a list row says Ready when the newest run of its task
> completed and the viewer has not seen it. `POST /projects/agent-runs/{run_id}/seen`
> marks the run seen for the caller only. Off, the default, no row gets the key
> and the route answers 404.
> The flip changes what each member of the org sees on the board, so it is an
> owner act under `specs/metorite_forge.md` §11.6a, fenced by `tests/unit/test_agent_ready_r8.py`.
>
> **WS-MCP — `MCP_FILE_UPLOAD_ORGS`, an agent attaches a file to a task.**
> *(Registered 2026-12-10 with FORGE-W6, task 5995. Gate id `enforcement-flip`.)*
> With the flag on, an outside agent may put a file of a closed list on a task
> that it can write. A flip sets the same value in two env files of the box:
> `.env` and `apps/services/agent_edge/.env`. The gateway and the agent edge
> each read their own. `scripts/flag_flip.py` writes both. Flip it only after the
> release that installs the Caddyfile of FORGE-W6, because the old one refuses a
> file over 6 MiB. The grant `enforcement-flip` covers the flip.
> `specs/metorite_forge.md` §11.7 is the authority.
>
> **WS-44 — the shell flags and `COMMAND_BAR_AI`.** *(Registered 2026-10-05
> with D87 to D89.)* To build NS-1 to NS-7 is AGENT-SAFE, and each slice ships
> dark. To turn on `NEXT_PUBLIC_SHELL_BAR`, `NEXT_PUBLIC_SHELL_NAV`,
> `NEXT_PUBLIC_SHELL_SCOPE`, `NEXT_PUBLIC_SHELL_DOCK` or `NEXT_PUBLIC_MY_DAY`
> in production is an owner flip. Each flag is build-time, so one flip
> changes what every organization sees on day one, and it answers Q2 for all
> of them. The dev-phase window does NOT open it, and `enforcement-flip` does
> not cover it.
>
> **`COMMAND_BAR_AI` on production is an owner flip**, because each tier-2
> call spends the org's credits (CLAUDE.md §3a rule 3). The grant
> `enforcement-flip` does not cover it. It also waits on H-171 and H-69.
> `specs/navigation_shell.md` §13.1 is the authority.
>
> ⚠️ **No plan-guard rule names these flags**, so this text is the only fence.
> A rule needs the `guard-write` grant.
>
> **WS-58 — the My Day feed flags.** *(Registered 2026-10-13 with D100 and
> D101.)* To build MD-1a to MD-12 is AGENT-SAFE, and each slice ships dark. To
> turn on `NEXT_PUBLIC_MY_DAY_FEED` in production is an owner flip, for the
> reason of the WS-44 flags above. `MY_DAY_COMPOSE`, and any `my_day.*` mode
> other than `off` in `DECIDE_FEATURE_MODES`, are owner flips because they
> spend the org's credits (CLAUDE.md §3a rule 3). A `my_day.*` mode spends only
> for an org in `MY_DAY_DECIDE_ORGS`, so a name in that list is half of the
> same flip. MD-10, a message outside the
> app, is owner-only because it reaches a real person. `specs/my_day_feed.md`
> §17.1 is the authority. No plan-guard rule names these flags either.
>
> **WS-58 — `MY_DAY_LEARN_ORGS`.** *(Registered 2026-11-16 with LOOP-4a.)*
> The flag lets the feed of an org learn from the member: the kind mutes and
> the affinity of each kind. It changes what each member of the org sees, and
> it spends no credits. So its flip is the `enforcement-flip` act. D218 binds
> it: the owner approves the preview before the flip.
> `specs/proactive_loop.md` §7.2 is the authority.
>
> The flag also adds `why_seen` to each card of the feed answer (LOOP-4b).
> It is a list of sentences that code writes. My Day shows them under "Why am I
> seeing this", so the preview must show that box too.
>
> The reach loop, the briefs and the chat brief read the same learned feed.
> So a kind that the member mutes leaves them too. A muted needs card in Later
> is no interrupt, and it is in no brief. The preview must show the brief too.
>
> The flag also lowers a reach class for one member (LOOP-5, built
> 2026-11-26). Three "Not useful" on a kind in 30 days move that kind one
> class lower for that member, so an interrupt waits for the brief. The
> preview must show `GET /reach/preview` for that member and for a second
> member of the org.
>
> **WS-53 — the CRM note labels.** *(Registered 2026-10-16 with CRM-Q26.)* To
> build CRM-Q26 is AGENT-SAFE, and it ships dark. A mode other than `off` for
> `crm.note_labels` in `DECIDE_FEATURE_MODES` is an owner flip, because each
> label request spends the org's credits (CLAUDE.md §3a rule 3). A `crm.` mode
> spends only for an org in `CRM_DECIDE_ORGS`, so a name in that list is half
> of the same flip. The grant `enforcement-flip` covers neither.
>
> The backlog of an org with many notes costs credits for days, so ask the
> owner first. `specs/crm_platform.md` §18.11 is the authority. No plan-guard
> rule names these flags either.
>
> **DEC-1 — the Projects decide features.** *(Registered 2026-11-08.)* To
> build the seam is AGENT-SAFE, and it ships dark. A mode other than `off` for
> `projects.align` in `DECIDE_FEATURE_MODES` is an owner flip, because each
> request spends the org's credits (CLAUDE.md §3a rule 3). A `projects.` mode
> spends only for an org in `PROJECTS_DECIDE_ORGS`, so a name in that list is
> half of the same flip. The grant `enforcement-flip` covers neither.
> `specs/project_alignment.md` §6.2 is the authority. No plan-guard rule names
> these flags either.
>
> **WS-53 — the CRM mapping pipeline.** *(Registered 2026-10-16 with
> CRM-Q20-1.)* To build CRM-Q20-1 is AGENT-SAFE, and it ships dark. A mode
> other than `off` for `crm.map_role`, `crm.map_target` or `crm.map_stage` in
> `DECIDE_FEATURE_MODES` is an owner flip, because each request spends the
> org's credits (CLAUDE.md §3a rule 3). A name in `CRM_DECIDE_ORGS` is half
> of the same flip. The grant `enforcement-flip` covers neither, until the
> owner answers the open question of `specs/crm_platform.md` §18.9.6.
> The probe after the flip spends credits too, so an agent prepares it and
> stops. No plan-guard rule names these flags either.
>
> **WS-53 — the CRM catalogue.** *(Registered 2026-10-17 with CRM-Q31-3.)* To
> build CRM-Q31-1 to CRM-Q31-3 is AGENT-SAFE, and each ships dark. Two flips
> differ. A name in `CRM_CATALOGUE_ORGS` spends nothing, so it is the grant
> `enforcement-flip`.
>
> A mode other than `off` for `crm.map_catalogue` in
> `DECIDE_FEATURE_MODES` is an owner flip, because each request spends the
> org's credits (CLAUDE.md §3a rule 3). A name in `CRM_DECIDE_ORGS` is half of
> that flip. The grant `enforcement-flip` does not cover it. The cost bound of
> one run is 24,000 estimated tokens and 12 requests for the catalogue step.
>
> `on` also writes catalogue items with no approval, which is owner call 1 of
> `specs/crm_platform.md` §18.13.8, so the owner flips `shadow` first. An
> agent prepares the check that follows the flip and stops, because that check
> spends credits as well.
> No plan-guard rule names these flags either.
>
> **WS-53 — the CRM open questions.** *(Registered 2026-10-17 with CRM-Q32.)*
> To build CRM-Q32-1 to CRM-Q32-6 is AGENT-SAFE, and each ships dark. A name
> in `CRM_QUESTIONS_ORGS` spends nothing, so it is the grant
> `enforcement-flip`. The org needs a place on `CRM_CATALOGUE_ORGS` too,
> which is the same grant. CRM-Q32 makes no model call, so it adds no owner
> flip. An answer of an admin writes the plan of that org only.
> CRM-Q32-7 waits for WS-61.
> CRM-Q32-8, CRM-Q32-9a and CRM-Q32-9b *(specified 2026-10-18)* are
> AGENT-SAFE, ship behind the same list and add no flip. The chat tool
> `crm_answer_question` writes through the same admin route for a CRM admin.
> For each other member it records a proposal in `zoho:questions`, and
> writes no plan. An admin confirms a proposal through the same route.
> `/reply` chooses the admin branch only on `has_permission`, before any
> write, and refuses `@auto` for each caller.
> The merge order: #1133, #1132, the spec, CRM-Q32-9a,
> `crm-questions-copy`, CRM-Q32-9b, then CRM-Q32-8.
>
> **WS-53 — the CRM note search.** *(Registered 2026-10-16 with CRM-Q27.)* To
> build CRM-Q27 is AGENT-SAFE, and it ships dark. A name in
> `CRM_NOTE_SEARCH_ORGS` is an owner flip. Each embed request of that org
> costs vendor money, and no credit row pays it (CLAUDE.md §3a rule 3). The
> grant `enforcement-flip` does not cover it. The first pass of DEWiN's 18,674
> notes costs at most about USD 0.19, over about 4 days. Billing in credits
> is an open owner question (`specs/crm_platform.md` §18.11.2, CRM-Q27). No
> plan-guard rule names this flag either.
>
> **WS-53 — the CRM module search.** *(Registered 2026-11-17 with CRM-Q34-7,
> task 3700.)* To build CRM-Q34-7 is AGENT-SAFE, and it ships dark. A name in
> `CRM_MODULE_FIND_ORGS` spends nothing, so it is the grant
> `enforcement-flip`. The flag reloads with no restart (`docs/flag_reload.md`).
>
> **WS-53 — the CRM rule that names a field.** *(Registered 2026-12-22 with
> CRM-Q34-8, task 3702.)* To build CRM-Q34-8 is AGENT-SAFE, and it ships dark.
> A name in `CRM_RULE_FIELDS_ORGS` spends nothing, so it is the grant
> `enforcement-flip`. The org also needs `CRM_ANSWER_FIRST_ORGS`. The flag
> reloads with no restart (`docs/flag_reload.md`).
>
> **WS-53 — the weekly read of a generic module.** *(Registered 2026-11-22
> with task 3869.)* To build it is AGENT-SAFE, and it ships dark. A name in
> `CRM_MODULE_REREAD_ORGS` makes the mirror read each generic module in full
> once in 7 days. It spends Zoho API credits of the org, inside the budget and
> the reserve of the sync run, and no money. So it is the grant
> `enforcement-flip`. The flag reloads with no restart (`docs/flag_reload.md`).
>
> **WS-53 — the CRM mirror age.** *(Registered 2026-11-22 with CRM-Q30c,
> task 3868.)* To build CRM-Q30c is AGENT-SAFE, and it ships dark. A name in
> `CRM_MIRROR_AGE_ORGS` spends nothing, so it is the grant
> `enforcement-flip`. The flag reloads with no restart (`docs/flag_reload.md`).
>
> **WS-53 — the CRM weekly digest.** *(Registered 2026-10-17 with CRM-Q28.)* To
> build CRM-Q28 is AGENT-SAFE, and it ships dark. A name in `CRM_DIGEST_ORGS`
> is an owner flip, because each digest spends the org's credits on
> `tier-powerful` (CLAUDE.md §3a rule 3). The grant `enforcement-flip` does not
> cover it. The cost bound is 3 requests for each org and week, about 8,400
> tokens at most. After the flip, the owner reads the credits of the first
> digest from `usage_event`. Delivery by email is CRM-Q28b, dark behind
> `CRM_DIGEST_EMAIL_ORGS`. It sends mail to a real person, so the owner first
> picks a sender, and a name in that list is an owner flip too. No plan-guard
> rule names these flags either.
>
> **WS-53 — the CRM number check.** *(Registered 2026-10-17 with CRM-Q29.)* To
> build CRM-Q29 is AGENT-SAFE, and it ships dark: `CRM_ANSWER_CHECK` is `off`.
> The agent who built it chose the grant `enforcement-flip` for `shadow` and
> for `on`. `shadow` spends nothing. `on` spends at most one more model
> request in a chat turn whose answer fails the check, and the member's own
> chat pays for it as for each other request. So no new payer exists. The
> owner can change this entry to an owner flip in one line. Then an agent
> prepares the flip and stops. `specs/crm_platform.md` §18.11.2 is the
> authority. No plan-guard rule names this flag either.
>
> **WS-29 — moving any customer onto the pooled tier.** Cutover is a data move against
> live customer data. AGENT-SAFE to build; **OWNER-GATE to execute.**
>
> **WS-29 / MT-1j — provisioning a REAL second organization.** *(Registered 2026-08-19
> with the mint of `saas_multitenancy.md` §11 MT-1j; the decision is **D43-3**.)*
> Building MT-1j and R8-testing it against scratch databases is **AGENT-SAFE and
> unblocked**. **Running it against a real second organization is OWNER-GATE**, and it is
> not a new gate class — it **composes three existing ones**: (a) the Customer Console
> service is on no box and where it runs was decided 2026-08-19 — D47, the production VPS (§8 gate 2, below as
> **(a)**); (c) provisioning writes an organization's membership, seats and subscription,
> which is the *"editing any live organization's entitlements, seats or credit balance"*
> class (§8 gate 4, below as **(c)**); and **H3's promotion of
> `infra/postgres/generated/04_policies.sql` is a human act in a window**
> (`saas_multitenancy_handover.md` H3 — 135 tables, an `ACCESS EXCLUSIVE` phase, and a
> lock-timeout design written after a 14h44m outage). **Before H3, a second organization
> exists with no database-level isolation** — measured 2026-08-19, `BASELINE_UNSCOPED`
> names 114 tables with no `organization_id` at all. An agent asked to "provision Fracktal
> as customer zero" (D36) must **build the path, test it two-org on scratch, and stop.**
>
> **WS-29 / MT-1f — turning per-tenant subdomains ON. ⚠️ WITHDRAWN (D51,
> 2026-08-24) — none of these acts will ever be performed.** The owner dropped
> subdomain workspaces entirely the day after the slice landed; the code half was
> removed with the decision. The five acts that were registered here (wildcard DNS
> record · DNS-01 wildcard cert + Caddy block · `AUTH_URL` pin ·
> `SUBDOMAIN_WORKSPACE_ENABLED` · `WORKSPACE_BASE_DOMAIN`) are struck — kept in
> this one paragraph so a future subdomain revival knows the runtime checklist and
> the CT-log/on-demand-TLS rejection that came with it (B1). The multi-org
> workspace CHOICE moved to a session claim: `saas_multitenancy.md` §11 MT-1k.


> **WS-30 / WS-31 — inviting a REAL member into a live organization, and flipping
> `MEMBER_INVITE_EMAIL_ENABLED`.** *(Registered 2026-08-24 with the mint of
> `customer_console.md` CP-2f + `subscription_console.md` SC-2c; the decision is **D49**.)*
> Building the invite path and R8-testing it against scratch databases is **AGENT-SAFE
> and unblocked**. Three acts on the live box are **OWNER-GATE and must be refused by
> name**:
> **(a)** granting the REAL deployment key the new `member_admin` capability — the
> capability-growth class of `customer_console.md` §8 gate 8, alongside `provision` and
> `seat_admin`; there is deliberately no HTTP route that edits a key's set;
> **(b)** running an invite against a live organization — it **writes that
> organization's membership**, which is §8 gate 4's *"editing any live organization's
> entitlements, seats or credit balance"* class, and it is now a write on **two planes**
> (tenant `app_user` + Console `org_membership`) rather than one;
> **(d)** setting `MEMBER_INVITE_EMAIL_ENABLED=true` (with a real `RESEND_API_KEY`) on a
> live deployment — the first flip makes this product send mail to third parties from
> `no-reply@metorite.com` on an admin's action, with **no rate limit in slice 1** (a
> named accepted risk in SC-2c, not an oversight). *(The label skips (c) on purpose: (c)
> is the MT-1j entry above, whose gate 4 clause this one composes rather than restates.)*
> An agent asked to "invite the team" must **build the path, test it against scratch
> Postgres, and stop.**

> **WS-31 / CP-12 — standing up staff identity on the Operator Console.** *(Registered
> 2026-08-26 with the mint of `specs/operator_identity_and_access.md`. The decision is
> **D64**, **amended 2026-09-01 by D70** — the provider is Google Workspace and the
> claim is `hd`.)* Building all seven slices and R8-testing them against scratch
> databases is
> **AGENT-SAFE and unblocked.** Seven acts are **OWNER-GATE and must be refused by name**:
> **(a)** configuring the Supabase Auth Google Workspace provider for staff, and holding
> its client secret — the external-account class of §6.0 B.
> **(b)** setting **`OPERATOR_SIGNIN_PROVIDER`**, `OPERATOR_GOOGLE_HD`,
> `OPERATOR_STAFF_DOMAINS` or `OPERATOR_BOOTSTRAP_EMAIL` on the box —
> `env-write`. ⚠️ **This clause left `OPERATOR_SIGNIN_PROVIDER` out until
> 2026-09-01, and it is the value that turns the rest on.** It holds `azure` or
> `google`, and it defaults to `azure`. A box that carries every other value
> and not this one stays on the Entra path. Every Google sign-in then answers
> 401, and no message names the unset variable. H-54 lists all six values.
> ⚠️ **The switch goes in TWO env files, and so does `OPERATOR_SUPABASE_URL`.**
> The API and the Next console are separate processes. H-54 holds the table,
> and the spec's §4.2a holds the same split beside the code.
> **(c)** flipping `OPERATOR_IDENTITY_ENABLED` on a live box — `enforcement-flip`, and it
> is the cutover from the shared passphrase to real identity.
> **(d)** removing `OPERATOR_CONSOLE_STAFF_SECRET` from the box — `env-write`. ⚠️ Doing
> **(d)** before **(c)** locks the whole team out of a live console.
> **(e)** granting a real person the `admin` role — a role write, already refused by
> CLAUDE.md §3.2 and by the "no agent may add, promote or suspend a member" rule in §4.
> **(f)** ⚠️ **using the break-glass operator token** — it bypasses every control the spec
> builds, and that is all of its purpose. An agent that believes it needs this has
> misread the ticket.
> **(g)** rotating that token after an incident — `secrets`.
> **Extended 2026-12-28 for D278, the passkey sign-in (`specs/operator_passkey_signin.md` §16).**
> Ten more acts are **OWNER-GATE**. Refuse each one by name.
> **(h)** The flip of `OPERATOR_PASSKEY_SIGNIN` on a box: `enforcement-flip`.
> **(i)** A value of that sign-in on a box: the origin, the brand name, the sender, the
> mail transport and the first admin. This is `env-write`.
> **(j)** The secrets `OPERATOR_CODE_SECRET` and the mail key: `secrets`. A person adds each value.
> **(k)** The first mail to a real person from the Console of a box.
> **(l)** A reset of the passkeys of a real person, and an add of a real person: a staff write.
> **(m)** The merge of OPC-PK-3a. It removes the direct Google sign-in of the operator console.
> **(n)** The merge of OPC-PK-3b. It removes the Supabase sign-in of the operator console.
> **(o)** The merge of OPC-PK-2d. It adds a `header_up` line to the operator site of
> `deploy/hostinger/caddy/Caddyfile`. That is gate (a) of the Caddy entry of this section.
> `tests/unit/test_caddy_auth_gate.py` fails until Vijay writes the
> `CADDY-AUTH-APPROVED` line. The next release restarts Caddy, so this slice is not dark.
> **(p)** The restart of Caddy with that line on a box, and the check of the client
> address after it: `deploy`.
> **(q)** A fixed host and `aroh-tls=acme` on the Aroh test stack: `deploy`, and a DNS record.
> Acts (c), (d), (e) and (f) above cover the other rows of §16 of that spec.
> ⚠️ **The dated grant of `.claude/OWNER_GRANTS.md` does not cover (h) to (q).** Each one
> needs a yes on the task from the owner of that console. Ishaan says yes for the Aroh
> console. Vijay says yes for the Metorite console, and only Vijay says yes to (n) and (o).
> Building the slices OPC-PK-1a to OPC-PK-2c is **AGENT-SAFE**. An agent can build the
> branch of OPC-PK-2d. It does not merge it.
> An agent asked to "give the team logins" must **build CP-12a…g behind the flag, leave
> the flag OFF, and stop.**

> **Two identity-boundary items, measured on the running deployment 2026-08-05 —
> both OWNER-GATE, and together they are what makes every other access control
> in this plan trustworthy or not.**
>
> 1. **`GATEWAY_INTERNAL_TOKEN` is byte-identical to `LITELLM_MASTER_KEY`** on the
>    box (same length, same sha256). It is *set*, so a "is it configured" check
>    reads green — it was set to the same value. The service identity is therefore
>    the key every agent's BYOK client holds. **Rotate it by redeploying**, never by
>    hand into `.env` alone: `deploy.yml` reconciles `.env.local` from `.env`, and
>    setting only the first locks out every signed-in member (see
>    `colleague_onboarding.md` §1.1's lockout warning).
>    ~~⚠️ Blocked 2026-08-05: the prescribed rotation *is* a redeploy, and the
>    delivery path is broken.~~ **UNBLOCKED 2026-08-09:** delivery recovered —
>    deploys landing since 2026-08-06, six green runs on 2026-08-07 UTC (#400
>    log-verified on the box; see WS-25). The rotation is executable again via a
>    redeploy; the
>    both-files reconcile warning above still binds, and the tip run's
>    health-verify failure (WS-25) is worth understanding before choosing the
>    deploy window.
> 2. ~~**Gateway `:8080` and workbench `:3001` are open to the internet**~~
>    **CLOSED 2026-08-05.** Both UFW rules removed (v4 and v6); verified from
>    outside the box that each now refuses while `https://api.…/health` still
>    answers 200 and the UI 307s to `/signin`. There is **no Hostinger cloud
>    firewall** on this VPS (`firewall_group_id: null`, firewall list empty), so
>    UFW is the only barrier and the only place this can regress.
>    Still owed: Caddy's `header_up -X-User-Email` / `-X-User-Role` strip
>    (`deploy/hostinger/caddy/Caddyfile`) — now defence-in-depth rather than the
>    load-bearing control, since the bypass path it guards is closed.
>
> Item 1 still blocks *trusting* app development: an owner predicate applied to a
> forged identity is not a control. Delivery works again (2026-08-09), so the
> only thing between here and the rotation is the owner choosing a window.

Force-push / history rewrite (BO-8) · credential rotation (Zoho, Hostinger
token) · enforcement flips (`ACTION_BROKER_ENFORCE` — ⚠️ **still UNSAFE as of
2026-08-11 and blocked on BO-1d**, not merely owner-gated: three `/tasks`
endpoints hard-500 and one write is silently swallowed because their callers
never read `_broker_gate`'s pending marker. BO-1a + BO-1b landed and did not
close this. See WS-1 and checklist §BO-1d. ⚠️ **A second blocker (2026-12-24,
AP-BUG-4): a failed CRM create can make a duplicate in Zoho.** A create that
raises after the Zoho call leaves the native row dirty. `pending_action_for`
(`routes/crm/broker_handlers.py`) sees only `pending` rows, so the next sync
offers a new card. A second approve then creates the record again. Close this
before the flip · `AGENT_PERMISSION_MODE=
enforce`, `MEM0_ENABLED`, `GRAPHITI_ENABLED`,
`SKILLS_FAIL_CLOSED` — the WS-23 fail-closed default-profile flip; review
`skills_scope_out.md` §3 dynamic-agent rows first · `SKILLS_INDEX_ONLY` —
the WS-23-successor skills-index flip: every agent's prompt becomes a
one-line-per-family index with bodies read on demand; see
`skills_scope_out.md` §7 · `INGESTION_CONSUMER` — the WS-4/BO-20
ingestion-consumer flip (the loop **shipped OFF** in BO-20a, 2026-08-02):
turning it on is not just "start a loop" — it cuts all three provider receivers
over from inline `emit_event` to enqueue-only so the consumer becomes the
**only caller of `emit_event`** (not "the single dispatch path" — that wording
was loose: `routes/agent.py:3476-3478` calls `dispatch_event` directly and is
untouched), which means Redis down = provider events dropped rather than
dispatched inline, logged as `<source>.queue.dropped`; see
`FOUNDATION_BUILDOUT_CHECKLIST.md` §BO-20.0 (answered: Option A) and its Q1) ·
**WS-6 observability activation** (Langfuse keys + bringing up
`--profile obs` in prod, `OTEL_EXPORTER_OTLP_ENDPOINT` in the deploy env,
`LLM_USAGE_AUDIT=1`, and re-enabling MAF telemetry by setting
`ENABLE_INSTRUMENTATION` — the kill switch is the env read at
**`executor.py:138`**, inside `_disable_agent_telemetry_once` (block
`:113-140`; the long-standing `:114` citation pointed into the comment banner
above it — corrected and re-verified 2026-08-03). It hides a known
ContextVar-reset bug that turns a successful streamed run into a `RUN_ERROR`) ·
**`copilot_sandbox_scope`** (`packages/acb_common/acb_common/settings.py:222`,
ships `""` = fully off, in-process everywhere). Putting `code_task` or
`app_builder` in it routes **real Copilot sessions into containers** — a live
execution-path change, not a config tweak. It was registered nowhere until
2026-08-03 ·
**`ISOLATION_TIER_ENFORCE`** — the new switch WS-3a introduces
(`permissions_sandbox_b6.md` §P5-a.2). Today every unscoped agent derives T2,
so flipping it **refuses most real runs**; it ships OFF and the refusal must be
behind it ·
**`CUSTOMER_CONSOLE_SPEND_GATE`** — WS-31 CP-6's two refusals (the 402 balance
gate and the 403 per-run breaker on the Customer Console's
`/v1/chat/completions`; `customer_console/main.py`, `_spend_gate_enabled`).
Ships OFF (registered 2026-08-18, same day it was built — the
`copilot_sandbox_scope` lesson). Flipping it is a **billing-behaviour change**
and the ORDER matters: with the shipped all-zero rate card it delivers every
cost of enforcement and none of the benefit — a zero-balance org (the state
provisioning leaves every org in) is refused on all AI calls while a funded
org can never reach 402, because nothing bills. Price the card first (itself
owner-gated commercial work, D19.2 — and `test_the_rate_card_ships_unpriced`
refuses a priced LADDER until BYOK zero-rating and the gate's pre-flight cost
invariant are closed; price live, never via migration), then flip ·
**the seven WS-31 Customer Console gates** (`specs/customer_console.md` §8),
registered 2026-08-18 because until then they lived **only in the spec** and a
gate the board cannot see is a gate a dispatched agent never reads. The
`GATEWAY_INTERNAL_TOKEN`/`LITELLM_MASTER_KEY` split (§8 gate 1) is already above;
the other six are **(a)–(f)**, and **(g)** is D42's neighbouring revenue gate,
registered here with them because an agent reading this list will meet it in the
same PR:
**(a) deploying the Customer Console service anywhere, and any VPS reach**
(§8 gate 2) — the service is built and on no box; where it runs was DECIDED 2026-08-19
(D47: the production VPS — own unit + env file, webhook-only public surface,
deploy gains the Console-ladder apply step); the DEPLOY act itself stays this
gate (`specs/customer_console_infrastructure.md` §5 item 4) ·
**(b) live Razorpay credentials and any real payment configuration** (§8 gate 3,
**CP-9**/D19.5) — ⚠️ *re-pointed 2026-08-18: this read "CP-8/D19.5", and CP-8 is
the **Operator Console and reconciliation**. The `payment_provider` seam had no
ticket body anywhere in the corpus and no code (one repo-wide hit,
`org_subscription.provider CHECK (…'razorpay'…)`); it is now
`specs/customer_console.md` **CP-9**, minted with this correction.* **Extended
the same day: creating the Razorpay ACCOUNT is owner-side even in TEST mode**,
and so is writing test-mode keys into CI or any deployment's env — any external
commercial account is an owner act (`specs/customer_console_infrastructure.md`
§5 item 5, §7). The consequence binds a dispatched agent: the whole seam is
built against a **fake provider with a real HMAC signer**, and WS-30 SC-4g
clause 2's test-mode capture rehearsal is **scripted and handed over, never
reported as run** ·
**(c) editing any live organization's entitlements, seats or credit balance**
(§8 gate 4) — concretely `POST /credits/grant`
(`customer_console/main.py:1104`, `grant_credits`), `POST /billing/seats`
(`:1049`, `assign_seat`), `POST /billing/seats/release` (`:1089`,
`release_seat`) and `POST /orgs/lifecycle` (`:637`, `set_lifecycle`) against a
real org — *(all four re-measured **2026-08-19** — :963/:908/:948/:500 →
:1104/:1049/:1089/:637 — after CP-9's six routes landed above and below them.
The 2026-08-18 set had itself corrected :690/:635/:675/:472, which predated
CP-2a/CP-2b and pointed into unrelated code. **Handler names travel beside the
numbers**, which is what made this drift a two-minute re-measure rather than a
hunt.)* Same gate class as WS-24 (d)'s member/role writes and as the
Subscription Console's fulfilment ·
**(d) flipping the Router ON for a real customer, and the §5.1 pooled cutover**
(§8 gate 5) — ⚠️ **the flag named in CP-4's done-when does not exist in code**
(verified 2026-08-18, repo-wide); CP-4 ships dark by having no caller, and this
gate binds the first caller ticket, which is where the flag arrives. The pooled
cutover half also carries the WS-3 T2 precondition (D16, top of this section) ·
**(e) issuing a production `cc_live_` key to a real organization** (§8 gate 6) —
`POST /keys` (`main.py:727`). Minting against fixtures is agent-safe ·
**(f) issuing a `cc_depl_` deployment key and setting it in a live deployment's
env** (§8 gate 7 — **new 2026-08-18 with CP-2b**, the sign-in↔registry wiring):
a credential issuance *and* a deployment env write, i.e. two existing gate
classes at once. The deployment key is the credential that lets a box ask the
registry about people, so a leaked or over-scoped one is a cross-deployment
question-asking capability; its capability set is deliberately `{resolve}` alone.
**Extended 2026-08-18 (F1 repair): setting `CUSTOMER_CONSOLE_RESOLVE_ENABLED=true`
on a live deployment** is the same gate — it is the Next-side switch that arms the
sign-in resolve hop (`workbench/control_plane/src/auth.ts`; ships unset = OFF,
byte-identical to pre-CP-2b sign-in). Flipping it is a deliberate availability
trade: a wired box **fails CLOSED** — every Console/gateway outage or
half-provisioned env becomes a sign-in refusal (`ConsoleUnavailable`) by design
(§6(g); the gateway route itself refuses when `is_wired()` is false, so a
half-provisioned box cannot silently admit). Flip only after BOTH sides are
provisioned: the gateway's `CUSTOMER_CONSOLE_URL` + `CUSTOMER_CONSOLE_DEPLOYMENT_KEY`,
and the Console reachable from the box ·
**(g) issuing a discount code against a live org** (D42.3, contract
`specs/subscription_console.md` SC-4g) — the SC-4e adjustment gate class:
authoring codes and the ₹0 path against fixtures is agent-safe, redeeming one
against a real organization is a revenue act ·
**(h) setting `SELF_SERVE_SIGNUP_ENABLED=true` on a live deployment, and
expanding a real deployment key's capability set beyond `{resolve}`** (§8 gate
8 — **new 2026-08-19 with CP-2c**, D46): the flag opens organization creation
to the public internet; the capability growth (`{resolve, provision}`) is
(f)'s issuance class applied to a wider credential and is CP-2c's proposed
answer to D43-2's open sub-question. Building the flow against fixtures,
minting wide keys in tests and fencing both flag positions is agent-safe.
The capability `domain_join` is the same class (SGN-4b, `signin_and_joining.md`
§4.4). The owner adds it by hand to a live key, and the demo of SGN-4 needs it ·
**(i) the `decide` vendor: TypeSafe, directly or through AI/ML API — the
account, its live key, and the first real tenant content sent to it** (§8 gate
9, **new 2026-09-23 with CP-13**, D75, **widened 2026-09-24 by CP-13h**, D75
clause 8). Opening either account is (b)'s class, an external commercial
account. Installing the key on `/providers` is §6.0 B1. Sending tenant content
to TypeSafe, directly or through AI/ML API, is a new class. D19.6 promises
India-only residency, and neither vendor states a region. A reseller call
passes through both sub-processors. Shadow mode sends the content too, so it
waits for the same answer. Building CP-13a to CP-13d and CP-13h against a test
key and made-up data is agent-safe.
⚠️ **Setting `DECIDE_ENABLED` on a live box is this gate, and the §3a dev window
does NOT open it.** It is the one switch between every tenant's content and
the `decide` vendor, and it covers the chat tool and the app slices. CLAUDE.md §3a rule 3
already says it: third parties still stop you ·
**WS-12 Phase 4.0's target choice** (minimal-bump vs full-bump,
`multi_agent_orchestration.md` §6 Phase 4.0) — a cost/schedule call, and the
reason WS-12 has **zero** dispatchable PRs. An agent may produce the 4.1
evidence and must then stop and report ·
**WS-12 Phase 4.6's manual soak** of the Copilot streaming path — an agent
cannot simulate or self-certify it, and must not mark 4.6 done without a
recorded human sign-off ·
**Calendar external sync (WS-21)** — needs Google Calendar and/or Microsoft
Graph **OAuth client credentials (client id + secret + redirect URI)
provisioned on the VPS** and registered in the Integration Registry;
`calendar_timeboxing.md` §13 P4 clause 1 ("a `calendar_accounts` row created
through a real OAuth connect flow") is unverifiable without them ·
**outbound nudge sending — one shared gate for two rows:** WS-21 §9.4's
Waiting-on chase block and WS-18's follow-up nudges both end in a real
outbound message from a real account. Drafting and queueing are AGENT-SAFE;
**sending is not**, and neither row may flip it independently ·
creating the bot Google account + real-meeting joins · Meta app review ·
real-account email sends / live-DB one-offs (`merge_ghost_messages --apply`) ·
~~**the WS-10 floor-control re-decision**~~ — **DECIDED 2026-08-10 (D25.4): CUT.**
The five `chat_session.floor_mode`s, turn queue, observer lane,
handoff-with-a-note and HITL floor-holder routing are retired unbuilt; steer
suffices. This gate is closed — an agent asked to "finish multiplayer Phase 2"
builds the S1 `subject:` slice and treats the floor-mode design as
historical ·
~~**the per-Center approvals-routing decision (WS-14 C4)**~~ — **DECIDED
2026-08-10 (D25.3): Center leads approve their Center's actions** (approver role
on the `org_group`; proposals carry a requesting-Center column; fallback to org
admins when unset). Acceptance may now be written; the ticket is "add the
column, written by every proposer" per the measurement below. Registered 2026-08-03 because it read as a UI
filter and was not one — `pending_actions` (`infra/postgres/66_pending_actions.sql:13-38`)
carries no requesting-member, group or Center **column**, so the follow-on is "answer Q2,
then add a column at the next free migration number". *(Corrected 2026-08-03: the
companion claim that `actor` never names the human is **false** — `routes/apps/tools.py:393`
and `routes/apps/actions.py:345` write `app:<slug>:<email>`. The gate stands on the real
measurement: five ad-hoc `actor` shapes, a human in two of six proposers. See
`department_centers.md` C4.)* ·
**the WS-10 `prefs`/`user` backfill APPLY** — running the classifier's output
against live Mem0 personal memories (`docs/multiplayer/memory-clearance.md` §8 Q1:
*"it should be a deliberate, communicated choice"*). The classifier itself and a
**dry-run report** are AGENT-SAFE and are the whole of the agent's mandate; the
mutating pass is a live-DB one-off ·
`test_owner_bootstrap.py` against prod (never) · any deploy that changes auth
behaviour (supervised window per `FOUNDATION_CONTINUATION.md`) ·
**the four WS-24 colleague-onboarding gates** (`specs/colleague_onboarding.md`
§1.1), registered 2026-08-04 because "invite a colleague" reads like a UI
action and is not one:


**(a) merging a Caddyfile change that alters the auth-relevant directives.**
The owner amended this gate on 2026-09-28: "Auto, except sign-in changes".
Since PR #498, every deploy installs `deploy/hostinger/caddy/Caddyfile` on the
box. So a merged Caddyfile is live on the next deploy. A routine edit merges as
usual. An edit to the auth-relevant directives is the gated act.

The fence `tests/unit/test_caddy_auth_gate.py` hashes these parts of the file:

- the header lines: `header_up`, `header_down`, `request_header`, `header`
- the sign-in blocks: `basic_auth`, `basicauth`, `forward_auth`
- what a path reaches: `handle`, `handle_path`, `route`, `rewrite`, `uri`,
  `redir`
- `tls`, `transport` and `import`, and every named matcher
- the label of every site block, and the `admin` option

The fence refuses a new hash until the owner records
`CADDY-AUTH-APPROVED <sha256>` in `.claude/OWNER_GRANTS.md`. It refuses an
`import` of a file outright, because that file comes from the box. ⚠️ A change
to `_BASELINE` in that test defeats the fence. Treat that change as this gate.

**(b) provisioning `GATEWAY_INTERNAL_TOKEN`** — a credential, and it must land
in **both** `/opt/acb/app/.env` and the workbench's `.env.local`. A mismatch
turns every proxied browser call anonymous. **WS-24b (2026-11-06) removed the
`LITELLM_MASTER_KEY` fallback** on both sides, and the
`GATEWAY_REFUSE_LLM_KEY_IDENTITY` flag with it. An unset token now fails closed:
internal calls get 401. Production had the token set and distinct on
2026-11-06, so it needs no env change. A new box must set the token ·
**(c) installing/scheduling the BO-23 backup timer** — building the dump
script, the manifest and the restore runbook is AGENT-SAFE; installing the
systemd unit and pointing it at prod data is not ·
**(d) any write to the member/role/group tables on the live box** —
`POST /admin/members`, `PUT /admin/members/{email}/roles`,
`PATCH`/`DELETE /admin/members/{email}`, `PUT /admin/members/{email}/overrides`,
`POST`/`DELETE /admin/groups/{slug}/members`. Inviting a real person, changing
what they can see, or removing them is the owner's act. An agent may write the
runbook, the preflight and the matrix, and must stop there ·
**running `scripts/onboarding_preflight.py` against production** — the script
is agent-safe to author and its DB checks read the live database, so an agent's
only mode is `--mode local`, which refuses the box-only checks by design ·
**the four WS-26 CRM gates** (`specs/crm_app.md`), registered 2026-08-05 (d added 2026-08-07):
**(a) the Zoho two-way sync against production** — **BUILT 2026-08-05 · BACKFILL RUN
2026-08-06 · SYNC LOOP ENABLED BY THE OWNER 2026-08-06.** (The old "never run"
reading is retired; the gate is NOT — it now governs changes to a *running* loop
rather than a first switch-on.) Measured at enablement: the loop cycles every 600s;
the first cycle pushed **nothing** (no row was dirty), pulled
737/1,189/1,516/551/1,909, and left **zero** rows dirty — echo suppression held. One
defect surfaced in the first cycles and is fixed in main (PR #375): the `Deals`
watermark could never advance, because this tenant returns no `Modified_Time` for any
module and no `Created_Time` for Deals, so that module re-pulled all 551 records every
cycle. Deal conflict resolution is consequently one-sided (native-wins) by design —
spec §7.1. Building the engine was AGENT-SAFE; **turning the sync flag on, the first
backfill run, and any hand-run sync cycle were the owner's acts and remain so**: the
engine **WRITES the live Zoho tenant**
(re-scoped 2026-08-05 per spec D-CRM-7, owner-directed), pushes native edits
up, and propagates deletes in both directions. The **code floor is
`admin:access:manage`**, not `integrations:use:zoho-crm` — audit finding
2026-08-05: migration 131 grants `member` `integrations:use:*`, so the
integration slug gates nothing ·
**(b) flipping `CRM_AUTO_LEAD`** — ships OFF; ON turns unknown inbound email
senders into CRM lead rows — **each born `zoho_dirty = true`, i.e. queued for
push into the live Zoho tenant on the next sync cycle (which
`POST /crm/sync/zoho` runs with or without `CRM_ZOHO_SYNC`)**. Ruled D-CRM-9
(owner, 2026-08-06): this is intended behaviour — agent- and auto-originated
writes enter the push queue exactly like human ones. So the flip is both a live
change to email-app behaviour and, transitively, a write path into Zoho.
**The settings field now EXISTS — `crm_auto_lead: bool = False` in
`packages/acb_common/acb_common/settings.py`, beside `crm_zoho_sync`** (WS-26d-autolead,
BUILT 2026-08-08, branch `ws-26d-autolead`; the ⚠️ "does not exist yet" note is
retired). **Built, NOT flipped, NOT deployed**, and while it is off the branch
changes no runtime behaviour at all. The hook is
`routes/email/scheduler_hooks.py::process_new_mail` — the one seam the scheduler,
the manual-sync route and the webhook all funnel through — and the flag is read
at that CALL SITE, before the CRM step is entered, so the OFF state issues no CRM
query; both the runtime regression and an AST assertion that the gate is
lexically outside the step live in `tests/unit/test_crm_auto_lead.py`. ⚠️ Three
things an owner should know before flipping: **(1)** the first ON-state run per
mailbox only ACTIVATES the cursor (`crm_auto_lead_cursors`, migration 163 — renumbered at merge; 157 is
held by open PR #399) and mints nothing — mail that arrived before that instant is
history by construction, which is what stops a deep resync minting a year of leads;
**(2)** the same is true after the flag is turned OFF and back ON, or after the
service is down, for more than an hour: the cursor RE-ANCHORS, the gap's backlog
mints nothing, and the cycle says so at WARNING on `sync.auto_lead_reanchored`.
That guard was added by diff review after an OFF→ON round trip was measured minting
**27 leads for a 27-day OFF window**, each pushing unattended into the live tenant —
so turning the flag off is genuinely a stop, not a pause that accumulates. ⚠️ **With
one bounded exception the owner should expect: mail received in the FINAL HOUR before
the flag goes back on IS minted** — one gap-width of mail (an hour), drained across
however many cycles the per-cycle cap takes, not a single batch. That is deliberate —
the re-anchor clamps the epoch one hour back rather than resetting it to now, because
this step only runs when a sync persisted mail, so the cycle that detects the gap is
always the cycle carrying the message that woke it; resetting would drop that message
every single night. If the OFF window's tail matters, flip the flag on at a quiet
moment; **(3)**
the accepted residual is that two concurrent syncs of one account can double-mint one
visible, hand-deletable duplicate (a UNIQUE index on `crm_leads.email` is refused:
1,516 imported rows may already carry duplicates, the migration-148 shape). One
operational note: a cycle that logs `sync.auto_lead_stalled` at WARNING every cycle
means a message at the head of the queue cannot be written and the cursor is
deliberately held — that is fail-closed toward the CRM and it needs a human, not a
restart ·
**(c) the WS-26e cutover + retirement** — the final import + parity check,
repointing the graph-mirror consumers (`sales_views.py`, `reconciler.py`),
retiring `ingestion/sources/zoho/` + cron + webhook + config (spec §7.4, which
includes an `.env.example` edit that plan-guard already blocks), and **revoking
the Zoho refresh token** — the act that executes part of WS-2's standing P0 ·
**(d) applying the WS-26f stage-metadata repair against prod**
(`POST /crm/import/zoho/stages?apply=true`) — it rewrites the live pipeline's lane
order, stage types and probabilities in one call, and the board every `feature:crm`
holder sees reorders under them; the dry-run (no `apply`) is agent-safe and is how the
proposal reaches the owner. If the tenant returns more than one pipeline the repair
must STOP unapplied (spec D-CRM-11). Re-minting the Zoho token with `settings.*` scopes,
should the probe report no-scope, is likewise the owner's act ·
**the five WS-27 Projects gates** (`specs/project_management_app.md`), (a)–(d)
registered 2026-08-05, (e) added 2026-08-08. ⚠️ **RE-CUT 2026-08-24 by D52 — read
this paragraph before the lettered ones.** (a) and (b) are **DEAD**: D52 deletes both
import endpoints and the whole outbound-push arm, and a gate over code that does not
exist teaches an agent to refuse the wrong thing. (c) **narrows** to the two acts that
are still the owner's — revoking the ClickUp tokens, and dropping ClickUp-sourced
columns on a live database. (d) is untouched. Their bodies are **kept struck rather
than deleted**, because the reasoning in (a) — *"the import is not wrong, it is
early"* — is the reusable part and the next connector will re-raise it verbatim ·
🆕 **(f) the D53 `gtd_*` → `pm_*` data move (WS-39 S3b) and the `gtd_*` drop (S3c)**
*(registered 2026-08-24 with D53.5)* — the same class as WS-29's pooled cutover: a
migration that **moves live customer task rows** between stores, and a later one that
**drops the source tables**, on a ladder that **cannot roll back** (R6). Building both
and R8-testing them against scratch databases is **AGENT-SAFE and unblocked**; running
either against a real database is the owner's act. ⚠️ The failure mode is specific and
worth naming: S3b writes into each member's **personal project**, so a mis-mapped
`member_email` does not lose a task — it publishes one person's private task into
somebody else's lens. Prove the mapping two-org on scratch before it is offered ·
~~**(a) running either ClickUp import endpoint against the production workspace**~~
**— DEAD 2026-08-24 (D52.2): both endpoints are deleted.** Struck body kept for its
reasoning:
~~⚠️ **ALSO BLOCKED ON WS-29a AS OF 2026-08-08**~~ — **LIFTED the same day:
migration 158 keyed all seventeen `pm_*` tables, which was the reason to
wait.** ⚠️ Two conditions replace it: migration 158 **must be applied to the
target database first** (it is on no real box yet — the deploy path is
broken, WS-25), and the mapping decision below still stands. Kept struck
because the reasoning is the reusable part: Metorite is becoming
multi-tenant and all seventeen `pm_*` tables carry no `organization_id`
(`specs/archive/multi_tenancy.md` §2). Importing a real workspace now writes hundreds
of tasks, activities, attachments and grants into unscoped tables, which turns
a one-line default on empty tables into a backfill plus an `ALTER` on live
rows. The import is not wrong, it is **early**: land WS-29a first. —
building both is AGENT-SAFE; executing them is not. `POST /projects/import/clickup/plan`
writes nothing to our DB but **reads the live ClickUp tenant** and spends LLM
budget classifying it; `POST /projects/import/clickup` writes the live DB, and
during coexistence a re-import is last-import-wins on ClickUp-sourced fields
(spec §7.1). **Confirming the Space→Center mapping is itself the owner's act
(D-PM-10):** an agent may propose the mapping and must not apply one, because a
wrong map grants a Center visibility of another department's work. Code floor is
`admin:access:manage`, per the WS-26b finding that `integrations:use:*` gates
nothing ·
~~**(b) enabling the WS-27c outbound push**~~ **— DEAD 2026-08-24 (D52.1): WS-27c is
cancelled and the push arm is deleted.** ⚠️ Note what does NOT die with it:
`ACTION_BROKER_ENFORCE` is still blocked on **BO-1d** and stays in the flag list above
— BO-1d is about four callers mis-reading `_broker_gate`'s pending marker, which is a
broker defect that outlives ClickUp. Struck body: against the real workspace — the sync's
ClickUp writes flow through `_broker_gate`. BO-1a + BO-1b landed 2026-08-11 (approving
a delete no longer marks the row `failed`; an ignored pending marker no longer shows a
green "synced" task that exists in no workspace), so WS-27c is buildable — but
**`ACTION_BROKER_ENFORCE` is now blocked on BO-1d**, the four callers that still index
the gate's pending marker as a result (three hard-500, one silently swallowed) ·
**(c) the WS-27g cutover + retirement — NARROWED 2026-08-24 (D52.1) to two acts.**
What is left of this gate, and all that an agent must refuse by name:
**(c-1) revoking the ClickUp tokens** wherever they are stored — the live
`integration_credentials` rows and any `CLICKUP_*` value in a deployment's env. A
credential act, the §6 `secrets`/`env-write` class. WS-39 S1 deletes every *reader*
of those tokens, which makes revocation safe to do at leisure and **does not do it** —
a token nobody reads is still a live token at ClickUp until somebody revokes it there.
**(c-2) dropping the ClickUp-sourced columns on a live database** — D52.3 keeps them
deliberately (R6: the deploy migrates before it restarts), so the drop is a later
release and the owner's call.
~~The rest — final import + parity sign-off, flipping the sync to pull-only then off,
repointing the graph-mirror consumers off the ClickUp arm, retiring
`ingestion/sources/clickup/` + the `ClickUpProvider` arm + `skill-clickup-sync` +
catalog/OAuth entries~~ — **all of it is now AGENT-SAFE deletion in WS-39 S1**: with
D52 there is no external system to sign parity off against, so what was a cutover is
just removing code. ~~and the root-`AGENTS.md` constraint-8 amendment (Metorite becomes
the PM system of record) — that amendment ships in the WS-27g PR, never before~~ —
**struck: D52.4 moves that amendment into the WS-39 S1 PR, because the PR it was
reserved for will never exist** ·
**(d) granting `feature:projects` or `data:org:read` to any real member** on the
live box — the same member/role-table write rule as WS-24 (d); the full-portfolio
view is deliberately `data:org:read`'s first consumer, so granting it now grants
visibility that previously granted nothing. ·
~~**(e) answering D-PM-12 — whether a `blocks` dependency CONSTRAINS the schedule
or only describes it**~~ **ANSWERED 2026-08-08 and the gate is CLEARED.** The owner
was given the three options and their costs and delegated the choice back
(*"go ahead with the decision that you think would be best"*); recorded as
**D-PM-12 = (c) constrain-and-warn**, so WS-27p's "derived and shown, never
enforced" stands unamended and no cascade of writes was introduced. Kept struck
rather than deleted because the shape of the gate is the reusable part: an agent
must still refuse to make `blocks` **push dates** — moving to option (b) is a new
owner decision, not an extension of this one, and it would strike WS-27p's
paragraph rather than sit beside it.
