# Metorite building blocks: one company OS that adapts to any company

**Status: ACTIVE, 2026-11-11 (D205).** This is the product shape of Metorite and the contract of its seams. Read it before you add a table, a registry, a manifest, a queue, an engine or a spec. Points 1 to 4 of D205 are the owner's of 2026-11-10. The owner approved points 5 to 10 on 2026-11-11 (decision pack task 2816). D206 holds the decisions of the epics.

**D-numbers.** `main` held D204 on 2026-11-11. D205 holds every decision of this spec. Re-check the number at merge, because the first merge wins.

**Tier: STRICT.** It tells agents what to build and what not to build.

**Anchor.** `origin/main` at `4b6a8cf81`. **V** = verified on `main`, with a path. **P** = planned, with a task number.

**Companion.** `project-docs/research/2026-11-final-review/blocks_inventory.md` holds the evidence for each row.

---

## 1. The promise in one screen

**A company shapes Metorite to its own work. The core stays the same for every company.**

A company configures eight things:

1. **Objects.** Its own record kinds and fields, such as a site, a patient visit or a machine.
2. **Pipelines.** Its own stages for deals, leads and work.
3. **Apps.** Apps that it builds in AI Studio, beside the built-in apps.
4. **Bots.** Bots on its own WhatsApp number, for customers and for the team.
5. **Workflows.** Rules, schedules and hand-offs between apps.
6. **Knowledge.** Its own pages, files and connected folders.
7. **Connectors.** Its old CRM, its drives, its mail and its payment account.
8. **Harness.** The setup items, nudges and guides that coach its people.

The core never changes for one company:

- one tenant boundary (D15) and one grant grammar (D12)
- one task store, one file library and one search
- one assistant (Mira), one review list ("Needs you") and one outbound voice (Reach)
- one workflow engine, one AI router and one look

**Why this works.** Every app is a package (D147). A package declares what it uses in one manifest. The core reads the manifest and gives the app its place in the shell, the chat, the MCP door, search, My Day and the audit. So a new app costs a manifest, and not a new seam.

**The owner's words (D147).** "Metorite can ... over time, mutate around the person and the organization."

---

## 2. The building blocks

Each block has one seam and one owner spec. A second implementation of a block is a defect (CLAUDE.md §4).

| Block | What it is | The one seam (owner spec) | Apps that use it | The rule that keeps it single |
|---|---|---|---|---|
| **Tenant and session** | Which company a row belongs to | `get_db()` and `tenant_session()` (V `acb_common/db.py`). `saas_multitenancy.md` (D15) | Every app | FORCE row level security on each new table. Fence `test_tenancy_boundary.py` (V) |
| **Members, groups, grants** | Who inside the company may see a row | `normalize_grant_subject` and `EffectiveAccess.intersect` (V `acb_auth/permissions.py`). `tenancy_and_visibility.md` (D12) | Every app | Two axes, no third. Fence `test_grant_subject_grammar.py` (V) |
| **Module use record** | Which module a member had open in a minute, and counts of a closed list of acts. Keys, ids and numbers only (D279) | `acb_common.usage_keys` for the keys, and the presence route of the gateway for the write (USG-2, not built yet) | The operator console | No second usage table and no second key list. A new module gets its key from its shell manifest. `operator_usage_analytics.md` owns it |
| **Roles and reporting lines** | Who leads whom, and which role a member holds. Used only to route a nudge (D235.3), and a question of the company model to the holder of its area (D257.3) | A resolver over the record owner, `org_role`, `group:<slug>` and `people.manager_id` (V `acb_auth/access.py`, `74_gtd_people_editable_and_resumes.sql`). It extends the ladder of `waiting_on_me.md` §4.5 (AP-15, P 1875). `proactive_loop.md` LOOP-30 | Nudges, the waiting ladder | It opens no read, and it adds no third subject (D12). It gives no score for a person. Fence `test_grant_subject_grammar.py` (V), `test_nudge_route_r8.py` (P, LOOP-30) |
| **Principals** | Who acts | The member is the only authority (D140.2). An agent or an install acts as a named member, cut down to its scopes (`ai_studio.md` B6, P 1413) | Mira, MCP agents, workflows, Studio apps, bots | No actor gets grants of its own. See D205.6 |
| **Audience** | Who outside the member list may receive a thing | One vocabulary: `internal`, `customer-safe`, `public` (P 2725, KS-11) | Knowledge, Studio surfaces, bots, team channels | Audience narrows. It never widens D12 |
| **Records and objects** | A typed record kind with fields | The typed object store (V `323_studio_objects.sql`, `studio/objects_store.py`). The one value check (V `acb_common/studio_fields.py`). `ai_studio.md` §3.1 | Studio apps, CRM custom objects (P 2734), extension fields (V `package_host/field_values.py`) | One field vocabulary. One association table. See D205.5 |
| **Outside people** | A customer, a patient, a guest | `crm_contacts` (V `144_crm.sql`), D174.7 | CRM, bots, booking, forms | No second contact store. Consent lives in CRM-M11 (P 1439) |
| **Products and prices** | What the company sells, at what price, from when | The CRM product catalog (P 2736, CRX-3a) | CRM quotes, bots, Knowledge, email | Others point to it. See D205.7 |
| **The task store** | Every task and its lenses | `pm_tasks` and `pm_task_personal` (V, D52 to D54). `project_management_app.md` §12 | Projects, Tasks, Calendar, My Day, CRM activities (P 2739), bot hand-overs (P 2656) | Fence `test_no_gtd_table_names.py` (V). A ticket is a task type |
| **Time** | Events and reminders that are not to-dos | `calendar_entries` (V `331_calendar_entries.sql`), `reminders` (V `307_reminders.sql`) | Calendar, booking (P 4426) | A booking is a row of `bookings` (P, BK-1), the store of record. Its calendar entry is a projection that only the booking engine writes (`calendar_events_reminders.md` §13.2) |
| **Files** | Every stored file | `artifacts` and its one writer (V `268_artifacts.sql`, `acb_memory/artifacts.py`). `artifact_management.md` (D162) | Chat, Knowledge (P 2718), email bodies (P 2646), WhatsApp media, Studio file fields (P, `ai_studio_rows/STU-FILE.md`: an upload keeps its key in `studio_record_files`, and its bytes in the one object store in the pool of D108) | An app table holds a join, never bytes |
| **Datasets** | Rows that the platform fetched from a connection, kept for a short time and queried with the one grammar | `data_sets` and its one writer (P, DATA-2a). `datasets.md` (task 5398) | The chat, sub-agents, `compute_run`, DOC-6 files | No row passes through the model. Mail is never a dataset. Fence `test_datasets_r8.py` (P, DATA-2a) |
| **Knowledge and retrieval** | Company facts that people and agents read | `gateway/retrieval/` (V `company.py`, `sources.py`). `visible_pages_clause` (V `routes/knowledge/core.py`). `knowledge_base.md` §20 (D105) | Chat, email, CRM, bots, MCP, Studio | A second read path is a defect (P 2715) |
| **Memory** | What Metorite keeps about one member, and the terms and rules of the company (D235.3) | Member: `user_settings.assistant_profile` and its one writer (V `acb_common/assistant_profile.py`). `personalization.md` §4 and §20. Org: the boundary table of `memory_architecture.md` §11 | Chat, My Day, Reach, the MCP | One home for each kind of memory (§10). Mem0 is not a store (D132). Fence `test_memory_isolation_r8.py` (V, MEM-14), `test_no_second_memory_store.py` (P, KG-11) |
| **Data meaning** | What the data of each source means: fields, joins, measures, words and verified queries (D226.1). Its company level, the company model, says what the company is: types, links, rules, measures and role questions, bound to the source models (D257) | `org_facts`, one provider for each source (V `gateway/org_facts.py`), and `connection_semantic_models` with its one writer. `semantic_model.md`. The company level: `company_models` with its one writer (P, ONT-1b), `company_model.md` | CRM, connections, the chat, the MCP, AI Studio, My Day | One meaning model for each source, and one company model for each org (§10.1). Fence `test_connection_semantic_model_r8.py` (V), `test_company_model_store_r8.py` (P, ONT-1b) |
| **Channels and conversations** | A message in or out of email, WhatsApp, Slack or a phone | The shared transport per provider (V `routes/whatsapp/transport/*`, `routes/email/transport/*`). `whatsapp_message_manager.md` | Email, My WhatsApp, team channels (P 2442), bots | One adapter per provider. See D205.8 |
| **Workflows and automation** | A trigger, steps and approvals | The workflow engine (V `routes/workflows/scheduler.py`, `engine/*`). The capped headless turn (V `jobs/unattended.py`). `workflows_app.md` (D6), `proactive_agent.md` | CRM rules (P 2744), nudges (P 2763), Studio apps, bots | No second scheduler. A watch is a template |
| **Actions and the door** | One typed capability of an app, with a class A, B, C or X | App manifests (V `acb_common/app_manifests/base.py`). The Studio action catalog (V `routes/studio/actions.py`). `external_agent_access.md` §19 (D136) | Mira, the MCP, Studio views, workflows, bots | Four MCP tools serve every app. See D205.9 |
| **Proposals and approvals** | A change that waits for a person | The waiting seam (V `routes/shell/waiting.py`). `waiting_on_me.md` | Every app with a held write, an ask or a draft | One "Needs you" (AP-Q11). Each queue is a kind of the seam |
| **Signals and delivery** | What Metorite tells a member, and when | My Day registry (V `routes/shell/feed.py`, `needs.py`). Reach (V `gateway/reach/*`). `my_day_feed.md` (D100), `proactive_reach.md` (D103). One sound player, `src/lib/shell/sound.ts` (P 2865, D210) | Every app, nudges, the brief, digests, sound cues (P 2862) | One registry. One budget for caps and quiet hours. One sound player. Fence `test_shell_feed.py` (V) |
| **Connections** | A link to an outside system and its credential | `integration_connections` (V `245_integration_connections.sql`, `connections/store.py`). `integrations_console.md` (D96) | CRM mirrors, MCP servers, GitHub, payments, Drive | A credential never enters the environment. Fence `test_integration_env_scoping.py` (V) |
| **Machines and accounts** | A computer that runs agents, each person's login on it, and the masked account that it uses. A job is an agent run with a start order (P, FORGE-3) | The machine record `agent_box_health` (V `539_agent_box_health.sql`, `580_agent_box_health_limits.sql`). `agent_coordination.md` §3.12.19, §3.12.20 and §3.14 (D252). The start order: `metorite_forge.md` (D268) | The Agents map, the board, the outside orchestrator, the Foreman | No second machine table and no second job store. No token, key or login in Metorite (advisory until the FLEET-8 test, D252) |
| **Import and mapping** | Records that come from a file or an old system | The CRM source seam (V `crm_sources/base.py`) and mapping plans (V `277_crm_mapping_plans.sql`). `crm_platform.md` §5 (D95.4) | CRM (P 2735, 2792 to 2807), Studio objects (P 1419) | One path: Shape, plan, dry run, approve, Undo |
| **AI calls and credits** | Every model call and its cost | The Router and `acb_llm.decide` (V `acb_llm/decide.py`). `customer_console.md` CP-11, `ai_tier_routing.md` (D90) | Every AI feature | No direct vendor call. One budget key for each usage name |
| **Payments** | Money from a company's customer to the company | STU-O10 (P 1515), D174.3 | Booking (P 4442), CRM invoices (P 2738), Studio apps | The org's own account. Metorite holds no money |
| **The public door** | A page or form that a guest uses with no sign-in | STU-O1 (P 1506), D174.1. Signed record links STU-O4 (P 1509) | Booking (P 4439), CRM forms (P 1438), Studio surfaces (P 1507) | No app builds its own public seam |
| **Change record** | Who changed what, through what, and how to undo it | CRM change history (V `routes/crm/change_log.py`, D164.5). `crm_conversational.md` §4. Projects: `pm_change_log`, written by triggers (P, LOG-3, D288, `project_management_app.md` §3.8a). It has no undo, and its `channel` and `stamp` hold what CRM calls `via` | CRM, Projects, Knowledge provenance (P 2720), bots (P 2695), imports | One shape for every app. Each app may keep its own table |
| **Number checks** | Whether a figure of an answer matches its source, and whether it makes sense | The one number check (V `acb_common/number_check.py`, CRM-Q29). The plausibility checks (P 3134 `acb_common/number_sense.py`, `number_sense.md`). The answer check that holds each answer (V `acb_skills/answer_check.py`) | Chat, CRM digests, every totals tool, outside apps through MCP (P 3141) | One check of each kind. A tool gives evidence, and the harness makes sure the answer says it |
| **Setup items** | What "set up well" means for each app | `setup_status` and the manifest `setup` field (P 1341, D196). `personalization.md` §18 | Every live app, wizards, the setup coach | One registry and one budget (D-PZ-13) |
| **The manifest** | What an app declares to the core | One envelope, one schema, one validator (V `acb_common/studio_manifest.py`). `package_host.md` §3 (D147) | Every app | A new need is a contribution point, never a new manifest |

---

## 3. How an app is made from blocks

**Every app is a projection.** It owns its screens and its domain rules. It borrows every other part from the blocks of §2.

### 3.1 The manifest of an app

An app ships one manifest. `package_host.md` §3.1 owns the envelope. Each section keeps the seam that reads it.

| Manifest section | What the app declares | The block that reads it | State |
|---|---|---|---|
| `objects` | Its record kinds and fields | Records and objects | V (Studio). V, dark, for a CRM module that a company makes (`packages_store.add_org_object`, 2734) |
| `actions` | Its door ops, each with a class | Actions and the door | V `app_manifests/knowledge.py`, `crm.py` |
| `views` | Its screens, as blocks | The Studio renderer | V (Studio blocks D2, D3) |
| `workflows` | Its triggers and steps | The workflow engine | V engine, P Studio E3 |
| `skill` | When Mira uses the app, and which actions she gets | Tool packs (V `acb_skills/tool_packs.py`) | V for a skill that stands alone (F3). P for the skill of an app: on `main` the manifest `skill` reaches no chat turn (F10b, task 3762) |
| `contributes.nav`, `jobs`, `search`, `needs`, `cards`, `agent` | Its place in the shell | The shell (D89) | V `app_manifests/shell/*.json` |
| `contributes.fields`, `slots` | Fields and panels on another app's record | The package host | V `package_host/field_values.py` |
| `consumes` (new point) | What it reads from Knowledge, with an audience and a staleness limit | Retrieval | P 2715 |
| `setup` (new point) | Its setup items | Setup items | P 1341, D196 |
| `nudges`, `insights` (new points) | Its signal rules, each with a reason and a batch key. `proactive_loop.md` §6 proposes the fields of a finding and of a kind | Signals and delivery | P 2762, 2763 |
| `prompts`, `resources` (new points) | Its MCP prompts and `app://` addresses | Actions and the door | P 2719, 2776. See D205.9 |
| `channels`, `surfaces` (new points) | The numbers and the public pages it claims | Channels, the public door | P 1511, 1507 |
| `guides` | Its how-to pages | The guide corpus (V `app_manifests/guides/*.json`) | V in part |

### 3.2 The rules that hold an app together

1. **Every layer reaches data through an action** (`ai_studio.md` §3). One permission check, one approval path and one audit row cover every way in.
2. **An action has one class.** A is a read. B is a write that the app can undo. C is hard to undo. X is on neither door.
3. **Each act in the app has a chat twin** (V `acb_skills/chat_parity.py`, fence `test_chat_parity.py`).
4. **The app joins the shell through its manifest.** It mounts no palette, bell or dock (fence `src/lib/shell/seams.test.ts`, V).
5. **The app reads other apps through their seams.** It never copies their rows (amended by D247, see `work_plan.md` §3). It never writes its own visibility predicate.
6. **A new need becomes a contribution point.** It never becomes a second manifest or a second registry.
7. **One capability set (D207.8).** A standard app that ships with Metorite and an app from the marketplace use the same manifest, blocks and doors. A standard app gets no private API, table or hook. A company customizes both with the same overlay and both take updates through the same merge.

### 3.3 Two examples

**The CRM.** Its objects are leads, contacts, companies and deals, plus custom objects (P 2734). Its door ops live in `crm.py` (V, P 2776). Its activities are tasks (P 2739). Its timeline reads email and WhatsApp through their transports.

The CRM rules run on the workflow engine (P 2744). Its nudges are My Day card kinds (P 2771). Its prices come from its catalog (P 2736).

**A clinic front-desk bot.** It is a Studio package. It claims the clinic's number (P 1511). A message starts a conversation run (P 4560). The run acts as the bot's `run_as` member, cut down to its allow list (P 1413).

The run answers from Knowledge pages with the `customer-safe` audience (P 2725). It books through the booking API (P 4439) on the public door (P 1506). It takes payment through STU-O10 (P 1515). A hand-over makes a task (P 2656).

---

## 4. How a company adapts Metorite

### 4.1 Custom objects and fields

- An admin adds fields to a built-in record. Projects keeps `pm_custom_fields` (V). The CRM keeps `crm_field_defs` (V). A package adds fields through `package_field_value` (V).
- **The field-store rule (D238.3).** One rule picks the store of a new field. The builder follows it and names the store on its plan card (P 4362).
  1. An admin adds a field to a built-in record in the settings of that app. It goes in the store of that app: `pm_custom_fields` or `crm_field_defs`.
  2. A package or a preset adds a field to a built-in record. It goes in `package_field_value`, through `contributes.fields` (`package_host.md` §8.3).
  3. A new record kind is a Studio object. So is a file, a link to another record or a list of items, because a field extension refuses those types (PKG-13). The object links to the record, and a panel shows it there (`package_host.md` §8.5).
  4. `app_data` holds the storage of a code-format app only (`ai_studio.md` L2).
  A merge of the stores of rows 1 and 2 stays a later decision. Fence: advisory until the eval cases of task 4362 exist.
- An admin or a builder adds a new object. A new object is a Studio object (D205.5). It gets fields, rules, state machines, formulas, views, door ops and chat tools.
- Every field uses one type vocabulary and one value check (V `studio_fields.py`).
- Records link through one association table with labels (P 2734).

### 4.2 Presets by industry

A preset is a set of packages, settings, templates and setup items. It is data, not code. A company picks one at onboarding and can change each part later.

| Preset | What it turns on | State |
|---|---|---|
| **Clinic** | Appointment types and pools, a front-desk bot, intake and consent, recalls, a service-business CRM, and the patient record of K9: restricted fields and files, signed notes and a patient copy (D241, D202.8). `front_office_apps.md` (WS-FO) plans it | P 2676, 2651, 1417. P 2754, 2669, 2684, 2683 (not verified, `front_office_apps.md` §11 item 7) |
| **Manufacturer** | Inventory, procurement and MRP-lite apps, a deliveries project for won deals, AMC renewals | P Studio K3, K4. P 2783, 2754 |
| **Agency** | Projects with phases, time as a typed field (D197.3), deal to project, client knowledge spaces | P 2755, 2716 |
| **Installer** | Field visits app, site photos, a job hand-off from a won deal, warranty fields on a deal | P Studio §3.6 example, P 2368, 2783 |
| **Software team** | An intake project with the Bug and Ticket types, the triage verdict, the GitHub connection with issues, a public report page, the factory line on the Agents map, the agent kit and its factory protocol (`software_factory.md`, D237) | P 4305 |

A preset never adds a table. It installs packages and fills settings.

**A preset may name the core records of the CRM (D238.6).** For example, Contacts reads "Patients" in a clinic. The names go in `crm_settings.labels` through `PUT /crm/settings/labels` (CRM-Z10g, V). The ids, the slugs, the door ops and the tool names stay. Every surface and the chat show the names (P 4358, 4359, 4360). Mirror mode keeps the names of the source.

### 4.3 Standard apps and AI Studio apps

Metorite ships standard apps, such as the operations and ERP apps of WS-OPS (MRP, inventory, procurement, production, maintenance, costing). An organization turns one on from Apps and customizes it with the overlay of WS-MKT (D207.7). A company can also start from the marketplace or build its own app.


A company builds an app in four shapes: a skill, a workflow, an app, or an app with a skill (`ai_studio.md` §2). The app uses the blocks of §2 only. A logic module returns proposed writes, and the platform applies them (`ai_studio.md` §3.7).

### 4.4 Connectors and mirrors

- A company connects an outside system in the app that needs it (D96.1). Integrations lists every connection (V).
- An old CRM comes in by one of three modes: federated, mirror or migrate (P 2790). Mirror is the default and reads only.
- A file from any tool comes in on the same path: Shape, mapping plan, dry run, approve, Undo (P 2794, 2735).
- Each connection shows one health state: connected, quiet, failing or needs consent (`integrations_console.md` read model, `company_context.md` §6).

### 4.5 Bots

A bot is a Studio package with a number, instructions, an allow list of actions and an audience (D205.6, D205.8). The bot owner picks a template (P 2694) and tests it in a sandbox (P 2671). A reviewer approves each version of the instructions (P 2692). A bot write is a draft that a member approves (P 2658).

### 4.6 Workflows

A company adds rules, schedules and hand-offs on the one engine. Examples: a stage-exit rule (P 2744), a won deal makes a delivery task (P 2783), a daily standup post (P 2444). An automation climbs the trust ladder of D131.

### 4.7 Knowledge

A company writes pages, links folders and sets an audience on a page. Each project gets a home article (P 2716). An agent writes a draft or a proposal only (D-KB-4).

### 4.8 The setup coach

Each app declares its setup items (D196). The chat raises one missing item at a time, inside one budget (D-PZ-13). A fix runs in the chat with a preview and Undo. A score per app follows in phase B (P 951). Organisation → Setup lists the items of the whole company by department, and each item can be snoozed (D282, `personalization.md` §18.15).

### 4.9 What a company cannot change

| Fixed part | Why | Source |
|---|---|---|
| Tenancy | A row belongs to one company. RLS binds it at the session | D15 |
| The grant model | Two axes and one grammar. No company adds a third axis | D12, D140.2 |
| The four acts that always ask | A delete, money, a member or role write, a send to an outside person | D131.7, D164.4 |
| The door classes | A, B, C and X mean the same in every app | D136 |
| The one look | Glass only. No app palette | D143, D149 |
| The one assistant and the one review list | Mira, and "Needs you" | D99, AP-Q11 |
| The AI router and the meter | The Router routes and meters every model call | D90, CP-11 |
| The audit | Every change leaves a change record | D164.5 |

**One exception to the four acts, approved by the owner on 2026-12-27 (task
6610).** A join by domain writes a member and asks nobody again. The owner of
the company turned that rule on for the domain. The join writes the role
`member` only. SGN-4c built that write. Slice SGN-4e will show each join to each
admin, and it is not built yet. `signin_and_joining.md` §4.4 owns the exception.

---

## 5. The user experience principles

1. **Few terms.** A member sees Goal, Milestone and Task (D199, D285). A builder sees App, Object, Field, Action, Workflow and Skill. §8 is the full list.
2. **Obvious structure.** Personal Center, Apps, AI Studio and Admin (`launch_surface.md` §2). A team view is a filter, never a Center (D87).
3. **Chat first, full parity.** Each click has a chat twin. Each chat act shows the same card as the app (D109).
4. **Setup screens show the result.** A setup step shows what changes before the member saves it. A fix shows the score change.
5. **AI proposes, and a person confirms.** An AI write is a card, a draft or a proposal. Undo stays on every confirmed change.
6. **One review list.** Every wait shows in "Needs you", in My Day and in the nav count (AP-Q11). No app builds its own approvals lane.
7. **Nudges that the member controls.** Reach sends nudges in batches, inside one cap and one set of quiet hours (Reach §6). Each nudge gives its reason. The member can snooze, dismiss or mute a kind.
8. **Failure copy explains.** A refusal says what happened, why, and the next step. It never shows a raw error.
9. **Mobile.** Each screen works at 390 px. The bar always shows (`navigation_shell.md` §9.1).
10. **Sound is rare and tasteful.** A few cues of one family mark the moments that matter. A message left or arrived, the agent needs me, My Day has a new card, or a reminder is due. One player plays them, inside the quiet hours of Reach. The member can turn each cue off. A cue never carries meaning alone (D210).

---

## 6. The rules for agents

### 6.1 Extend a seam. Never add a parallel one.

Before you add a table, a registry, a manifest, a queue, an engine or a spec, do these steps:

1. Find the block in §2.
2. Read its owner spec.
3. Extend its seam. Add a provider, a kind, a contribution point or a column.
4. If the seam cannot hold the need, stop. Ask the owner on the task.

### 6.2 The seams and their fences

| Seam | Fence | State |
|---|---|---|
| Tenant boundary | `tests/unit/test_tenancy_boundary.py` | V |
| Grant grammar | `tests/unit/test_grant_subject_grammar.py` | V |
| No `gtd_` table | `tests/unit/test_no_gtd_table_names.py` | V |
| Shell seams | `workbench/control_plane/src/lib/shell/seams.test.ts` | V |
| Manifest schema | `tests/unit/test_studio_manifest.py`, `tests/unit/test_shell_manifests.py` | V |
| One field value check | `tests/unit/test_studio_fields.py`, `tests/unit/test_package_field_values.py` | V |
| Door coverage | `tests/unit/test_mcp_edge_coverage.py`, `tests/unit/test_knowledge_chat_coverage.py` | V |
| Chat parity | `tests/unit/test_chat_parity.py` | V |
| One feed registry | `tests/unit/test_shell_feed.py` | V |
| Waiting seam | `tests/unit/test_waiting_seam_r8.py` | V |
| Retrieval | `tests/unit/test_company_search_sources.py` | V |
| CRM change history | `tests/unit/test_crm_change_history.py` | V |
| Projects change log | `tests/unit/test_pm_change_log_coverage_r8.py`, `test_pm_change_log_privacy_r8.py`, `test_pm_change_log_parts_r8.py` and `test_pm_change_log_writers.py` (LOG-3 to LOG-5) | P |
| Credentials out of the environment | `tests/unit/test_integration_env_scoping.py` | V |
| One sound player | `src/lib/shell/soundSeam.test.ts` (SND-1, task 2865) | P |
| The cohesion map (§10) names a fence for each row, or says advisory | `tests/unit/test_cohesion_map.py` | V |
| One memory boundary: no org reads another org's memory, and no member reads another member's concerns | `tests/unit/test_memory_isolation_r8.py` (MEM-14) | V |
| One nudge router: no step reaches a person who cannot open the record | `tests/unit/test_nudge_route_r8.py` (LOOP-30) | P |
| One contribution point per need | advisory until a fence exists | P |
| One change-record shape | advisory until a fence exists | P |

### 6.3 Writes by an agent

- An agent write is a proposal, a draft or a door request. It never applies in silence.
- The member decides on a card in Metorite (`external_agent_access.md` §19.5).
- An automation may act alone only inside a scope and a cap that the member approved once (D131.3).

### 6.4 Provenance

- The server fills every change record. A client cannot forge it.
- The record holds: `actor`, `on_behalf_of`, `via`, `client`, `run_id`, `model`, `sources`, `before`, `after`, `undo_of`.
- Metorite treats text from a document, a customer or a connector as data. That text never becomes an instruction.

---

## 7. The conflicts found and the decisions needed

### 7.0 The owner's decisions of 2026-11-10 (D205 points 1 to 4)

1. **This spec is the product shape.** A company adapts Metorite through objects, pipelines, apps, bots, workflows, knowledge, connectors and the harness. A vertical (a clinic, a manufacturer, an agency, an installer) is a preset over the core blocks, never a fork. An agent extends a seam and never adds a parallel one (§6.1).
2. **Booking is in scope.** A guest books a person's free time from a public page or a bot. The guest pays the company through the company's own payment account. This narrows `calendar_events_reminders.md` §12 for booking only: a guest sees free slots and never a calendar view. Rooms and resources stay out. Metorite's own mail sender stays off. The booking API lives in the Calendar app (epic task 2675). The Studio Bookings block (`ai_studio.md` O11) uses that API and builds no second one.
3. **WhatsApp is bots.** A company sets up its own number in Metorite and runs bots on it (epic task 2650). The inbox and ingest direction of `whatsapp_message_manager.md` is on hold. Its transport, webhook and Embedded Signup stay the base of the bots.
4. **The CRM becomes complete** (epic task 2732). It gets quotes, invoices, and a forecast for sales, delivery and cash. AI covers every part. A mirror reads other CRMs (epic task 2790), and the CRM joins the MCP. This reverses the non-goal on quotes in `crm_app.md`. `crm_platform.md` CRM-S9 is the base.

### 7.1 Conflicts that existing decisions settle

These need no owner call. The task text must change before a build starts.

| Conflict | The rule that settles it | Tasks to change |
|---|---|---|
| A booking page builds its own public seam | D174.1, one public door | 4439 uses 1506 |
| Typed MCP tools for Knowledge and CRM | D136.2, four tools | 2719, 2720, 2782, 2787 become door ops |
| A CRM "Needs your attention" lane, and an Approvals chip | AP-Q11, one "Needs you" | 2779, 2622 close into 2303 |
| A nudge engine with its own states, cap and quiet hours | D100, D103, D161 | 2763, 2764 |
| A second setup coach and score | D196.2 | 2765, 2773 close into 946, 949, 952 |
| A Knowledge file table outside the library | D162 | 2718 |
| Two "Mira in a WhatsApp group" slices | `whatsapp_assistant_channel.md` §19 | 2659 closes into 2445 |
| The customer-safe flag twice | KS-11 says it owns it | 2698 closes into 2725 |
| The customer card twice | `crm_conversational.md` §14 | 2756 closes into 2435, 2436 |
| Four consent stores | D174.7, CRM-M11 | 2657, 2753, 2684 use 1439 |
| Id prefixes clash: CX (`company_context.md`), CH (`skills_registry.md`), WS-CM (Console and Money), WB-1 and WB-2 (`hardening_backlog.md`) | R2, an id is never reused | The CRM epic uses CRX-n, the sales harness uses SLH-n, the mirror epic is WS-MIR with MIR-n, and the two web rows become WEBH-1 and WEBH-2 |

### 7.2 The decisions that the owner approved on 2026-11-11

| Proposed | Question | Recommendation | Why |
|---|---|---|---|
| **D205.5** | Where does a CRM custom object live? | A Studio object of the system package `crm` | It gets fields, rules, views, door ops and chat tools from Studio. One object store stays one store |
| **D205.6** | Who is a bot? | An install that acts as a `run_as` member, cut down to its allow list and its audience | D140.2 keeps one principal. A second principal breaks the one grammar |
| **D205.7** | Who owns product and price? | The CRM product catalog (2736) | One source of price. Knowledge pages and Studio items point to it |
| **D205.8** | Which runtime runs a WhatsApp bot? | A Studio package on O6, O7 and O8. WS-WB is the product layer | D174 accepted the O group. One engine runs every unattended conversation |
| **D205.9** | How does an app give an outside agent more than door ops? | The manifest also declares MCP resources and prompts. The tools stay four | `kb://` and `crm://` addresses arrive with no new tool |
| **D205.10** | Is the publish audience a page property? (KS-Q1) | Yes. The audience of §2: `internal`, `customer-safe`, `public`. It narrows and never widens D12 | Its epic names it as an owner gate. A page property inside the grant grammar is not a third axis |

---

## 8. Glossary

| Term | Meaning |
|---|---|
| **Organization** | One company. The tenant |
| **Member** | A person in an organization. The only principal |
| **Group** | A set of members. A team is a group (D204.8) |
| **Space** | A root of the Projects tree, or a Knowledge area |
| **Goal, Milestone, Task** | The three levels of work that a member sees (D199, D285). Code and specs call the milestone an epic |
| **App** | A package that the shell shows. Built-in or made in AI Studio |
| **Object** | A record kind, such as a visit or a deal |
| **Record** | One row of an object |
| **Field** | One typed value on a record |
| **Action** | One typed capability of an app, with a class |
| **Workflow** | A trigger, steps and approvals on the one engine |
| **Skill** | What tells Mira when to use an app |
| **Bot** | A package that answers on a channel |
| **Channel** | Email, WhatsApp, a team channel or Slack |
| **Contact** | A person outside the organization |
| **Connection** | A link to an outside system |
| **Mirror** | A read-only copy of an outside system |
| **Proposal** | A change that waits for a person |
| **Needs you** | The one list of what waits on a member |
| **My Day** | The one feed of what matters today |
| **Reach** | How Metorite messages a member first |
| **Setup item** | One thing an app needs to work well |
| **Audience** | Who outside the member list may receive a thing |
| **Change history** | The record of each change, with Undo |

---

## 9. The epics of 2026-11-10 and the blocks they extend

Each epic writes its owning spec in its first slice. Until then this table and the epic text are the source. An agent builds no slice before that spec exists, except a slice of the spec itself.

| Epic (task) | Id prefix | Owning spec (planned, written by) | Blocks it extends |
|---|---|---|---|
| WS-LL learning loop (2624) | LL-n | `orchestration_playbook.md` §6c and §7a (written) | Signals and delivery, the change record, the setup items |
| Agent kit (2547) | KIT-n | `orchestration_playbook.md` §6a (written) | Actions and the door |
| Rich email composer (2640) | RC-n | `email_app_master_plan.md`, new section (RC-0, task 2641) | Files, channels |
| WS-WB WhatsApp bots (2650) | WB-n | `whatsapp_bots.md` (WB-0, task 2651) | Channels, principals, actions, the public door (D205.6, D205.8) |
| WS-BK booking (2675) | BK-1 to BK-8 | `calendar_events_reminders.md` §13 (BK-0, task 2676) | Time, the public door, payments |
| WS-KS knowledge everywhere (2713) | KS-n | `knowledge_shared.md` (KS-0, task 2714) | Knowledge and retrieval, files, audience (D205.10) |
| WS-CX CRM complete (2732) | CRX-n | `crm_complete.md` (CRX-0, task 2733) | Records and objects, products and prices, the task store, workflows (D205.5, D205.7) |
| WS-HX app harness (2757) | HX-n | a contribution point section of `package_host.md` (HX-0, task 2762) | Signals and delivery, setup items, the manifest |
| WS-CH CRM sales harness (2758) | SLH-n | `crm_complete.md` (SLH-0, task 2770) | Signals and delivery, setup items |
| WS-MIR CRM mirror and connectors (2790) | MIR-n | `crm_connectors.md` (MIR-0, task 4700) | Import and mapping, connections |
| WS-MKT app marketplace (2818) | MKT-n | `app_marketplace.md` (MKT-0, task 2820, written) | The manifest, actions and the door, records and objects |
| WS-OPS operations apps (2819) | OPM-n | `operations_apps.md` (OPM-0, task 2824) | Records and objects, products and prices, the task store, workflows, files |
| WS-CON company content (3039) | CON-n | `company_context.md` §16 (CON-0, task 3040) | Files, knowledge and retrieval, the organization identity |
| WS-OTW one-time workflows (3010) | OTW-n | `workflows_app.md` §14 (OTW-0, task 3011) | Workflows, signals and delivery, the action door |
| WS-SND sound cues (2862) | SND-n | `DESIGN_SYSTEM.md` §4c and `proactive_reach.md` §8.4 (SND-0, task 2864) | Signals and delivery, the one look |
| SCALE (2566) | SC-n | `agent_coordination.md` and `dev_capacity.md` | none (process) |
| Company intelligence (4150) | CI-n for the rungs. The rows keep the id of their owner spec | §10 of this spec (CI-0, task 4163, written). The rows: `knowledge_graph.md` §9, `semantic_model.md` §10.2, `personalization.md` §20, `memory_architecture.md` §11, `proactive_loop.md` §10, `proactive_reach.md` §16 | Knowledge and retrieval, memory, roles and reporting lines, signals and delivery, connections |

---

## 10. The cohesion map: one home for each kind of knowledge (D235)

**Status: ACTIVE, 2026-11-28 (D235, CI-0, task 4163).** The owner asked for this map on task 4150, so that the AI systems work as one, and no two features overlap or compete. D235 holds the owner's words. Every lane that works on the chat, AI Studio, the sandbox, the graph, memory or the proactive loop follows it. The research note is `project-docs/research/company_intelligence_2026-11.md`.

### 10.0 The company memory layer

The graph, memory and the meaning model form ONE layer in five parts: records,
identity, links, timeline, and meaning and memory. The apps keep the records.
The graph is the index that joins the parts, and it copies no record (amended by D247, see `work_plan.md` §3).
`knowledge_graph.md` §13 owns the layer: its write path, its read path, its
visibility rule, the traces of the demos and what each member gains. The owner
accepted its three open parts on 2026-11-28 (D236).

### 10.1 The map

A thing has ONE home. Code that needs it reads it through the seam of that home. The third column names the places where the thing must never live. **V** = the fence is on `main`. **P** = the slice in brackets writes it.

| The thing | Its ONE home | Never kept in | Fence (R7) |
|---|---|---|---|
| What the data of a source **means**: fields, joins, measures, synonyms and verified queries | The meaning model: `connection_semantic_models` and its one writer, the CRM catalogue and `crm_business_rules` (WS-SEM, `semantic_model.md`) | A skill, a sandbox tool, memory, the graph | `test_connection_semantic_model_r8.py` (V) |
| **What the company is**: types, links between types, shared attributes, life cycles, rules about how records relate, measures and role questions | The company model: `company_models` and its one writer, the company level of the block "Data meaning" (WS-ONT, `company_model.md`, D257) | The graph (it holds pointers), Studio objects (they hold records), org memory, a skill | `test_company_model_store_r8.py` (P, ONT-1b) |
| **Which records are linked**: the same customer across apps | The graph: `kb_entities` and `kb_links`, pointers only (WS-KG, `knowledge_graph.md`) | The meaning model, memory | `test_kg_links_r8.py` (V) |
| **How to do a task**: a procedure that repeats | A Studio skill (`studio_skills`). It may point to a verified query of the model (D-SEM-6), and it never copies one | The meaning model | advisory until a skill lint exists |
| **New logic as code**: a tool that the chat builds on the fly | A sandbox-built tool, kept as a Studio package (SBX-5, SBX-6, `agent_sandbox.md` §0d) | A second store of source facts. A tool reads a source through the door and the model, and never holds what a field means | advisory until SBX-5 names its fence |
| **A frequent need**: Excel, PDF, an export | A core tool: `make_document`, `make_spreadsheet` (`chat_parity.md` §6.6). The sandbox covers only the long tail | A sandbox copy of a core tool for one org | advisory |
| **A large result of a fetch, at rest**: the rows of an API op, of an MCP tool that pages, or of a file | The dataset store: `data_sets` and its one writer (`datasets.md`) | The spill (it keeps one text result in one process), a Studio object, org memory, the sandbox box | `test_datasets_r8.py` (P, DATA-2a) |
| **A member's preferences and concerns** | The member profile: `user_settings.assistant_profile`, with the kind `concern` and its history (`personalization.md` §20) | Studio, the graph, org memory | `test_assistant_profile_r8.py` (V), `test_memory_isolation_r8.py` (V, MEM-14) |
| **Company terms and rules in prose** | Org memory. `memory_architecture.md` §11.1 gives each kind of term one home. A rule about how records relate goes to the company model (D257.5) | Mem0 (retired, D132) | `test_memory_isolation_r8.py` (V, MEM-14) |
| **What the company knows in prose**: pages, documents and files | Knowledge: `kb_pages`, `kb_documents` and the one index `kb_chunks` (`knowledge_base.md`, `knowledge_curation.md`, `company_context.md` §16). The graph points to a page | Org memory, a skill, the graph | advisory |
| **Finding things** | `search_company` and its one registry (`gateway/retrieval/`) | A second index | `test_company_search_sources.py` (V) pins the registry. A second index is advisory: a reviewer checks it |
| **What a member's mail says, in short**: the digest of a thread and the rollup of a customer for each month | The Email app: `email_thread_digests` and `email_counterpart_rollups` (WS-MIQ, `mail_intelligence.md`). Each row is private to its mailbox | Knowledge, org memory, the graph. The graph keeps typed signals only (KG-30) | `test_mail_intel_privacy_r8.py` (P, MIQ-2) |
| **A watch or a risk** | A kind of `finding_contract`, sent by My Day and Reach. A "watch this for me" of a member is a workflow template that emits findings (LOOP-34, which takes AUTO-5 of `proactive_agent.md`) | A second nudge engine | `test_finding_contract.py` (V), `test_shell_feed.py` (V) |
| **Who gets a nudge** | The block "Roles and reporting lines" of §2: a resolver over the record owner, `org_role`, `group:<slug>` and the reporting line (D12) | A new subject, a score for a person | `test_grant_subject_grammar.py` (V) refuses a new subject. `test_nudge_route_r8.py` (P, LOOP-30). A second resolver is advisory: a reviewer checks it |

### 10.2 The rules that keep the map true

1. **The chat picks a source of truth in this order.** The meaning model gives what a field means. The graph gives which records are linked. Search gives text. A skill gives a procedure. A core tool comes before the sandbox. Fence: advisory until KG-7 (task 792) adds the order to the tool text.
2. **A gap that the sandbox fills twice becomes a core-tool candidate.** Two kept tools for the same need set the core-tool mark in the Tool gaps view. `tool_gaps` (SBX-1a, V `studio/tool_gaps.py`) holds the count. SBX-22 (task 4173, `agent_sandbox.md` §12) sets the mark, and LOOP-16 (task 3456) reads it. Fence: `test_a_need_filled_twice_is_a_core_tool_candidate` (SBX-22, built dark, R8).
3. **No feature writes a fact that another block owns.** Where code needs the fact, it reads it through the seam of that block. Fence: advisory. A reviewer checks each new table against §10.1.
4. **A model proposes, and a person certifies.** A model may propose a map of a source, a link of two records, a concern or an org term. Each one is kept only after a person says yes (D235.1, D235.4). Retrieval calls no model (D128). The owner opened that one rule on 2026-12-03 (row SEM-V7 of `semantic_model.md` §15.9).
5. **Memory changes ranking and tone, never access.** A concern or an org term never widens what a member may read (D12).
6. **A finding's entity is never a person.** Routing picks a person, and a finding is about a record (`finding_contract.py` `ENTITY_TYPES`, fence `test_finding_contract.py`, V).

### 10.3 The rungs (D235.5)

The order is rung 1, 2, 4, 3, 6, then 5. Each rung ends in its demo on production (D211).

| Rung | Task | The demo | Its rows |
|---|---|---|---|
| 1 | 4164 | "Tell me everything about Acme" gives one card from every app | `knowledge_graph.md` KG-6, KG-7, KG-8 and the R1 rows that lane-kg writes (ids KG-15 to KG-19 are kept for them) |
| 2 | 4165 | A Zoho Books customer and a CRM company show as one entity, with the reason. An admin splits them with one click | `knowledge_graph.md` KG-20 to KG-23, and KG-31 (D236.2) |
| 4 | 4167 | "I worry about cash flow" becomes a watch after one tap, and the next answers lead with cash | `personalization.md` PZ-54 to PZ-57, `memory_architecture.md` MEM-10 to MEM-14, KG-11 (task 795) |
| 3 | 4166 | A new database gets a proposed map. An admin certifies it, and the chat answers over it | `semantic_model.md` SEM-13c, SEM-13e-1 (task 4576), SEM-13e-2 (task 4577), SEM-13e-3 (task 4509), SEM-14, SEM-15, SEM-16, SEM-18, SEM-18a, SEM-18b, SEM-19 to SEM-21, SEM-9b |
| 6 | 4169 | Three signals of one account give ONE nudge to its owner. The team lead gets it after 2 days with no act | `proactive_loop.md` LOOP-28 to LOOP-34, `proactive_reach.md` RE-11, `knowledge_graph.md` KG-29 and KG-30 (D236.3 and D236.1) |
| 5 | 4168 | "Why did collections slow in October?" joins four sources, shows the evidence and says "consistent with" | `knowledge_graph.md` KG-24 to KG-28 |

**D257.7 (2026-12-05).** ONT-1 of `company_model.md` takes the place of rung 3. It absorbs SEM-16, SEM-20 and SEM-21 only. The other rows of rung 3 stay, and they run beside ONT-1 and ONT-2. Its demo (task 4166) needs SEM-20 and SEM-21, so it waits on ONT-1. The six ONT rungs follow (epic task 5304). ONT-4 builds on the rows of rung 6.

D281 (2026-12-29) moved the designs of ONT rung 3 and rung 4 ahead of the demos, and not their build rows.

