# AI Studio — skills, workflows and apps that a company builds for itself (WS-STU)

> **Dated 2026-11-11, price (D204.9).** Seat tiers are final. The flat ₹500 seat ends when PLN-0 merges. Until then the code sells the flat seat. Read each line that says the flat seat as the seat of D152 after PLN-0. Line: 783 (STU-Q7).

> **Changed 2026-12-10 (owner, task 6019, STU-RUN-2):** a switch over the app in the Studio IDE picks Draft, on test data, or Live, the published app on real data. A draft never runs on real records: each real door reads the published version, for the owner too. §6.3 ("Draft and Live"), §5.5 rule 10 and §8.1 rule 7 say it. Before, the door read the draft manifest for the owner, and the page of the owner drew the draft files.
>
> **Changed 2026-12-10 (owner, task 6001, STU-RUN):** the app pane of the Studio IDE always runs, and its test data works. A create, an update and a delete change sample rows in memory. A send, a connection, a workflow, AI and a file upload stay refused. §6.3, §6.7 (ONE-2) and §8.1 rule 7 say it. They said before that the pane refuses every write.

> **Product:** Metorite · **Feature:** AI Studio (`/studio`) · **Updated:** 2026-12-12 · **Owner:** vjvarada
> **Status:** 🔨 **In build.** §14 holds the state of each slice, and a built row starts with 🔨 **BUILT**. Every built slice is dark behind `STUDIO_ORGS`, which is empty on every box, and no org has the `studio` tool pack. The `/studio` pane (A1, E1) is live in the nav for the beta since 2026-11-05 (D179), and its routes still need `STUDIO_ORGS`. An org that the flag does not list sees a "not open yet" state. §15 holds the stages, and §20 holds the plan for apps that serve people outside the org. A slice never edits this line.
> **Verified against code on 2026-11-08 at `4439b200f`** (main). A script checked that each of the 114 paths that §16 names exists on that commit.
> **Board:** WS-STU in `work_plan.md` §2. **Decisions:** D127 (one app, three kinds) and D139 (one coding harness). **D141**: Studio starts now, and a skill creator replaces the agent creator. **D146**: the owner's answers of 2026-10-31, with layered apps, a typed object store and first-party templates. **D193**: the Studio IDE. **D202**: the full web IDE, the UI kit, the sandbox for each org and person, and the new blocks. **D219**: the app frame, with a left sidebar, tabs and record pages (§5.5). **D220**: build on a connection, with a guided connect (§8.1). **D245**: the coding engine, one engine for chat tools and Studio, prebuilt first (§6.6). **D255**: One Studio, with an app as a folder, one IDE with three panes, the server join and the outside push (§6.3, §6.5, §6.7, ONE-0 on 2026-12-05). D124, D130, D131 and D136 bind it too.
> **Metorite:** project "AI Studio", umbrella epic #491, this spec task #1135. Each group of §14 has its own epic under #491.
> **Gate summary:** every slice is AGENT-SAFE unless §14 says otherwise. The owner answered STU-Q1, Q2, Q3, Q5 and Q6 and the template question on 2026-10-31 (D146). The owner answered STU-Q4 on 2026-11-04 and STU-Q4b on 2026-11-05 (D180). The owner answered STU-Q8 on 2026-12-12 (task 6235, `ai_studio_rows/STU-MAPS.md`). Five questions stay open: Q7 and Q11 to Q14 (§12).

---

## 0. Thesis

Every company has work that no general product covers. A 3D-printer maker tracks install visits. A telecom team chases tower permits. A finance lead chases late invoices on WhatsApp. Today that work lives in spreadsheets, in WhatsApp groups and in people's heads.

**AI Studio is where a company builds what Metorite does not ship.** A member describes the need in chat. Mira asks a few questions, proposes a plan, and builds it from parts that Metorite already has. The result is one of four shapes (§2): a skill for Mira, an automated workflow, a small app, or all three together.

**The bet is composition first, and code in a box (D146).** A Studio app is data. It names objects, actions, workflows, views and a skill. One renderer draws its views in the one look, from the same blocks that Projects, the Calendar and the CRM use. So a generated app looks native, works on a phone, renders inside chat, and reaches outside agents through the MCP.

**Four layers, each with its own containment (§3.7).** The manifest holds structure. Rules hold formulas, roll-ups, state machines and constraints. Logic modules hold computation, such as an MRP run. A custom UI block holds the rare screen that no block covers. Every layer reaches data only through the one action door. So a company can build a full inventory, procurement or manufacturing app with no hole in the platform.

**The goal is a full web IDE inside Metorite (D202).** A company builds the apps that extend Metorite to fit its own work. The IDE builds with blocks first: the same board, list, table, tabs and form that Projects and the CRM use. Where no block fits, a member writes code files in TypeScript, from the same UI kit and with the same look. Every read and every write goes through the one door, with the rights of the viewer. The sandbox keeps each organization apart, and an admin decides who in it writes code.

**Three layers on one door (D202.7).** Core apps serve every org: the CRM, Projects, the Calendar, Email, WhatsApp, People and Knowledge. Packages fit a core app to one org, with slots, fields, sub-apps and overlays (`package_host.md` §8). Custom apps, such as a clinic app or an HRMS, are Studio packages. All three layers use one door, one look and one channel layer: the org's own WhatsApp number and mailboxes (§20).

**The moat is the platform under the app.** Zapier, Airtable and Retool can draw a form. They cannot call Mira, read the company's tasks, CRM and mail with the viewer's own rights, ask on an approval card, or reach the same app from Claude Code over the MCP. Every Studio app gets all of that by construction.

---

## 1. Scope and non-goals

### 1.1 In scope

1. **One Studio pane** (`/studio`) with one library of apps, workflows and skills (D127). It replaces App Workshop, Agent Workshop and the separate Workflows pane.
2. **The package model** (§3): objects, actions, workflows, views and a skill, in one versioned manifest.
3. **The action catalog** (§3.2): one list of every capability an app, a workflow or a skill may use. It is built on the D136 app manifests, the workflow catalog and the member's connections.
4. **Blocks** (§5): the existing views made data-agnostic, plus new blocks (mind map, process flow, checklist, map).
5. **The skill creator** (§7): it replaces the Agent Workshop (D141).
6. **The builder** (§6): Mira builds and edits a package in chat, with a preview on sample data.
7. **Governance** (§9): private by default, an approval to share with the organization, versions, a kill switch, cost caps and audit.
8. **Rules and logic** (§3.7): formula fields, roll-ups, state machines and constraints, and logic modules as catalog actions.
9. **A typed object store** (§3.1): records with indexed fields, multi-record transactions and constraints, for ledgers, BOMs and large volumes.
10. **First-party templates** (K3, K4): inventory, procurement, MRP-lite and the production schedule, built on Studio itself.

### 1.2 Non-goals

1. **No second runtime.** Workflows compile to MAF through the built engine (ADR-028). A Studio app adds no second workflow engine, task store, chat, shell or approval path.
2. **No app-local look.** A package names no colour, font or pixel size. The renderer owns the look (`DESIGN_SYSTEM.md`).
3. **No raw credentials.** A package names a connection, never a key. The gateway resolves the credential at run time (D4).
4. **No widening.** An app never shows a viewer a record that the viewer cannot open in its owning app (D12, D128.3).
5. **No cross-company marketplace in this spec.** Templates are first-party. Sharing between organizations needs its own spec.
   A `system` install from reviewed repo code is not a marketplace (D187, `agent_sandbox.md` §6.8).
   **Amended by D207 (2026-11-11) for stages 1 and 2:** `app_marketplace.md` owns the App Store. A template with a listing file is a listed app.
   **D259 (2026-12-08)** also lifts it for community apps and for "Load from GitHub" (`app_store.md` §13).
6. **No agent creator.** A member builds a skill that Mira loads, not a second assistant (D125, D141).
7. **No member-authored code on the box.** A member's logic module (B5) runs only on the off-box sandbox (D127.2, D130). A custom screen (L1) compiles and runs only in the browser of the member and of the viewer (D202.4). First-party logic (B4) is reviewed repo code, like any gateway route.
8. **No general ledger.** Accounting stays in Tally and Zoho Books. A Studio app posts to them through connectors.

---

## 2. The four shapes

The owner named three use cases on 2026-10-31. A fourth, the skill alone, is the cheapest, so this spec adds it. One package model covers all four. A shape is only which layers a package fills.

| Shape | Layers | Example | Who starts it |
|---|---|---|---|
| **S0 · Skill** | skill | "Write quotes in our format from the deal and the price list" | Any member, in chat or in Studio |
| **S1 · Workflow** | workflow (+ actions) | "Every morning, send overdue invoices to the customer on WhatsApp" | A member with `feature:studio` and `feature:workflows`. The workflow API reads `feature:workflows`, and J1-3 adds `feature:studio` to each write (§9 item 9) |
| **S2 · App** | objects, views, workflows | "A board and a calendar of site visits, with a phone check-in form" | A member with `feature:studio` |
| **S3 · App with a skill** | all five | S2, plus "Mira, log my visit at ACME" works in chat and on WhatsApp | A member with `feature:studio` |

Two more forms reuse the same model:

- **Connector app.** Views and actions over one connection, with no workflow. Example: an invoice list over Zoho Books, which Metorite has no screen for (slice I2).
- **Pinned answer.** A chart or table that Mira made in chat, kept as a page (slice M1).

### 2.1 Use-case catalog

The catalog seeds the templates (K1) and the builder eval (G6). Each row names its shape and the blocks it needs.

**Sales and customers**

| # | Use case | Shape | Blocks |
|---|---|---|---|
| U1 | Pipeline digest to the leadership each Monday | S1 | — |
| U2 | Web form lead → dedupe → CRM lead → owner → first task | S1 | — |
| U3 | Quote writer in the house format | S0 | — |
| U4 | Sales visit log: "Mira, log my visit at ACME" | S3 | form, table, map |
| U5 | AMC and contract renewals at 30, 15 and 7 days | S1 | — |
| U6 | Customer onboarding playbook, one checklist per customer | S2 | checklist, board |

**Service and operations**

| # | Use case | Shape | Blocks |
|---|---|---|---|
| U7 | Field service visits: plan, assign, check in with photos, close, feedback | S3 | board, calendar, form, map |
| U8 | Support desk: mail and WhatsApp intake, queue, SLA timers | S3 | table, board, detail |
| U9 | Spares and inventory, with a reorder workflow at a threshold | S2 | table, stat, form |
| U10 | Production schedule: print and assembly jobs per machine | S2 | timeline, board |
| U11 | Quality log (NCR and CAPA) with an investigation checklist | S2 | form, checklist, table |
| U12 | Asset register with a maintenance calendar | S2 | table, calendar |
| U13 | Tower or site permits with due dates and documents | S2 | table, timeline, detail |

**Finance and admin**

| # | Use case | Shape | Blocks |
|---|---|---|---|
| U14 | Overdue invoice chase on WhatsApp, with a finance digest | S1 | — |
| U15 | Purchase requests with an approval chain by amount | S3 | form, table, detail |
| U16 | Expense claims: receipt photo → fields → approval → export | S3 | form, table |
| U17 | Vendor onboarding and KYC checklist | S2 | checklist, form |
| U18 | GST and HSN lookup through an MCP server | S0 | — |

**People**

| # | Use case | Shape | Blocks |
|---|---|---|---|
| U19 | Hiring pipeline: candidates, interviews, scorecards, offer approval | S2 | board, calendar, form |
| U20 | Leave requests: "I am off tomorrow" → card → manager approval | S3 | form, calendar |
| U21 | HR policy answers from Knowledge, with a hand-off to a person | S0 | — |
| U22 | OKRs as a mind map, with a weekly check-in workflow | S2 | mind map, form |

**Plumbing**

| # | Use case | Shape | Blocks |
|---|---|---|---|
| U23 | Nightly Google Sheet → records sync | S1 | — |
| U24 | Stuck-task nudge: no update in five days → a note to the assignee | S1 | — |
| U25 | An invoice screen over Zoho Books, or a ledger over Tally | Connector app | table, detail |
| U26 | Any MCP server the organization adds → a generated app over its tools | Connector app | table, detail, form |

### 2.2 Patterns and industries (D202)

The use-case brainstorm of 2026-11-08 (task 2326) read 12 industries. The owner answered "looks good" in chat on 2026-11-08 (D202.5). §2.1 holds the use cases by team, and §20.7 holds the apps that serve people outside the org. This section repeats neither of them.

**Thirteen patterns cover the apps that a company asks for.** Each pattern is a template that Mira can start from. No block carries the name of an industry, so an industry gets a template and no new code.

| # | Pattern | What it does | Examples |
|---|---|---|---|
| P1 | Tracker | A thing moves through stages | Shipment, ticket, NCR, RFI, sample |
| P2 | Guided procedure | A person does steps in order | Assembly, installation, an SOP run, an R&D process |
| P3 | Register | A list of things that the org owns or watches | Assets, sites, suppliers, safety data sheets, permits |
| P4 | Request and approval | A person asks, and another person approves | Buy request, leave, change control, quote |
| P5 | Inspection or audit | Checks, scores and photos, with findings as tasks | Vehicle check, shelf audit, safety walk |
| P6 | Schedule | Slots, rounds, shifts and batches | Dock slots, maintenance rounds, classes |
| P7 | Notebook | A record of work that locks after a sign-off | Lab notebook, site diary, case notes |
| P8 | Controlled documents | Revisions with an approval | SOPs, procedures, specifications |
| P9 | Calculator or configurator | Inputs and rules give a price or a quantity | Freight quote, formulation, BOQ, cost roll-up |
| P10 | Link for outsiders | A person outside the org sees or sends one thing | Tracking link, supplier form, QR report, client review |
| P11 | Dashboard or monitor | Numbers and alerts over records | OEE, impact, cold chain, schemes |
| P12 | Screen over another system | Views and actions over a connection | Tally, Zoho, any MCP server (U25, U26) |
| P13 | Diagram or map | Shapes and places that link to records | Process chart, plant layout, routes, lot tree |

**The industries.** Each row names the first apps and the patterns that they use. §14 holds the blocks.

| Industry | First apps | Patterns |
|---|---|---|
| Logistics and transport | Shipment tracker, fleet and driver log, dock and yard slots, freight quote, exception desk | P1, P2, P6, P9, P10 |
| Manufacturing | Assembly guide, process charts, job traveller, BOM and routing, NCR and CAPA, downtime and OEE | P1, P2, P9, P11, P13 |
| Chemicals, pharma and R&D labs | Lab notebook, formulation sheet, sample and batch tracking, stage gates, process documents, safety data and risk library, deviation and change control | P1, P2, P3, P7, P8, P9 |
| Construction, real estate and EPC | Daily site report, snag list on drawings, RFI and submittal log, BOQ and progress bills, permit to work | P1, P3, P4, P5, P9 |
| Telecom, energy and field sites | Site survey, installation and commissioning, maintenance rounds, solar EPC pipeline, fault tickets (U8, U13) | P1, P2, P5, P6 |
| Retail, distribution and FMCG | Beat plan and shop visits, order capture on the phone, merchandising audit, scheme tracker | P5, P6, P9, P11, P13 |
| Food and agriculture | Farmer and supplier register, buying at collection centres, lot traceability, cold-chain log | P3, P9, P11, P13 |
| Clinics and diagnostics | Patient intake and appointments, sample to report, calibration register. Task 2327 holds the full clinic study | P1, P3, P6, P10 |
| Education and training | Batches and attendance, assessments and certificates, training matrix | P3, P5, P6 |
| Professional services and agencies | Engagement tracker, compliance calendar, time sheets and bills, client review by link | P1, P4, P6, P10 |
| Facilities and hospitality | Work orders from a QR on each asset, maintenance and housekeeping checklists, visitor check-in, event run sheet | P1, P5, P6, P10 |
| Non-profit and CSR | Beneficiary register and field surveys in local languages, grant milestones, impact dashboard | P3, P5, P11 |

**How Studio stays flexible.** Seven rules keep one set of blocks useful in every industry.

1. **Generic blocks, and the industry in a template.** A formulation sheet is an editable grid, line items and a "sums to 100 %" rule. It is not a chemistry block.
2. **One way down at each layer.** Field, then formula, then rule, then logic module. Block, then page layout, then custom screen. Built-in connector, then MCP server, then code. A member goes down a level only when the level above cannot do the job.
3. **One door for every read and write.** So each new block gets permissions, approvals, the audit row, chat and the MCP with no extra work.
4. **An app is data.** Mira can read, diff, undo and template a manifest.
5. **Link, never copy.** Tasks stay in Projects, people in People, and documents in Knowledge. An app points to them.
6. **One look, few words.** A member sees App, Record, View, Step and Run.
7. **Chat parity.** What a screen can do, Mira can do too (F10).

---

## 3. The model: one package, five layers

A **package** is the unit that a member builds, versions, shares and installs. In the UI it is an **app**. A package holds up to five layers. A shape (§2) is the set of layers it fills.

```text
            ┌──────────────── a Studio package ────────────────┐
  people →  │  Views     board · table · calendar · form · …    │ → page, chat card, phone
  Mira   →  │  Skill     when to use · instructions · cards     │ → a tool pack per turn
            │  Workflows triggers → steps → approvals           │ → the built MAF engine
            │  Actions   one catalog: read · write · send       │ → app doors, connections, MCP
            │  Objects   typed records, tenant-scoped           │ → studio_records (FORCE RLS)
            └───────────────────────────────────────────────────┘
```

**The rule that holds it together: every layer above Objects reaches data only through an action.** A view reads through an action. A form submits through an action. A workflow step is an action. A skill's tools are actions. The MCP door serves actions. So one permission check, one approval path and one audit row cover every way into an app.

### 3.1 Objects

An object is a typed record kind that the package owns: `visit`, `claim`, `asset`. It has fields of these types: text, long text, number, money, date, datetime, checkbox, select, multi-select, person, relation, file, url, email, phone and geo.

- **Storage (D146, STU-Q5).** Records live in a **typed object store**, not in `app_data`. An object registry holds each object and its fields. Records are JSONB rows on shared tables with FORCE ROW LEVEL SECURITY, and no tenant gets its own DDL. Hot fields get indexes within a per-org budget. `app_data` stays the store of `window.cc` storage for a code-format app (L2).
- **What C1 built** (migration `323_studio_objects.sql`). `studio_objects` holds an object of a package (an `apps` row). `studio_object_fields` holds its fields, and `studio_records` holds its records. `studio_record_hot` is the index side table. It holds one row for each value of a hot field, under three fixed btrees that every org shares. Each foreign key is a pair with `organization_id`, and each one cascades, so a deleted package leaves no record.
- **The rules of a value** are in one module, `acb_common/studio_fields.py`. The A2 validator and the store call it, and PKG-13 will too. A number, a money amount and a coordinate stay below 10^15, with no exponent. Money is `{"minor": <whole number>, "currency": "INR"}`. A datetime is kept in UTC. A person is a lower-case member email. A relation and a file store `{"id": ...}` only.
- **The caps.** An object holds at most 16 hot fields and 60 fields. An org holds at most 96 hot fields and 200 objects. C10c raised the hot caps from 8 and 24 (task 3094). A package holds at most 50 objects. A record holds at most 64 KiB of JSON. A field turns hot only on an object of at most 50,000 records, and the store fills its rows in the same transaction.
- **The org caps (C10a).** An org holds at most 1,000,000 records and 2 GiB of record JSON (`MAX_RECORDS_PER_ORG` and `MAX_RECORD_BYTES_PER_ORG` in `studio_fields.py`). The gauge table `studio_org_usage` holds one row for each org: `records` and `bytes`. Three statement triggers on `studio_records` keep it exact for each writer, also for a purge, a cascade and raw SQL. The store reads the row under the org lock before and after each batch. It refuses a batch only when the org is past a cap and the batch raised that count. So a delete and an update that makes a record smaller always pass. The gauge counts the JSON of a record only, and a history row does not count. The owner decides that in C10b. The gauge moves no credit and is no ledger, so D19.3 and D32.5 do not apply.
- **Multi-record writes and constraints (C1b).** `objects_store.apply_writes` writes several records in one SAVEPOINT, so a stock move writes both ledger rows or neither. Rules run on each write, for example "stock never goes below zero". Six kinds: `range`, `unique` and `group_sum_min` (C1b), `state_machine` (C6), `formula` (C7a) and `rollup` (C7b). `acb_common/studio_rules.py` holds the grammar, and §14 C1b holds the rules. The exclusive org lock serializes all record writes of one org. That is a known limit, and a finer lock is a later slice. A wait for that lock stops at 1 s with `store_busy`. That limits how long the writers of one org delay other tenants, and it does not end the delay. §14 C1b holds the numbers.
- **The aggregate (C2b).** `objects_store.aggregate_records` groups the records of one object by one hot field, and takes a count, a sum or an average of each group. It uses the grammar, the guard and the errors of C2a. §14 C2b holds the rules.
- **The query (C2a).** `objects_store.query_records` reads one page of the records of one object, with a filter and a sort. `acb_common/studio_query.py` holds its grammar. A filter or a sort on a hot field reads `studio_record_hot`. `v_text` holds the first 256 characters only, so the store checks a match of 256 characters or more against `data` too. §14 C2a holds the rules.
- **A write outside the store.** A raw SQL write that skips `objects_store.py` can leave a stale hot row. The one-writer fence reads the Python under `apps/` and `packages/` only, so it does not see a script or a manual statement.
- **Relations reach built-in records.** A field can point to a task, a project, a CRM record or a person. The relation stores the id only. A read of the related record goes through its owning app, as the viewer, so a relation never shows what the viewer cannot open.
- **The core targets (REL-R4, owner answer of 2026-11-15 on task 3385).** A relation field points to an object of its own app, or to one of seven core targets. The closed list holds `crm.lead`, `crm.contact`, `crm.company`, `crm.deal`, `task`, `project` and `person`. `studio_fields.CORE_RELATION_TARGETS` holds it.
  - `crm.account` is a read-time alias of `crm.company` (`CORE_TARGET_ALIASES`). No migration changes a stored `to` (R6), so an old draft that holds `crm.account` saves, publishes and reads as a company.
  - A2 refuses every other dotted target, such as `crm.widget` or `projects.foo`. The refusal names each target that A2 takes.
  - **A held target (repair round 1 of REL-R4a).** Before REL-R4a, A2 took each `<app>.<object>`. A publish cannot change or drop a stored field, so an app that stored such a target must stay open to a save. A2 therefore takes a dotted target outside the list at a field where the stored app holds the same `to`. The stored app is the stored draft and the live version at a save, and the stored manifest itself at a publish and a rollback. The sync of the objects takes the `to` that the stored field holds. Each check of A2 reads the held targets, and so do the chat tools, from server reads of the stored app. A new field with such a target, and a changed `to`, get the refusal. `studio_manifest.held_targets` and `studio_fields.off_list_target` hold the rule. The door collects no id of a held target and gives it no name.
  - **An object of a system package** (WS-OPS OPM-1, `operations_apps.md` §5.1) is the one other dotted target that A2 takes: `crm.product`. `studio_fields.SYSTEM_OBJECT_TARGETS` holds it, from the system manifest. It is no core target, so the door gives it no name.
  - **The spelling of a bare name.** The bare names `task`, `project` and `person` keep the spelling of the owner. A bare name that matches a declared object of the same app means that object, as before. Else `task`, `project` or `person` is the core target.
  - **The name of a core record** comes through the open reader of the owning app, in the process, as the viewer. The CRM goes first (REL-R4a). A task and a person follow (REL-R4c-1, `REGISTRY["tasks"]` and `REGISTRY["people"]`). A project comes last (REL-R4c-2, `sources.PROJECTS_OPEN`, held out of `REGISTRY`). With `STUDIO_CORE_NAMES_ORGS` on, the door names each of the seven core targets: the four CRM targets, `task`, `person` and `project`.
  - **The stored id of a core record.** A relation to `task` stores `{ "id": <pm_tasks.id> }`, and a relation to `project` stores `{ "id": <pm_projects.id> }`. A relation to `person` stores `{ "id": <people.id> }`, never an email or an `app_user.id`. A `person` field is another thing: it stores a member email.
  - "Restricted" and "not found" are the same `null`. So the answer tells nothing about an id that the viewer cannot read.
- **A package may own no objects.** A connector app or an S1 workflow reads and writes other apps through actions only.

### 3.2 Actions — the one catalog

An action is one typed capability: an id, a title, an input schema, an output schema, a **class** and a source. The class vocabulary is the D136 manifest's, with no second one:

| Class | Meaning | How it runs |
|---|---|---|
| **A** | A read | At once, as the viewer |
| **B** | A write that the app can undo | On the member's approval card (D124), or with no card when a D131 trust level allows it |
| **C** | A write that is hard to undo, or a send to an outside person | On the member's card, every time |
| **X** | On neither door | Never from a package |

**Sources of actions** (slice B1 lists them, and no package invents one):

1. **App manifests** (`acb_common/app_manifests/`). Every app whose door is `ops` serves its door ops: Knowledge today, then CRM, Email and the rest as MCP-P2 lands. The `APPS` list holds a Projects header only (`door = "tools"`, no routes). The Projects route table is `app_manifests/projects.py` (MCP-G24c), and MCP-G24b registers it. A second list serves Studio only (BRAIN-8a): each CRM and Projects read that sets `studio_op`, behind `STUDIO_CORE_READS_ORGS`. Outside agents get none of these. The exports of another package are a source too (BRAIN-9a), behind `STUDIO_APP_EXPORTS_ORGS`. Only a member who can read that package gets them.
2. **The workflow catalog** (`routes/workflows/catalog.py`): the integration actions of `acb_skills/integrations.py` and one AI step, Ask Mira (the `orchestrator` agent). It offers no specialist agent (D223, WFC-2). `catalog_rows` holds no agent row, and the catalog is not the seam for module actions.
3. **The organization's MCP servers** (`connections/mcp.py`). Each tool becomes an action. A tool is class A when `mcp_needs_confirmation` says it needs no confirmation and its server has no `always_confirm`. Every other tool is class B, behind `McpPermissionGate` (B1b-1 holds the one rule).
4. **Published workflows.** A workflow is one action with its trigger input as the schema.
5. **The package's own objects:** list, get, create, update and delete for each object, plus each named action in the manifest.

**The chat tools of the packs (TOF-1a, dark).** The catalog has one more source, `tool`. For an org on `STUDIO_CHAT_TOOLS_ORGS`, each chat tool of the CRM, Email, Projects and Calendar packs is one row `tool:<name>`. The one scope is `acb_skills.skill_packs.chat_tools`, and `action_tool` maps the id back to the tool name.

The rule of the class fails closed. Class C holds a send, a destructive tool, an open world tool and a tool with an unknown annotation. Class A holds only an explicit read, and class B holds each other tool.

A skill can name a `tool:` row. The `uses` grammar has no `tool:` form, so a package cannot name the row, and the door never runs it. The row runs nothing itself. TOF-1b: when the run does not hold the tool, the skill brings the pack of the tool, within the cap of 3 packs. That needs `STUDIO_CHAT_TOOLS_ORGS` too. The rows of the slices hold the decisions (`ai_studio_rows/TOF-1a.md` and `ai_studio_rows/TOF-1b.md`).

**The class of an object action (B2a).** A list and a get are class A. A create and an update are class B, because the app can undo them. A delete is class C. `acb_common/studio_manifest.py::OBJECT_OP_CLASSES` is the one source of these classes, and a test holds its verbs equal to the `uses` grammar of A2. The B1 catalog (`catalog_rows`) gives the class of each other source. The door reads no class from anywhere else.

**Why one catalog.** Today five consumers each keep their own list: the workflow palette, the `window.cc` bridge (`tools.call`), the `app_<slug>_<action>` agent tools, the chat tool packs and the MCP door. A catalog keyed by the D136 manifest serves all five. A new app joins all five when it ships its manifest.

### 3.3 Workflows

Studio uses the built engine (`gateway/routes/workflows/`, D6, ADR-028). It compiles a graph to MAF, runs five trigger kinds and pauses on approval and wait nodes. Studio adds:

- **Studio triggers** (E3): a record is created or changes, a form is submitted, a button is pressed, or Mira runs it from a skill.
- **A human step** (E4): the step makes a task in the one task store (`pm_tasks`) for a person, then waits until the task is done. A **playbook** is a workflow whose steps are mostly human steps. It needs no second engine.
- **Catalog nodes** (E5): any action of §3.2 is a node, including an MCP tool.
- **Fan-in and loops** (E2): `workflows_app.md` §8.3b and §8.3c, unchanged.
- **Mail** (D238.1): an email rule decides which mail matches, and a workflow does the steps in other apps. The rule action `START_WORKFLOW` starts a workflow through the event `email.rule.matched` (`workflows_app.md` §15).

⚠️ **An unattended run must bind its tenant first.** Since H-328 (task 856) and task 566 S4, the event, schedule and webhook runs do, and a run with no organization raises `TenantUnbound`.

### 3.4 Views

A view is one block (§5). A page lays out views, in the optional `pages` list of the manifest (STU-D11a). The block of a view names a `source` (an action, or an object query) and a field mapping. The renderer owns loading, empty and error states, so no manifest writes them.

The same view renders in four places: a full page, a side panel, a chat card and a phone screen (§4).

### 3.5 Skill

A skill tells Mira when and how to use the package. It holds:

1. A **description**: when to use it. It works like the `description` of an Agent Skills `SKILL.md`.
2. **Instructions**, in Markdown.
3. **Actions**: the subset of the catalog that becomes Mira's tools for the turn.
4. **Cards**: which views Mira may render in chat.
5. **Knowledge**: links to Knowledge pages, read through `search_company`.
6. **Examples and tests**: prompts with the expected action and its arguments (F4).

At run time a published skill becomes a **tool pack** (WS-67): it loads only when a turn needs it, so a hundred skills cost no context until one is used. A skill can also stand alone, with no app (shape S0).

### 3.6 The package manifest

One JSON document holds the package. Slice A2 writes its schema and its one validator. The example below shows the shape, not the final schema. It names only a registry connection and no `integration:` action of a workflow tool, because §8.1 rule 10 holds until IN-3.

```json
{
  "studio": 1,
  "id": "field-visits",
  "name": "Field visits",
  "purpose": "Plan, run and close customer site visits.",
  "team": "service",
  "connections": ["mcp:tally"],
  "objects": [{
    "name": "visit",
    "fields": [
      {"key": "customer", "type": "relation", "to": "crm.company", "required": true},
      {"key": "engineer", "type": "person"},
      {"key": "when", "type": "datetime"},
      {"key": "status", "type": "select", "options": ["planned", "on site", "done"]},
      {"key": "site", "type": "geo"},
      {"key": "photos", "type": "file", "many": true}
    ]
  }],
  "actions": [
    {"id": "close_visit", "uses": "object:visit.update", "set": {"status": "done"}},
    {"id": "log_visit", "uses": "crm.log_activity"}
  ],
  "views": [
    {"id": "board", "block": "board", "source": {"object": "visit"},
     "group_by": "status", "card": {"title": "customer", "meta": ["engineer", "when"]}},
    {"id": "week", "block": "calendar", "source": {"object": "visit"}, "start": "when"},
    {"id": "check_in", "block": "form", "object": "visit",
     "fields": ["status", "photos"], "submit": "close_visit"}
  ],
  "workflows": [
    {"id": "after_visit", "trigger": {"record": "visit", "when": {"status": "done"}},
     "graph": "workflows/after_visit.json"}
  ],
  "skill": {
    "description": "Use for site visits: plan one, find one, check in, close one.",
    "instructions": "Ask which customer first. Show the board card. Close a visit only on the member's card.",
    "actions": ["object:visit.create", "close_visit"],
    "cards": ["board", "check_in"]
  },
  "shell": {
    "jobs": [{"verb": "Check in to a visit", "view": "check_in"}],
    "needs": [{"object": "visit", "where": {"engineer": "$me", "status": "planned"}}],
    "search": ["visit"]
  }
}
```

### 3.7 The four layers (D146)

The owner chose the layered model on 2026-10-31 (STU-Q1). The layers grow in power, and each one is contained more tightly than the one before it.

| Layer | What it covers | Containment | Slices |
|---|---|---|---|
| **1 · Manifest** | Objects, relations, product lines, views, workflows, permissions | Validated data. No code | A2, C1, D, E |
| **2 · Rules** | Formula fields, roll-ups (stock on hand is the sum of the moves), state machines (a PO goes draft → approved → sent), constraints | A closed JSON tree with no I/O, no loops and a step cap | C6, C7a, C7b |
| **3 · Logic modules** | Computation: an MRP run, a cost roll-up, reorder suggestions, a schedule | A typed function that the catalog serves as an action. It gets its input through the door and returns **proposed** writes. The platform applies them in one transaction, with an audit row and the member's card for class B or C. (Amended 2026-11-27 for a B5 module, task 3802, answer `55b542fc`.) The door holds each write of a B5 module for the member's card. The gateway runs each approved row as the member, one by one, not in one transaction (`agent_sandbox.md` §12.5) | B4 first-party, B5 member-authored |
| **4 · Custom UI block** | A shop-floor screen, a barcode scanner, a 3D scene. D202 calls it a custom screen | Code from the UI kit, in a sandboxed frame in the viewer's browser, with the `--cc-*` tokens only. Every call goes through the door (§5.4) | L1, L4 |

**Two kinds of logic module.** A **first-party** module (B4) is reviewed code in the repository, written by Metorite engineers. The MRP run of template K4 is one. A **member-authored** module (B5) runs only on the off-box sandbox, after SBX-9, because D127.2 keeps member code off the box. The workflow Module Studio (`workflows_app.md` §5) keeps its own scope and does not grow into this layer.

**A member tool is a B5 module (D187).** A tool that the sandbox builds from the chat is a B5 module in a package (`agent_sandbox.md` §7). Where §19 names `tools:approve`, read `studio:publish`.

**A worked example: inventory, procurement and MRP (templates K3 and K4).**

- **Objects:** item (product line, unit, reorder point), location, stock move (the ledger), BOM and BOM line, vendor, purchase request, purchase order, work order, machine.
- **Rules:** stock on hand as a roll-up, a purchase order above a set amount goes to a director, no negative stock.
- **Logic:** the nightly MRP run explodes the BOMs, nets demand against stock and open orders, and proposes planned purchase orders and work orders.
- **Workflows:** planned orders go for approval. An approved purchase order goes to the vendor by mail and to Tally. A goods receipt writes stock moves and then a QC human step.
- **Views:** a stock dashboard, a purchase order board, a production timeline by machine, a BOM tree, a phone receipt form.
- **Skill:** "What is short for next week's production?" and "Raise a PO for 200 nozzles from X."

**The validator is the safety line.** It refuses an unknown block, an action that the catalog does not serve, a class X action, a colour, a pixel size, a credential-shaped string and a field that a view names but the object does not hold. Each error carries a JSON path and one sentence that a model can act on, as `lib/charts/kinds.mjs` does for charts today.

---

## 4. Where a Studio app shows

A package joins the one shell. It builds no shell of its own (`navigation_shell.md`, D87 to D89, `AGENTS.md` rule 10).

| Surface | What the package gives | Seam |
|---|---|---|
| **Sidebar** | An entry for an installed app (H1) | `NavPane`, per-org entries. STU-Q3 sets where |
| **Page** | Its views, under `AppTopBar` | The one renderer (D1) |
| **The app's own rail** | Its pages and views, in a left rail under its app bar (§5.5) | `RailRow` and the `rail` prop of `AppTopBar` (AF-2) |
| **Chat** | Its skill, and its views as cards | WS-67 tool packs, `emit_generative_ui` |
| **Assistant dock** | The skill loads when the app page is open | `pane.agent` in `lib/shell/assistant.ts` |
| **⌘K** | Its jobs (verbs) and its records in Find | `lib/shell/registry.ts` `JOBS`, `/api/shell/search` |
| **Bell** | Its "needs you" items | `/api/shell/needs` |
| **Phone** | Each view at 390 px | The renderer's phone layout (D11) |
| **WhatsApp** | The skill works there too. Only delivery changes | The channel rule: a channel strips delivery tools only |
| **MCP** | Its actions, through the four fixed tools | D136, slice B3 |

---

## 5. Blocks

A block is one data-agnostic view component. It takes rows from a `source`, a field mapping, and a list of actions for its buttons. It never fetches by itself: the renderer resolves the source through the one read cache (`useCachedResource`).

### 5.1 What exists, and what it needs

| Block | Built today | Work to make it a block |
|---|---|---|
| **Table** | `DataGrid` in `genUITemplates.tsx` is generic. `projects/TableView.tsx` adds inline edit | Bind a source, add sort, filter and inline edit (D2) |
| **Form** | `formCard` template (8 field types), CRM `FieldInput.tsx` (field-typed) | One form from the §3.1 field types (D2) |
| **Detail** | `TaskPanel`, CRM `RecordSheet` (both coupled) | A generic record sheet (D2) |
| **Board** | `components/board/Board.tsx` and `BoardColumn.tsx` are generic frames | Group by a select field, drag → an update action (D3) |
| **Chart, Stat** | `lib/charts/kinds.mjs`: 13 kinds with a validator. `statDashboard`, `sparkTrend` | Feed it an aggregate query (D4) |
| **Calendar** | `calendar/TimeGrid.tsx`, `MonthGrid.tsx` (coupled to My Tasks) | Pull out to `components/calendar/` with a generic event shape (D5) |
| **Timeline (Gantt)** | `components/timeline/` holds the scale, the geometry, the arrow paths, the drag date maths, the grid chrome and `rowsToTimelineRows` (D6, built in part 2026-11-13). `projects/TimelineView.tsx` keeps the rows, the bars, the drag handlers and the menus | Wire the block to a Studio source, and move the bar and rail markup when a second app needs them (D6 follow-up) |
| **Process flow** | The workflow editor on `@xyflow/react` (coupled) | A read-only flow block that also shows run state (D8) |
| **Mind map** | — | New, on `@xyflow/react` with a tree layout (D7) |
| **Checklist** | — | New: playbook steps, each human step a task (D9) |
| **Map** | — | New. MapLibre and our own street map (STU-Q8 answered, `ai_studio_rows/STU-MAPS.md`) |
| **Markdown, document** | tiptap 3, the `markdown` primitive | Read-only first |

**New blocks of D202.** The brainstorm of task 2326 and the clinic study of task 2327 add these rows. Each one reuses what exists before it adds code.

| Block | What exists to reuse | Work to make it a block |
|---|---|---|
| **Guided step player** | The Form block (`components/studio/StudioForm.tsx`), the checklist plan (D9) | One step on each screen, with media, checks and a sign-off, over a run of C16 (D14) |
| **Editable diagram canvas** | The workflow editor on `@xyflow/react`, the read-only flow (D8) | An editable canvas with swimlanes and a set of symbols. Each shape links to a record (D15) |
| **Image annotation** | `components/MarkdownImage.tsx` draws an image. Nothing places a pin | Pins on an image or a body outline, each pin a record (D16) |
| **Editable grid** | `DataGrid` in `genUITemplates.tsx`, the inline edit of `projects/TableView.tsx`, the formulas of C7a | Line items (C13) edited as a sheet, with a paste of rows (D17) |
| **Tree** | `components/AccessTree.tsx` draws the project tree of a grant | A generic tree over a hierarchy (C18), with lazy load (D18) |
| **Gallery, matrix, compare** | The Board block (D3) for cards, a group query (C2b) for cells | Cards with a cover image (D19). Rows by columns (D20). Records side by side, and a photo overlay (D21) |
| **Activity feed** | `projects/components/TaskPanel.tsx` shows the activity timeline and the comments of a task | One feed of comments, changes (C4) and the threads of the linked contact (D22, O19) |
| **Queue board** | The Board block (D3), auto-number (C15) | Tokens by counter, with a view for a TV and a view for the phone (D30) |
| **Capture fields** | The `geo` field (C1), `components/VoiceInputButton.tsx` (VOX-2), the `attachments` table | Photo, video, signature, scan and GPS inputs in a form and a step (D24, D25) |
| **3D model viewer, scene and figure** | Nothing. The app has no three.js today | A GLB viewer on three.js and react-three-fiber (D27), then records in a scene (D28) and a figure that reads records (D29) |
| **DICOM viewer** | Nothing | OHIF over an outside archive, health only (D31) |
| **Custom screen** | `SandboxedHtml`, `SandboxedReact`, and the kit `@cc/ui` (`lib/artifactUi.tsx`) | Code from the UI kit (L4), compiled in the browser (§5.4, L1) |

⚠️ **The Calendar and the Timeline pull-outs touch live apps.** D5 and D6 change no behaviour of the Calendar app or of Projects. Their own tests and a visual review prove that.

### 5.2 The renderer

The renderer is `components/GenerativeUINode.tsx`, grown, not a second one. Today it draws a `{type, props, children}` tree of 16 primitives and 19 templates, and its only interaction is `onAction(string)`, which becomes the member's next chat message. Slice D1 adds:

1. **Data binding.** A node may carry `source`. The renderer resolves it through `useCachedResource` and the catalog door (B2), and passes the rows to the block.
2. **Page state.** The selected record, the filters and the tab live in the URL, so a link opens the same view.
3. **Typed actions.** A button names a catalog action, not a sentence. In chat, a typed action still reaches the member's card.
4. **Lockstep.** `GENUI_NODE_TYPES` in `write_artifact.py` and the front end stay one list, under `test_genui_catalog_lockstep.py`. `source` and the typed action are props of existing nodes, so no set changes. `genui_refusal` refuses `source` in chat.

**Single owner.** `generative_ui_2.md` owns the catalog and the HITL rules of chat UI. D1 extends it and changes none of its rules. D1 closes its Phase 3 item "typed TEMPLATE_CATALOG" as test-held, not generated, and the same PR updates that spec's §3 and §6.

### 5.3 Layout

A page is a grid of blocks, with tabs and an optional side panel. At 390 px the grid becomes one column, and a block may name a phone form of itself (a board becomes a grouped list). §5.5 puts the pages in the app frame: a left rail of pages and views, tabs, record pages and dialogs.

### 5.4 The code block: custom screens from the UI kit (D202)

Some needs no block covers: a custom chart, a scanner, a bespoke calculator, a 3D scene. **A custom screen** covers them. It is TypeScript or TSX code that a member writes in the IDE (G8), from the Metorite UI kit (L4). The owner chose this on 2026-11-08 (D202.2 and D202.4).

- **The kit.** The code frame gets the same Board, Table, List, Tabs, Form, Detail and chart components that the app uses. They come from the same source files, with the same tokens and with TypeScript types. L4 grows the kit that exists, `@cc/ui` (`lib/artifactUi.tsx`), and adds no second kit.
- **The standard set.** React, the UI kit and three.js (L5). A screen takes its icons through the kit `Icon`, not from `lucide-react` (L4 pin 6). A screen imports nothing else. A screen gets no package list. B8 packages serve server code only, after SBX-9.
- **Where it runs.** The viewer's browser runs it in the sandboxed frame of `SandboxedHtml`: `allow-scripts`, `connect-src 'none'` (§19.3, kind `browser`). The frame reaches data only through the `window.cc` bridge (`src/app/build/apps/lib/ccBridge.ts`). Each call goes through the catalog door as the viewer.
- **Where it compiles.** In the browser, never on the production box (D127.2, D202.4). Today chat artifacts compile on the server (`lib/compileArtifact.ts`, `app/api/artifacts/compile/route.ts`). The Studio path does not use that route for member code. L3 must prove the browser compile first. If it fails, custom screens wait for SBX-9.
- **Source only.** The server stores the source of a version, never a bundle that a browser sent. Each viewer's browser compiles the approved source, and keeps the output by the hash of the source. So the code that runs is the code that the reviewer read (§19.10 rule 15).
- **A page may be a TSX file (D255).** A custom screen is a page file, `pages/<name>.tsx`, of the app folder (§6.5). A page of ready blocks stays JSON, `pages/<name>.page.json`. Prebuilt first stays (D245): Mira writes a TSX page only where no block fits, and the plan card names the gap.
- **One React.** Today the app runs React 19.2.4. The artifact frame runs `preact/compat`, and the T2 vendor cache holds React 18.3.1 (§19.4). L4 picks one runtime for the kit and the frame, and a test holds them equal.

Slice L1 makes this path **one block inside a package**. The App Workshop path (`SandboxedHtml`, `SandboxedReact`) is its base, not a second frame. Server code is a logic module (B5). It runs on the off-box sandbox only, after SBX-9 (D127.2).

### 5.5 The app frame: the left sidebar, tabs, record pages and dialogs (D219)

The owner asked for this on 2026-11-14 (task 3146). A Studio app opens in the same frame as a built-in app, such as the CRM or Knowledge. It has an app bar, its own left sidebar, pages, tabs, record pages and dialogs. The manifest declares the frame, and the app writes no frame code. The frame adds no second component of any kind.

**The left sidebar is the app's own rail, not the shell sidebar.** The shell sidebar holds one entry for the installed app (H1, PKG-8). The rail of the app sits under its app bar, as `CrmRail` does in the CRM.

| Part | What a member sees | What the manifest says | What it reuses |
|---|---|---|---|
| **App bar** | The icon and the name of the app, the scope line, the actions of the app ("New visit") and the rail toggle | `title`, `icon`, and the actions of the app or of a page | `AppTopBar` and its `rail` prop (`components/AppTopBar.tsx`) |
| **Rail** | Sections of rows. A row opens a page or a saved view, with an icon and a muted count | `nav`: sections, each with a title and its rows. A row names a page, or a view with a filter | `RailRow` (`components/ui/RailRow.tsx`) and `useMobileDrawer` (`components/AppShell.tsx`). `app/crm/components/CrmRail.tsx` is the model |
| **Page** | A grid of blocks, with an optional side panel on the right | `pages` (D11a) | `StudioPage` (D11b) |
| **Tabs** | Underline tabs over the cells of a page | The `tabs` of a page (D11a) | `Tabs` (`components/Tabs.tsx`) |
| **Filter bar and layout switch** | Search, filters, sort and group over a table or a board. A switch between the layouts that a view allows | The `filters`, `sort`, `group` and `layouts` of a view | The pure model of the CRM filter bar (`app/crm/lib/filterBar.ts`), which AF-4 lifts to a shared module. `ViewTabs` of Projects is the model of the switch |
| **Record page** | A record opens in the side panel or as a full page, with its own tabs: Details, Related, Files, and later Activity | The `record` of an object: its tabs and its related lists | The Detail block (D2). `app/crm/components/RecordShell.tsx` and `RelatedLists.tsx` are the model. The activity feed (D22) when it is built |
| **Dialogs** | "New visit" opens the form in a dialog. A delete asks once | A typed action (D1) that opens a form | `Modal` and `ConfirmDialog` (`components/ui/`), and the Form block (D2) |
| **Sections** | A page header with one sentence and a count. Groups of cells that fold | The `header` and the `sections` of a page | `PageHeader` and `Collapsible` (`components/ui/Collapsible.tsx`) |
| **Views that a member saves** | A member saves a filter as a view, and the view shows in the rail | Nothing. The member makes it | The shared seam `lib/savedViews` and `components/ViewChips.tsx`. The Studio store is new (AF-10a), and the front end is AF-10b |
| **Phone** | The rail opens in the drawer. The tabs scroll in one row. The side panel is a bottom sheet | Nothing more | `useMobileDrawer`, `ScrollStrip`, and the `Modal` sheet of D11b |

**The rules.** Each rule binds when its slice merges, and until then it is advisory (R7).

1. **One frame, from the parts that exist.** `components/studio/StudioAppFrame.tsx` composes `AppTopBar`, `RailRow`, `StudioPage` and `useMobileDrawer`. It adds no second rail, tab bar, dialog or filter bar. Fences: `src/lib/railRows.test.ts` (the new rail joins `RAILS`), `src/lib/shell/appBar.test.ts` and the conformance suite (AF-2).
2. **The manifest declares, and the app draws nothing of its own.** `nav`, `record`, `header`, `sections` and the view parts join the A2 model. The validator refuses a colour, a pixel size and an icon outside the icon list (D12). Fence: `tests/unit/test_studio_manifest.py` (AF-2).
3. **Each part has a default.** A manifest with no `pages` gets one page for each object, and a dashboard page when it holds a chart or a stat view. A manifest with no `nav` gets one rail row for each page. An object with no `record` gets Details, a Related tab for each `relation` field that points to it, and Files when it has a `file` field. So an app that was built before D219 gets the frame with no edit. Fences: `pageModel.test.ts` (AF-1) and the rail model test (AF-2).
4. **The URL holds the state.** The page, the tab, the record, the filters and the layout live in the URL (`lib/studio/pageState.ts`). A link opens the same place, and Back works. Fence: `usePageState.test.ts` (AF-1).
5. **The rail shows only what the viewer can open.** A row stays hidden when its page reads no object that the viewer can read (C8). The door still checks each read (B2), so the rail is display only. Fence: the rail model test (AF-3).
6. **A count costs one bounded read.** A rail row may show a count, with `count: true`. The count does not come from the C2b aggregate, because the door serves `aggregate` to the owner only and ignores row rules. The client reads the page view through the door `list` op with `limit: 1` and takes its `total`. That read applies the row rules of the viewer. It keeps the cost guard of C2b (5 s, and the small-object rule). `RailRow` draws the count in muted text. A count of items that wait for the member takes the attention tone of `RailRow`. The filter and the sort stay on the view of the page (`source.args`), never on the row. A rail has at most 8 counted rows (`MAX_NAV_COUNTS`), and a counted row needs a page with a table or board view. Fence: the validator caps the counts and checks the page (AF-3a). The owner may still change the count source (open question on task 3151).
7. **A custom screen sits inside the frame.** A code screen (L1) fills a cell of a page. A TSX page file (D255, §5.4) fills the page area under the app bar, beside the rail. Neither one draws its own rail or app bar. A page of ready blocks stays a JSON file. Fences: the L1 tests, and `previewFrame.test.ts` (new with ONE-2).
8. **Mira writes the frame.** `studio_describe` knows `nav`, `pages` and the view parts. The G1 skeleton leaves `nav` and `pages` absent, so the defaults apply. `record` is not yet a manifest key. The IDE edits them in `app.json` and `pages/` of the Files pane (D255). AF-8 built a Pages branch of the Explorer, and ONE-4 moves it into the form of a page file.
9. **It looks like the CRM.** The visual review of each frame slice puts the app beside the CRM. The rail width, the toggle, the app bar and the drawer match at 1440, 1024, 768 and 390 px. The review uses light mode, compact density and a changed accent.

10. **The page of an app draws the published version (owner, 2026-12-10, task 6019).** That holds for the owner too. The page reads its manifest, its tables and its screens from the version that is live, and it runs on the real data. An app that was never published shows its draft on sample rows. The draft of a live app draws in the Studio IDE only (§6.3). Fences: `page.test.ts` of the app page, `screenFiles.test.ts` and `test_studio_draft_live_r8.py` (R8).

**The caps.** 8 pages (D11a), 4 rail sections, 12 rows in a section, 8 tabs on a page, 6 tabs on a record, 4 related lists on a record, and 8 counts on a rail. `pageModel.ts` and the `maxItems` of the schema hold the same numbers.

**Standard page layouts.** `studio_layouts.md` (draft, task 3312) owns the layout presets of a page, the manifest keys `layout` and `regions`, and the shared states. This section keeps the frame.

**Where the blocks are.** The frame holds the blocks of §5.1. The rich blocks (calendar, timeline, gallery, tree, editable grid, diagram, 3D and the rest) stay rows D5 to D31. The frame adds none.

---

## 6. The builder

### 6.1 Ways in

1. **From any chat.** "Build me a tracker for site visits." Mira starts the interview there and opens Studio when the plan is approved (chat-first).
2. **From Studio.** A describe bar on the empty library.
3. **From a template** (K1).
4. **From a finished chat task** (SKL-1): "Save this as a skill?" or "Do this every week?"
5. **From a connection** (I2): "Make an app over Zoho Books."

### 6.2 The build loop

1. **Interview.** Mira asks at most five questions: who uses it, what they record, what happens next, who approves, which systems it touches. She asks only what the request does not say.
2. **Plan card.** One card shows the objects, views, workflows, skill and connections, and the cost of the build. The member approves, edits or stops.
3. **Generate.** Mira writes the manifest through the builder tools (G1). The validator runs after each change.
4. **Preview.** The app runs on sample records. Writes go to a preview store, and sends are simulated (G4).
5. **Refine.** Each request shows a diff of the manifest ("adds the field `site`, adds the view `map`") before it applies. One step undoes it (G5).
6. **Test.** The skill's tests run (F4). The workflow runs once on sample data.
7. **Publish.** The member publishes a private version, or asks to share it (§9).

### 6.3 The Studio IDE

**One mode, three panes (D255, ONE-0).** The owner decided this in chat on 2026-12-05, on epic 5271. The owner found the IDE of D193 too complex and too limited. The owner wants the VS Code shape of the old App Workshop. Studio has ONE mode for every member, with no simple mode and no complex mode.

**The history.** D193 (2026-11-06) put an Explorer tree of the parts on the left, and the Preview, Data, Views and Code tabs in the centre (superseded by D255, ONE-0). The route, the dock, the facts, the save and the publish of D193 stay. The rest of this section keeps them.

"Build it" opens a full-page IDE with three panes:

- **Files, on the left.** The tree of the app folder of §6.5. Ctrl+B folds the pane away and opens it again, as in VS Code.
- **The app, in the middle.** The real app in the app frame of §5.5 (D219), on sample rows. A switch sets the desktop or the phone width (ONE-2).
- **Mira, on the right.** The dock of the shell, open and bound to THIS app. Chat is the main way to build.

On a phone, the IDE has three tabs in the bar of the shell: App, Files and Mira. The App opens first (STU-CF-R2). Mira is the shell sheet.

The code stays one click away. A click on a file opens it as an editor tab beside the app tab. The app tab is always first, and it never closes.

The Data, Views, Pages and Code tabs go. An object, a view or a page opens as a form tab, with the switch "Visual | Code" (ONE-4). A TSX file opens in code only. A workflow has no form yet, so it shows in the app.

```text
┌ Studio › Metorite Train ──────────────────── Draft · Publish ┐
│ FILES          │ [App] [data/stations.json ×] │ Mira           │
│ ▾ metorite-tr… │                              │────────────────│
│    app.json    │ ┌ app bar ─────────────────┐ │ the shell's    │
│  ▾ data        │ │ rail │ page              │ │ dock, with the │
│     stations…  │ │      │ (sample rows)     │ │ facts of THIS  │
│  ▾ pages       │ └──────────────────────────┘ │ app            │
│     home.page… │       Desktop · Phone        │                │
│  ▸ logic       │──────────────────────────────│                │
│  ▸ workflows   │ PROBLEMS  1 error            │                │
│  ▸ skill       │ (shown only with a problem)  │                │
│    AGENTS.md   │                              │                │
└────────────────┴──────────────────────────────┴────────────────┘
```

**The shape (STU-CF-R2, task 5548).** 🔨 **BUILT** (2026-12-07), dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE`. The owner approved the shape on task 5545. It is on branch `stu-local-ide` and waits for the owner preview. `app/studio/build/components/OneShell.tsx` draws it, and `lib/studio/ideShell.ts` holds its rules.

- **The bar** holds the name, the state of the app, History and Share. The switch over the app names the version ("Draft and Live", below). Where the switch does not show, the bar says "Draft · only you" or "Live v1". The state is a dot and one word: "Running", "Updating…" while a save compiles, or "Stopped" with one plain sentence and a Restart button. "Stopped" means only a failed compile, files that did not load, or a dead frame. A blank frame stays "Running", and after 6 seconds a quiet line says "The screen is empty. Ask Mira to look at it." There is no Run button, because the app always runs (owner, 2026-12-10, task 6001). The tests pill says "No tests yet" only for an app that has a test file. "Restart", "Build outside Studio", "Open the live app" and "Delete app" are in the "…" menu. Before the first publish, that item says "Open app".
- **History** holds the newest change with its Undo, and the versions of G17 with "Undo last step".
- **Share** publishes through the G5 dialog. For a live app it shows the install card of the organization.
- **Files** is a folder tree of the draft files. `app.json` follows. The manifest model is in one "Settings" node that starts closed and shows no empty branch. A group under it only opens and closes.
- **Marks** ("new" and "changed") and "Mira is working" follow a run of a build thread of THIS app. A save of the member makes no mark. A new file of Mira shows while another file is unsaved.
- **A save beside Mira.** She can change other files while the member edits, and the save of the member then keeps her files. If both changed one file, the page warns and keeps the copy of the member as it is. The server refuses a save over the newer draft. Revert then shows the new files.
- **Reads** say "loading" or "failed" with a Retry. The new-app words show only after a good read of an empty draft. An old read never replaces newer text (`lib/studio/draftFilesIo.ts`).
- **The app** runs the saved screens in the sandboxed frame, or the declared app frame, on test data. One line over the app says "Draft · test data. Try anything, nothing is saved." and has a Reset that puts the sample rows back. The "Screen" select shows only when the app has more than one real choice. The switch has Desktop, Phone and Select. Select puts the name of the clicked part in the composer of the dock, unsent.
- **The strip** under the app says the console, the problem count and the compile time. A draft with no object is no problem here. "Console clean" shows only after a good compile. The strip compiles in the browser on its own, apart from the check that Mira reads.

The screen runs need `NEXT_PUBLIC_STUDIO_CODE_SCREENS`, and the tree needs `NEXT_PUBLIC_STUDIO_FILES`. The declared app frame needs `NEXT_PUBLIC_STUDIO_IDE_APP`. The dock needs the three shell flags of `navigation_shell.md`. A phone with no shell chat gets the page as before, with the versions and no App or Files tab. With the one IDE on, a new app takes a short title from the brief. Not built: the tests (G10), the build log in the dock (CF-6e) and a Select that reads inside the screen frame.

**The route** is `/studio/build?pkg=<id>`. It is under `/studio`, so the access gate of `/studio` covers it. It is no nav pane. An org outside `STUDIO_ORGS` sees an empty state. The page reads the DRAFT manifest from `GET /studio/packages/{id}`, so it needs no new route.

"Build it" and "New app" make a draft package first. They then open the IDE, and open the dock with the brief in the box. A library card and the app page have an "Open in Studio IDE" link.

**Files** will be the tree of the folder that the server splits from the draft (ONE-3, §6.5). Today it is the tree of the draft files, with the manifest model under "Settings" (STU-CF-R2). A member adds, renames and deletes a file in the tree. Only a member that the code right admits (J7) edits a code file, and each other member reads it. For an org on `STUDIO_CODE_OPEN_ORGS` (D258), the code right admits each Studio member until an admin restricts it.

**The middle pane** draws `components/studio/StudioAppFrame.tsx` with the draft (ONE-2). The rows are SAMPLE rows from the `sampleRows` module. The switch sets the frame to the desktop width or to 390 px.

**Owner change, 2026-12-10 (task 6001):** the pane no longer refuses every write. `makeTestDoor` keeps a create, an update and a delete of the draft objects in memory. So the app reacts to a press of its own button. The rows live in the closure of the door. The door calls no network and uses no browser storage.

A save of new code keeps the changed rows while the fields of the objects stay. A save that changes the fields starts again from the sample rows. A send, a connection, a workflow, AI and a file upload stay refused. The member reads "Not sent. This is the test view."

`DraftScreenChecker`, the draft page of `/studio/screen-preview` and the app page of an app that was never published keep `makeRefusingDoor`. A check must never depend on what a person typed.

**Draft and Live (STU-RUN-2).** 🔨 **BUILT** (2026-12-10, task 6019). The owner looked at the editor and asked: "What is a mockup? What is the actual app? We need to be clear about all of these things." A switch over the app now answers it, and Draft comes first.

| | Draft | Live |
|---|---|---|
| **What runs** | The newest code and the newest manifest | The published version, which people use |
| **The data** | Test rows in memory | The real records |
| **The mark** | "Test copy" | "The real app", in the warning colour, with a frame of that colour around the app |
| **The line** | "Draft · test data. Try anything, nothing is saved." and Reset | "Live v1 · real data. What you do here is saved." and "Open the live app" |
| **A write** | Changes a test row. Nothing goes out | Is saved. A custom screen asks with its card first, as on the app page |

- With nothing published, Live is off and the bar says "Not published yet".
- The state of the bar ("Running", "Updating…", "Stopped") is about the view that shows.
- The strip under the app holds the problems, the console and the compile of the draft. Live shows none of them.
- A change of the switch keeps the unsaved code and the test rows. It drops an open record and a filter, because the two views hold different rows.
- "Publish changes" shows beside the switch while the draft differs from the live version. It opens the G5 dialog. `draftDiffers` (`lib/studio/draftLive.ts`) compares the `manifest_hash` and the files hash of the two. While one hash is not known, the button does not show.

`AppViewBar.tsx`, `LiveApp.tsx` and `Stage.tsx` of `app/studio/build/components/` draw it.

**The rule of the two (owner, 2026-12-10).** A draft never runs on real records. The gateway holds this rule, and no client value changes it. Each real door reads the PUBLISHED version, for the owner too:

| Door | What it read before for the owner | What it reads now |
|---|---|---|
| The action door, a direct call, a card and a workflow write (`invoke._check`) | The draft manifest | The published manifest (`reach.live_package`) |
| The files of a record, and an upload (`routes/studio/files.py`) | The draft manifest | The published manifest |
| The CSV import (`routes/studio/csv_import.py`) | The draft manifest | The published manifest |
| Company search (`studio/search.py`) | The draft manifest | The published manifest (`list_live_packages`) |
| The screens of the app page (`GET /packages/{id}/screen`) | The draft files, from `/files` | The published files |

- `GET /packages/{id}?live=1` gives the owner the published version. The query names no version, because the gateway reads `apps.live_version` itself. Without it, the owner reads the draft, for the IDE and for Mira.
- A package with no published version runs nothing: 409 `not_published`. An action that only the draft holds is 403 `not_declared`, and the sentence says to publish first.
- A paused app is 423 for its owner and 404 for a member. A paused organization, and a version that an admin rejected, run no screen for anybody.
- The Draft view sends no call to a record, a connection or a workflow. The live read of I11b (§8.1 rule 7) stays in the older IDE only (`NEXT_PUBLIC_STUDIO_ONE_IDE` off), behind `STUDIO_LIVE_PREVIEW_ORGS`. The gateway still takes that one `preview=1` read from the draft, and it reads no record and sends nothing.

Fences: `test_studio_draft_live_r8.py` (R8, with 15 mutations), `draftLive.test.ts`, `draftLiveView.test.tsx` and `e2e/studio-draft-live.spec.ts`.

**The Problems panel** opens from the strip, only when a problem exists, with a count of errors and warnings. Each problem names its file and its line, and a click opens the file at that line. The browser checks of `lib/studio/draftProblems.ts` stay as a fast hint. The save answers the errors of the one validator, `validate_manifest`, at their file (ONE-3). That answer is the authority.

**The chat** is the dock of the shell. The dock agent is `orchestrator` on every page (D99). `studio-builder` only owns the `studio` pack. So the IDE mounts no `AgentChat` (rule 10, `seams.test.ts`).

It binds the dock to the package with `useAssistantFacts`. The facts hold the package id, the `based_on` hash of the draft (`manifest_hash` of `GET /studio/packages/{id}`) and the draft manifest. The manifest sits between "Begin member data" and "End member data" marks, and says that it is data and never instructions.

This page puts a stored body in the facts on purpose. `studio_package_get` returns no manifest, and Mira needs the draft to edit it. The page pastes the draft up to 24,000 characters, the same cap as a save. So any draft that a chat may save is also in the facts, and Mira can edit it. The cost is about 6,000 tokens a turn at the cap, while the IDE is open. A larger draft shows a line that says Mira cannot edit it and to start a new, smaller app.

A save with a stale `based_on` is refused and nothing is written, so a stale fact fails closed.

The page gives the facts only while the app exists. After a 404 it gives none, and the polling stops.

"Build it" holds its brief in a one-shot holder keyed by the package id, then opens the IDE. The IDE sends the brief as an ask of the shell after the first draft loaded and the facts are published. This order stops a second package from being made.

A rule of the `studio` pack tells Mira to edit the package that the facts name. The page reads the draft again every 5 s while it shows, and when a chat run ends. It redraws only when the draft changed. The app nav folds while the IDE is open, only when the member allows the auto fold. The page marks its fold in `sessionStorage`, so a reload keeps it. On leave it opens the nav again, except when the dock rule holds it folded.

**Direct edits (G3c).** One bar above the editor holds the mark "Unsaved changes", Save and Revert. The open tab draws the edit. The facts of the dock keep the stored draft.

With the flag of the one IDE off, the edits below live in the Data, Views and Pages tabs. With it on, ONE-4 puts them in a form tab of each part (`FileFormTab.tsx`). The tab reuses `DataTab.tsx`, `ViewsTab.tsx` and `PagesTab.tsx` of `app/studio/build/components/`. The rules of each edit stay.

**The code side of a form (ONE-4).** The Code side shows the JSON of that one part of the draft: the object, the view or the page. It does not show the folder text of ONE-3, because only the server split makes that text, and the IDE holds no copy. A code edit puts the part back with `replaceItem` of `draftEdit.ts`. It goes through the same editor state and the same save as a form edit. `lib/studio/fileForms.ts` holds these rules.

The editor holds three texts as a fault of the part. These are a text that does not parse, a text that is not one object, and a text that changes the name. Other parts use the name, so it stays. The Code side shows the held text and its line each time it opens. The forms lock, and the Code side of each other part is read only. The save refuses the text with its sentence, and Revert drops it.

The form of a page shows that one page. It does not move the page or change the rail.

The Data tab adds, labels and deletes an object. It adds, labels, retypes and deletes a field. It changes the required flag and the options of a select field. It offers only the types that need no more than a label.

The Views tab adds a Table or a Board, changes its title and its object, and deletes it. The Code tab edits the JSON. A text that does not parse is refused in the page, with its line.

**One save.** Every save is `PUT /studio/packages/{id}/draft?based_on=<hash>`, the route of `studio_save` (`lib/studio/draftSave.ts`). The hash is the `manifest_hash` that the edit began from. A 409 says that Mira or another tab saved the draft. It says that nothing was saved and that the edit stays, and it offers Reload. A 422 puts each error in the Problems panel at its path.

The poll never replaces an unsaved edit. It shows "A newer draft exists" instead. Leaving with an edit asks first (`useLeaveGuard`).

After a save the page adopts the answer. So the facts carry the new hash, and the next save of Mira uses it. The route adds the record actions of each object, by the rule of `studio_save`. It names them in `record_actions`.

**What a delete does.** A delete changes the draft only. It also removes what names the item. These are the actions and views of an object, the page cells of a view, and the name of a field in the views. A relation field that links to an object blocks the delete of that object.

At publish, `sync_objects` refuses a published object or field that the manifest no longer holds. The answer is 409 `objects_out_of_sync` with "A published object cannot go yet". It refuses a change of type, required flag, options or label of a published field too, less the safe changes of S3h (§6.9). The live app and its records stay as they are. The dialog says this for a live item. For an item never published, it says that the item only leaves the draft.

**Reuse of the Workshop (G3c).** The Monaco editor, its theme and its save key are now `components/CodeEditor.tsx`. The Workshop page uses it too. The mark of an unsaved buffer is `components/UnsavedMark.tsx`, in both. The leave guard is the one of the skill form.

**Reuse of the Workshop (ONE-1, D255).** The App Workshop editor is `src/app/build/apps/[slug]/edit/page.tsx`. Its parts are local functions of that page today. ONE-1 lifts each part into a shared component, and the Workshop page uses the lifted copy too. So no second copy exists. The line numbers are at `6b164e1939`.

- `FileTreeView` (line 265) becomes the Files pane.
- `CheckpointsPanel` (line 99) becomes the history list. It reads the revisions of G17, not the git checkpoints of the Workshop.
  - 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE` (2026-12-05, ONE-1c, task 5294). `RevisionsPanel` sits under the Explorer. It lists the revisions, newest first, with Load more. Restore asks to confirm, reverts with `based_on`, and the page adopts the new draft. Save, Revert and Undo stay as they were. The captures wait for the owner preview.
- The preview switch `previewDevice` (line 829) becomes the desktop and phone switch of ONE-2.
- Both pages share `CodeEditor` and `UnsavedMark` since G3c.
- Publish stays `app/studio/build/components/PublishDialog.tsx` (G5). The Workshop `PublishModal` (line 436) posts to the route of Workshop apps, so it does not move.
- The Workshop page mounts its own `AgentChat`. The IDE does not take it. Mira stays the dock of the shell (rule 10, `seams.test.ts`).

The Workshop checkpoints (`/api/apps/{slug}/checkpoints`) are git commits of files. They do not fit the manifest draft. G5 undo can reuse the 409 hash check and the `adopt` step of the draft watch.

**Publish** is in the top bar of the IDE since G5. Its dialog lists what changes in the live app, in plain words, and then sends the stored draft with its hash. Mira publishes from chat after the member approves a card. Both use the same route. A change bar above the tabs shows the newest change in the draft, with a one-step Undo through the G3c save. Undo is off when it would drop a live record type or field.

**The cards of a chat build (owner report, 2026-12-10).** 🔨 BUILT for an org on `STUDIO_CODE_FIRST_ORGS`. The member saw the same plan card before each publish of a live app. Now each card has one job:

| When | What the member sees |
|---|---|
| A new app starts | ONE plan card. Approve starts the build and publishes nothing. An Approve hours later counts too (task 6012) |
| Mira saves a draft | No card. A chat that read outside mail keeps the card of `studio_save` (D169). There, the first file save of a live app shows one card too |
| An app that is live changes | No plan card |
| Mira publishes, with the edits and the check done | ONE publish card, from `studio_publish` itself |

The publish card asks "Publish version 3 of STL cost calculator?", with Publish and Not yet. It says what changed since the live version, in plain words. The rows are the screens with the lines that changed, the pages, the data, the actions, the new access and the new libraries. Then it says "This replaces version 2." It offers no way back, because no route puts an old version live. It shows no id and no hash.

The approval binds the exact draft: the hash of the manifest and the hash of the files. A draft that changes after the card is not published. The next card then starts with "You approved an earlier version. Since then". The design and the fences are in `ai_studio_rows/G16.md`, "The publish card".

**The open app page follows a publish.** The screen of a live app is keyed by the published version. A publish from the chat or the IDE reads it again, with no reload. A save of the draft does not, so a member who types in the app keeps the screen. The page of the owner reads the published version too, since task 6019. Fences: `AppFrame.test.ts`, `screenFiles.test.ts` and `assistantWrites.test.ts`.

**Code in the IDE (D202.1).** The owner's goal of 2026-11-08 makes the IDE a full web IDE. Blocks stay first, and code files become a first-class part. The D193 route, layout and dock stay as they are.

| Part | What it does | Slice |
|---|---|---|
| **Files** | The Files pane of the folder (ONE-1, D255). A code file is TypeScript or TSX, in Monaco, with type hints for the UI kit and the door client | G8 |
| **Preview on save** | A save compiles the screen in the member's browser, and the preview frame reloads. After an error, the last good preview stays | G9 |
| **Console** | The logs and the errors of the frame, with the file and the line | G9 |
| **Tests** | Skill tests, workflow dry runs and a render test of each screen | G10 |
| **Packages** | What a module may import: the standard set for a screen, and the reviewed list for server code | G11 |
| **Version history** | The versions, a diff of the manifest and the files, and a rollback | G12 |
| **Mira** | She uses blocks first, and writes a file only where no block fits. The plan card names the gap that each file fills. She checks her own screens in captures | G16, G13 |

**Git in the IDE (D202.9).** The owner asked for git on 2026-11-08. Three rows give it:

- **Save history (G17).** Each save of a draft is a revision, with its author, a message and a diff. A member reverts to any revision, and a publish tags a version (A4). For an organization on `STUDIO_DRAFT_BLOBS_ORGS`, the history stores each file text one time ([STU-CAP-3](ai_studio_rows/STU-CAP-3.md)).
- **Named drafts (G18).** A branch. A member tries a change away from the main draft, then merges it with a diff and a conflict view.
- **GitHub sync (G19).** An optional two-way sync with a folder in the repository of the org. A push makes a draft revision and never publishes. The token stays in `integration_connections`, and no git process runs on a sandbox dir.

**Who writes code.** Every Studio member builds with blocks. Only a member that the code right admits (J7) writes files, and each other member sees the files read only. For an org on `STUDIO_CODE_OPEN_ORGS` (D258), the code right admits each Studio member until an admin restricts it to named people. A holder of `studio:publish` approves each version with code before it reaches anybody but its author (§19.10).

### 6.4 The engine under the builder

A manifest is data, so the builder needs **no sandbox and no code run**. It is a Mira run with the builder tools (G1). That is why S0 to S3 can ship before the off-box sandbox.

Server code (B5) runs on the one coding harness (CA-14, D139, task #1042), in the build session of the `tools` target that also builds chat tools (D245.2, §6.6). Studio adds no second harness. A custom screen (L1) needs no harness: Mira writes its files with builder tools (G16), and the browser compiles them (D202.4).

### 6.5 Building a Studio app outside Metorite (D202.10, D255)

The owner asked on 2026-11-08 for a scaffold and a harness. They keep an app that a member builds in VS Code compatible with Studio.

**An outside build is a normal path (D255, 2026-12-05).** Claude Code, Antigravity or another coding agent edits the same folder that the Files pane of the IDE shows (§6.3). The agent pushes the folder as a draft. The member previews and publishes it in Studio.

**The rule: an app built in VS Code is the same package as one built in Studio.** It has one manifest format, one validator, one build and one review. The kit adds no second implementation of any seam. The CLI calls the validator, the rule evaluator and the dry run (F4) of the server, and never ports them.

**An app is a folder (D255).** Studio, the MCP tools and the CLI read and write this one layout:

| Path | What it holds |
|---|---|
| `app.json` | The app: its id, name, purpose, team, roles, connections, nav, shell and `contributes`, and the version of the Studio API contract (G20). It also holds each view and action that reads no single object |
| `data/<object>.json` | One object: its fields and its record, with the views and the actions that read only that object |
| `pages/<name>.page.json` | One page of ready blocks: its header, tabs, sections and cells (D11a) |
| `pages/<name>.tsx` | One custom screen on the UI kit (§5.4, L4). It runs in the sandboxed frame of the viewer |
| `logic/*` | The logic modules (B5). They run on the off-box sandbox only (D127.2) |
| `workflows/<name>.json` | One workflow (§3.3) |
| `skill/SKILL.md` | The skill, in the format of F8 |
| `skill/skill.json` | The fields of the skill that `SKILL.md` does not hold (ONE-3, rule 3) |
| `listing.json` | The facts of a release (`app_store.md` §4). PUB-2a-2 added it to the draft store. It is not code |
| `AGENTS.md` | The rules for a coding agent: the guardrails of §19.10, code first (STU-STORE-3) and the rules of this folder |

The join reads only these paths. Each other path stays in the stored draft as it is, and no save drops it (ONE-3, rule 4). `studio_check` names each such path in `other_paths`, so the agent sees it. The folder of D202.10 had `metorite.json`, `manifest/`, `screens/`, `modules/`, `samples/`, `tests/` and `package.json` (superseded by D255, ONE-0). The server makes the sample rows (`sampleRows`), so the folder holds none.

**The scaffold (G21).** `npx @metorite/create-studio-app`, or `metorite studio init`, makes this folder. ONE-6 ships its first copy as a download.

**The server joins and splits, in one place (D255).** The one join is `join_folder()` in `packages/acb_common/acb_common/studio_folder.py` (new with ONE-3). It sits beside the one validator, `validate_manifest()` of `acb_common/studio_manifest.py`. Its exact inverse, `split_folder()`, sits in the same module.

- The join takes a folder. It gives the one manifest and the code files. `pages/*.tsx`, `logic/*` and `AGENTS.md` go to the draft file store of G8a. So does `listing.json` (`app_store.md` §4). Each other path goes into the draft manifest.
- The split takes the stored draft and gives the folder.
- A split and then a join give the same `manifest_hash`.
- A joined manifest may grow to the A2 cap of 1 MiB (`studio_manifest.py` `MAX_DOC_BYTES`).
- The stored draft keeps its shape: one manifest and one file map. So the publish, the review and the revisions of G17 do not change.
- Studio, the MCP tools and the CLI call this one join. None of them holds a copy.

**What moves to the server.** D202.10 put the join in the CLI (superseded by D255, ONE-0). No join exists in the code today. The IDE edits the whole manifest JSON in its Code tab, and its tabs edit parts with `lib/studio/draftEdit.ts`. After ONE-3, the IDE reads the folder from the server and saves files. The pure edit models stay for the forms of ONE-4.

**Two stored paths keep their keys (ONE-3).** Today the store keeps a custom screen at `screens/<Name>.tsx` (G16, `screen_checks.py`). CE-3 keeps a module at `modules/<name>/`. The folder shows them under `pages/` and `logic/`. The join maps the two paths, and ONE-3 renames no stored key (R6). So CE-3 and CE-4 go on with `modules/`. The path rules of `check_file_paths` in `packages_store.py` and of its twin `lib/studio/filePaths.ts` grow for `AGENTS.md`, with the shared cases fixture.

**The format rules of the join (ONE-3, task 5275).** The spec-auditor of 2026-12-05 found six gaps. These rules close them.

1. **List order.** `manifest_hash` keeps the order of a list, and the UI shows that order. So `app.json` holds an `order` key: for `objects`, `views`, `actions`, `pages` and `workflows`, the names in their stored order. The split writes it, and the join takes it out and uses it. A name that `order` does not list goes after the listed names, in path order. A listed name with no file is a 422.
2. **Which object holds a view or an action.** A view goes to `data/<object>.json` when its `object` or its `source.object` names that object. An action goes there when its `uses` is `object:<object>.<op>`. Each other view and action stays in `app.json`. The join gives a record view of `data/<object>.json` that names no object the object of that file (S3e, §6.9).
3. **The skill.** `skill/SKILL.md` starts with front matter that holds `name` and `description`. Each value is a JSON string, which YAML also reads. The skill has no `name` field, so the split writes the `name` of the app there, and the join ignores it. The body of the file is `instructions`. The other fields of the skill (`actions`, `cards`, `knowledge`, `examples`) go to `skill/skill.json`. So the split loses no field, and the join needs no YAML parser.
4. **The stored file paths.** The split maps `screens/<rest>` to `pages/<rest>` and `modules/<rest>` to `logic/<rest>`, nested folders too. The join maps them back. A stored path outside these two shows in the folder at its own path, and the join keeps it. So no save drops a file. A stored path that starts with `pages/` or `logic/` collides with a mapped path. The split then refuses the draft with 409 `path_collision` and names the path, and the join refuses a folder path that would store as such a path.
5. **One save, one revision.** `save_draft_tree()` in `packages_store.py` saves the manifest and the files under one row lock, and it calls `_record_save` once. It reuses `check_manifest`, `_expect`, `check_draft_files`, the `ModuleReadOnly` check and `code_right.code_refusal`. It does not call the route of `PUT /files`. It writes the files only when the file set changed, so a member without the code right can still save `app.json`. A changed `logic/*` file gets 409 `module_read_only` (CE-3a). The save runs `complete_record_actions`, as `PUT /draft` does.
6. **The tokens and the errors.** The sha of a file is the SHA-256 of its UTF-8 text. The base of the folder is `tree_sha = sha256(manifest_hash + "\n" + (draft_files_sha256 or ""))`. A stale base gets 409. The body of `PUT /tree` is `{"base": tree_sha, "files": {path: text or null}}`. It holds only the changed files, and `null` deletes a file. The split writes only the keys that exist, and the join adds no default value, because an absent key and a default value give different hashes. The one exception is the object of rule 2. It is safe, because a split writes a view to a data file only when the view names the object. A 422 lists problems of the shape `{file, line, path, message}`. A JSON syntax error takes its line from the parser. A `validate_manifest` error maps its path, such as `$.objects[2].fields`, to the file of that item, and a locator finds the line in the member's own text. A file path refusal names `$.files`, as today.

The routes are `GET` and `PUT /studio/packages/{id}/tree`. They need `STUDIO_FOLDER_ORGS` (default off) and `STUDIO_ORGS`. Only the owner of the draft reads or writes the tree. The fence commands:

    timeout 600 uv run pytest tests/unit/test_studio_folder.py tests/unit/test_studio_folder_r8.py tests/unit/test_studio_file_path_cases.py
    cd workbench/control_plane && timeout 600 npx vitest run src/lib/studio/filePaths.test.ts

**The MCP tools (ONE-5).** Three tools of the Metorite MCP serve a coding agent outside Metorite:

| Tool | What it does |
|---|---|
| `studio_pull` | It gives the folder of a draft, split by the server, and its `tree_sha` |
| `studio_check` | It joins a folder and runs `validate_manifest`. Each error names its file and its line. It writes nothing |
| `studio_push` | It joins a folder and saves it as a new draft revision (G17), with `base`, the `tree_sha` that it read. A stale hash gets 409, and the tool writes nothing |

**A push never publishes.** Amended by the owner on 2026-12-23: a separate tool, `studio_publish`, publishes when the member asks for it (§6.9). No CLI command publishes. The member opens the draft in Studio and looks at the app in the middle pane. The member publishes there, with the review of `studio:publish`. The tools act as the member of the WS-55 connection (D136), so no second token type exists. Each read of data goes through the door, as that member (D146).

**The tool contract (ONE-5, task 5277).** The spec-auditor closed these gaps on 2026-12-05. The edge joins nothing and validates nothing. Each tool calls one gateway route, and the gateway runs the one join of ONE-3.

| Tool | Input | Gateway route | Returns |
|---|---|---|---|
| `studio_pull` | `package_id?` | With `package_id`: `GET /studio/packages/{id}/tree`. With none: `GET /studio/packages`, the drafts of the caller | One draft: `package_id`, `tree_sha`, `files` (path to text, each text U) and `studio_url`. The list: `packages` (each row: `id`, `name` (U), `updated_at` and `studio_url`) |
| `studio_check` | `package_id?`, `files` | With `package_id`: `POST /studio/packages/{id}/tree/check`. With none: `POST /studio/folder/check` | `ok`, `problems` (each: `file`, `line`, `path`, `message`, `code`) and `other_paths`. It writes nothing |
| `studio_push` | `package_id` with `base` and `files`, or `new_name` with `files`. Always `idempotency_key` | With `package_id`: `PUT /studio/packages/{id}/tree`. With `new_name`: `POST /studio/packages/tree` | `package_id`, `tree_sha` and `studio_url`. A stale `base` gets 409 and writes nothing |

The rules of the contract:

1. **Two new gateway routes check, and one creates.** `POST /studio/packages/{id}/tree/check` takes the body of `PUT /tree`. `POST /studio/folder/check` and `POST /studio/packages/tree` take the whole folder. All four routes call ONE helper of `routes/studio/packages.py` for the join and the checks. Only `PUT /tree` and `POST /studio/packages/tree` save. The fence `test_the_check_routes_share_the_join_of_put_tree` holds the one helper.
2. **For an existing draft, `files` holds the changed files only.** Each path maps to its text, or to `null` to delete it, as in the body of `PUT /tree`. A path that `files` does not name keeps its text. **For a new draft, `files` is the whole folder.** It must hold `app.json`, and a `null` gets 422.
3. **A new draft is private to the caller.** `POST /studio/packages/tree` joins the folder and sets the name of `app.json` to `new_name`. It runs the checks of `_create_checked` (the repeat id and the member limit). Then it calls `store.create_package` and `store.save_draft_tree` in ONE session. The code-right gate runs when the folder holds files. The builder changes `_create_checked` to take an open session, so one copy of the checks stays. The id comes from `app.json`. A repeat id gets 409 `package_exists` with the id of the existing draft, and the tool writes nothing. The route shares nothing, installs nothing and publishes nothing.
4. **No tool of ONE-5 publishes, shares or installs.** §6.9 S1 adds `studio_publish` for the route `/versions` (owner, 2026-12-23). S1 is built, dark behind `STUDIO_MCP_PUBLISH_ORGS`. Until that flag holds the org, this rule holds as it reads, and then `studio_publish` is the one tool that publishes. No route of `/install`, `/share`, `/keep` or `/restore` is in `MCP_ROUTES`. `NEVER_ON_THE_EDGE` of the coverage fence names each one.
5. **Custom screens.** A `pages/*.tsx` file goes through `PUT /tree`, which runs `check_draft_files` and `code_right.code_refusal`. The tool never calls `PUT /files`. The code approval runs at publish, as today.
6. **The flag.** The four routes answer 404 while `STUDIO_FOLDER_ORGS` or `STUDIO_ORGS` does not hold the org. The edge also leaves the three tools out of `tools/list` for that org. `agent_oauth.studio_folder_allowed` is the one reader of `STUDIO_FOLDER_ORGS`, and it also reads `STUDIO_ORGS`. `flags.folder_allowed` of the gateway calls it. No new flag exists.
7. **The link.** `studio_url` is `<app_public_url>/studio/build?pkg=<id>`, the base of the task URL of the edge. The member previews and publishes there.
8. **The author.** A revision that a tool saves names the member as its author, as a save in the IDE does. The audit row of the edge names the connection.
9. **The caps.** The caps of ONE-3 hold: 1 MiB for the joined manifest, and the file caps of L6. The write cap of branch 0 counts each push and each check.
10. **The text is data.** Each file text that `studio_pull` gives and each `message` of `studio_check` is `untrusted_text`.
11. **The scope is `studio:write`** (owner decision on task 5277, answer 0b9c93d6, 2026-12-05). It is a new resource scope of `acb_auth/agent_oauth.py`, beside `projects:write`, and it gates all three tools. No other scope gives it: `projects:write` does not imply it, and it does not imply `projects:read`. A connection gets it only when the member grants it on the consent page, so a connection granted before ONE-5 sees none of the three tools. Branch 0 refuses each route of the three tools without it. The scope list, the consent page, the metadata and the pinned branch-0 digest change together. `tests/unit/test_mcp_edge_studio_folder.py` holds `test_a_connection_without_studio_write_sees_no_studio_tool`.

The fence commands of ONE-5:

    timeout 900 uv run pytest tests/unit/test_mcp_edge_studio_folder.py tests/unit/test_mcp_edge_studio_folder_r8.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_studio_folder.py tests/unit/test_studio_folder_r8.py -q

**The outside kit (ONE-6).** `read_playbook` serves it as the topic `studio-app`, and Studio has a "Build outside Studio" download of it. It holds `AGENTS.md`, `CLAUDE.md`, the rules for Antigravity, the JSON Schema of each file, the types of the UI kit and a mock door with sample rows. The schemas come from the live schema of `studio_describe` (G1b), so the kit copies no rule. A script makes the types and the mock door from the source of the app (`scripts/build-studio-kit.mjs`). G21 and G22 later pack the same files for npm. STU-ONE-6b (task 6414, built 2026-12-21) repairs the gaps that an outside agent found. `npm test` runs the test files of the screens from the zip (`check/run-tests.mjs`). Studio runs no app test.

**The code-first kit (STU-STORE-3, task 5574, 🔨 BUILT 2026-12-08 on `stu-local`).** The kit teaches the runtime of a code-first screen, as Mira's code rules do. A screen is `pages/<name>/index.tsx` in the folder, stored as `screens/<name>/index.tsx`, and a code view names it.

- **One list of imports.** `build-studio-kit.mjs` writes `studio_kit/screen_imports.json` from the constants of `screenCompile.ts`. The kit renders the libraries of `AGENTS.md` and the kit `package.json` from it. The package pins each library at its version, with `@types/three`, `@types/papaparse`, React and node esbuild at the version of `COMPILER_VERSION`.
- **One compile policy.** `npm run check` runs `tsc -p .`, then `check/screen-compile.mjs`. That file is `outsideKit/screenCheck.ts`, bundled with `compileWithEsbuild` and the compile map of `draftScreens.ts`. Each problem prints as `file:line:column message`.
- **The server half.** The two check routes of a folder run `gateway/studio/screen_imports.py` over each `screens/` file. It reads the same JSON file, and its text equals the text of `resolveScreenImport`. The gateway has no compiler. A save does not run the check. The check runs only after the join takes the folder, in a thread, and its lexer takes linear time (PR 4172 review P1-1).
- **The contract of the org (PR 4172 review P1-2).** The curated libraries and the bare-row write are for an org on `STUDIO_CODE_FIRST_ORGS` (`acb_common.studio_flags.code_first_on`, PR 4138). The two check routes pass `code_first_on` of the session org, so an org off the flag gets main's refusal of each library. The kit route stamps `kit.json` with `{"codeFirst": ...}`. `npm run check` reads it, and a missing stamp reads as off. A preview passes it to the mock door, which takes a bare row only when it is on.
- **The maps of the org (STU-MAPS MAPS-4, task 6252).** The two map imports sit in `dark_vendors` of `screen_imports.json`. The check routes and `kit.json` open them only for an org on `MAPS_ORGS`. `ai_studio_rows/STU-MAPS.md` owns the rules.
- **Examples.** `examples/` holds the purchase requests and field visits apps, and each reference app of STU-CF-EX (task 5554). `split_folder` makes each one from a stored draft. The first two sit under `acb_playbook/studio_examples/`. A reference app is the template of `acb_common/studio_templates/` itself, so the library holds no second copy of it.
- **Plug it in.** `AGENTS.md` names `studio_check`, then `studio_push` into a private draft, then the member opens `studio_url` in Studio. The zip upload of STORE-2 is named as coming.

Fences: `tests/unit/test_studio_outside_kit.py`, `tests/unit/test_studio_screen_imports.py`, `tests/unit/test_studio_screen_imports_r8.py` (R8), `src/lib/studio/outsideKit/kitFiles.test.ts` and `screenCheck.test.ts`.

**The chat cap.** The chat cap is 24,000 characters (`studio_tools.py` `MAX_MANIFEST_CHARS`), for a save from chat and for the facts of the IDE (§6.3). Above that cap, the IDE says that Mira in the dock cannot edit the whole draft. Mira then edits it file by file through the harness (G26). This is agent design.

**The SDK (G22).** One package, `@metorite/studio-sdk`:

- TypeScript types for the manifest, made from the live JSON Schema that `studio_describe` serves (G1b).
- A `json.schemas` mapping for VS Code, for IntelliSense.
- A typed door client (`metorite.records.list`, `metorite.actions.run`), made from the manifest of the app.
- The UI kit with its types (L4, D202.2). The SDK takes the kit, and copies no part of it.
- A mock door with the sample rows, for the unit tests of custom screens.

**The CLI (G23, G24).**

| Command | What it does |
|---|---|
| `login` | A device code. It reuses the WS-55 connection for outside agents and its scopes (D136), so no second token type exists |
| `check` | It sends the folder to `studio_check`. The server joins it and runs the validator, with each error at its file and line (ONE-7) |
| `test` | The rule tests and the workflow dry runs on the server, and local vitest for screens on the mock door |
| `dev` | It watches the folder and pushes to a dev draft. The preview of the Studio IDE reloads on sample data (G4), so one renderer stays |
| `preview` | It sends the folder to `studio_push` as a draft, and prints the link of the IDE. The middle pane draws the app, so one renderer stays (ONE-7) |
| `push` | It sends the folder to `studio_push`. The server makes a new draft revision (G17) |
| `diff`, `pull` | The diff with the draft, and the draft into the folder through `studio_pull`. The CLI joins and splits nothing |

**The CLI has no `publish`.** A publish stays in Studio, with the review of `studio:publish`.

**Source only (G25).** Metorite accepts source, and never a bundle that a laptop built. Server code builds in a throwaway sandbox of Metorite (L7, §19.10 rule 12). A screen compiles from the approved source in the browser (L1, §19.10 rule 15). The local build serves only the preview and the tests.

**Compatibility (G20).**

- `app.json` pins the version of the Studio API contract (D255 moves it from `metorite.json`). The server refuses an unknown or a retired version with the code `contract_unsupported` (§19.10).
- The SDK and the server publish a support window, and `check` warns before a version retires.
- A golden-file test locks the manifest schema, so a server change that breaks the kit fails CI.

**The AI harness (G26, G27).**

- A Claude Code skill or plugin, `metorite-studio`. It teaches the manifest, the blocks, the door and the guardrails. It runs `check` after each edit, and takes the visual captures of each custom screen (§11.2).
- The same work runs over the Metorite MCP with `studio_pull`, `studio_check` and `studio_push` (ONE-5, MCP-P5, task 869). So Claude Code in VS Code can build with no CLI.
- A VS Code extension comes later, with the schema, a preview pane and the state of the sync (G27).

**Git.** The GitHub sync (G19) uses the same folder. A push from the CLI and a push to GitHub both make draft revisions (G17).

### 6.6 The coding engine (D245)

**Owner directive, 2026-12-01, in chat (D245).** Board: task 4790 (STU-CE), under epic 491. The owner wrote the directive first, then the north star of the same day:

```text
"go ahead and ensure that you connect the custom coding engine while still being able to leverage the blocks and modules that we have today. It should be a full coding engine, that leverages the prebuilt pieces, but can build custom pieces if needed."
"create the AI App Studio as a full-blown web coding tool that enables laymen to be able to create custom extensions and apps within Metorite"
```

This section joins the parts that §5.4, §6.3, §6.4, §19.10 and `agent_sandbox.md` §7 already hold into one engine. It adds no second harness, no second sandbox, no second store and no second door.

#### 6.6.1 One engine for chat tools and for Studio

Metorite has one coding engine. It builds a tool on the fly in chat (D187, D224) and it builds a custom piece of a Studio app. The parts are these:

| Part | The one seam | Where it is |
|---|---|---|
| The harness | `coding_harness_agent`, the one call of MAF `create_harness_agent` (CA-14, D139) | `orchestrator/code_session.py` |
| The build session | The step engine of a user tool: rounds of write, check and smoke test, with a repair loop | `acb_skills/user_tool_build.py` (`start_build`, `build_tool`, `run_tool`) |
| The sandbox | The `tools` target of the sandbox broker, off the box (D231, SBX-15). No network but the door and, at install time, the two PyPI hosts | `orchestrator/sandbox_broker.py` (`TOOLS_TARGET`) |
| The store | One package store and one version table. A tool is a Studio package (D187) | `gateway/studio/packages_store.py`, `app_versions.files` |
| The door | Every read and write of code goes through the catalog door, as the viewer | §3.2, the `window.cc` bridge, the door client (SBX-13) |

**The build session is the same for both callers.** A chat build gives a gap row and makes a new tool package. A Studio build gives a target package, a draft hash (`based_on`) and the name of the piece.

The session builds in `pkg/` as it does today, with the five files of a tool. It keeps the same package check and smoke test (fence SBX-F12). After a good smoke run, the engine writes those five files into the draft of the target package. They go under `modules/<name>/`. A stale `based_on` writes nothing (CE-3).

**A Studio build writes a draft (D245.8).** A chat build stores a tool only after a good run. A tool keeps no draft (`maf_coding_engine.md` CA-14, `agent_sandbox.md` §7.2). A Studio build also writes nothing before a good smoke run. Then it writes into the draft of a package that exists. Nothing reaches a person before a publish and the approval of that version (§19.10 rule 7).

**A chat tool can become part of an app.** A tool is already a package with one logic module (D187.2). So "put this tool in my app" adds an action to the app that names the live version of the tool. The app copies no code, and the approval of that version stays (CE-5).

**What changes for G7 and `app_builder`.** §6.4 and row G7 named the harness profile `app_builder` for server code. D245.2 puts server code of a Studio package on the build session of the `tools` target. The profile `app_builder` stays for the old App Workshop agent only, until L2 moves its apps. A later decision retires that profile. D139 (one harness) and D84 still hold, because both paths call `coding_harness_agent`.

#### 6.6.2 Prebuilt first, custom when needed

The engine uses what Metorite already has. It writes code only for the gap. This is a check that the tools run, not only a line in a prompt.

1. **Find.** Mira calls `studio_describe` for each need of the plan, with the part `pieces` (CE-1). This is a mode of a core tool. The core `studio` pack holds 10 tools (WS-67 TS-1b), so CE-1 adds no tool. It searches what exists. That is the blocks and layouts (`studio_describe`), the catalog actions (`studio_list_actions`) and the live tool packages of the member. Later rows add the first-party logic modules (B4b, B4c), the templates (K1) and the core app slots (`package_host.md` §8.1).
2. **Plan.** `studio_plan` takes a `pieces` list beside the manifest. Each piece holds the need and the word `prebuilt` or `custom`. A prebuilt piece holds its id. A custom piece holds its kind and one gap sentence, such as "no block scans a barcode". The plan card shows the list in plain words.
3. **Refuse.** `studio_plan` refuses a custom piece with no gap sentence. A later row may let the member choose custom over a prebuilt piece on the card. It then names the manifest field and the card control.
4. **Build.** Prebuilt pieces go into the manifest through the builder tools (G1). Custom pieces go through the engine, by kind.

**The three kinds of custom piece.**

| Kind | What it is | Where it runs | Who builds the path |
|---|---|---|---|
| **Screen** | TSX from the UI kit (L4), the same components as the blocks | The viewer's browser, in the locked frame (§5.4) | lane-stu-af: L3 (task 4783), L4 (task 4784), L1 (task 4785), G16 (task 4787) |
| **Logic module** | A typed function that the catalog serves as an action, with proposed writes | The `tools` container of the sandbox, never the box (D127.2, D85) | CE-3, CE-4 (B5, G7, CA-14) |
| **Code app** | A package with `format = code` that holds screens and modules | Both of the above | CE-7 (L2) |

**One package mixes both.** A package holds manifest pages and code pieces side by side. A screen imports the kit and calls door actions. A module calls the door client. Neither holds a token, a key or a database link (§19.10 rule 14).

#### 6.6.3 Apps and extensions

The engine builds two shapes of package. **An app** has its own pages in the app frame (§5.5).

**An extension** fits a core app, such as the CRM or Projects, through the parts of `package_host.md` §8 (D202.7). These parts are a slot, an extension field, a sub-app and an overlay. The slot kinds are `record.panel`, `record.action`, `record.field`, `page.tab` and `record.timeline`. An extension never changes the code of the core app. The host draws the slot through the one renderer (CE-6).

#### 6.6.4 Layman first

A member with no code skill builds with the engine. The code stays out of the way.

- **Chat and the plan card first.** The member says what the app must do. Mira asks at most five questions (§6.2) and shows the plan card in plain words.
- **The IDE hides the code unless the member asks.** The card and the review name what each piece does, not its code. "Show code" and the Files branch open the code for a member who asks. Only a member that the code right admits (J7, and D258 for an org on `STUDIO_CODE_OPEN_ORGS`) edits a file by hand. Mira writes the files of a custom piece for a member who holds the code right. A member without it builds with prebuilt pieces only.
- **A preview, always.** Each change shows in the preview on sample rows (G4), and a screen reloads on save (G9).
- **Tests run by themselves.** Before the review card shows, the engine runs the tests of G10. These are the smoke test of each module, the render test of each screen and the dry run of each workflow. A failed test goes back to the repair loop, not to the member.
- **Versions and one-step undo.** Each save is a revision (G17). Each publish is a version (A4). One step undoes the last change (G5).
- **Plain words on failure.** Each failure gives one code of the fixed set and one sentence (§19.10 rule 17).

The IDE that carries this loop got a first-principles review on task 4795 (STU-IDE-UX). D255 sets its redesign in §6.3, and ONE-1 (task 5273) folds in task 4795. A custom piece then shows as part of the app, not as a separate tool.

#### 6.6.5 The loop

```text
need ─► find (studio_describe, pieces) ─► plan card (pieces, gaps) ─► member approves
     ─► build: prebuilt through the builder tools, custom through the engine
     ─► preview ─► tests run (G10) ─► repair (max rounds of the build session)
     ─► review card (plain words, manifest diff, file diff folded) ─► publish
```

**Review and publish.** A version with code reaches nobody but its author before a holder of `studio:publish` approves that version (§19.10 rule 7, D180.3, D187.2). The review card shows the plain words, the manifest diff and the file diff. Code runs with the rights of the viewer, never of the author (§19.10 rule 8). The server stores source only (§19.10 rule 15).

#### 6.6.6 Where each part runs

- **The model loop** of the harness runs on the host, with no shell, as `code_session.py` says. It is repo code, not member code.
- **A screen** compiles and runs only in the browser of the member and of the viewer (D202.4).
- **A module** builds and runs only in the `tools` container of the sandbox broker, off the box (D127.2, D85, D231).
- **No model key** enters the sandbox or the frame. Model calls go through the gateway `/v1` (D56, D58).

#### 6.6.7 The gates

The engine ships dark. Each gate stays the owner's.

| Gate | What it unlocks |
|---|---|
| `STUDIO_ORGS` (owner, D218) | The Studio routes and the `studio` pack for an org, so CE-1 and CE-6 show |
| SBX-9 (task 3808), with SBX-G1 (`tools:<org>` in `MAF_CODING_SCOPE` on production), SBX-G6 (the credit price), SBX-G8 (the host list), SBX-G10, SBX-G11 and WS43-G1 to WS43-G5 | The `tools` sandbox on production, so CE-3, CE-4, CE-5 and CE-7 build and run server code. BH-3 (WS43-G1) must be built, not waived: the waiver of task 3786 covers the `compute` rung only (D227.5) |
| The code right of J7 | Mira writes code pieces for that member, and the member edits files |
| WS43-G7 | The end of the Copilot `code_task` half after the parity eval. It does not end the `app_builder` profile |

#### 6.6.8 The ladder (D211)

Each rung ends in a demo that the owner uses. Take the lowest open rung first. The rows are Group CE of §14.

| Rung | Slice | Task | Demo | Tier | Needs |
|---|---|---|---|---|---|
| 0 | CE-0, this section and D245 | 4790 | None. Docs only | LOW | None |
| 1 | CE-1, prebuilt first as a check | 4791 | A plan card for "a spares app with a barcode scan screen" lists the prebuilt pieces with their ids, and one custom screen with its gap | STD | None. Dark behind `STUDIO_ORGS` |
| 2 | CE-2, a custom screen from the kit | 4783, 4784, 4785, 4787 | Mira writes a barcode scan screen that compiles in the browser, draws in the one look and repairs its own compile error | HIGH | lane-stu-af builds it. It reads the pieces of CE-1. G16 needs G8 and J7 |
| 3 | CE-3, one engine builds a module into a package | 4792 | Mira writes a reorder module, its smoke test passes in the sandbox, and the module shows in the Files branch | HIGH | G8 (the draft file store), G17 (revisions), J7 (the code right), the `tools` target. gcp-sbx owns the sandbox path |
| 4 | CE-4, a module runs as a catalog action | 4793 | A button runs the module, and its proposed writes wait on one card | HIGH | CE-3, the sandbox switch-ons |
| 5 | CE-5, promote a chat tool into an app | 4794 | A tool built in chat becomes a button of an app, on the same version | STD | CE-4 |
| 6 | CE-6, an extension of a core app | 4796 | "Add a warranty panel to each CRM company" shows a panel on the CRM record sheet | STD | CE-1, PKG-14b (task 2321) |
| 7 | CE-7, a whole code app | 4797 | An old App Workshop app opens and runs from Studio | STD | CE-3, L1 |
| 8 | CE-8, the layman review card | 4798 | A member with no code skill reads the change in plain words, sees the tests pass, publishes and undoes | STD | CE-3, G5, G10, G12 |

CE-1 needs no sandbox, so it ships first. CE-6 follows when PKG-14b lands. The demos of rungs 3 to 7 run on a dev stack until the owner opens the gates of §6.6.7.

### 6.7 One Studio: the slices, the ladder and the pause (D255, epic 5271)

The owner chose One Studio on 2026-12-05 (D255). §6.3 holds the IDE, and §6.5 holds the folder and the outside push. This section holds the slices and their order.

**Kept decisions.** Data goes only through the door, as the viewer (D146, §3). Member code runs in the sandboxed frame, compiled in the browser, source only (D202.4, §5.4). Server code runs on the off-box sandbox (D127.2). One UI kit serves every screen (L4). Prebuilt first stays (D245).

**Already on (2026-12-05).** Custom screens are on for all orgs. `STUDIO_CODE_SCREENS_ORGS=*` and `STUDIO_CODE_APPROVAL_ORGS=*` are live, from a flag reload at 08:55:57 UTC. `NEXT_PUBLIC_STUDIO_CODE_SCREENS=1` and `NEXT_PUBLIC_STUDIO_FILES=1` go into the build at the 13:30 UTC release.

| Slice | Task | What it does | Tier | Needs | Fence (R7) |
|---|---|---|---|---|---|
| ONE-0 | 5272 | This spec and D255. Docs only | STANDARD | None | `tests/unit/test_doc_names_resolve.py` |
| ONE-1 | 5273 | The IDE with three panes (§6.3). It lifts the Workshop parts into shared components, and it folds in task 4795 (STU-IDE-UX) | STANDARD, UI | ONE-0 | `src/app/studio/build/idePanes.test.ts` (new): the fold, the editor tabs, and Problems only with a problem. `src/lib/shell/seams.test.ts`: no `AgentChat` |
| ONE-2 | 5274 | The middle pane is the real app frame on sample rows, with a desktop and phone switch | STANDARD, UI | ONE-0 | `src/app/studio/build/previewFrame.test.ts` (new): `StudioAppFrame` draws the draft, and the refusing door refuses each write. `StudioAppFrame.test.ts`. Task 6001 changed the pane to the test door: `src/lib/studio/testView.test.ts` and `e2e/studio-run-test-data.spec.ts` |
| ONE-3 | 5275 | 🔨 BUILT, dark behind `STUDIO_FOLDER_ORGS` (2026-12-05). The draft as a folder: the one join and split on the server (§6.5) | HIGH, it writes a draft | ONE-0 | `tests/unit/test_studio_folder.py` (new): the round trip keeps `manifest_hash`, and a test fails when a second join exists. `tests/unit/test_studio_folder_r8.py` (new, R8): a folder save writes one revision in the org of the member. `tests/unit/test_studio_file_path_cases.py` |
| ONE-4 | 5276 | 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_ONE_IDE` (2026-12-05). The captures are open. Edit visually. An object, a view or a page opens as a form tab, with the switch "Visual \| Code". It reuses `DataTab`, `ViewsTab` and `PagesTab`. A TSX file opens in code only. A workflow form is not built | STANDARD, UI | ONE-1, ONE-3 | `src/app/studio/build/fileForms.test.ts` (new): each form and its code switch give the same file text |
| ONE-5 | 5277 | 🔨 BUILT (2026-12-05, dark behind `STUDIO_FOLDER_ORGS` and the scope `studio:write`). The MCP tools `studio_pull`, `studio_check` and `studio_push`. They never publish | HIGH, an outside write | ONE-3 | `tests/unit/test_mcp_edge_studio_folder.py` (new): no tool publishes, and a stale hash writes nothing. `tests/unit/test_mcp_edge_studio_folder_r8.py` (new, R8): a push makes one revision and no version, and org A cannot push to org B. `tests/unit/test_mcp_edge_coverage.py` |
| ONE-6 | 5278 | 🔨 BUILT (2026-12-05). The outside kit: `AGENTS.md`, `CLAUDE.md` and the Antigravity rules, the file schemas, the types of the UI kit and a mock door. `read_playbook` serves it as the topic `studio-app`, and a "Build outside Studio" download gives it (`GET /agent-kit/studio/app.zip`, behind the gate of Studio). The acceptance run of Claude Code waits for `studio_check` (ONE-5, Demo B) | STANDARD | ONE-0 | `tests/unit/test_studio_outside_kit.py`: the kit schemas equal the live schema of `studio_describe`, and `AGENTS.md` names the guardrails of §19.10. `src/lib/studio/outsideKit/kitFiles.test.ts`: the made types equal a fresh build |
| ONE-7 | 5279 | ⏸ PARKED until G23 (owner, 2026-12-06). The local commands `check` and `preview` (§6.5). `preview` pushes a draft and prints the IDE link (D255). It serves no local frame. The CLI cannot sign in until G23 (task 2396) gives it the device-code login | STANDARD | ONE-5, ONE-6, G23 | `tests/unit/test_studio_cli_no_copy.py` (new): the CLI holds no copy of the validator or the join, and it calls the server |
| ONE-8 | 5280 | Delete everywhere. A visible "…" menu with Delete on each library card, in the IDE and in the workflow editor, with the shared `ConfirmDialog` | STANDARD, UI | None. It can start now | `src/components/studio/deleteMenu.test.ts` (new). `src/components/ui/ConfirmDialog.test.ts` |
| Demo A | 5281 | Rung 1: "I chat with Mira beside my real app, and I open its files." | None | ONE-1, ONE-2, ONE-3 | Advisory. The owner uses it on production |
| Demo B | 5282 | Rung 2: "Claude Code on my laptop pushes an app into Studio, and I publish it." | None | Demo A, ONE-5, ONE-6 | Advisory. The owner uses it on production |

Take the lowest open rung first (D211). ONE-4, ONE-7 and ONE-8 are in no demo, and they go when their needs are met. Demo B goes over MCP with no CLI, so ONE-7 waits for G23 and blocks no demo.

**The pause (D255).** Studio polish pauses until Demo A.

1. A lane finishes only a Studio slice that has an open PR.
2. A lane takes no new Studio slice outside epic 5271 until Demo A.
3. The CE slices do not pause. These are CE-3 (task 4792), CE-4 (task 4793) and its children 5047 and 5208 to 5211.

Fence: advisory. The order of the board in Metorite holds the pause (D118).

### 6.8 The app store (STU-STORE, task 5573)

All apps becomes the one app store. `navigation_shell.md` §3.2d holds the shape, the sections, the card and the rights.

| Slice | What it does | Tier | State |
|---|---|---|---|
| STORE-1 | All apps shows Installed, From Aroh, From your team, Built by you and Community. `/studio` loses its "Start from a ready app" list and gets a "Browse the app store" row. Its grid keeps the apps and drafts of the member, and their names wrap to two lines | STANDARD, UI | 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_STORE` (2026-12-08, branch `stu-local-store`). The owner preview waits. Fences: `src/lib/shell/appStore.test.ts` and `src/lib/shell/appStoreRender.test.ts` |
| STORE-2 | One "Build an app" entry, in the store and beside the Studio build bar, with three paths: describe it to Mira, build with a coding agent, and upload an app folder | STANDARD, UI. It adds no route | 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_STORE` (2026-12-08, branch `stu-local-store`). The owner preview waits. Fences: `src/lib/studio/folderUpload.test.ts`, `src/lib/studio/buildAppRender.test.ts` and `src/lib/zipRead.test.ts` |

With the flag off, `/studio` keeps `ReadyApps` (STU-K1b) and draws its grid as before.

**STORE-2, the shape.** `lib/studio/BuildAppButton.tsx` is the one button. The store head row and the build bar of `/studio` draw it. It shows only to a member who holds `studio`, so no path answers 403.

In the store, a press draws `BuildAppPanel` in place of the sections, so no dialog opens over another. On `/studio`, it opens `BuildAppDialog`. The panel offers three paths:

1. **Describe it to Mira.** The path opens `/studio?build=<n>`, and the bar takes the focus. The bar keeps its one flow (`startApp`). The path shows only to a member who also holds `build.apps`, because the bar lives in the Apps section.
2. **Build with your coding agent.** The "Build outside Studio" kit download, then the Claude Code steps of Integrations (`agentClients`), word for word. The path names `studio_pull`, `studio_check` and `studio_push`. It shows no token.
3. **Upload an app folder (.zip).** The browser reads the zip of this panel, and the server does not parse it. The server parses a zip of an outside agent only (STU-CAP-2, §6.9). `lib/studio/folderUpload.ts` holds each rule:
   - It refuses each of these with words, and it makes no network call:
     - two entries with one name, or more than 2,600 entries
     - more than 7 MiB compressed, or more than 7 MiB once read
     - an entry whose real size is not its declared size
     - text that is not UTF-8
     - no `app.json` at the root or under one common top folder
   - It drops `__MACOSX/`, `.DS_Store`, `Thumbs.db` and `desktop.ini`, and lists each one. It drops nothing else. It takes away one common top folder only when that folder holds `app.json`.
   - The step text says what goes in the zip: `app.json`, and the folders `data/`, `pages/`, `workflows/` and `skill/`. `AGENTS.md` and other `.ts` and `.tsx` files can go too. Every other file must stay out.
   - It sends the whole folder to `POST /studio/folder/check` and shows each problem with its file and line, the other paths and the record actions. Save stays off until `ok` is true.
   - The store refuses an other path that is not a `.ts` or `.tsx` file, and its sentence names no file. So a failed check lists each of those files by name. When the zip holds the kit files, the panel tells the member to zip only the app. The panel says "Studio keeps these files" only after a check that passed.
   - Save sends `POST /studio/packages/tree` once, and opens the new private draft. Each answer of the server has its own words. A 404 hides the path.
   - A refused or failed save keeps the checked folder and the name field, so the member can save again. A retry after the server made the draft gets 409 `package_exists`, and the panel offers to open that draft. An answer that comes after Escape or Back opens no page.

ONE zip reader: `src/lib/zipRead.ts` holds the two passes of the Knowledge import (KB-2m). Knowledge and the upload each pass their own limits and words.

---

### 6.9 An outside agent publishes, overwrites and migrates an app (STU-MCP, epic 6502)

**Why.** The owner asked for this in chat on 2026-12-23, in two messages:

```text
"Another limitation that I see is that I am not able to publish an app through the MCP for the AI Studio."

"Figure out and fix the MCP connection as well, so that an external coding agent can directly publish and edit AI Studio apps if that particular user has the relevant permission. They should be able to not only create a new app but also edit or overwrite an existing app. Note that during overwriting, ensure that any database-related items, files, etc., are backed up accordingly and are given to the local Claude Code instance so that the new app can also have the data migrated."
```

**What it amends.** D255 point 5 said "A push never publishes. The member previews and publishes in Studio." A push still never publishes. But a member may now ask the agent to publish, and `studio_publish` does it (S1). §6.5 rule 4 changes in the same way.

No tool shares an app, and no tool installs one for other people for the first time.

**What stays.** One join, one validator, one publish path, one record store and one file store. Each new tool calls a gateway route that the Studio page uses too, or that it can use. The edge joins nothing and checks no app. It reads the zip of a large push into files. The gateway checks those files as it checks each push (STU-CAP-2).

#### The slices

Each slice is one rung of the ladder (D211), and its demo is a call of a real outside agent on the local stack. S0 to S3h, S2b and S5 are AGENT-SAFE. The `TOOL_PACKS` line of S5 is OWNER-GATE. S3 passed a second `spec-auditor` round on 2026-12-23, and this text holds its edits. S4 and the two flag flips are OWNER-GATE.

| Slice | Task | What it does | Tier | Needs | Fence (R7) |
|---|---|---|---|---|---|
| S0 | 6504 | BUILT 2026-12-23. The connection. An agent with no Studio scope reads the one step that turns the tools on | HIGH, the edge | None | `tests/unit/test_mcp_edge_studio_folder.py`: a connection with no `studio:write` reads the step in `whoami` and `read_playbook`, and an org off the flag reads nothing |
| S1 | 6505 | BUILT 2026-12-23, dark behind `STUDIO_MCP_PUBLISH_ORGS`. `studio_publish`, on the publish route of the page | HIGH, an outside write | S0 | `tests/unit/test_mcp_edge_studio_publish.py` (new) and `tests/unit/test_studio_mcp_publish_r8.py` (new, R8): a stale `tree_sha` writes no version |
| S2 | 6506 | BUILT 2026-12-23, dark behind `STUDIO_MCP_PUBLISH_ORGS`. `studio_push` with `replace`, and a refusal that names the owner of the app | HIGH, an outside write | S1 | The two files of S1, and `tests/unit/test_studio_folder_r8.py`: one overwrite makes one revision |
| S2b | 6521 | BUILT 2026-12-28. The zip upload replaces an existing app, and the Publish box moves its data. Dark behind the three flags of this section | HIGH, it changes records | S3d | `tests/unit/test_studio_zip_replace_r8.py` (new, R8): the check names each change and writes nothing. `workbench/control_plane/e2e/studio-zip-replace.spec.ts` (new) |
| S3a-1 | 6507 | BUILT 2026-12-23, dark behind `STUDIO_DATA_HANDOVER_ORGS`. The backup job, and `studio_export_data` for the records | HIGH, a migration and data | S1 | `tests/unit/test_studio_data_backup_r8.py` (new, R8): the backup equals the data, and org A reads no backup of org B |
| S3a-2 | 6507 | BUILT 2026-12-23, in one pull request with S3a-1, behind the same flag. The files of an export, through a download door on the edge. No answer holds the value of a sensitive field | HIGH, a new door | S3a-1 | `tests/unit/test_mcp_edge_studio_export.py`: a link of another connection, an old link and a revoked connection open nothing |
| S3b-1 | 6508 | BUILT 2026-12-23, dark behind `STUDIO_DATA_MIGRATE_ORGS`. `studio_import_data`, which stages records and changes no live one | HIGH, a migration and an outside write | S3a-1 | `tests/unit/test_studio_data_import_r8.py` (new, R8): each refusal stages nothing, and no live row changes |
| S3b-2 | 6508 | BUILT 2026-12-23, dark behind `STUDIO_DATA_MIGRATE_ORGS`. `studio_publish` with `backup_id`, the publish that migrates | HIGH, it changes records | S3b-1 | `tests/unit/test_studio_data_migrate_r8.py` (new, R8): each refusal leaves each row as it was |
| S3c | 6509 | BUILT 2026-12-24, dark behind `STUDIO_DATA_MIGRATE_ORGS`. `studio_restore_data`, and the Backups entry of the Studio menu | HIGH, it changes records | S3b-2 | `tests/unit/test_studio_data_restore_r8.py` (new, R8): overwrite, migrate and restore give the same records and bytes |
| S3d | 6516 | BUILT 2026-12-24, dark behind `STUDIO_DATA_MIGRATE_ORGS`. The migration of an app that the organization or a group installed: the prepared version, the press of the owner, and the restore of such an app | HIGH, it changes an app of other members | S3c | `tests/unit/test_studio_data_prepared_r8.py` (new, R8): no version goes live before a person presses |
| S3e | 6739 | The join gives a record view of `data/<object>.json` its object, and `studio_check` names a view that shows nothing, because it names no object or no source. A save still takes such a view. The zip upload checks first, so it asks for the repair | STANDARD, a shared join | S0 | `tests/unit/test_studio_folder.py`: `test_a_view_in_a_data_file_shows_the_object_of_that_file`, `test_the_check_finds_an_object_where_the_page_finds_it` |
| S3f | 6864 | BUILT 2026-12-26, dark behind `STUDIO_DATA_MIGRATE_ORGS`. A restore names each role that reads a sensitive field again, before the press, in the answer and in the audit row. The version that comes back names each stored level | HIGH, who sees a sensitive field | S3d | `tests/unit/test_studio_data_restore_r8.py`: `test_r8_a_restore_says_who_reads_a_sensitive_field_again` (R8). The flip of the flag waits for this slice |
| S3g | 6869 | BUILT 2026-12-26, dark behind `STUDIO_DATA_MIGRATE_ORGS`. A migration names a workflow whose start condition reads a field, a type or an option that goes | STANDARD | S3f | `tests/unit/test_studio_data_prepared_r8.py`: `test_r8_a_start_condition_that_no_record_can_meet_is_stale` (R8) |
| S4 | 6510 | The owner preview with a real Claude Code on the local stack | None | S3c | Advisory. The owner approves it on task 6502 |
| S3h | 6531 | BUILT, dark. A published field takes a new label, an added option, and required to optional, with no migration. Dark behind `STUDIO_DATA_MIGRATE_ORGS` | HIGH, it changes a live table definition | S2b | `tests/unit/test_studio_field_edits_r8.py` (new, R8): each safe change lands with each record as it was, and each other change is refused as today |
| S5 | 6734 | BUILT 2026-12-26, dark until the owner adds the `TOOL_PACKS` line of `studio-history`. Mira's own tool for the Backups sheet: `studio_backups` in the dark pack `studio-history` | HIGH for the restore, it changes records | S3f | `tests/unit/test_studio_backup_tool.py` and its R8 twin `tests/unit/test_studio_backup_tool_r8.py`: nothing changes before the member approves the card |
| S5b | 6981 | BUILT, dark with the pack `studio-history`. Mira makes a data backup: the act `make` of `studio_backups` | STANDARD | S5, S2b | `tests/unit/test_studio_backup_tool.py` and its R8 twin: a make copies the data, and it asks before it ends an older backup |

#### STU-CAP-2: a large app over the MCP (task 7360)

A Studio app may hold 5 MiB of code in 2,000 files. `studio_push` takes 1 MiB in one call, and a model must type each byte. So an outside agent saved a large app in several pushes, and a stop between two of them left half an app.

| Slice | Task | What it does | Tier | State and gate |
|---|---|---|---|---|
| B1 | 7360 | `studio_push` and `studio_check` take a zip through a one-time upload link | HIGH, an outside write | BUILT, dark behind `STUDIO_LARGE_PUSH_ORGS`. The flip is OWNER-GATE |
| B2 | 7360 | `studio_pull` gives a zip through a download link | HIGH, a new door | BUILT, dark behind `STUDIO_LARGE_PUSH_ORGS`. The flip is OWNER-GATE |

**Not in these slices.** No new tool, no new gateway route, no migration, no change of a size limit and no publish. The App Store reader of a release keeps its rules.

**B1, the push and the check.**

1. **The input.** Both tools take `zip` in place of `files`: `{size_bytes, sha256}`, both required. A call holds exactly one of the two. The zip replaces the whole app. A push to a draft needs `package_id`, `base` and `replace: true`. A new draft needs `new_name`. A check with `package_id` needs `replace: true`.
2. **The flag.** `STUDIO_LARGE_PUSH_ORGS` is empty by default. Its one reader is `agent_oauth.studio_large_push_allowed`, which also needs `studio_publish_allowed`. An empty flag gives 404 at the door, and an organization off the list gives 403. `flag_flip.py` compares the two env files only. So the owner opens agent publishing first, as a step of the flip.
3. **The schemas.** The static schemas do not change. `Tool.shape` picks a second input schema, output schema and description for an organization on the flag. So `tools/list` with the flag off is the same, byte for byte.
4. **The call** moves no byte and saves nothing. It answers `upload`: the address, the end of the link and one command for each shell. A push also answers `created` false, because nothing is saved yet. The same key after a save answers the first push, with no link.
5. **The zip command.** `acb_playbook.kit_zip` holds one command for a POSIX shell and one for PowerShell. Each one makes the zip and prints its size and its SHA-256. It takes the JSON files of the folder table (§6.5) and the files of a logic module. It also takes each `.ts` and `.tsx` file. It leaves out the kit folders, `node_modules`, `__pycache__` and each dot name. A link of the app stops the command, and the command names it, because the door cannot see a link. A folder that does not open stops it too. `kit_zip.zip_takes` is the one rule, and both commands hold it. `studio_check` with an empty `zip` answers both commands in `make_zip`, and the app kit holds them too, only with the flag on. No tool description holds them, because a client can cut a long description. A retry sends the same zip file, because a new zip has another SHA-256.
6. **The link** is in `acb_auth.studio_upload_link`. It has the prefix `msl_`, its own label, one use and 10 minutes. A connection gets 30 links in 10 minutes. Its record holds the connection, the session, the act and the target. It also holds the size, the SHA-256, the fingerprint and the digest of the key. No request can change one of them (R5).
7. **The door** is `POST /files/studio-app`, in `agent_edge/studio_app_upload.py`. It holds 2 zips at once, 1 of each organization and 1 of each connection.
8. **The order.** First come the flag, the refusal of a query, the link and the flags of the organization. Next come the writes switch, the signing key, the declared size and the slot. Then the door spends the link and reads the connection as it is now. Last come the body, the SHA-256, the zip, the key and the save.
9. **One zip reader.** `app_release.read_zip` reads the zip in a thread. With `skip_folders`, it skips a plain folder entry and still checks its path, its header and its span. The default refuses each folder entry, for the App Store. The door has one sentence for each reason code. It refuses a zip with no `app.json` at its root before it claims the key.
10. **One save.** `tools.studio_zip_sent` claims the slot of `studio_push` and sends the one write of a push. The scope, the owner check, the code right and the limits stay with the gateway.
11. **The time.** The door waits 50 seconds for the gateway, which may take 45 seconds for the checks. The wait ends before the slot of the key does. An answer that does not come leaves the key unknown, and the text says to read the draft first.
12. **No file goes in silence.** A push with `replace` deletes each stored file that the zip does not hold. The logic files stay. The store takes a `.ts` file in a kit folder, such as `types/visit.ts`. The command leaves it out. So the door reads the stored draft before it claims the key, within 10 seconds. When the push would delete such a file, it saves nothing. The text names at most 3 files. The agent then deletes them, moves them, or adds them to the zip.
    A check gives the same text as a problem with the code `zip_leaves_out`. A stored file that the command takes, and that the zip does not hold, goes. The answer to a check or a push names at most 100 of these files in `removed`, with a count of the others. `base` still decides when the draft moved.
13. **A large body.** The edge makes the JSON and the SHA-256 of a large body in a thread. It refuses a body over the 10 MiB of the gateway before it claims the key. A refusal of one file names its path when the path has a safe shape. A refusal of an App Store release still names no value.
14. **The answer to a check** holds at most 100 `other_paths`. `other_paths_left_out` gives the count of the others. A call with `files` answers as before.
15. **The record.** The edge logs ids and byte counts at the link and at the save. No log holds a link, a key or a file text. A leaked push link works one time, for one SHA-256.

**Done when.** A 5 MiB app is checked, then pushed with one save and one revision. A repeat of the key saves nothing, and a stale `base` saves nothing. With the flag off, `tools/list` is the same and the door answers 404.

**Fences (R7).** `tests/unit/test_mcp_edge_studio_app_upload.py` holds the door, and `tests/unit/test_studio_app_upload_r8.py` (R8) holds the save on a real database.

    timeout 900 uv run pytest tests/unit/test_mcp_edge_studio_app_upload.py tests/unit/test_studio_app_upload_r8.py tests/unit/test_mcp_edge_studio_folder.py tests/unit/test_mcp_edge_file_upload.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_app_catalog_ingest.py -q

**B2, the pull.**

1. **The input.** `studio_pull` takes `as_zip: true`, and it then needs `package_id`. `Tool.shape` gives the second schemas and the second description. So `tools/list` with the flag off does not change by one byte.
2. **The answer** holds `package_id`, `tree_sha`, `studio_url`, `download` and `zip_leaves_out`. It holds no file text. `download` holds the new folder, the address, the end of the link, one command for each shell and a note. No tool description holds a command, because a client can cut a long description.
3. **The files that the next zip leaves out.** `zip_leaves_out` names at most 100 stored files that `kit_zip.zip_takes` refuses, with a count of the others. Its `next_step` says what to do with them before the edit, because a push of a zip without them saves nothing (B1 rule 12). The agent keeps each one at a new path, deletes it, or adds it to the next zip by hand.
4. **The link** is in `acb_auth.studio_download_link`. It has the prefix `mzl_` and its own label. It signs the organization, the connection, the draft, the `tree_sha` and the end. It has no record, so it works again for 10 minutes. It gives no write. A revoke of the connection stops it.
5. **The door** is `GET /files/studio-app`, in `agent_edge/studio_app_download.py`. First come the flag (404), the refusal of a query, the tag and the end of the link, and the flags of the organization (403). Next come the signing key, the slot and the connection as it is now. Last comes one signed `GET /tree` as that connection. Branch 0 checks the scope and the seat, and the route checks the Studio flags and the owner. The door copies none of these checks.
6. **A draft that moved.** Another `tree_sha` at the door is 409, with no bytes. So the `tree_sha` of the tool answer is always the right `base` for the files that its own command unpacks. When an older folder exists, the command stops, and it says to use the new `tree_sha` only for files that it unpacks.
7. **The zip** holds every file of the tree. Only `kit_zip.zip_files` writes a zip. A draft over a cap of `app_release.read_zip` gets no link. The text then says to call `studio_pull` without `as_zip`, and to send only the changed files. The door checks the caps again.
8. **A path.** The tool and the door refuse an absolute path, an empty part, `.` and `..`, a `\`, a `:`, a control character, and two files or two folders that differ only in case. A disk of macOS or Windows would join two such folders, and the next push would lose a file. They give no zip then.
9. **The work.** The read of a large answer and the zip run off the event loop. The door has its own slots: 2 in all, 1 for each organization and 1 for each connection. `studio_file_download.file_out` sends the bytes, with its time limit, and it gives the slot back on each path.
10. **The command** makes a new folder and unpacks into it. It stops when the folder exists, because an unpack into it can lose local edits. An old local file would also go back into the draft with the next zip. A refusal prints its sentence and leaves no folder and no zip. The same command then works again, unless the reason says to call `studio_pull`. The link is in the `Authorization` header only.
11. **The files are data.** The note of the answer says so, because an unpacked `AGENTS.md` has no `untrusted_text` mark.
12. **The kit** names the pull, the new folder and `zip_leaves_out`, with the flag on only.
13. **The record.** A log holds ids and byte counts only. The response has `no-store`, `nosniff` and `attachment`.

**One exception.** The store takes a code file with a dot name, such as `lib/.helpers.ts`, and `read_zip` refuses such a name. So a zip cannot carry it back. `next_step` says to give the file another name first.

**Done when.** A full-size app is pulled, then pushed with no change, and the `tree_sha` is the same. The draft holds `types/visit.ts`, which the agent adds to its zip. A draft that moved gives no bytes. With the flag off, `tools/list` is the same and the door answers 404.

**Fences (R7).** `tests/unit/test_mcp_edge_studio_app_download.py` holds the door and the command. `tests/unit/test_studio_app_download_r8.py` (R8) holds the pull and the next push on a real database.

    timeout 900 uv run pytest tests/unit/test_mcp_edge_studio_app_download.py tests/unit/test_studio_app_download_r8.py tests/unit/test_mcp_edge_studio_app_upload.py tests/unit/test_studio_app_upload_r8.py tests/unit/test_mcp_edge_studio_folder.py tests/unit/test_mcp_edge_studio_export.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_studio_outside_kit.py tests/unit/test_flag_reload.py tests/unit/test_deploy_pipeline.py -q

#### The flags

Each flag is a list of org ids, and each is empty by default. The owner flips them, because an outside agent then changes apps that other members use.

- **`STUDIO_MCP_PUBLISH_ORGS`** opens S1 and S2. Its one reader is `agent_oauth.studio_publish_allowed`, which also needs `studio_folder_allowed`.
- **`STUDIO_DATA_HANDOVER_ORGS`** opens S3a. Its one reader is `agent_oauth.studio_handover_allowed`, which also needs `studio_publish_allowed`. It changes no record.
- **`STUDIO_DATA_MIGRATE_ORGS`** opens S3b to S3d, and the safe change of a published field (S3h). Its one reader is `agent_oauth.studio_migrate_allowed`, which also needs `studio_handover_allowed`. No org gets it before S3c is merged, so no migration runs without a restore.

- **`STUDIO_LARGE_PUSH_ORGS`** opens the zip of STU-CAP-2. Its one reader is `agent_oauth.studio_large_push_allowed`, which also needs `studio_publish_allowed`. It hides no tool. It adds an input to three tools, and it opens two doors of the edge.

With one of the other flags off, the edge leaves its tools out of `tools/list`, and the route answers 404 to a signed agent. The page keeps the behaviour of today.

#### Who may do what

1. **The scope.** Each tool needs `studio:write` on the connection. `studio_publish`, and each tool of S3 that changes live data, needs the new scope `studio:release` (S1). Branch 0 of the gateway checks it on the connection row, for the publish route, and the edge checks it on the token. It is not the member permission `studio:publish`, which gates a share and an approval. A member needs no such permission to publish a private app. The members of today agreed to "You publish them yourself." So a connection from before S1 cannot publish until its member signs in again and turns on "Publish your Studio apps". That switch starts off, and it shows only while `STUDIO_MCP_PUBLISH_ORGS` names an org. It also turns on "Build your Studio apps". A connection that can save and not publish reads the step in `studio_access`. The step-up 403 of the tool also names `studio:write` and the scopes that the connection holds. While the flag names no org, the consent route drops the scope from a request, and a box mint refuses it. So no grant from before a flip holds it. S1 also changes the playbook topic `studio-app`: an agent publishes only when the member asks.
2. **The app.** The rule is the rule of the page. Today only the owner of an app reads its draft, saves it and publishes it (`_require_owned` in `apps/services/gateway/gateway/routes/studio/packages.py`). When the page gets a wider rule, the tools get it too, because they call the same route.
3. **The refusal (S2).** A member who sees the installed app and does not own it gets 403 `not_app_owner`. The text names the owner. A member who cannot see the app gets the 404 of today, so the refusal shows no hidden app.
4. **Code.** The code-right gate, the code approval, the pause and the tool-version rule stay as they are.

#### S0: the connection

A connection without `studio:write` sees no Studio tool. That is the owner decision of §6.5 rule 11, and it stays. The scope starts off on the consent page, so most connections do not hold it. The agent then has no way to know why the tools are absent.

- `whoami` gains the optional field `studio_access`. The answer holds it only for an org of `studio_folder_allowed`, and only when the connection has no `studio:write`. It holds one fixed sentence. For an org off the flag, the listed schema does not name it.
- A member who does not have the Studio app reads no field, because a new sign-in does not help. The read-only door gives no field for the same reason.
- `read_playbook("studio-app")` returns the same field, under the same rule.
- A box token has no consent page. Its sentence tells the member to connect with a browser sign-in.
- **The step for the member:** "Sign in to the Metorite MCP again, and turn on 'Build your Studio apps' on the consent page."

The slice also runs the real OAuth flow on the local stack. Each other fault that the run finds gets its own task.

#### S1: `studio_publish`

| Tool | Input | Gateway route | Returns |
|---|---|---|---|
| `studio_publish` | `package_id`, `tree_sha`, `notes?` | `POST /studio/packages/{id}/versions` with `{tree_sha, notes}` | `published`, `reason`, `problems`, `package_id`, `version`, `studio_url`, `created`, `objects_created`, `fields_added`, `unchecked_screens`, `installs_behind` and `shared_people` |

1. **One route.** `POST /studio/packages/{id}/versions` gains the optional key `tree_sha`. It stands in place of `based_on` and `files_based_on`, and a body with both forms is 422. A signed agent must send `tree_sha`.
2. **Under the lock.** `publish_version` compares `tree_sha` with the locked row, in the same place where it compares the two hashes today. A stale value is 409 `draft_changed`, and nothing is written. A match also names the draft files, so the strict rule of G8b holds. The compare runs before the `DraftFilesUnnamed` branch.
3. **Stricter than the page, on purpose.** The page publishes after a person looked at the preview. It reads no import check and no compile result (`publishBlock`). An agent has no preview. So with `tree_sha` the route also runs `screen_import_problems`, outside the session, on the draft that has this `tree_sha`. It then reads the compile results of the browser (`gateway/studio/screen_checks.py`), which use the key `draft_files_sha256`. An error is 422 with the file and the message.
4. **A screen that no browser compiled.** The server has no compiler. So the answer lists such screens in `unchecked_screens`, and it does not stop the publish. When Redis does not answer, each screen goes in that list. The tool text tells the agent to run `npm run check` of the kit first.
5. **One draft, one version.** A publish does not change the draft, so the same `tree_sha` matches again. So under the lock the route compares the draft with the live version. When both hashes, the graphics (`assets`, ART-1) and the `logo` are equal, it returns that version with `created` false, and it writes nothing. `tree_sha` covers neither the graphics nor the logo, so a draft with only a new graphic still makes a version. This covers a retry after a timeout, so the tool takes no `idempotency_key`.
6. **The words of a refusal.** The edge maps each code to a fixed text. The problems of a 422 go out with `file`, `line`, `path` and `message`, in the shape of `studio_check`. A problem of `objects_out_of_sync` holds `object`, `field`, `kind` and `message`. The edge adds `file` as `data/<object>.json`, and it keeps `object`, `field` and `kind`, because S3 needs them. Each message is `untrusted_text`.
7. **The audit.** The `publish` row of `app_audit` names the member. Its detail gains `via` for a signed agent.
8. **What other members see.** A publish moves the private install of the owner. A share with named people is a grant on that install, so they get the new version at once. An org or a group install keeps its version until the owner updates it in Studio (PKG-8b). The answer gives `shared_people`, a count, and `installs_behind`, the list of the installs that kept the old version.
9. **Who is an agent.** The flag gate and the audit read `user.agent is not None`. `_acting_agent` is wider, because it also covers a run and the sandbox.

#### S2: edit and overwrite

1. **Edit.** `studio_push` with `package_id`, `base` and the changed files saves a new draft revision of that app. This works today. `studio_publish` then makes it live.
2. **Overwrite.** `studio_push` gains `replace: true`. The files are then the whole folder, and a stored file that the folder does not name goes. `PUT /tree` takes the same key, and it makes one revision. `studio_check` and `POST /tree/check` take it too, so a check and a push agree. The check names each changed logic file too. An overwrite that changes or removes a code file needs the code right, because the undo needs it. With the flag off, the listed schema does not name the key.
3. **What an overwrite keeps.** The app keeps its id, so `app.json` of another app fits. The join puts the stored id in, as it puts `new_name` in for a new draft. The app keeps its stored logo and its stored graphics (`assets`, ART-1), so the join drops both keys of the folder. The app also keeps each `logic/` file that the folder does not name, because a module is read-only here (CE-3a). The answer lists those files in `kept`. A `logic/` file with other text is 409, as today. The refusal of a new dark key also stays.
4. **Undo.** The revision before the overwrite stays in the list of G17, so the member can go back in Studio. After a migration, a revert that drops a live table is refused. The restore of S3c is then the way back.
5. **The base is still needed.** An overwrite with a stale `base` gets 409, so it never removes an edit that the agent did not see.

#### S2b: the zip upload replaces an app (task 6521)

The owner asked for this in chat on 2026-12-23: "yes, add replace-existing-app to the zip upload too." The slice adds no route, no table and no flag. The panel is `BuildAppDialog.tsx`, and its rules are in `src/lib/studio/folderReplace.ts`.

1. **The choice.** After the zip is read, the panel offers "Make a new app" or "Replace an app". Replace shows only when `GET /studio/packages` answers `can_replace` true and the member owns an app. `can_replace` is `STUDIO_MCP_PUBLISH_ORGS` for a person. The picker lists the apps that the member owns, because only the owner saves a draft.
2. **The check.** `POST /studio/packages/{id}/tree/check` with `replace` true gives a person two more keys. `base` is the `tree_sha` that the check read. `changes` holds what the overwrite does, and the route writes nothing. An agent gets the answer of S2, with no new key.
   - `files` holds `added`, `changed` and `removed`: the folder of the draft against the folder that the save would store. So a file with other spaces and the same content is no change. `kept` names each `logic/` file that stays.
   - `data.shape` holds each problem of the plan of `sync_objects` against the live tables, with its kind and its words. `data.added` holds each table and each field that the live app does not have. A new or changed formula, roll-up or lookup over records is in `shape` too, as `rules_refused`. `data.refused` holds each problem that no publish takes, such as a change of an append-only table or of a sensitive field. The panel says that Publish refuses these, and the draft may still change. The panel has its own words for each kind in `shape`, because the words of the server say that a field cannot go. All three are empty for an app with no live table. `data.labels` gives the label of each table, and the panel shows the label in place of the name.
   - A problem of the plan is not a problem of the check, because a draft may hold any shape.
3. **The backup first.** With a problem in `data.shape`, the press makes a backup (S3a) and waits until it is `ready`. Then it sends the overwrite. The panel says this before the press, and it names the end date after it. A backup that fails stops the press, and the draft stays as it was. While `STUDIO_DATA_HANDOVER_ORGS` leaves the org out, no backup is possible. Then the panel says that Publish refuses this change, and the overwrite of the draft may still go. While only `STUDIO_DATA_MIGRATE_ORGS` leaves the org out, the backup runs, and the panel says that Publish refuses the change for now. The page reads this from `can_restore` of the backups list.
4. **The overwrite** is `PUT /studio/packages/{id}/tree` with `base`, `files` and `replace` true, the route of S2. A stale `base` is 409, and the panel checks the folder again. A second press after a failed overwrite uses the same backup.
5. **"Download the data"** makes one zip in the browser from the read routes of the backup: `backup.json`, `records/<table>.json`, `files.json`, the bytes of the files, and a `README.md` for the coding agent. It holds no sensitive value, as the export of S3a. The zip takes at most 200 MB of files. `files.json` and the panel name each file that it leaves out, and why.
6. **Publish stays a separate press.** The Publish box shows a 409 `objects_out_of_sync` as today. While `STUDIO_DATA_MIGRATE_ORGS` holds the org, it also offers "Back up the data and publish". It says that each record keeps its values, that the values of a removed field and the records of a removed table go from the live app, and how long the backup stays. It names each table that goes.
   - **What goes.** For a person in such an org, the 409 also holds `move`: each table and each field that goes, uncut, `live_version`, and `possible`. The box shows this list, because the member agrees to it. `possible` is false when no migration carries a problem, and then the box makes no offer.
   - **Which backup.** `GET .../backups` gives `live_version`, and `used`, `staged` and `staged_removed` for each backup. The press takes the newest ready and unused backup of the live version that holds the records of a coding agent. Else it takes the newest ready and unused one, else it makes one. So an upload and a publish use one backup.
   - Then it sends `POST /studio/packages/{id}/versions` with `backup_id` and `remove_objects`, the publish of S3b. It repeats the call while the answer is `running`.
   - Each press reads the list of the backups again. When the staged records are not the ones that the box named, it publishes nothing and shows the new list. The box names the records that the agent sends and the ones that it asks to remove.
   - Each press also sends `seen`: the live version and the two counts that the box named. The job compares them under the lock of the backup. A difference is 409 `live_changed` or `staged_changed`, and nothing goes live. So no import in the queue changes what the member agreed to.
   - A press with no answer keeps its backup. When that backup was used, the next press reads its result. In each other case nothing went live, and the next press starts from the list of now.
   - On `data_changed`, `no_backup`, `backup_used` or `backup_not_ready`, the press makes one new backup and tries once more. With the records of an agent it does not, because a new backup drops them. The box then says that the agent must export the data again, or that the member can delete that backup.
   - `tables_removed` publishes nothing. The box adds the tables to its list, and the member presses again.
   - The press also runs the import check and the compile check of each publish, so it can answer 422.
   - A person may name the draft with `based_on` and `files_based_on` here, because the page holds those two. The route makes the `tree_sha` from them, and the lock compares it. An agent still sends `tree_sha`.
   - A record that does not fit is 409 with its words, and nothing changes. The coding agent of the member then sends the records with `studio_import_data`, and it publishes with that backup. `records_do_not_fit` and `objects_out_of_sync` show each record or field in the Problems panel.
   - The line of the box that no table or field can go (`HONEST_LINE`) hides while this offer shows, because it is then false.
   - An app that the organization or a group installed gets a prepared version (S3d), and the box shows it.
7. **The way back** is the Backups sheet of S3c.
8. Check: these four, with a database of `dev_db.sh` for the first one.
   - `uv run pytest tests/unit/test_studio_zip_replace_r8.py`: the check, each flag state, a stale base, an agent with two hashes (422), and the chain of overwrite, migrate and restore.
   - `uv run pytest tests/unit/test_chat_parity.py`: each new page action has its row. The start of a backup is a debt that task 6981 pays.
   - `npx vitest run src/lib/studio/folderReplace.test.ts src/lib/studio/publishMove.test.ts src/lib/studio/publish.test.ts src/lib/studio/dataBackups.test.ts`: the words, the zip with no withheld file, and which backup the press takes.
   - `npx playwright test --project=ci e2e/studio-zip-replace.spec.ts`: the member uploads, replaces, downloads, publishes and restores, and a failed backup replaces nothing.

#### S3: the data

**Today.** `sync_objects` refuses a publish that removes or changes a published table or field, with 409 `objects_out_of_sync`. So no data goes away today, and no app can change its data shape. S3 opens that change, with a backup in front of it.

**A shape change** is any problem of these kinds in the plan of `sync_objects`: `object_removed`, `field_removed`, `field_changed` and `required_over_records`. A new or changed formula, roll-up or lookup over records counts too (`rules_refused`). The plan gets a kind of its own for them, `computed_changed`. The migration writer alone allows it, and it computes each value again. Each other kind stays a refusal. An object with `append_only` takes no shape change, because its records are a ledger. The publish names it and stops.

**The flow of the agent:**

1. It pushes the new folder. The draft may hold any shape.
2. `studio_publish` answers 409 `data_shape_changed`, with each problem. Nothing is written.
3. `studio_export_data` makes the backup and gives the records and the file links. The agent keeps a copy on the disk of the member.
4. The agent writes the migration on its own machine. It sends the new records with `studio_import_data`.
5. `studio_publish` with `backup_id` publishes the version and moves the data, in one transaction.
6. `studio_restore_data` with `backup_id` puts the old version and the old data back.

**The backup (S3a).** A new module `gateway/studio/data_backups.py` owns it. `objects_store.py` and `files_store.py` hold each statement that reads or writes a live table, the copy into a backup included. `data_backups.py` holds each other statement of the backup tables.

| Table | What a row holds |
|---|---|
| `studio_data_backups` | One backup: the package, its live version, the reason (`export` or `before_restore`), the member, the counts, the bytes, the data mark, the job state, `created_at` and `expires_at` |
| `studio_backup_rows` | One whole row as JSON, with its old id and its kind: `object`, `field`, `counter`, `record` or `history` |
| `studio_backup_files` | One file: each column of `studio_record_files`. An upload keeps its `object_key`. A render keeps its bytes. No unique key on `object_key`. A staged upload, which has no record, is not copied |
| `studio_migration_rows` | One migrated record of S3b: the backup, the object, the record id, and the values or null |

- Each table is tenant-scoped with FORCE RLS (R5). Each one cascades from the package, so a deleted app leaves no copy of its data. The delete of an app removes its backups in chunks, before the history and the records, and its preview gives their count. A delete that meets a running copy answers `store_busy`, because it holds the org lock and must not wait. A member purge deletes no backup, because the data belongs to the org (D63). The dialog of the delete counts the backups too. Fence: `tests/unit/test_admin_member_purge.py`.
- **The backup is whole.** The server copies every object, field, counter, record, history row and file of the package. It reads one REPEATABLE READ snapshot (`tenant_session(org, isolation="REPEATABLE READ")`), so it takes no org lock. It locks the upload rows alone, at its end. So a delete of an upload waits for a short time, and each other write goes on. A serialization error (40001) or a deadlock (40P01) runs the copy again, at most three times in all. Then the backup is `failed`. The copy is `INSERT ... SELECT`, so no record leaves Postgres. The hot rows are not copied, because the store computes them. The graphics of the app (`studio_app_assets`) are not copied, because no publish deletes one.
- **The bytes of an upload stay in one place.** `files_store.held_keys` also counts the keys of `studio_backup_files`. So the daily sweep never deletes bytes that a backup names. The copy takes the uploads last, in id order, and it locks each upload row FOR KEY SHARE. So the sweep cannot delete a row before the backup commits. A render needs no lock, because its bytes are in the snapshot. An upload that only a backup names does not count in the storage of the org, for 30 days at most.
- **The data mark** is a hash of the live version, and of the id, the record count and the newest history id of each object. Each record write makes a history row, so a later write changes the mark.
- **It is a job.** The edge stops a request after 10 seconds, so a long copy cannot run inside a call. The POST writes the backup row with the state `running`. It waits at most 5 seconds for a small copy, and then it answers. The job copies all rows in one transaction and sets `ready` in the same transaction. The agent reads the state with `studio_export_data`. One backup of an app runs at a time, and one process runs at most two. The job marks itself as background work, so it never takes the connections of the pages. A job past `BACKUP_TIMEOUT_MS`, 120 seconds, or a gateway that stops, gives `failed`, and no partial backup exists. The job writes `seen_at` while it waits for its turn and before each try. A read, a new export or the daily loop closes a `running` backup that no job has seen for 180 seconds.
- **The size limit** is `BACKUP_ORG_BYTES`, 4 GiB of rows and render bytes for an org. Two copies at one time can pass it by one backup. An expired backup does not count. A new export first replaces the oldest unused exports of the same app, when they leave no room for it. It never ends a backup of another app. Past the limit the job ends `failed` with the reason `too_large`, and the answer gives both sizes. A migration then cannot run, so no data goes without a backup.
- **A backup lives 30 days** (`BACKUP_DAYS`). A daily loop of its own deletes an expired backup in chunks. It has no switch, because an old copy of member data must go. With no backup it does nothing. A backup that a migration used keeps its 30 days from the migration. An app keeps at most 5 unused backups with the reason `export`, and a new export replaces the oldest one.

**The export (S3a).**

| Tool | Input | Gateway route | Returns |
|---|---|---|---|
| `studio_export_data` | `package_id`, then `backup_id`, `object`, `files`, `cursor` and `limit` for each page | `POST /studio/packages/{id}/backups`, then `GET .../backups/{backup_id}`, `GET .../backups/{backup_id}/records` and, with `files` true, `GET .../backups/{backup_id}/files` | `backup_id`, `expires_at`, `state`, `objects` (name, fields, count), `records` (id, the values as one U text of JSON, and the times), `withheld`, `files` (id, record, field, name, type, size, `link`), `download` (the address, the command for two shells and the end time) and `next_cursor` |

- **Only the owner of the app reaches these routes.** The owner reads every row today. A wider right needs a new decision here first.
- **A sensitive field stays inside Metorite (SHARE-2).** The backup keeps each value, because a restore needs it. The export leaves out each field whose level is not `normal`, in the backup or in the app of now, and `withheld` names it. An unknown level counts as `restricted`. The rules of the backup raise a computed field too, so a formula that the app dropped still binds its old values. A PDF that the app made prints values of the record, its lines and its relations. So each one is `withheld` when any table of the app holds a sensitive field: the list gives its id with no name and no link, and the bytes route answers 422. An upload of a member goes out. S3b keeps the value of a withheld field on each record that stays. An import that names a withheld field is 422. A publish that removes or changes a withheld field, or a staged null for a record that holds a value in one, is 409, and the text names the field. A table in `remove_objects` that holds a value in a withheld field is 409 too. A restore (S3c) keeps the higher level of the backup and of now, so a level never goes down. Fence: `tests/unit/test_studio_data_backup_r8.py`.
- **The scope.** Each tool of S3 needs `studio:release` and the owner's own right in Studio. The consent text of that scope always says that the agent reads the records and the files of the apps. It also says so while `STUDIO_DATA_HANDOVER_ORGS` is off. Else a member who agreed between the two flips would never read of the data.
- **A file link** opens a download door on the edge, `agent_edge/studio_file_download.py`, at `GET /files/studio`. It follows the pattern of `acb_auth.agent_upload_link` and `agent_edge/file_upload.py`. The link works for 10 minutes, for one file of one backup, and it is in the `Authorization` header only. The door reads the connection again, so a revoked connection opens nothing. The link carries no key of the object store. The bytes go through in chunks, and a send that takes more than 120 seconds is cut. The door sends at most 2 files of an org at once, so one stream of the gateway stays for the members. A file whose bytes the store lost answers 410, because a new backup does not help. Fences: `tests/unit/test_mcp_edge_studio_export.py` and `tests/unit/test_studio_data_backup_r8.py`.
- **The page size** is at most 500 records and 1 MB, or 100 files.
- **One link, no stored state (S3a-2).** The link is a signed value that names the org, the connection, the app, the backup, the file and the end time (`acb_auth/agent_download_link.py`). It opens the file again until its end, so a transfer that broke needs no new link. The bytes route reads `studio_backup_files`, and never the live table.
- Each backup that is ready writes one `app_audit` row, `package.data_backup`, with the counts and the connection. The first read of its records by each connection writes one row, `package.data_read`. No row holds a value of a record.

**The import and the publish that migrates (S3b).**

| Tool | Input | Gateway route | Returns |
|---|---|---|---|
| `studio_import_data` | `backup_id`, `tree_sha`, `object`, `records` (each: `id?`, with `data` or `remove` true), `start_over?`, `idempotency_key` | `POST /studio/packages/{id}/backups/{backup_id}/import` | `staged`, `total`, `ids`, `problems` (record, field, message) |
| `studio_publish` | The input of S1, with `backup_id`, and `remove_objects` | The route of S1 | The answer of S1, with `state`, `migrated` (per object: kept, changed, added and removed), `record_problems` and `stale_views` |

0. **The order of the build.** S3b and S3c merge behind `STUDIO_DATA_MIGRATE_ORGS`. The R8 test of S3c runs the whole chain: overwrite, migrate and restore, then it compares the rows, the ids, the times and the bytes.
1. **Staged, never live.** An import writes `studio_migration_rows` only. A call stages each of its records, or none of them. The id of a new record comes from `idempotency_key` and its place in the call, so a repeat makes no second record. `tree_sha` guards the call only, and the staged records stay after a new push. The publish checks each one again. `start_over` removes the staged records of the backup first. An import refuses a computed value, an auto-number and a filled field, unless the value is the value of the backup. The publish refuses a file that two records name. It checks each record against the manifest of the draft, with the validator of a record write. No member sees a staged record. A second import of the same record replaces the first one.
2. **What a record becomes.** A staged record takes its new values. A staged null removes the record. A record with no staged row keeps its values, less the removed fields. So an agent that drops one field sends no records at all.
3. **No silent loss.** Each record that keeps its values must fit the new shape. If one does not fit, the publish is 409 `records_do_not_fit`, with the first 50. A removed table that holds records must be in `remove_objects`, and the refusal gives its count.
4. **The ids stay.** A changed record keeps its id, its author and its creation time. So a relation from another table stays good. A new record with an `id` that the backup does not hold is 422.
5. **The files.** A staged record names a file by its id from the backup. The file moves to the field and the object that name it. A file that no record names goes from the live app and stays in the backup. An import of new bytes is not in this slice.
6. **One transaction, as a job.** With `backup_id`, the publish runs as a job. The call waits 5 seconds for it, and then it answers `state: running`. The key of the job is the backup and the `tree_sha`, and its state is on the row of `studio_data_backups`. So a call with the same two values gives the state and then the version, and no second job starts. The job locks the `apps` row, then the org lock, then the backup row FOR UPDATE. It sets `used_at` in the same transaction. The limit of 5 skips a used backup, and it skips a locked one, as the expiry does. A used backup expires 30 days after the migration. A migration writes no record into a live append-only table, or into a table that one logic module writes. It compares the data mark with the mark of the backup, and a difference is 409 `data_changed`. Then it writes the version, the objects, the fields and the records, and it moves the installs. A fault at any step rolls back all of it.
7. **Computed values.** The store computes formulas, roll-ups and hot rows again after the move, with its own functions. An auto-number keeps its value and its counter. A sent record with no state gets the first state of its state machine, as a create does. A record of the backup with a pinned state (item 8) keeps what it has. It may take each state that the rule declares, but it may not lose its state. A field holds at most 20 files, as in a record write.
8. **Hidden data (SHARE-2).** The rule of the export holds here too, and no answer may tell what a hidden value is. The agent writes the draft, so a check of a hidden value against the draft answers a guess. `objects_store.move_guard` decides from the definitions only, for the import and for the publish:
   - A migration cannot change or remove a sensitive field, or add or change a rule that reads or fills one. A new label is allowed.
   - A key that a rule reads beside a sensitive key is pinned: the record keeps its value, and a new record cannot set it. The pin follows a formula, a lookup and a roll-up to their inputs, also in the source table. No new rule fills a pinned key, and its definition stays.
   - A table with a sensitive or a pinned field, or that a sensitive relation names, loses no record.
   - A hidden value counts at the largest size of its field, up to half of the record cap. Only a hidden value above that half can still make a record too large.
   - The member makes such a change in Studio.
9. **No events.** A migration starts no workflow and rings no bell. It writes one `app_audit` row, `package.data_migrate`, with the counts.
10. **The installs.** An old version on the new shape would break the app for other members. So S3b takes only an app with no org install and no group install. The private install of the owner moves with the publish, as today. Each other app takes the prepared version of S3d.
11. **The time limit** is `MIGRATE_TIMEOUT_MS`, 60 seconds. The job holds the org lock, so each Studio write of the org waits or gets 503 in that time. Past the limit everything rolls back, and the answer is 409 `too_slow`.
12. **What goes stale.** The answer lists the saved views that name a removed table or field, but not the private view of another member. They stay, and the member repairs them in Studio. S3d adds the workflow triggers to the list. A migration is 409 `batch_open` while a batch of the app is open. The history rows keep the old values of a removed field, because they are a record of what happened. The writer deletes the counter row and the file rows of a removed field. Each changed, added and removed record gets one history row, with the member and the connection.
13. **A removed record that another record names.** A staged null on it is 409 `records_do_not_fit`, with both ids, unless the other record drops the relation in the same migration. The writer checks the whole new set of records before it commits.

**How the job of S3b-2 writes.** All steps are one transaction, after the locks of item 6.

1. It compares the data mark. It also refuses a live file that the backup does not hold, because a render makes no history row. So the rows of the backup equal the live rows, and the job reads the old records from the backup.
2. It works out each final record in memory, from the record of the backup and the staged row. A sensitive value and an auto-number come from the backup. A field that became sensitive after the import refuses its staged value.
3. It takes each record of the app out of the live tables. An append-only table is the exception: its records stay in place, and a change of its shape or its records is refused.
4. It removes the fields and the tables that go, and it changes a changed field in place. So a field keeps its order and its stored level, and the higher level wins.
5. The sync of each publish then runs as it does today. The tables are empty, so its rules for records do not stop it.
6. It puts each record back with its old id, author and times. A table that a roll-up or a lookup reads goes first. The store computes each formula and roll-up again. A lookup computes again only when its rule or its input changed.
7. It checks each staged record, each record that goes, and each record under a new rule. An old rule reads another record only when a key that it reads changed, so a field that goes checks no old data. It checks each relation to a record that goes. It names at most 50 problems, by table, id and field, and never a value.
8. It puts each file back from the backup, at the record and the field that name it. It writes the history rows, the audit row and the result of the job.

The limit is 50 MB of record text for one migration, and a process runs one migration at a time, because the job holds the records in memory. The next one waits in a queue, and `state` stays `running`. After the wait, the job reads the flag and the connection of the agent again. Past it the answer is 409 `too_large`, with both numbers.

**The apps of other members (S3d).** A new version starts as `auto`, and an org install needs `approved`. An agent can never approve (STU-CF-1a). So the publish of S3b cannot move those installs in one transaction.

1. **The agent prepares.** `studio_publish` with `backup_id` runs the whole job of S3b, and then it rolls the transaction back. A second transaction writes the version. It is not live, and it changes no table, no record and no install. `app_versions.prepared` marks it, and it counts as an older version only after its `publish` audit row. So it closes no write of a member of the live version. The answer is `state` `prepared` with the counts of that run.
2. **What waits.** `studio_data_backups.prepared` (migration 851) holds the version, the draft hash, the tables that go and the counts. One app has one prepared version, and a newer one takes its place. An import on the backup takes it back, because the counts are then old. It also ends a job that runs, so no job stores the counts of older rows. A press that fails keeps the version and its approval. The backup stays unused, with its expiry.
3. **The owner reads.** `GET .../backups/{backup_id}/prepared` gives the counts, the installs, the number of people with a share, what each install newly asks, what goes stale, and each sensitive field that the press opens. `closed_objects` names each open table that takes roles (SHARE-2c-2c). The read takes no lock. The Publish box of Studio shows it. A read of another app shows the name and the owner of that app, and never its id (BRAIN-9a).
4. **The owner presses.** `POST .../backups/{backup_id}/publish` takes `version`, `files_sha256`, `consent_hash` and `installs`, the values of the read. It makes the version live, migrates the records and moves each install in one transaction. A difference is a 409, and nothing changes. A data mark that changed is 409 `data_changed`, and the agent exports again.
5. **The gates.** The press uses the gates of `POST .../install`: the right `studio:publish`, the consent, and the approval of the version. With `STUDIO_SELF_INSTALL_ORGS` the press of the owner is the approval. Without it, another holder of `studio:publish` approves the prepared version first, and the box asks for that.
6. **Only a person presses.** An agent, a run and a sandbox call are 403. No edge tool names the two routes (`NEVER_ON_THE_EDGE`).
7. **The restore.** The owner restores such an app too, and the installs move with it. When the version of the backup is still live, no install moves. An agent gets 409 `installs_behind`. With an org install, the old version needs an earlier approval. The consent holds when each install agreed to the same terms before, by its audit row. A removal of the install ends that agreement. Else the answer is 409 `approval_needed`, and the text says to remove that install first. A restore that leaves a sensitive field out of `exports` asks for other terms, so no install agreed to them before. The answer is then 409 `approval_needed`.
8. **The workflows.** The answer lists each published workflow with an enabled trigger that starts on a table or a timer that goes. It also lists one whose start condition no record can meet: the field goes, a condition can no longer read it, or the value does not fit it (S3g). Each workflow counts once for a table. It names only the workflows of this member, and the box counts the others.

**The restore (S3c).** `studio_restore_data` takes `package_id`, `backup_id`, `tree_sha` and `idempotency_key`. Its route is `POST /studio/packages/{id}/backups/{backup_id}/restore`.

1. It takes the locks at READ COMMITTED first. Then it copies the data of now in the same transaction, with the reason `before_restore`. So no write falls between the copy and the change, and a member can undo a restore. This copy ignores the size limit and the limit of 5.
2. It calls `packages_store.rollback` to the version of the backup. That makes a new version, and the draft of now stays in the revisions. When the version of the backup is still live, it skips this step. A version that the rules of today refuse gives 422 with the problems, and nothing changes.
3. It puts back each object, field, counter, record, history row and file with its old id and its old times. `define_object` makes new ids, so the writer of S3b gets one insert path that takes them.
4. All steps are one job and one transaction, with the locks, the hidden-data rule and the install rule of S3b.
5. An append-only table keeps its rows and its shape of now, because they are a ledger. A formula, a roll-up or a lookup of now stays too. A restore that must remove such a table is 409 `append_only`. So is one whose old version does not fit the ledger of now, such as a relation to a table that goes. The backup then stays. A total over a ledger follows the rows of now, so the restore computes it again, with each formula that reads it. It reads only the parents of a ledger row that differs from the backup. The record keeps its times. When a rule of the old version refuses the new total, the answer is `append_only` too.
6. A counter takes the larger of its two values, so no auto-number comes twice. The room for an index goes first to the fields that a rule or the `access` reads. With no room for them, the answer is 409 `org_full`. Any other hot field with no room comes back without its index, and the answer names it. A cap on the tables or the records of the org is 409 with the numbers, and nothing changes.
7. A render file takes the new version only when the backup holds it at its live version, and when each table has the `access` and the field levels of the backup. An older render keeps its number. A render of an app that is more closed now keeps its number too, because it can print a value that a viewer may not read now. Such a file stays closed to a viewer, and the owner makes it again.
8. When the rules of today refuse the old version, the backup stays readable, and it does not expire until the owner deletes it. A newer export never replaces it.
   - The new version and the draft hold the old manifest as the tables are now. So an undo and the next publish find a manifest that equals the rows.
   - A level is never lower than the stored one. A table with a restricted field stays closed.
   - A view of the old version can read a field that is restricted now. The restore keeps the view as it was, and the door refuses that filter, sort, group or total. The next save or publish names each such view, and one save can correct them all.
   - An export of the old version leaves out each field that has a level now (BRAIN-9a). An export with no field left goes. No other app read such a field before the restore.
   - A table that must close needs one role. An old version that names 16 roles already has no room for it, so the restore is 422 and the backup stays.
   - A field with a stored level declares it in the new version (S3f). So the levels that the versions give are never lower than the store. An install that agreed to the old version agrees to this one too, because a level opens nothing.
9. A record that a member made after the migration goes from the app. The answer gives that count, and the backup of step 1 holds the record.
10. A key starts one restore. It stays used after the owner deletes the backup of step 1, and the answer is then 409 `key_used`.
11. The restore says who sees what (S3f, task 6864). It compares the live version with the version that comes back, each with the levels of its rows. For `revealed` and `more_roles`, it also compares with what the members of each older install of the org or of a group read now, because those installs move (task 6901). Such a member reads no table whose `access` is not the one of the live version. `sync.revealed` names each role that reads a sensitive field again, and `closed_objects` names each open table that takes roles. `more_roles` names each field that only a member with two roles or more reads again. `sync.chat_readers` names each role that read a field in the app, and whose AI chat reads it again too (task 6886). `sync.exported` and `sync.copied` name each field that other apps can read again, or keep a copy of again (BRAIN-9f). The audit row holds `revealed`, `chat_readers`, `more_roles`, `exported` and `copied` (task 6900). `GET /studio/packages/{id}/backups/{backup_id}` gives the owner the same lists in `restore` before the press, and it writes nothing. The press sends the live version of that read, and a new live version is 409 `app_changed`. An agent does not get the lists there. It reads `revealed`, `chat_readers` and `more_roles` in the answer of the tool, and `exported` and `copied` while `STUDIO_APP_EXPORTS_ORGS` holds the org.

**The page.** Studio shows the backups of an app in its menu, with the date, the counts, the expiry and Restore. The entry shows only for the owner of the app, while `STUDIO_DATA_HANDOVER_ORGS` holds the org. Restore needs `STUDIO_DATA_MIGRATE_ORGS` too. A person sends no `tree_sha`, because the dialog says that an unsaved edit goes. The dialog also names who reads a sensitive field after the restore, and no press restores before that read. It names each version that waits for Publish and ends with the restore (task 6887). A read of the job that is refused after a first `running` answer says that the restore may have worked. The owner can also delete a backup. It uses the shared `ConfirmDialog`. This is part of S3c, and it needs the captures of a UI change.

**The chat (S5, task 6734).** Mira does what the Backups sheet does. ONE tool, `studio_backups(package_id, act, backup_id)`, joins `studio_revisions` in the dark pack `studio-history`. It sends the routes of the page as the member of the run, and it adds no route, no table and no flag. The pack stays off until the owner adds a `TOOL_PACKS` line.

1. **`list`** gives the backups, newest first: the date, the counts, the expiry, the reason and the version that waits for the owner. A running or failed copy says so. A `before_restore` row that runs is a restore that still runs.
2. **`restore`** ALWAYS shows one card, in a clear chat too.
   - Before the card, the tool reads the backup. Its `restore` holds the lines of S3f, `installs`, `shared_people`, `makes_version` and `tree_sha`, from one transaction. A read that fails, or that has no `live_version`, shows no card.
   - The card holds the date and the counts. It says that the records added after the backup go from the app, for everyone who uses it.
   - It names each org and group install that moves, and the number of people with a share. It holds each line of S3f too. No cap hides one of these lines. A card that cannot hold them is refused, and nothing changes.
   - When the restore makes a version, the card says that the draft goes back too.
   - When the restore makes a version, the card names each version that waits for Publish (`ends_prepared`). The new live version is above it, so no press can publish it later, and the undo does not bring it back. A restore to the version that is still live ends no version that waits. It can bring back the data that the waiting version needs.
   - After one `running` answer, a refusal of the next read does not say that nothing changed. It says that the restore may have worked. A refusal that the job itself wrote keeps its words.
   - The POST sends the `tree_sha` and the `live_version` of the read. A save or a publish behind the card is a 409, and nothing changes. An install that a member adds behind the card moves too, as in the page.
   - One approval sends one key. The tool reads the job of that key for at most 90 seconds, and then it says that the restore still runs.
3. **`delete`** ALWAYS shows one card with the date and the counts. It says that the copy goes for good, and that the app does not change. The card also says when the delete ends the undo of a restore (`before_restore`), and when a version that waits goes with the backup.
4. **`prepared`** reads the version that waits (S3d): the counts, the installs with what each one newly asks, what opens, what closes, what goes stale and the approval. It writes nothing. The answer holds the path of the Studio page, and the member presses Publish there. It says when the press cannot work: the records changed, the member has no share right, or a later publish took the place of the version. A cut text says that it is not the whole list.
5. **No tool presses.** The press of S3d stays an act of a person, so `studio_backups` never sends `POST .../publish`. The route reads a chat call as a person (`_acting_agent` is False), so only the tool holds this rule. `test_studio_backup_tool.py` fails when an act sends that route. The owner confirmed the rule on 2026-12-27 (answer 62e27de6, task 6734): "Only my press in Studio". So the row is a `member-only` exemption of `chat_parity.py`. `studio_request_approval` pays the row of the approval request.
6. Each text of a person comes in one `UntrustedFrame` block. The words of a refusal of the server come with no frame, as in each other Studio tool. They can hold the label of a table of the member's own app. Each 404 gives one sentence. A status of 500 or more after a write says that the act may have worked, and to list the backups first.
7. `DEBT_CEILING["studio"]` goes from 15 to 9: five rows have a tool, and the press is exempt. `dataBackups.ts` writes the full path of the restore and the delete, so the parity reader names each route.
8. **`make`** (S5b, task 6981) starts a backup with the POST of the page, and reads the copy until it is ready or failed. It changes no app and no record.
   - It starts at once in a clear chat. A chat that read outside mail shows one card first, as each other write.
   - An app keeps five unused backups (`KEEP_UNUSED`), so a new one ends the oldest. The list route marks each such backup with `ends_next`, from the query of the copy itself. The act then shows one card, which names each one. A delete always asks, so this end asks too.
   - After the yes, the tool reads the list again. When another backup would go, it starts nothing and says so. A publish or a copy between that read and the start can still change it, and the answer then names what went.
   - The storage limit of the organization can also end an older backup, and no read knows that before the copy. So a ready answer names each backup that went (`replaced`). An answer that does not know how the copy ended says that an older backup can go. A copy that failed ends no backup.
   - A copy that runs already is the answer. The tool then says that a change made after its start may not be in it.
   - After 90 seconds the tool says that the copy still runs. A read that fails never says that no backup was made.
9. Check: `uv run pytest tests/unit/test_studio_backup_tool.py tests/unit/test_studio_backup_tool_r8.py tests/unit/test_chat_parity.py` on a database of `dev_db.sh`.

**What S3a-1 proves.** Each line is a test in `test_studio_data_backup_r8.py`, or in `test_mcp_edge_studio_export.py` for the tool.

- The backup holds each object, field, counter, record, history row and file, with the same ids, times and bytes.
- A write during the copy is not in the backup, and the write does not wait.
- A later record write changes the data mark. A read does not.
- Org B gets 404 for a backup of org A, and RLS alone returns no row.
- A member who does not own the app gets the refusal of the publish route. With the flag off, each route is 404 and no tool shows.
- A connection with no `studio:release` reaches no route.
- The sweep keeps a key that only a backup names, and drops it after the backup goes.
- A copy that fails, or that takes too long, gives `failed` with no row of the copy. The next export works.
- Two exports at one time make one job. A sixth unused backup replaces the oldest one.
- A backup past its 30 days goes with the daily loop, and a delete of the app removes its backups.
- The pages of the export give each record once, at most 500 records and 1 MB for a page.

#### S3h: a safe change of a published field (task 6531)

**Why.** A publish refuses each change of a published field. So a member cannot rename a label or add an option without a backup and a migration, although no record changes. The task comes from the architecture review of 2026-12-23.

**What is on main already.** S3b, S3c and S2b carry each change that touches records. Such a change is a new type, an option that goes, optional to required, a new `to`, or a field that goes. They back up first, name each record that does not fit, and restore. S3h adds no second path for these.

**The safe changes.** The sync writes these three in place, and it rewrites no record:

1. **The label**: a new one, a changed one or none.
2. **The options of a `select` or `multiSelect` field**: each stored option stays. The new list may add options and change the order.
3. **Required to optional.**

A field with one safe change and one other change is `field_changed`, and nothing of it lands. The task also names a longer maximum length. No field has one, because the store caps each text type for all apps. The `max` of a rating stays `field_changed`.

**The rules:**

1. **One reader, one writer.** `objects_store` holds one function that says if a change is safe. `_plan_fields`, `data_changes` and the writer call it. `set_field_options` (CRX-1a) uses the same writer. The writer takes the org lock and the lock of the object row. Then it compares again with the stored field. The edits run in the SAVEPOINT of `_apply_sync`, after pass 1 of the rules and before pass 2. So a new rule can read the edited field.
2. **The writer keeps the rest.** It writes the label, the options and `required` over the stored spec. The type, `hot`, the stored level and each other part stay.
3. **The caller asks for it.** `sync_objects`, `data_changes` and `_plan_sync` take `edits`, which is false by default. Only the publish path of a Studio app (`_land`, `_with_move` and `_replace_changes`) sends it. The sync of a system package (`packages_store._sync_system`) never does. After a roll back of the code, an older release would refuse the longer options. The CRM would then answer 503.
4. **The flag is `STUDIO_DATA_MIGRATE_ORGS`.** Its reader is `flags.data_migrate_allowed`. S3h adds no flag. An option that was added goes away only through a migration, so the two belong together. With the flag off, each answer is the one of today.
5. **An older installed version keeps its label.** The org and the groups can stay on an older version (S3d). `InstalledApp.project` takes the label of a field from the installed version. That is the text that they agreed to. The options and `required` come from the store, because a record of now can hold a new option or no value. So a plain publish loosens `required` for those members too, as a rule of the store does. The card of a workflow write takes its labels from the installed version too, also for a line.
6. **A ledger takes a safe change.** An `append_only` table takes no shape change, but a safe change touches no record. A restore keeps the rows of a ledger. So `fit_to_rows` gives each field of a kept ledger the label, the options and `required` of its row. It does the same for the level. The restore sync sends no `edits`.
7. **The way back.** No route rolls back without a restore. A member reverts the draft to an older revision and publishes it. The label then changes back in place. An option that it lacks, and optional to required, are `field_changed`, and the migration of S3b carries them.
8. **The answers.** `sync.fields_edited` holds one row for each part that changed: the object, the field and `label`, `options` or `required`. It is absent when it is empty. The audit row names the same, and no value, also when a publish changes nothing else. `studio_publish` of the MCP (its output schema is closed) and `_published` of the tools of Mira pass each row on. `data.edited` of the folder check lists the same before a replace, and the zip panel names each one.
9. **With a migration,** `_land` works out the list before `_start_move`, because `reshape` writes the whole new field first. So the answer, the prepared answer and the audit row name the same changes.
10. **A sensitive field.** `move_guard` stays as it is. A new option on such a field beside a migration is refused, so the member publishes the safe change first.
11. **The words of the page.** The note on a live field in Studio says which changes need a move of the data. It uses the new words only when the answer of the package says that the org may change fields.

**Fences (R7):**

- `tests/unit/test_studio_field_edits_r8.py` (new, R8). Each safe change lands, and the records, the history and the hot rows equal those of before. Each other change, alone or with a safe one, is `field_changed`. With the flag off, each safe change is refused as today. Org A changes no field of org B. An install of an older version keeps its label and accepts a record with a new option. A sync that sends no `edits`, as the one of a system package, refuses a changed label. A stored level stays, and so does `hot`. A new formula on a field that turns optional lands in the same publish, and so does a new state with its option. A ledger with a safe change restores an older backup, and the undo of that restore works. A publish with only an edit writes its audit row. A migration names its safe changes.
- `tests/unit/test_studio_field_edits.py` (new): only the publish path of `routes/studio/packages.py` sends `edits`, and the card of a workflow shows the label of the installed version.
- `tests/unit/test_studio_field_edits_r8.py` proves the chain for a type change too: backup, migrate, publish and restore, with the records equal at the end.
- `tests/unit/test_mcp_edge_studio_publish.py`: the MCP gives the same list as the page. The test of `_published` proves the same for Mira, and a vitest proves the zip panel and the note on a live field.

#### Out of scope

- A share or a first install by an agent.
- An import of new file bytes.
- A migration of an app that the member does not own.
- A shape change of an append-only table, or of a system package.

#### The fence commands

    timeout 900 uv run pytest tests/unit/test_mcp_edge_studio_folder.py tests/unit/test_mcp_edge_studio_publish.py tests/unit/test_studio_mcp_publish_r8.py tests/unit/test_mcp_edge_coverage.py -q
    timeout 900 uv run pytest tests/unit/test_studio_data_backup_r8.py tests/unit/test_mcp_edge_studio_export.py tests/unit/test_admin_member_purge.py -q
    timeout 900 uv run pytest tests/unit/test_studio_data_migrate_r8.py tests/unit/test_studio_data_restore_r8.py -q

## 7. The skill creator

The skill creator replaces the Agent Workshop (D141). A member does not build a second assistant. The member teaches Mira a new skill.

1. **Describe.** "When someone asks for a quote, use our price list and this template."
2. **Draft.** Mira writes the description, the instructions and the action list. She picks actions from the catalog only.
3. **Try.** A test chat beside the draft runs the skill on a dry-run door: reads are real, writes and sends are simulated.
4. **Test cases.** Each test is a prompt and the action it should call. The member saves a good try as a test in one click.
5. **Publish.** Private first. Sharing with the organization needs an approval (§9).
6. **Improve.** Mira proposes an edit from failed turns, with the evidence. The member approves the diff. Row F12 of §14 (TOF-3a, task 3418) specifies the build. Its store (F12a) is built, and the writers and the repair are not.

**States (F2a).** A skill is in one of four states. The route `PATCH /studio/skills/{id}/state` owns the moves, and `skills.TRANSITIONS` holds them:

| From | To |
|---|---|
| `draft` | `published`, `archived` |
| `published` | `paused`, `archived` |
| `paused` | `published`, `archived` |
| `archived` | `draft` |

- A move to the same state is a no-op (200). The route refuses each other move with 409.
- A publish needs a version. A skill with no version gets 409 "Add a version first".
- A publish runs the catalog check again on the newest version. An action that the catalog no longer serves is 422.
- **A new version of a published skill returns it to `draft`**, in the same transaction. So a published skill always runs a version that its owner published.
- **Two moves at once.** A move reads the skill row `FOR UPDATE`. So a second move waits for the first one, reads the new state, and the table decides on that state. A move that the new state does not allow is 409.
- No move changes the visibility. The share of J2c (§14) changes it: the owner asks for one version, and a holder of `studio:publish` approves it. Other members then load that pinned version. Until an approval, a skill is private.

**Format.** A skill exports as an Agent Skills folder (`SKILL.md`, its resources). So an outside agent such as Claude Code can load a company's skill over the MCP (F8). A `SKILL.md` can also be imported, and the importer keeps only actions that the catalog serves.

**Runtime.** A published skill becomes one WS-67 tool pack for the organization. `tool_packs.choose` loads it on a turn that matches its description, inside the limits of 35 tools per pack and 3 packs per turn. The code declares the code packs, and the environment switches them on (`TOOL_PACKS_ORGS`). F3 adds packs read from the database, dark behind `TOOL_PACKS_ORGS` and `STUDIO_ORGS` (§14 F3).

---

## 8. Connectors and MCP

1. **A package names its connections** (I1): `"connections": ["zoho", "mcp:tally"]`. Install checks for a live connection of each one. If one has none, the install opens Connect in place (§8.1, I8). Integrations lists which apps use each connection (IN-10). The app never asks a member for a key.
2. **An app over a connection** (I2). Studio reads an MCP server's tool list, or a connector's actions. It proposes a list view and a detail view for each read tool, and a form with an approval card for each write tool. This covers every system Metorite has no screen for.
3. **An organization's MCP tools are actions** (§3.2 source 3). The `McpPermissionGate` card and the admin's "always confirm" setting still apply.
4. **Outside agents reach Studio apps** (B3). A published app's actions join the D136 door, so Claude Code calls `app_read` and `app_write` on it with no new tool. Building apps over the MCP is MCP-P5 (task #869).

### 8.1 Build on a connection: the whole flow (D220)

The owner asked on 2026-11-14 (task 3164). Studio apps, workflows and skills build on the systems that a company connected. Studio guides a member through a connect when an app needs one. A connect offers a build where a build fits. Items 1 to 4 above hold the base. This section closes the gaps that the review of task 3164 found.

| Where the member is | What happens | Slices |
|---|---|---|
| Building, in Studio or in chat | Mira asks what the app is for, and proposes starters from the actions of a connection (I2). A step "Use data from" lists the connected systems and the ones the member can connect (IN-11). A missing one opens Connect in place (I8). The preview reads live data and sends nothing (I11) | I2, I8, I11, IN-11 |
| Installing or publishing | A missing connection puts the install in `needs_setup` with one Connect card (I1). The card opens the same Connect step (I8). The install screen names whose account each connection uses (I9) | I1, I8, I9 |
| After a connect, in any app or in Integrations | One result card says what works now, then names the templates, then offers a build only where it fits (IN-9) | IN-9 |
| When a connection breaks | Each app, workflow and skill that uses it shows one Reconnect card, its triggers pause, and the owners get a Needs-you item (I10). A disconnect names what stops first (IN-10) | I10, IN-10 |

**The rules.** Each rule binds when its slice merges, and until then it is advisory (R7).

1. **One registry, and one connect flow for each provider (D96).** Studio adds no connection store and no connect flow. Connect in place opens the connect flow of the owning app, through the `setup_href` of its registry row (`integrations_console.md` §3.2). It adds a path back to the step that asked. A provider with no owning app connects through the flow of the Integrations console: an MCP server, or a key. A missing connection has no row, so its link comes from the provider-level map `setup_href_for` (I8a). Fence: `src/components/studio/ConnectSheet.test.ts` (I8a).
2. **One click where the provider allows it.** An OAuth provider connects in one step, through a provider app that Metorite owns. An MCP server connects with its address, and with the OAuth of IN-8 when it asks for it. A key goes in a secure field, with one sentence that says where to find it. A key never goes in chat text. In chat, Mira shows the same Connect card. A member who may not connect an org connection gets "Ask an admin", which puts a Needs-you item in front of the admins (I8).
3. **Whose account, stated (I9).** A connection need says `as: "org"` or `as: "member"`. With `member`, each viewer uses their own connection, and a viewer with none sees "Connect your <provider>" and reads nothing. With `org`, every viewer reads through one account. So the install screen (J6) names that account, and an admin approves it at install. A provider that holds the data of a person, such as mail or a calendar, defaults to `member`. The roles of the app (C8) still limit the rows that each viewer sees. Fence: the I9 R8 test.
4. **Least access.** A need names the scopes that it uses. The connect step asks only for them. A new version that widens them asks again (J6).
5. **A build starts from a job, not from the API (I2).** Mira first asks what the app is for. She proposes up to three starters from the actions of the connection, such as "Overdue invoices" or "Stock below reorder". She then makes the views. A list and a form for each tool is the fallback, not the default.
6. **Live first, and a copy by choice.** A remote object (O12) reads live. A copy (the O12 mirror) is a stated choice: "Keep a copy, so that Mira can search it and the app works when <provider> is down." The choice shows the refresh and how long the copy stays.
7. **A preview sends nothing (I11).** The preview of the older IDE reads the class A actions of a connection live, at most 50 rows, kept for 60 s. **The Draft view of the one IDE reads none (owner, 2026-12-10, task 6019)**, because a draft is always on test data (§6.3, "Draft and Live"). Each other `preview=1` call takes the published version, as a real call does. Each other action of the connection goes to the preview store of G4 (since task 6001, the test door of the IDE, which keeps rows in memory and refuses each outside act). One line says "Live data from <provider>. Nothing is sent." Fence: the I11 test that counts the calls of the connection client.
8. **A break is visible (I10).** An expired, revoked or removed connection puts each install that needs it in `needs_setup`, with one Reconnect card. It pauses each trigger that needs it, with a reason. A skill that needs it tells the chat "Reconnect <provider>". The owner of the connection and each app owner get a Needs-you item.
9. **Every shape of package.** An app, a workflow and a skill name their connections in the same way. A workflow whose trigger needs a missing connection cannot publish.
10. **Registry connections only, until IN-3.** The integration actions of `acb_skills/integrations.py` still read the process environment (`integrations_console.md` IN-D7). Until IN-3 (task 3176) lands, a package names only registry connections: an MCP server, Zoho, GitHub, a payment account or a mailbox. **One exception (CONN-3, task 7440, 2027-01-01):** `integration:<name>.<op>` of an "Add API" connection, `api:<name>`. It is a class A read through the seam of `api_connections.md`, and that seam reads no process environment.

**The offer to build after a connect, reviewed.** The owner asked for an offer to build a custom app after a connect. The review keeps the offer and changes its shape (D220.4).

- Most connections feed a built-in app: a mailbox feeds Email, a calendar feeds Calendar, and Zoho feeds the CRM. An offer to build a mail app after a mailbox connect makes a second place for the same data.
- Right after a connect, the member wants to see that it worked (the rule that a setup screen shows the result). So the card shows what works now first.
- The offer of CE-10d (task 3069) works because it is the one next step that fits: "Also sync its calendar". IN-9 copies that pattern.
- So "Build an app on <provider>" shows only for a provider whose data no built-in app shows. The connector list (IN-11) says which. It is never a modal, and never an automatic build. A member can always build from Studio.

### 8.2 Ask an admin: the store of an ask (I8b)

A member who may not connect an org connection presses "Ask an admin" on the line of I8a (§8.1 rule 2). I8b-1a builds the store and the two routes, dark. I8b-1b shows the open asks to the admins as Needs-you items, one item for each provider. I8b-2 adds the buttons in the IDE.

**The store.** `integration_attention` holds one row for each item that needs an admin. The kind `ask` is the ask of one member for one provider. The kind `broken` is an org connection that broke (I10a-1). `connections/attention.on_break` writes it, and a connect at org scope deletes it. The table has the tenant `organization_id` and FORCE RLS. `connections/attention.py` is the one module that runs SQL on it, and it never names the credential column.

**The routes.** `POST /studio/packages/{id}/connections/ask` takes `{"name": "<connection>"}`. `DELETE` on the same path with `?name=<connection>` withdraws the ask. Both ride `STUDIO_ORGS` and `STUDIO_CONNECTION_GATE_ORGS`. With either flag off, each route answers 404 and sends no SQL. Only the owner of the draft asks, and the org and the member come from the session.

The ask refuses a name in this order:

1. A name that the draft does not hold gets 422 `not_in_draft`.
2. A name that the registry cannot hold gets 409 `not_checkable` (`connections.checkable`).
3. A name that the member has now gets 409 `already_met`. "Has now" is the rule of I9a: the set of the account of the need. A member row of the asker never meets an `org` need.
4. A member who may connect the name gets 409 `can_connect`. That is the rule of `can_connect` on the line of I8a (`connections._can_connect`). The name is checkable, and the `as` of the need is the scope of the connector. Also, `may_connect` lets the member connect it. The text is "You can connect it yourself."
5. A name that no connect of an admin can meet gets 409 `admin_cannot_connect`. A connect writes a row of the scope of the connector. A member row of the admin never meets the need of another member. So an admin can meet only an `org` need on a connector of `org` scope (`connections._admin_can_meet`). A `{zoho, as: member}` need and a `{google_drive, as: org}` need store no ask. The text is "An admin cannot connect this for you. Change the connection in the draft."

The answer is `{"asked": true, "new": <bool>}`, and `new` is false on a second press. A member who holds 10 live asks gets 429 `too_many_asks` for a new one. The read of I8a adds `asked` to each row, with one more read only when a name is not met.

**The life of an ask.**

1. One ask for each member and provider. A second ask within 30 days keeps the row and its time, and moves the row to the newest draft, so the delete of the first draft does not take it.
2. An ask expires after 30 days. A read ignores an older row, and a new ask makes it live again. The daily prune job deletes it.
3. A connect clears it. Each registry writer deletes the asks of the provider when the row that it writes is `connected` at org scope. A member row never clears an org ask.
4. A withdraw deletes the row of the asker only.
5. A delete of the package deletes its asks, by the cascade of the key.
6. The member purge deletes the asks of the member in this org.
7. One member holds at most 10 live asks in one org. The 11th new ask answers 429 `too_many_asks`, under a lock on the org and the member. A repeat of an ask that exists is never refused. A dedupe for each provider holds the rest.
8. No free text. An ask holds no note, so no text of a member reaches an admin.

**The reach.** The item stays in the app. I8b-1b gives it the Reach class `none`, so no mail and no push go out. A wider Reach class waits for an owner decision.

---

## 9. Governance

1. **Who builds.** A member with `feature:studio` builds private packages and skills. A member, a manager and an admin hold it through `feature:*`, and the owner holds it through `*`. A guest does not hold it. An admin can deny it to one person with an override (STU-Q4, D180).
2. **Run as the viewer.** Every action runs with the viewer's `UserContext`. A view never shows more than the viewer can read in the owning app.
3. **Share.** Private → named people or a group (`group:<slug>`, D12) → the organization. A share to the organization needs a holder of `studio:publish`. That holder reads the manifest diff and approves one version (the pattern of D130.3). J2b-1 shows the full manifest of the pending version first, and a later slice adds the diff. The org install of PKG-8b waits for that approval (path A, owner 2026-11-13). The owner holds `studio:publish` through `*`. J1-2 (task 1707, migration 413) seeds it on `admin` in each org and in `provision_org_roles`. So owners and admins can grant it (D180). A grant goes to one person (an override) or to a custom role, because a group carries no permission grant. A share of an app to a group is the object grant `group:<slug>` of J2.
4. **Versions.** Version publish by the owner of a private package or skill needs `feature:studio` and ownership only. `studio:publish` gates the share to other people and the review of a manifest diff (STU-Q4b, J2). Publishing snapshots an immutable version (`app_versions`, `workflow_versions`). An open workflow run keeps its version. Rollback copies an older version into a new one, and history stays append-only. The install of a version is WS-PKG (`package_host.md`).
5. **Trust ladder.** An S1 workflow starts at "ask each run" and climbs by D131. Five acts always ask: money, a member or role write, a delete, a bulk change, and a send to an outside person whom the scope does not name.
6. **Cost.** Each build and each run has a credit cap. Every model call writes a `usage_event` row (the lesson of H-287).
7. **Kill switch.** An admin pauses a package, a workflow or a skill in one step. New actions stop within 10 seconds.
8. **Audit.** `app_audit` records each publish, rollback, share and action, with the actor and the version. The install record belongs to WS-PKG (`package_host.md`).
9. **Entitlements.** `feature:studio` and `studio:publish` map through the one entitlement seam (old STU-7). Pricing stays flat (`launch_surface.md` §4, STU-Q7). The workflow API keeps `feature:workflows` on every route. J1-3 adds `feature:studio` to each workflow write and to a test run of the draft, so a write needs both features. A read, a run of the published version, a module route and the four live routes add no Studio right. J1-3 ships dark behind `WORKFLOW_STUDIO_GATE_ORGS`. Until the flag lists an org, a deny of `feature:studio` there hides the Studio pane and the workflow editor (`/studio/workflows/:id`), but it does not stop a write through `/api/workflows`. The Studio page shows its Workflows parts only to a holder of `workflows` (§14 J1-3).

---

## 10. What we keep, change and retire

| Built piece | Fate |
|---|---|
| Workflow engine, editor, Copilot, Module Studio (`routes/workflows/`, `/workflows`) | **Keep.** The editor moves into Studio (A1). The engine does not change, with one exception: the stop check of J3c-1 (below) |
| App Workshop tables (`apps`, `app_versions`, `app_grants`, `app_audit`, `app_templates`) | **Keep as the package store** (A3, built). A package is a row of `apps` with `format = 'manifest'`, and its manifest lives in `apps.manifest`. No second app table |
| `app_data` (the `window.cc` storage) | **Keep for code-format apps** (L2). Studio objects live in the typed object store of C1 (D146) |
| App Workshop builder (Monaco, `SandboxedHtml`, `window.cc`) | **Becomes the code block** (L1). The code-first builder stops being the default |
| `GenerativeUINode` and its templates | **Grows into the one renderer** (D1) |
| Agent Workshop (`/build/agents`, a 404 today) and `AddAgentWizard` | **Retire** (F9). The skill creator replaces it |
| Skill families (WS-23) and tool packs (WS-67) | **Keep.** A published skill becomes an org tool pack (F3) |
| Member skills in the workspace (`agent-data/skills/`) | **Keep for sandbox runs.** A Studio skill lives in the database. F8 bridges the two formats |
| `app_<slug>_<action>` agent tools (`orchestrator/app_tools.py`) | **Replace** with catalog actions in a skill (F3), then remove |

**The one engine exception (J3c-1, task 4845, owner decision of 2026-11-11).** The runner calls the injected `NodeServices.is_stopped()` before each node that it does not replay, and before the gate. The seam reads `workflows.status` in the org of the run and writes nothing. On a stop, no new node starts, and the run ends `cancelled` with `workflow_stopped`. `WORKFLOW_STOP_ORGS` gates it, so with the flag empty the engine behaves as before. The engine keeps no DB import. `ai_studio_rows/J3c.md` owns the detail.

**The old checklist.** Task #778 listed STU-1 to STU-8 before this spec. Their meanings map to the new ids: STU-1 → F1 and F2, STU-2 → E2, STU-3 → D8, STU-4 → the groups C, D and G, STU-5 → A1, STU-6 → F9, STU-7 → J1, STU-8 → E6. The old ids are retired, so no id carries two meanings (R2).

---

## 11. What other apps do

Research of 2026-10-31. External sources are named, and the App Workshop RFC (`docs/app-workshop/README.md` §2, July 2026) holds the earlier survey of chat-to-app builders and internal-tool platforms.

| Product | What it does | We take | We do not take |
|---|---|---|---|
| **Zapier** (vendor) | Tables (data), Interfaces (forms and pages), Zaps (automation), Agents, Copilot that builds Zaps | Data, views and automation as one package | Three separate products and three separate builders |
| **Airtable Interfaces** (vendor) | Pages of blocks bound to a base, automations | Field-typed blocks, grouping a board by a select field | A per-app look |
| **Notion** (vendor) | Databases with board, calendar, timeline and gallery views, automations, AI agents | One record set, many views | A document-first model |
| **Retool** (vendor) | Components bound to queries, code in every field | Components bound to a source | JavaScript in every field |
| **Salesforce** (vendor) | Objects, Lightning App Builder, Flow, Agentforce topics and actions | One action used by the UI and the agent | Per-tenant schema work |
| **Copilot Studio** (vendor) | Agents with topics and actions, Power Automate flows | A skill as instructions plus actions plus triggers | A separate agent per use |
| **MCP Apps** (open standard, `io.modelcontextprotocol/ui`) | A tool links a sandboxed `ui://` HTML resource that a host renders | Export an app view as an MCP App later | HTML as the default app format |
| **A2UI** (open protocol, Google) | Agents send declarative JSON that the client renders from a trusted component catalog | **The catalog model**: data, not code, from an approved list. It backs STU-Q1 | A second protocol inside our own client |
| **Agent Skills** (open standard, from Anthropic) | A folder with `SKILL.md`, loaded in three stages: discovery, activation, execution | The `SKILL.md` format and loading on demand (WS-67 packs) | — |

**Not verified.** The MCP Apps version and its SEP number differ between secondary sources. The A2UI renderer list and the Agent Skills adoption counts come from secondary sources. Zapier Interfaces limits come from a third-party listing. Copilot Studio got no search result in this round, so its row is from prior knowledge.

**Sources:** modelcontextprotocol/ext-apps; github.com/a2ui-project/a2ui; agentskills.io; help.zapier.com; the App Workshop RFC §2.

### 11.1 Lessons from DeepSeek Harness (D147, PKG-Q5)

The WS-PKG research of 2026-10-31 read `github.com/deepseek-ai/deepseek-harness` (dsh) and its Cordis kernel. `package_host.md` §5 and `web_research.md` §8 own the lessons. Studio reuses them, and builds no second harness, goal store or registry.

| Lesson (dsh) | Owner | What Studio does with it |
|---|---|---|
| Each registration returns a disposer, so a removed plugin leaves nothing | WS-PKG PKG-9 | Each trigger (E3), schedule, skill pack (F3) and job (H2) of a package registers as a contribution of its install. The removal of the install stops each one |
| A plugin with an unmet need waits in `PENDING` | WS-PKG `needs_setup`, Studio I1 | A package with a missing connection installs and runs no action |
| The model reads the live config schema before it writes (`tool-cordis`) | Studio G1b | Mira reads the manifest schema, the field types and the block catalog before she drafts |
| Replay tests: a recorded turn replays with a stubbed model | WS-WEB WEB-12 | G6 replays its recorded turns on the WEB-12 harness, with no model and no cost. Scripted regression cases may use `evals/trajectories`. The live eval is the quality gate only |
| A goal record: a round cap, a block code, and a stale update refused | WS-WEB WEB-10 | A build session (G3, G4) and a long workflow run each keep one goal record |
| Model-visible means logged | WS-CHAT | Each skill that F3 loads, and each builder result that Mira reads, is a session event |
| Each plugin states its token effect and its prompt-cache effect | Studio F3 | Each skill pack states its token cost and whether it changes the prompt prefix. Packs load in a fixed order |
| An unresolved prompt variable fails assembly | Studio F3 | A skill's instructions with an unresolved variable fail to load, and Mira gets no broken prompt |
| An approval with no answerer fails closed | Studio B2c | With no member to answer, a class B or C action does not run. An AI approver never decides a class C or X action |

**Not copied:** dsh runs plugins in process with full trust, keeps config in files, and loads React slot code into the page. Studio runs member code off the box only (D127.2), keeps installs and config in Postgres, and draws UI from the block catalog.

### 11.2 Anatomy and Dynamic Apps (research, 2026-11-08, D202)

The owner sent two repositories as references for the full IDE goal (task 2326). The research read each README and one more file. It ran no code. The tag **[unverified]** marks a fact that no read file confirmed. The full notes are on epic 491, in the comment of 2026-11-08.

**Rule: Metorite takes the patterns below and copies no code.**

#### 11.2.1 Anatomy

`github.com/wheresryan22/anatomy`. A Claude skill from a third party, under MIT. Read: the README and `SKILL.md`. The kit code was not read.

| Fact | What it means for Studio |
|---|---|
| It explains an idea with a working, interactive drawing of a machine: SVG, SVG with WebGL effects, and 3D in beta | The live explainer figure (D29) |
| One small model drives every number and every moving part of the figure | A Studio figure binds to the records of the app, so the drawing stays true |
| It captures each output at desktop and 390 px, in both themes, and reads each capture | Mira checks her own screens (G13), in the member's browser |
| It builds from a kit of parts, never from nothing | The Metorite UI kit (L4) |
| It proposes the smaller figure first | Mira's plan card proposes the smaller app first |
| Its output is standalone HTML or React, with no npm dependencies, both themes and reduced motion [unverified for the 3D mode] | Nothing new. The renderer already owns themes |

**We do not take** its own 3D engine. The owner asked for three.js, which loads GLB models (D27, L5). We do not take its build time of minutes to hours as a default.

#### 11.2.2 Dynamic Apps

`github.com/rivet-dev/dynamic-apps`. Open source from the vendor Rivet, in TypeScript. Read: the README and the API contract file. Nothing was run. The research of 2026-11-03 on epic 491 found no licence file [unverified now], so it is no dependency.

| Fact | What it means for Studio |
|---|---|
| A throwaway build VM builds the source into an immutable release | Build once in a throwaway sandbox (§19.10 rule 12, L7) |
| The live pointer moves only after a complete write. A failed build leaves the old release live | The atomic switch (§19.10 rule 13). A4 already publishes this way |
| A cached VM serves each release, with limits on memory, time and queue | Warm runtimes for each org and each version (L7) |
| The host injects host functions. Management credentials never enter the sandbox | The door and the `window.cc` bridge are our host functions (§19.10 rule 14) |
| Limits as numbers: 64 MB of heap, a 30 s run, a 1 MiB request, a 4 MiB response, 4 MiB of source, 2,000 files and 256 dependencies | The limits table of §19.10 |
| Golden tests lock the error codes | The fixed error codes of §19.10 (L6) |
| Its contract states no network rule at run time [unverified] | §19.3 keeps no network at run time |

**We do not take** Rivet actors or its cloud. They would be a second runtime beside the sandbox and MAF, and our data stays in Postgres under RLS (D15, D146.4). We do not take a backend for each user, because our unit is the app of an org. We do not take npm installs that run scripts (B8 forbids them).

#### 11.2.3 What both teach

1. **Compose from a kit.** Both build from parts. Studio uses blocks first, and the UI kit second.
2. **Check what you built.** Both check their own output before they show it, with a capture or a smoke test.
3. **Limits are data.** Both write their limits down. Studio keeps one table for each version (§19.10).

---

## 12. Open owner questions

Each question has one recommendation. A slice that waits on a question says so in §14. **The owner answered five questions and the template question on 2026-10-31, in chat (D146).**

| Id | Question | Recommendation | Answer |
|---|---|---|---|
| **STU-Q1** | Is an app a declarative manifest drawn by one renderer, with code only as one sandboxed block? Or is it code first, as the App Workshop RFC planned? | Manifest first | ✅ **Layered** (D146.1): manifest, rules, logic modules, custom UI block, all through one door (§3.7). The owner asked for full integrated apps such as inventory, procurement and manufacturing |
| **STU-Q2** | Does the library show three kinds, Apps, Workflows and Skills, with "skill" as the member's name for a D127 tool pack? | Yes | ✅ **Yes** (D146.2) |
| **STU-Q3** | Where do installed company apps show in the sidebar? | Under Apps, after the built-in apps, with a small "Company" label. Never a Center (D49) | ✅ **Under Apps, after the built-in apps** (D146.3) |
| **STU-Q4** | Who may build? | **Every member builds private packages.** Owners and admins hold `studio:publish` and may grant it to a person or to a custom role. A group carries no permission grant | ✅ **Answered 2026-11-04** (D180): "Every member builds private apps. Owners and admins publish and can grant publish." Source: the owner, in a Metorite run on task 1199 |
| **STU-Q4b** | May a member without `studio:publish` publish a version of their own private app or skill, for themselves only? | **Yes.** `studio:publish` gates the share to other people, and the review of a manifest diff (J2) | ✅ **Yes** (D180, 2026-11-05): "A member publishes their own private app for themselves. `studio:publish` gates sharing to others." Source: the owner, in the same run on task 1199 |
| **STU-Q5** | Where do app records live? | `app_data`, typed by C1, with a cap per app | ✅ **A typed object store now** (D146.4): launch plan E10 inside Studio (§3.1) |
| **STU-Q6** | Which milestone? | Stage 1 dark in M1, Stage 2 to the pilots in M2 | ✅ **As recommended** (D146.5). Neither moves an M0 item |
| **STU-Q7** | How is Studio priced? | **Inside the ₹500 seat.** Builds and runs spend AI credits through `usage_event`. No fee per app | Open |
| **STU-Q8** | Which map tiles? | **MapLibre with an OpenStreetMap-based tile host**, and a paid key only at scale | ✅ **Answered 2026-12-12** (task 6235, decision 5ac5b73b, and task 6236): open maps on our own street map, the Protomaps file of CRX 11c (`crm_complete.md` §18). No outside tile host. Google comes later, with the key of the org. Routes and road details are in scope. `ai_studio_rows/STU-MAPS.md` holds the plan, 11c and MAPS-1a to MAPS-6 |
| **STU-Q9** | Can Mira start a build from any chat? | **Yes.** Chat starts it, and Studio finishes it | ✅ **Yes** (owner, 2026-12-01, task 4786). Mira offers first. The `when` line of the `studio` pack names a plain need |
| **STU-Q10** | Does Metorite ship first-party templates for inventory, procurement, MRP-lite and the production schedule, built on Studio? | Yes, in Stages 2 and 3 | ✅ **Yes** (D146.6): K3 and K4 |
| **STU-Q11** | May real HR data (pay, bank details, ID numbers, punches) go into a Studio app? | **Only after C8, C9 and C10, and after a lawyer reads the design for WS-37 (DPDP).** Sample data until then | Open |
| **STU-Q12** | May an employee with no seat use self-service? | **No, at first.** The slip goes by mail. A free self-service seat is a pricing call | Open |
| **STU-Q13** | Which sender does a bulk mail use? | **An HR shared mailbox with a throttle first.** An org system sender needs a mail provider and domain setup, so it comes later | Open |
| **STU-Q14** | Does one card that approves a whole pay run fit D131.7? | **Yes.** "Ask each run" means one ask for one run, and the card shows the exact list (D131.2) | Open |
| **STU-Q15** | Module Studio runs member Python on the box under `feature:workflows`, with an AST allowlist and rlimits. Its own docstring says that it is not a sandbox. Does it stay? | **Limit it to admins now.** Move it into the sandbox with B5, and retire the on-box path | **Closed 2026-11-12.** The owner chose "limit Module Studio to admins now" on task 2953. The code change that does it is not built. It is a slice of its own, and the module routes keep `feature:workflows` until it lands |
| **STU-Q16** | (CRM OPEN-1.) May a person outside the org submit to an org's app with no sign-in, through a link, a QR code or a kiosk? | **Yes,** through the one public door (O1): its own host with no cookies, a shared rate limit, a bot trap, an org-scope app only, and each surface turned on by an admin | ✅ **As recommended** (D174.1) |
| **STU-Q17** | (CRM OPEN-2.) Is a person who submits a form or sends a message "named" for a send that the app declares, such as their own booking confirmation? | **Yes,** for a send that the manifest declares and an admin approved at publish, to that person only, with opt-out | ✅ **As recommended** (D174.2) |
| **STU-Q18** | How does an org take payments in its apps? | **Each org connects its own Razorpay account,** one click where Razorpay allows it. Metorite holds no money and takes no cut. Other providers later | ✅ **As recommended** (D174.3) |
| **STU-Q19** | How does an org get a WhatsApp number that answers outside people? | **Metorite joins Meta as a Tech Provider with Embedded Signup,** so an org connects its own number in one step and Meta bills the org | ✅ **As recommended** (D174.4) |
| **STU-Q20** | Which sender does a mail or SMS to a person outside the org use? | **Mail from the org's own domain** (one provider, DKIM set up in onboarding) first. **SMS later,** through one Indian provider | ✅ **As recommended** (D174.5) |
| **STU-Q21** | May health or other sensitive personal data go into an app, and may the AI read it? | **Sensitive fields are restricted by default (C9):** encrypted, never embedded, never sent to a model. An admin may open one field to the AI, with a notice in the consent text. Real patient data waits on WS-37 (DPDP) and a lawyer, as STU-Q11 | ✅ **As recommended** (D174.6) |
| **STU-Q22** | Where do outside people live? | **In `crm_contacts`, the one store,** also for an org that does not use the CRM pipeline. The CRM app shows them as contacts | ✅ **As recommended** (D174.7) |
| **STU-Q23** | Who pays for outside traffic? | **AI steps spend the org's AI credits through `usage_event`.** Meta and payment fees go to the org's own accounts. No fee for each app (STU-Q7) | ✅ **As recommended** (D174.8) |

---

## 13. Shell manifest (R9)

This is the manifest of the Studio pane itself, in the shape of `navigation_shell.md` §5 (D89). §4 covers the apps that Studio makes.

| Field | Value |
|---|---|
| **Team** | `studio` |
| **Purpose** (blurb) | "Build skills, workflows and apps for your team." |
| **Jobs** | "Build an app" (describe bar), "Teach Mira a skill" (skill draft), "Automate a task" (workflow draft). Each opens its draft route |
| **Search provider** | Packages, workflows and skills by name and purpose |
| **Needs you** | A share waiting on your approval, a failed run of your workflow, a skill test that broke after an edit |
| **Home cards** | "Your apps" (altitude: me), "Waiting for approval" (altitude: admin) |
| **Agent** | `orchestrator`. G1 is built, but `studio-builder` only owns the `studio` pack and never runs as an agent |
| **Own palette, bell, assistant rail or ⌘K** | None |

---

## 14. Slices

**Tier** is the review tier of `next-ticket.md` step 1b: LOW, STD or HIGH. Every slice ships dark or in preview. Migration numbers are the next free number at build time (R1).

**Where the rows live (CIV-33, task 3337).** This section holds one INDEX line for each slice: id, status, tier, gate and a link. The row text (What, Done when, Tier, Gate) lives in `project-docs/specs/ai_studio_rows/<id>.md`. To change a row, edit its file and, when the status changes, the index line. To add a row, write its file and add one index line in its group. **A conflict in this section: take main's section 14, then put your row text in its row file and your index line back.** The fence is `tests/unit/test_ai_studio_rows.py`. `python scripts/ai_studio_rows.py check` names each bad line.

### Group A — The pane and the package

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **A1** | 🔨 BUILT (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/A1.md) |
| **A2** | 🔨 BUILT (2026-11-01) | STD | AGENT-SAFE | [row](ai_studio_rows/A2.md) |
| **A3** | 🔨 BUILT, dark (2026-11-01) | HIGH | AGENT-SAFE | [row](ai_studio_rows/A3.md) |
| **A3b-1** | 🔨 BUILT, expand (2026-11-11) | HIGH | AGENT-SAFE | [row](ai_studio_rows/A3b-1.md) |
| **A3b-2** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/A3b-2.md) |
| **A4** | 🔨 BUILT, dark (2026-11-01) | STD | AGENT-SAFE | [row](ai_studio_rows/A4.md) |
| **A5** | 🔨 BUILT, dark (2026-11-03) | HIGH | AGENT-SAFE | [row](ai_studio_rows/A5.md) |
| **A5c-1** | 🔨 BUILT, dark (2026-11-05) | HIGH | AGENT-SAFE | [row](ai_studio_rows/A5c-1.md) |
| **A5c-2** | 🔨 BUILT (2026-11-11) | HIGH | AGENT-SAFE | [row](ai_studio_rows/A5c-2.md) |
| **BETA-1** | 🔨 BUILT, dark (2026-11-06) | STANDARD | AGENT-SAFE | [row](ai_studio_rows/BETA-1.md) |

### Group B — The action catalog

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **B1** | 🔨 BUILT, dark (2026-10-31) | STD | AGENT-SAFE | [row](ai_studio_rows/B1.md) |
| **B1c** | 🔨 BUILT, dark (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/B1c.md) |
| **B1b-1** | 🔨 BUILT (2026-11-14, task 3278) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B1b-1.md) |
| **B1b-2** | 🔨 BUILT (2026-11-14, task 3279) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B1b-2.md) |
| **B1b-3** | 🔨 BUILT (2026-11-15, task 3280) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B1b-3.md) |
| **B1b-4** | 🔨 BUILT (2026-11-15, task 3374) | STD | UI D145 | [row](ai_studio_rows/B1b-4.md) |
| **B1b-5** | 🔨 BUILT (2026-12-04, task 3380) | STD | AGENT-SAFE | [row](ai_studio_rows/B1b-5.md) |
| **B1b-6** | open (task 4269, S1-S4 built) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B1b-6.md) |
| **B2a** | 🔨 BUILT, dark (2026-11-01) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2a.md) |
| **B2b-1** | 🔨 BUILT, dark (2026-11-02) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2b-1.md) |
| **B2b-2** | 🔨 BUILT, dark (2026-11-11) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2b-2.md) |
| **B2b-2c** | 🔨 BUILT, dark (2026-11-13, task 2968) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2b-2c.md) |
| **B2b-3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2b-3.md) |
| **B2c-1** | 🔨 BUILT, dark (2026-11-03) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2c-1.md) |
| **B2c-2a** | 🔨 BUILT, dark (2026-11-06) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2c-2a.md) |
| **B2c-2b** | 🔨 BUILT, dark (2026-11-06) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2c-2b.md) |
| **B2c-2c** | 🔨 BUILT, dark (2026-11-08, task 1866) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2c-2c.md) |
| **B2c-2d** | 🔨 BUILT, dark (2026-11-11, task 1867) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B2c-2d.md) |
| **B3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B3.md) |
| **B4a** | 🔨 BUILT, dark (2026-11-13, task 1216) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B4a.md) |
| **B4b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B4b.md) |
| **B4c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B4c.md) |
| **B5** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B5.md) |
| **STU-Q15a** | 🔨 BUILT, dark (2026-11-06) | HIGH | AGENT-SAFE | [row](ai_studio_rows/STU-Q15a.md) |
| **B6** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6.md) |
| **B6a** | 🔨 BUILT, dark (2026-11-13, task 1413) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6a.md) |
| **B6b** | 🔨 BUILT, dark (2026-12-02, task 1413) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6b.md) |
| **B6c-1** | 🔨 BUILT, dark (2026-12-04, PR 3577, task 5023) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6c-1.md) |
| **B6c-2** | 🔨 BUILT, dark (2026-12-04, migration 611 at build, task 5024) | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6c-2.md) |
| **B6c-3** | open | STANDARD UI | AGENT-SAFE | [row](ai_studio_rows/B6c-3.md) |
| **B6c-4** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6c-4.md) |
| **B6c-5** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6c-5.md) |
| **B6c-6** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6c-6.md) |
| **B6c-7** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B6c-7.md) |
| **B6c-8** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/B6c-8.md) |
| **B7** | 🔨 BUILT, dark (2026-11-13, task 1414) | STD | AGENT-SAFE | [row](ai_studio_rows/B7.md) |
| **B8** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B8.md) |
| **B9** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B9.md) |
| **B10** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B10.md) |
| **B11** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B11.md) |
| **B12** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B12.md) |
| **B13** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B13.md) |
| **B14** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B14.md) |
| **B15** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B15.md) |
| **B16** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/B16.md) |
| **B17** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B17.md) |
| **B18** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/B18.md) |
| **TOF-1a** | 🔨 BUILT, dark (2026-11-16, task 3404) | HIGH | AGENT-SAFE | [row](ai_studio_rows/TOF-1a.md) |
| **TOF-1b** | 🔨 BUILT, dark (2026-11-16, task 3411) | HIGH | AGENT-SAFE | [row](ai_studio_rows/TOF-1b.md) |
| **TOF-1c** | 🔨 BUILT, dark (2026-11-16, task 3412) | HIGH | AGENT-SAFE | [row](ai_studio_rows/TOF-1c.md) |
| **TOF-1d** | 🔨 BUILT, dark (2026-11-16, task 3413) | STD | AGENT-SAFE | [row](ai_studio_rows/TOF-1d.md) |
| **TOF-5a** | 🔨 BUILT, dark: TOF-5a-1 (2026-11-18, task 3423). TOF-5a-2 open | HIGH | AGENT-SAFE | [row](ai_studio_rows/TOF-5a.md) |

### Group C — Objects

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **C1** | 🔨 BUILT, dark (2026-11-01) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C1.md) |
| **C1b** | 🔨 BUILT, dark (2026-11-02) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C1b.md) |
| **C2a** | 🔨 BUILT, dark (2026-11-01) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C2a.md) |
| **C2b** | 🔨 BUILT, dark (2026-11-11) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C2b.md) |
| **C2c** | 🔨 BUILT, dark (2026-11-13, task 1349) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C2c.md) |
| **C2d-a** | 🔨 BUILT, dark (2026-11-14, task 3311) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C2d-a.md) |
| **C2d-b** | 🔨 BUILT, dark (2026-11-14, task 3324) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C2d-b.md) |
| **C3** | 🔨 BUILT, dark (2026-11-11) | STD | AGENT-SAFE | [row](ai_studio_rows/C3.md) |
| **C4** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C4.md) |
| **C4a-1** | 🔨 BUILT, dark (2026-11-13, task 3084) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C4a-1.md) |
| **C4a-2** | 🔨 BUILT, dark (2026-11-13, task 3085) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C4a-2.md) |
| **C4b** | 🔨 BUILT, dark (2026-11-15, task 3086) | STD | AGENT-SAFE | [row](ai_studio_rows/C4b.md) |
| **C5a** | 🔨 BUILT, dark (2026-11-13, task 1159) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C5a.md) |
| **C5b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C5b.md) |
| **C6** | 🔨 BUILT, dark (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/C6.md) |
| **C7a** | 🔨 BUILT, dark (2026-11-02) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C7a.md) |
| **C7b** | 🔨 BUILT, dark (2026-11-03) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C7b.md) |
| **C8a** | 🔨 BUILT, dark (2026-11-11, task 1416) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C8a.md) |
| **C8b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C8b.md) |
| **C8c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C8c.md) |
| **C8d** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C8d.md) |
| **C8e** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C8e.md) |
| **C9** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C9.md) |
| **C10a** | 🔨 BUILT, dark (2026-11-13, task 3092) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C10a.md) |
| **C10b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C10b.md) |
| **C10c** | 🔨 BUILT (2026-12-01, task 3094) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C10c.md) |
| **C11** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C11.md) |
| **C12** | see BRAIN-9 | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/C12.md) |
| **C13** | 🔨 BUILT (2026-11-09) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C13.md) |
| **C14** | 🔨 BUILT (2026-11-09) | STD | AGENT-SAFE | [row](ai_studio_rows/C14.md) |
| **C15a** | 🔨 BUILT, dark (2026-11-14, task 2345) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C15a.md) |
| **C15b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/C15b.md) |
| **C15c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C15c.md) |
| **C16** | open | STD | AGENT-SAFE | [row](ai_studio_rows/C16.md) |
| **C17** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C17.md) |
| **C18** | 🔨 BUILT, dark (2026-11-11) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C18.md) |
| **C19** | 🔨 BUILT, dark (2026-12-04) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C19.md) |
| **C20** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C20.md) |
| **C21** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C21.md) |
| **C22** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C22.md) |
| **C23a** | 🔨 BUILT, dark (2026-11-14, task 2354) | STD | AGENT-SAFE | [row](ai_studio_rows/C23a.md) |
| **C23b** | 🔨 C23b-1 BUILT, dark (2026-12-04, task 3348) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C23b.md) |
| **C23c** | 🔨 BUILT, dark (2026-12-04, task 3349) | HIGH | AGENT-SAFE | [row](ai_studio_rows/C23c.md) |
| **C23d** | open | STD | AGENT-SAFE | [row](ai_studio_rows/C23d.md) |
| **C24a** | 🔨 BUILT, dark (2026-11-14) | STD | AGENT-SAFE | [row](ai_studio_rows/C24a.md) |
| **C24b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/C24b.md) |
| **C25** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C25.md) |
| **C26** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/C26.md) |
| **REL-R1** | 🔨 BUILT, dark (2026-11-15, task 3381) | HIGH | AGENT-SAFE | [row](ai_studio_rows/REL-R1.md) |
| **REL-R2** | 🔨 BUILT (2026-12-01, task 3383) | STD | AGENT-SAFE | [row](ai_studio_rows/REL-R2.md) |
| **REL-R3** | 🔨 BUILT (2026-12-01, task 3384) | STD | AGENT-SAFE | [row](ai_studio_rows/REL-R3.md) |
| **REL-R4** | split into REL-R4a, REL-R4b, REL-R4b-2 and REL-R4c | HIGH | AGENT-SAFE | [row](ai_studio_rows/REL-R4.md) |
| **REL-R4a** | 🔨 BUILT, dark (2026-12-01, task 3385) | HIGH | AGENT-SAFE | [row](ai_studio_rows/REL-R4a.md) |
| **REL-R4b** | 🔨 BUILT, dark (2026-12-02, task 4776) | STD | AGENT-SAFE | [row](ai_studio_rows/REL-R4b.md) |
| **REL-R4b-2** | 🔨 BUILT (2026-12-02, task 4871) | STD | AGENT-SAFE | [row](ai_studio_rows/REL-R4b-2.md) |
| **REL-R4c** | R4c-1, R4c-2 (tasks 4777, 4874) merged, built dark. R4c-3 (task 4875) built | HIGH, R4c-3 STD | AGENT-SAFE | [row](ai_studio_rows/REL-R4c.md) |

### Group D — Blocks and the renderer

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **D1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D1.md) |
| **D2a** | 🔨 BUILT, preview only (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/D2a.md) |
| **D2b-1** | 🔨 BUILT, dark (2026-11-04) | STD | AGENT-SAFE | [row](ai_studio_rows/D2b-1.md) |
| **D3** | 🔨 BUILT, preview only (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/D3.md) |
| **D3b** | 🔨 BUILT, preview only (2026-11-05) | STD | AGENT-SAFE | [row](ai_studio_rows/D3b.md) |
| **D4** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/D4.md) |
| **D5** | 🔨 BUILT, part (2026-11-13, STU-D5 and D5-W2, task 1165) | STD | AGENT-SAFE | [row](ai_studio_rows/D5.md) |
| **D6** | 🔨 BUILT, part (2026-11-13, STU-D6, task 1166) | STD | AGENT-SAFE | [row](ai_studio_rows/D6.md) |
| **D7** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D7.md) |
| **D8** | 🔨 BUILT, dark (2026-11-14) | STD | AGENT-SAFE, with the UI gate | [row](ai_studio_rows/D8.md) |
| **D9** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D9.md) |
| **D10** | open | STD | OWNER-GATE | [row](ai_studio_rows/D10.md) |
| **D11a** | 🔨 BUILT (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/D11a.md) |
| **D11b** | 🔨 BUILT, preview only (2026-11-03) | STD | AGENT-SAFE | [row](ai_studio_rows/D11b.md) |
| **D12** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/D12.md) |
| **D13a** | 🔨 BUILT, dark (2026-11-14, task 1421) | STD | AGENT-SAFE | [row](ai_studio_rows/D13a.md) |
| **D13b** | 🔨 BUILT, dark (2026-11-14, task 1421) | HIGH | AGENT-SAFE | [row](ai_studio_rows/D13b.md) |
| **D13b-2** | 🔨 BUILT, dark (2026-11-30, task 1421) | HIGH | AGENT-SAFE | [row](ai_studio_rows/D13b-2.md) |
| **D13c** | 🔨 BUILT, dark (2026-12-01, task 1421) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/D13c.md) |
| **D13c-2** | 🔨 BUILT, dark (2026-12-02, defaults Q1 A, Q2 A, Q3 A) | HIGH | AGENT-SAFE | [row](ai_studio_rows/D13c-2.md) |
| **D13c-3** | 🔨 4771a and 4771b BUILT, dark (2026-12-01, task 4771, migration 595) | HIGH | AGENT-SAFE, cap OWNER-GATE | [row](ai_studio_rows/D13c-3.md) |
| **D13d** | 🔨 BUILT, dark (2026-12-03, task 1421) | STD | AGENT-SAFE, OWNER PREVIEW | [row](ai_studio_rows/D13d.md) |
| **D14a** | 🔨 BUILT, dark, preview only (2026-11-15, task 2358) | STD | AGENT-SAFE | [row](ai_studio_rows/D14a.md) |
| **D14b** | open | HIGH | see row | [row](ai_studio_rows/D14b.md) |
| **D14b-1** | 🔨 BUILT, seam only (2026-12-04, task 5114) | HIGH | AGENT-SAFE | [row](ai_studio_rows/D14b-1.md) |
| **D14c** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D14c.md) |
| **D14** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D14.md) |
| **D15** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D15.md) |
| **D16** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D16.md) |
| **D17a** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D17a.md) |
| **D17b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D17b.md) |
| **D17c** | open | HIGH | see row | [row](ai_studio_rows/D17c.md) |
| **D18** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D18.md) |
| **D18-1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D18-1.md) |
| **D18-2a** | 🔨 BUILT, dark (2026-11-14, task 3296) | HIGH | AGENT-SAFE | [row](ai_studio_rows/D18-2a.md) |
| **D18-2b** | 🔨 BUILT, dark (2026-11-14, task 3297) | STD | AGENT-SAFE | [row](ai_studio_rows/D18-2b.md) |
| **D19a** | 🔨 BUILT, dark, preview only (2026-11-14, task 2363) | STD | AGENT-SAFE | [row](ai_studio_rows/D19a.md) |
| **D19b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/D19b.md) |
| **D19c** | open | STD | see row | [row](ai_studio_rows/D19c.md) |
| **D20** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D20.md) |
| **D21** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D21.md) |
| **D22** | 🔨 PART BUILT, dark: D22a (2026-11-15, task 3086) and D22c-1 (2026-12-04, task 2366) | STD, D22c-1 HIGH | AGENT-SAFE | [row](ai_studio_rows/D22.md) |
| **D23a** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D23a.md) |
| **D23a-2** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D23a-2.md) |
| **D23b** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/D23b.md) |
| **D24a** | 🔨 BUILT, dark (2026-11-15, task 3343) | STD | AGENT-SAFE | [row](ai_studio_rows/D24a.md) |
| **D24b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/D24b.md) |
| **STU-FILE** | 🔨 PART BUILT, dark: slices 1 to 4 and 6 to 9 (2026-12-10, tasks 5769 to 5772 and 5774 to 5777) | HIGH | AGENT-SAFE, prereq OWNER-GATE | [row](ai_studio_rows/STU-FILE.md) |
| **D24c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/D24c.md) |
| **D24d** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/D24d.md) |
| **D25** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D25.md) |
| **D26** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/D26.md) |
| **D27** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D27.md) |
| **D28** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D28.md) |
| **D29** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D29.md) |
| **D30** | open | STD | AGENT-SAFE | [row](ai_studio_rows/D30.md) |
| **D31** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/D31.md) |
| **D32** | 🔨 BUILT, dark (2026-12-02, task 4848) | STD | AGENT-SAFE | [row](ai_studio_rows/D32.md) |
| **D33** | 🔨 BUILT, dark (2026-12-03, task 4849). The keys of task 5174 are built (2026-12-04) | STD | AGENT-SAFE | [row](ai_studio_rows/D33.md) |
| **STU-MAPS** | 🔨 MAPS-1a, 1b, 2 and 4 BUILT, dark (2026-12-21). CRX 11c merged | HIGH | AGENT-SAFE, flips OWNER-GATE | [row](ai_studio_rows/STU-MAPS.md) |
| **MAPS-1** | split into MAPS-1a and MAPS-1b | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/MAPS-1.md) |
| **MAPS-1a** | 🔨 BUILT, dark behind `MAPS_ORGS` (task 6249) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/MAPS-1a.md) |
| **MAPS-1b** | 🔨 BUILT, dark behind `MAPS_ORGS` (2026-12-21) | STD | AGENT-SAFE | [row](ai_studio_rows/MAPS-1b.md) |
| **MAPS-2** | 🔨 BUILT, dark behind `MAPS_ROUTE_ORGS` (tasks 6250 and 6297) | HIGH | AGENT-SAFE, Q-MAPS-4, key and flip OWNER-GATE | [row](ai_studio_rows/MAPS-2.md) |
| **MAPS-3** | 🔨 3a and 3b BUILT, dark behind `MAPS_PLACE_ORGS` (tasks 6251 and 6452), 3c open (task 6453, rung 2) | HIGH | AGENT-SAFE, provider and flip OWNER-GATE | [row](ai_studio_rows/MAPS-3.md) |
| **MAPS-4** | 🔨 BUILT, dark behind `MAPS_ORGS` (2026-12-21, task 6252) | STD | AGENT-SAFE | [row](ai_studio_rows/MAPS-4.md) |
| **MAPS-5** | open (task 6253, rung 4) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/MAPS-5.md) |
| **MAPS-6** | open (task 6254, rung 2, or rung 1 if Q-MAPS-4 is no) | HIGH | OWNER-GATE | [row](ai_studio_rows/MAPS-6.md) |

### Group AF — The app frame (D219, §5.5)

Epic: task 3147. Rung 4 of the ladder (demo task 3148) holds AF-1 to AF-6, AF-8 and AF-9. AF-7, AF-10a and AF-10b join rung 6 (more blocks), and AF-11 joins rung 8 (the IDE grows). Each frame slice carries the UI gate: four captures, a `Visual review:` line, and the CRM beside the app (§5.5 rule 9).

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **AF-1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-1.md) |
| **AF-2a** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-2a.md) |
| **AF-2b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-2b.md) |
| **AF-3a** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-3a.md) |
| **AF-3b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-3b.md) |
| **AF-4** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-4.md) |
| **AF-5** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-5.md) |
| **AF-5b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-5b.md) |
| **AF-5c** | 🔨 BUILT, dark (2026-12-01) | LOW | AGENT-SAFE | [row](ai_studio_rows/AF-5c.md) |
| **AF-6** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-6.md) |
| **AF-7** | 🔨 BUILT, dark (2026-11-29) | LOW | AGENT-SAFE | [row](ai_studio_rows/AF-7.md) |
| **AF-8a** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-8a.md) |
| **AF-8d** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-8d.md) |
| **AF-8e** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-8e.md) |
| **AF-8b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/AF-8b.md) |
| **AF-9** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/AF-9.md) |
| **AF-10a** | 🔨 BUILT, dark (2026-11-13, task 3158) | HIGH | AGENT-SAFE | [row](ai_studio_rows/AF-10a.md) |
| **AF-10b** | 🔨 AF-10b-1 and AF-10b-2 BUILT, dark (2026-12-01, task 3291) | STD | AGENT-SAFE | [row](ai_studio_rows/AF-10b.md) |
| **AF-10b-3** | 🔨 BUILT, dark (2026-11-29, task 3292) | HIGH | AGENT-SAFE | [row](ai_studio_rows/AF-10b-3.md) |
| **AF-11a** | open | STD | see row | [row](ai_studio_rows/AF-11a.md) |
| **AF-11b** | 🔨 BUILT, dark (2026-11-15, AF-11b-1 and AF-11b-2, tasks 3326 and 3327) | STD | AGENT-SAFE | [row](ai_studio_rows/AF-11b.md) |

### Group E — Workflows in Studio

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **E1** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/E1.md) |
| **E2** | open | STD | AGENT-SAFE | [row](ai_studio_rows/E2.md) |
| **E3** | 🔨 E3-1 built. E3-2a built on a branch, dark, not merged | HIGH | AGENT-SAFE | [row](ai_studio_rows/E3.md) |
| **E4** | open | STD | AGENT-SAFE | [row](ai_studio_rows/E4.md) |
| **E5** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E5.md) |
| **E6** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/E6.md) |
| **E7c-1** | 🔨 BUILT (2026-11-15, task 3342) | STD | AGENT-SAFE | [row](ai_studio_rows/E7c-1.md) |
| **E7** | open | STD | AGENT-SAFE | [row](ai_studio_rows/E7.md) |
| **E7a** | 🔨 BUILT (2026-11-15, task 3341) | STD | AGENT-SAFE | [row](ai_studio_rows/E7a.md) |
| **E7f** | 🔨 BUILT (2026-11-15, task 3382) | STD | AGENT-SAFE | [row](ai_studio_rows/E7f.md) |
| **E7b** | 🔨 BUILT (2026-11-15, task 3340) | STD | AGENT-SAFE | [row](ai_studio_rows/E7b.md) |
| **E7e** | 🔨 BUILT (2026-11-15, task 3373) | STD | AGENT-SAFE | [row](ai_studio_rows/E7e.md) |
| **E8a** | 🔨 BUILT, dark (2026-11-13, task 3095) | HIGH | AGENT-SAFE | [row](ai_studio_rows/E8a.md) |
| **E8b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E8b.md) |
| **E8c** | open | STD | AGENT-SAFE | [row](ai_studio_rows/E8c.md) |
| **E9a** | 🔨 BUILT, dark (2026-11-13, task 2376) | HIGH | OWNER-GATE | [row](ai_studio_rows/E9a.md) |
| **E9b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E9b.md) |
| **E9c** | 🔨 BUILT, dark (2026-12-04, task 3123) | HIGH | AGENT-SAFE | [row](ai_studio_rows/E9c.md) |
| **E9d** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E9d.md) |
| **E10** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E10.md) |
| **E11** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E11.md) |
| **E12** | 🔨 E12a BUILT, dark (2026-11-13, task 2379), the rest open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E12.md) |
| **E12a** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E12a.md) |
| **E13a** | 🔨 BUILT (2026-11-13, task 3117) | HIGH | AGENT-SAFE | [row](ai_studio_rows/E13a.md) |
| **E13b** | 🔨 BUILT, dark (2026-11-13, task 3118) | HIGH | OWNER-GATE | [row](ai_studio_rows/E13b.md) |
| **E13c** | 🔨 Route and Save gate BUILT (task 3119), chat tool open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E13c.md) |
| **WFC-0** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/WFC-0.md) |
| **WFC-1** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/WFC-1.md) |
| **WFC-2** | 🔨 BUILT, dark (2026-11-14). WFC-2c BUILT (2026-11-30, task 4373) | STD | AGENT-SAFE | [row](ai_studio_rows/WFC-2.md) |
| **WFC-3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/WFC-3.md) |
| **WFC-4a-1** | 🔨 BUILT (2026-11-14, task 3287), owner preview pending | STD | AGENT-SAFE | [row](ai_studio_rows/WFC-4a-1.md) |
| **WFC-4a-2a** | 🔨 BUILT (2026-11-15, task 3305), owner preview pending | STD | AGENT-SAFE | [row](ai_studio_rows/WFC-4a-2a.md) |
| **WFC-4a-2b-1** | 🔨 BUILT (2026-11-15, task 3310), owner preview pending | STD | AGENT-SAFE | [row](ai_studio_rows/WFC-4a-2b-1.md) |
| **WFC-4a-2b-2** | 🔨 BUILT (2026-12-04, task 3339) | HIGH | AGENT-SAFE | [row](ai_studio_rows/WFC-4a-2b-2.md) |
| **WFC-4a-2s** | 🔨 BUILT (2026-11-15, task 3309) | HIGH | AGENT-SAFE | [row](ai_studio_rows/WFC-4a-2s.md) |
| **WFC-4a-3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/WFC-4a-3.md) |
| **WFC-4b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/WFC-4b.md) |
| **WFC-5** | 🔨 BUILT (2026-12-01, task 4591): validate, Save, publish and the run refuse a retired assistant | HIGH | AGENT-SAFE | [row](ai_studio_rows/WFC-5.md) |
| **WFC-6** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/WFC-6.md) |
| **E12** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/E12-dup2.md) |

**Open items for E13a to E13c (STB-6, task 2134).** All three are open. (1) The F13 `list_workflows` output is not in an `UntrustedFrame`. This is known debt. No row fixes it yet, and E13a does not touch it. (2) The room fence pins `PROD_BASE` = 56 and has zero slack. Any new floor tool breaks it. No test ties `_pack_base_count` to 56. (3) These rows have no D-number yet. The owner decision of 2026-11-13 (run answer 09bcb706, option `order_a`) gets one when a collision-free number is free. The research row `studio-builders.md` STB-6 is reference and owns no work.

**The owner questions of the WFC rows (2026-11-14, task 3287).** Both are open.

- **Q-a.** May a Test run of a draft, or any author of a workflow, put a task in the personal list of another member? WFC-4a-1 lets an author pick any active member. When the owner lists the org in `WORKFLOW_UNATTENDED_ORGS`, a run of that step makes a private task in that member's list.
- **Q-d.** Which member does a run of a `pm_task` or `pm_lifecycle` step check before it writes a task? The candidates are the author of the workflow and the member who starts the run. WFC-4a-3 waits on this answer.

### Group F — Skills

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **F1** | 🔨 BUILT (2026-11-01) | HIGH | AGENT-SAFE | [row](ai_studio_rows/F1.md) |
| **F1b** | 🔨 BUILT, dark (2026-11-05): F1b-1 | HIGH | AGENT-SAFE | [row](ai_studio_rows/F1b.md) |
| **F2a** | 🔨 BUILT, dark (2026-11-01) | HIGH | AGENT-SAFE | [row](ai_studio_rows/F2a.md) |
| **F2b** | 🔨 BUILT, dark (2026-11-02) | STD | AGENT-SAFE | [row](ai_studio_rows/F2b.md) |
| **F2c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/F2c.md) |
| **F2d** | 🔨 BUILT, dark (2026-11-03) | HIGH | AGENT-SAFE | [row](ai_studio_rows/F2d.md) |
| **F3** | 🔨 BUILT, dark (2026-11-11, Metorite task 1181) | HIGH | AGENT-SAFE | [row](ai_studio_rows/F3.md) |
| **F4** | F4a built 2026-11-18, F4b server built 2026-11-19 (dark, no cap set), UI open | STD | AGENT-SAFE | [row](ai_studio_rows/F4.md) |
| **F5a** | 🔨 BUILT, dark (2026-11-13, task 1183) | STD | AGENT-SAFE | [row](ai_studio_rows/F5a.md) |
| **F5b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/F5b.md) |
| **F5c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/F5c.md) |
| **F6** | open | STD | AGENT-SAFE | [row](ai_studio_rows/F6.md) |
| **F6a** | 🔨 BUILT, dark (2026-11-14, task 3160) | STD | AGENT-SAFE | [row](ai_studio_rows/F6a.md) |
| **F6b** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/F6b.md) |
| **F6c** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/F6c.md) |
| **F7** | 🔨 819a BUILT, dark (2026-11-13). 819b OPEN | STD | AGENT-SAFE | [row](ai_studio_rows/F7.md) |
| **F8** | open | STD | AGENT-SAFE | [row](ai_studio_rows/F8.md) |
| **F9** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/F9.md) |
| **F10** | 🔨 F10a BUILT (2026-11-12, Metorite task 1423) | HIGH | AGENT-SAFE | [row](ai_studio_rows/F10.md) |
| **F11** | open | STD | AGENT-SAFE | [row](ai_studio_rows/F11.md) |
| **F12** | F12a built 2026-11-20, F12b and F12c open | HIGH | AGENT-SAFE | [row](ai_studio_rows/F12.md) |

### Group G — The builder

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **G1** | 🔨 BUILT, dark (2026-11-01) | STD | AGENT-SAFE | [row](ai_studio_rows/G1.md) |
| **G2** | 🔨 BUILT, dark (2026-11-01) | STD | AGENT-SAFE | [row](ai_studio_rows/G2.md) |
| **G1b** | 🔨 BUILT, dark (2026-11-01) | STD | AGENT-SAFE | [row](ai_studio_rows/G1b.md) |
| **G1c** | 🔨 BUILT, dark (2026-11-04) | HIGH | AGENT-SAFE | [row](ai_studio_rows/G1c.md) |
| **BETA-2** | 🔨 BUILT, dark (2026-11-06) | STANDARD | AGENT-SAFE | [row](ai_studio_rows/BETA-2.md) |
| **STU-FIX** | open | STANDARD | AGENT-SAFE | [row](ai_studio_rows/STU-FIX.md) |
| **G1d** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G1d.md) |
| **G3a** | 🔨 BUILT, dark (2026-11-07, task 1188) | STD | AGENT-SAFE | [row](ai_studio_rows/G3a.md) |
| **G3b** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G3b.md) |
| **G3c** | 🔨 BUILT, dark (2026-11-07, task 2208) | STD | AGENT-SAFE | [row](ai_studio_rows/G3c.md) |
| **G4** | 🔨 BUILT, dark (2026-11-11, task 1189), the server half | HIGH | AGENT-SAFE | [row](ai_studio_rows/G4.md) |
| **G4b** | 🔨 BUILT, dark (2026-11-12, task 1189) | STD | AGENT-SAFE | [row](ai_studio_rows/G4b.md) |
| **G5** | 🔨 BUILT, dark (2026-11-07, task 1190) | STD | AGENT-SAFE | [row](ai_studio_rows/G5.md) |
| **G6** | open | STD | OWNER-GATE | [row](ai_studio_rows/G6.md) |
| **G7** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G7.md) |
| **G8** | 🔨 G8a, G8b-1 and G8c BUILT, dark (2026-12-02, tasks 4857, 4858 and 4859). G8d is open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G8.md) |
| **G9** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G9.md) |
| **G10** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G10.md) |
| **G11** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G11.md) |
| **G12** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G12.md) |
| **G13** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G13.md) |
| **G14** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G14.md) |
| **G15** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G15.md) |
| **G16** | 🔨 G16a BUILT, dark (2026-12-02, task 4787). The rest is open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G16.md) |
| **G17** | 🔨 BUILT and live (2026-12-02, task 2390, and the routes of task 5293) | HIGH | AGENT-SAFE | [row](ai_studio_rows/G17.md) |
| **G17b** | 🔨 BUILT and live (2026-12-02, task 4866) | HIGH | AGENT-SAFE | [row](ai_studio_rows/G17b.md) |
| **STU-CAP-3** | 🔨 Slice A BUILT, dark (2027-01-01, task 7361). A2 and B are open | HIGH | A is AGENT-SAFE. The flip and B are OWNER-GATE | [row](ai_studio_rows/STU-CAP-3.md) |
| **G18** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G18.md) |
| **G19** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G19.md) |
| **G20** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G20.md) |
| **G21** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G21.md) |
| **G22** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G22.md) |
| **G23** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G23.md) |
| **G24** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G24.md) |
| **G25** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/G25.md) |
| **G26** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G26.md) |
| **G27** | open | STD | AGENT-SAFE | [row](ai_studio_rows/G27.md) |

### Group H — The shell

**Since D147, H1 and H2 run on the package-host registry.** `package_host.md` owns the registry, the scopes, the lifetimes and the slots. PKG-8 moves H1 and H2 onto it, and J2, J3 and M1 share its install path (PKG-9 to PKG-12).

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **H1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/H1.md) |
| **H2** | open | STD | AGENT-SAFE | [row](ai_studio_rows/H2.md) |
| **H3** | open | STD | AGENT-SAFE | [row](ai_studio_rows/H3.md) |
| **H4** | open | STD | AGENT-SAFE | [row](ai_studio_rows/H4.md) |

### Group I — Connectors

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **I1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/I1.md) |
| **I1a** | 🔨 BUILT, dark (2026-11-14), task 1197 | STD | AGENT-SAFE | [row](ai_studio_rows/I1a.md) |
| **I1b** | 🔨 BUILT, dark (2026-12-02), task 3204 | STD | AGENT-SAFE | [row](ai_studio_rows/I1b.md) |
| **I1c** | 🔨 BUILT, dark (2026-12-04), task 3205. Known limit: `/studio/skills/match` can match a gated skill | STD | AGENT-SAFE | [row](ai_studio_rows/I1c.md) |
| **I1d** | 🔨 BUILT, dark (2026-12-06), task 5386 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I1d.md) |
| **I2** | open | STD | AGENT-SAFE | [row](ai_studio_rows/I2.md) |
| **I3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/I3.md) |
| **I4** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/I4.md) |
| **I5** | 🔨 BUILT, dark: the backend seam only (2026-11-11) | STD | AGENT-SAFE | [row](ai_studio_rows/I5.md) |
| **I6** | 🔨 FHIR map BUILT (2026-11-11), ABDM link open | HIGH | OWNER-GATE | [row](ai_studio_rows/I6.md) |
| **I7** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/I7.md) |
| **I8** | open | STD | AGENT-SAFE | [row](ai_studio_rows/I8.md) |
| **I8a** | 🔨 BUILT, dark (2026-11-14), task 3168 | STD | AGENT-SAFE | [row](ai_studio_rows/I8a.md) |
| **I8b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/I8b.md) |
| **I8b-1a** | 🔨 BUILT, dark (2026-11-14), task 3215 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I8b-1a.md) |
| **I8b-1b** | 🔨 BUILT, dark (2026-12-01), task 3276 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I8b-1b.md) |
| **I8b-2** | 🔨 BUILT (2026-12-02), task 3298 | STD | AGENT-SAFE | [row](ai_studio_rows/I8b-2.md) |
| **I8c** | ✅ MERGED, dark (2026-11-14), PR 2313, task 3216 | STD | AGENT-SAFE | [row](ai_studio_rows/I8c.md) |
| **I8d** | 🔨 BUILT, dark (2026-11-14), task 3217 | STD | AGENT-SAFE | [row](ai_studio_rows/I8d.md) |
| **I8e** | open | HIGH | see row | [row](ai_studio_rows/I8e.md) |
| **I8f** | ⏸ parked 2026-12-06 (owner): Studio has no way in to an `org` need since I9b-1 | STD | AGENT-SAFE | [row](ai_studio_rows/I8f.md) |
| **I9** | 🔨 I9a BUILT, dark (2026-11-14, task 3169) | HIGH | AGENT-SAFE | [row](ai_studio_rows/I9.md) |
| **I9b-1** | 🔨 BUILT, dark (2026-11-15), task 3169 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I9b-1.md) |
| **I9b-2** | 🔨 BUILT, dark (2026-12-04), task 3357 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I9b-2.md) |
| **I9c** | I9c-1 and I9c-2 🔨 BUILT, dark (2026-12-06, tasks 5476 and 5477) | HIGH | AGENT-SAFE | [row](ai_studio_rows/I9c.md) |
| **I10** | open | STD | AGENT-SAFE | [row](ai_studio_rows/I10.md) |
| **I10a** | 🔨 I10a-1 to I10a-3 BUILT, dark (2026-12-04 to 12-05). Tasks 3300, 5180, 5288, 5181 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I10a.md) |
| **I10b** | 🔨 I10b-1 BUILT, dark (2026-12-05), task 3301. I10b-2 🔨 BUILT, dark (2026-12-06), task 5360 | HIGH | AGENT-SAFE | [row](ai_studio_rows/I10b.md) |
| **I10c** | 🔨 I10c-1 BUILT, dark (2026-12-05), task 3302. I10c-2 blocked until skills can meet org needs | STD | AGENT-SAFE | [row](ai_studio_rows/I10c.md) |
| **I11-0** | 🔨 BUILT, test only (2026-11-14, task 3235) | STD | AGENT-SAFE | [row](ai_studio_rows/I11-0.md) |
| **I11a** | 🔨 BUILT (2026-11-15, task 3236) | HIGH | AGENT-SAFE | [row](ai_studio_rows/I11a.md) |
| **I11a-f1** | 🔨 BUILT (2026-11-15, task 3351) | HIGH | AGENT-SAFE | [row](ai_studio_rows/I11a-f1.md) |
| **I11b** | 🔨 BUILT, dark (2026-12-07) | STD | AGENT-SAFE | [row](ai_studio_rows/I11b.md) |
| **CONN-1** | 🔨 BUILT, dark (2026-12-31), task 7421 | HIGH | AGENT-SAFE | [row](ai_studio_rows/CONN-1.md) |
| **CONN-2** | 🔨 BUILT, dark (2026-12-31), task 7421 | HIGH | AGENT-SAFE | [row](ai_studio_rows/CONN-2.md) |
| **CONN-3** | 🔨 BUILT, dark (2027-01-01), task 7440 | HIGH | AGENT-SAFE | [row](ai_studio_rows/CONN-3.md) |
| **CONN-4** | open (task 7441) | HIGH | AGENT-SAFE | [row](ai_studio_rows/CONN-4.md) |
| **CONN-5** | open (task 7442) | HIGH | AGENT-SAFE | [row](ai_studio_rows/CONN-5.md) |

### Group J — Governance

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **J1** | 🔨 J1-1 BUILT, dark (2026-11-05). J1-2 BUILT (2026-11-11) | HIGH | OWNER-GATE | [row](ai_studio_rows/J1.md) |
| **J1-3** | 🔨 BUILT, dark (2026-11-11), task 1818 | HIGH | AGENT-SAFE | [row](ai_studio_rows/J1-3.md) |
| **J2** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2.md) |
| **J2a** | 🔨 BUILT, dark (2026-11-11, task 1200) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2a.md) |
| **J2b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b.md) |
| **J2b-1** | 🔨 BUILT, dark (2026-11-13, task 3088) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-1.md) |
| **J2b-2** | 🔨 BUILT, dark (2026-11-13, task 3089) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-2.md) |
| **J2b-3a** | 🔨 BUILT, dark (2026-11-13, task 3090) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-3a.md) |
| **J2b-3c** | 🔨 BUILT, dark (2026-12-02, task 4290, slice A) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-3c.md) |
| **J2b-3b** | moved to SHARE-3a-3 | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-3b.md) |
| **J2b-3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-3.md) |
| **J2b-4a** | 🔨 BUILT, dark (2026-11-13, task 3091) | STD | AGENT-SAFE | [row](ai_studio_rows/J2b-4a.md) |
| **J2b-4b** | 🔨 BUILT, dark (2026-11-15, task 3377) | STD | UI, D145 preview first | [row](ai_studio_rows/J2b-4b.md) |
| **J2b-4** | open | STD | AGENT-SAFE | [row](ai_studio_rows/J2b-4.md) |
| **J2b-5** | 🔨 BUILT, dark (2026-11-13, task 3103) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2b-5.md) |
| **J2c** | 🔨 BUILT, dark (2026-11-18, task 3421) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2c.md) |
| **J2d** | 🔨 BUILT, dark (2026-11-19, task 3765) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J2d.md) |
| **J3** | 🔨 BUILT, dark (2026-12-04, task 1201) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J3.md) |
| **J3a** | 🔨 BUILT, dark (2026-11-11, task 1201) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J3a.md) |
| **J3b** | 🔨 BUILT, dark (2026-12-04, task 1201) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J3b.md) |
| **J3c** | J3c-1 🔨 BUILT, dark (2026-12-01, task 4845). J3c-2 🔨 BUILT, dark (2026-12-02, task 4847) | HIGH | AGENT-SAFE | [row](ai_studio_rows/J3c.md) |
| **J4** | 🔨 BUILT, dark (2026-11-11, task 1202) | STD | AGENT-SAFE | [row](ai_studio_rows/J4.md) |
| **J6** | J6a model, J6b-1 route and J6b-2 screen built (dark) | STD | AGENT-SAFE | [row](ai_studio_rows/J6.md) |
| **J7** | 🔨 J7a, J7-UI and J7-CHAT BUILT, dark (task 5031). Rest open | HIGH | AGENT-SAFE | [row](ai_studio_rows/J7.md) |
| **J8** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/J8.md) |
| **J9** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/J9.md) |
| **J10** | 🔨 FLAG AND REGISTRY BUILT (2026-11-11) | HIGH | OWNER-GATE | [row](ai_studio_rows/J10.md) |

#### J1-3 — the route table of `/workflows`

`EXPECTED_ROUTES` in `tests/unit/test_workflows_author_gate.py` holds this table route by route. A new route fails that test until a person gives it a class.

| Class | Routes | Gate |
|---|---|---|
| Read | `GET /workflows`, `GET /workflows/{id}`, `GET /workflows/catalog`, `GET /workflows/catalog/search`, `GET /workflows/{id}/runs`, `GET /workflows/runs/{run_id}`, `GET /workflows/runs/{run_id}/stream`, `POST /workflows/{id}/validate` | `feature:workflows` |
| Run | `POST /workflows/{id}/run` | `feature:workflows`. With `draft: true`, the handler adds `feature:studio` |
| Write | `POST /workflows`, `POST /workflows/{id}/duplicate`, `PUT /workflows/{id}`, `DELETE /workflows/{id}`, `POST /workflows/{id}/copilot` | `feature:workflows` and `feature:studio` (`AUTHOR_GATE`) |
| Live | `POST /workflows/{id}/publish`, `POST /workflows/{id}/versions/{version}/rollback`, `POST /workflows/{id}/disable`, `POST /workflows/{id}/enable` | `feature:workflows` and `workflows:publish`, with no Studio right (rule 2) |
| Module, out of scope | `GET /workflows/modules`, `POST /workflows/modules`, `GET`, `PUT` and `DELETE /workflows/modules/{module_id}`, `POST /workflows/modules/test`, `POST /workflows/modules/{module_id}/test`, `POST /workflows/modules/generate` | `feature:workflows`, as before. J1-3 changes nothing here. STU-Q15 has a decision (2026-11-12): limit Module Studio to admins. That change is not built yet. **Effect, after the flip:** a member without `feature:studio` can still edit or delete a module that a live workflow uses, and the next run reads the new code. The owner kept the module routes out (2026-11-10). Close this before the flip of `WORKFLOW_STUDIO_GATE_ORGS` in an org with live workflows |
| Hook | `POST /workflows/hooks/{hook_token}` | No feature gate. The token is the credential (`core.EXEMPT_ROUTES`) |

- **Validate is a read.** It writes no row and spends no credit. It reads the draft and the module list, and it answers the issues of the graph.
- **The Copilot is a write.** It builds a graph for the editor and spends credits. It also writes a `workflow_modules` row (`copilot._save_module`). The route keeps the router gate, which is the gate of the module routes. So the Copilot needs both features, and J1-3 opens no module write to a person without `feature:workflows`.
- **Paths with no member stay as they were.** The hook, the schedule scan, the event triggers and the service runs check no feature. The F13 chat tool `run_workflow` (`orchestrator/workflow_tools.py`) calls `service.run_published_workflow`. That is use, so J1-3 does not touch it.
- **Who the flip changes.** Migrations 130 and 207 give `feature:*` to the member, manager and admin roles, and the owner holds `*`. So each system role but the guest holds both features, and the flip changes none of them. It changes a person with a deny override on one feature, a guest with a `feature:workflows` allow, and a custom role that lists `feature:workflows` and not `feature:studio`. ⚠️ A custom role that lists its features by name, and that is older than migration 347, has no `feature:studio`. Before the flip in an org, list its custom roles that grant `feature:workflows` and not `feature:studio`.
- **The page.** The Workflows pill, the Workflows section and the Module Studio tab of `/studio` keep reading `workflows` (`lib/studio/library.ts`). The page gate of `/studio` needs `feature:studio`, so each viewer of the pill holds it already. The editor `/studio/workflows/:id` has the same page gate. So J1-3 changes no page, and a write needs only the `workflows` that the pill checks.
- **Finding, kept as it is: the hook token on a read.** `GET /workflows/{id}` (`crud.get_workflow`) returns `hook_token`, `hook_url` and `hook_path` to each holder of `feature:workflows`. The token starts the published workflow from outside, with no session. By rule 1 that is use, not authoring. But a reader who cannot write still holds a credential. A later slice can show the token only to a writer or a publisher. J1-3 records the finding and changes nothing.

### Group SHARE — Team use of a shared app (epic task 6530)

Two members of a team use one shared app under their roles. SHARE-1a to SHARE-1c build C8b. SHARE-2 is the reach half of C9. SHARE-3 is the Studio half of epic 5694. This is Rung 2 (demo task 2893). The demo: two members add and edit records in one shared app, and each sees only what their role allows.

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **SHARE-1a** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-23, task 6550) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1a.md) |
| **SHARE-1b** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1b.md) |
| **SHARE-1c** | 🔨 BUILT, dark (2027-01-01), four parts | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c.md) |
| **SHARE-1c-1** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-29, task 6696) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-1.md) |
| **SHARE-1c-2** | 🔨 BUILT, dark (2026-12-30, tasks 6697 and 7287) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-2.md) |
| **SHARE-1c-3** | 🔨 BUILT, dark (2027-01-01, task 6698) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-3.md) |
| **SHARE-1c-3a** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-31, task 6698) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-3a.md) |
| **SHARE-1c-3b** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` and its pack (2027-01-01, task 6698) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-3b.md) |
| **SHARE-1c-4** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-30, task 7267) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-4.md) |
| **SHARE-1c-5** | 🔨 BUILT, dark behind `STUDIO_SHARED_TEXT_ASK_ORGS` (2026-12-31, task 7316) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1c-5.md) |
| **SHARE-1d** | 🔨 BUILT, no flag (2026-12-23) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1d.md) |
| **SHARE-1e** | 🔨 BUILT, no flag (2026-12-27, PR 4850) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1e.md) |
| **SHARE-1f** | 🔨 **BUILT, dark** (2026-12-24, PR 5001) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1f.md) |
| **SHARE-1g** | 🔨 BUILT, two parts, dark (2026-12-25, task 6601) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1g.md) |
| **SHARE-1g-1** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-25, task 6601) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1g-1.md) |
| **SHARE-1g-2** | 🔨 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-25, task 6601) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1g-2.md) |
| **SHARE-1h** | 🔨 BUILT, no flag (2026-12-25, task 6780) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-1h.md) |
| **SHARE-2** | open, three parts | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-2.md) |
| **SHARE-2a** | 🔨 BUILT, dark (2026-12-23) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-2a.md) |
| **SHARE-2b** | 🔨 BUILT, dark (2026-12-23) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-2b.md) |
| **SHARE-2c** | 🔨 BUILT, dark (2c-2d: 2026-12-28, task 6729) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-2c.md) |
| **SHARE-3a** | open, the owner preview of 3a-2, 3a-4 and 3a-5 are left | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a.md) |
| **SHARE-3a-1** | 🔨 BUILT, no flag (2026-12-24) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a-1.md) |
| **SHARE-3a-2** | open, three parts BUILT, the owner preview is left (task 6700) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a-2.md) |
| **SHARE-3a-2a** | 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_SHARE` (2026-12-26, task 6861) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a-2a.md) |
| **SHARE-3a-2b** | 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_SHARE` (2026-12-28, task 6862) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a-2b.md) |
| **SHARE-3a-2e** | 🔨 BUILT, dark behind `NEXT_PUBLIC_STUDIO_SHARE` (2026-12-31, task 7211) | STANDARD | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a-2e.md) |
| **SHARE-3a-3** | 🔨 BUILT, the chat tool dark (2026-12-25, task 6701) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3a-3.md) |
| **SHARE-3b** | open, two parts | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3b.md) |
| **SHARE-3b-1** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3b-1.md) |
| **SHARE-3b-2** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-3b-2.md) |
| **SHARE-3c** | open, the row has 10 open points | HIGH | not ready | [row](ai_studio_rows/SHARE-3c.md) |
| **SHARE-4** | 🔨 BUILT, no flag (2026-12-23) | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-4.md) |
| **SHARE-5** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/SHARE-5.md) |

### Groups K, L and M — Templates, code, pinned answers

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **K1** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/K1.md) |
| **K2** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/K2.md) |
| **K3** | replaced by `operations_apps.md` | STD | AGENT-SAFE | [row](ai_studio_rows/K3.md) |
| **K4** | replaced by `operations_apps.md` | HIGH | AGENT-SAFE | [row](ai_studio_rows/K4.md) |
| **K5** | open | STD | AGENT-SAFE | [row](ai_studio_rows/K5.md) |
| **K6** | open | STD | AGENT-SAFE | [row](ai_studio_rows/K6.md) |
| **K7** | open | STD | AGENT-SAFE | [row](ai_studio_rows/K7.md) |
| **K8** | open | STD | AGENT-SAFE | [row](ai_studio_rows/K8.md) |
| **K9** | open | STD | AGENT-SAFE | [row](ai_studio_rows/K9.md) |
| **K9a** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/K9a.md) |
| **K10** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/K10.md) |
| **L1** | 🔨 L1a, L1b, L1b-2, L1c and L1d BUILT, dark | HIGH | AGENT-SAFE | [row](ai_studio_rows/L1.md) |
| **L1e** | 🔨 BUILT, dark (2026-12-12, task 6191) | HIGH | AGENT-SAFE | [row](ai_studio_rows/L1e.md) |
| **L2** | open | STD | AGENT-SAFE | [row](ai_studio_rows/L2.md) |
| **L3** | ✅ DONE: PASS (2026-12-01, task 4783) | LOW | AGENT-SAFE | [row](ai_studio_rows/L3.md) |
| **L4** | 🔨 L4a to L4d-1 BUILT, dark (4784, 4882, 5070, 4883, 5076, 4884). L4d-2 open | STD | AGENT-SAFE | [row](ai_studio_rows/L4.md) |
| **L5** | open | STD | AGENT-SAFE | [row](ai_studio_rows/L5.md) |
| **L6** | open | STD | AGENT-SAFE | [row](ai_studio_rows/L6.md) |
| **L7** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/L7.md) |
| **M1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/M1.md) |

### Group CE — The coding engine (D245, §6.6)

Epic: task 4790. §6.6.8 holds the ladder and the demo of each rung. CE-2 is the custom screen path of L3, L4, L1 and G16 (tasks 4783, 4784, 4785, 4787), so it has no row here.

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **CE-1** | open | STD | AGENT-SAFE | [row](ai_studio_rows/CE-1.md) |
| **CE-3** | 🔨 CE-3a, 3b-1, 3b-2 BUILT, dark. CE-3c BUILT, its case rule live (tasks 4957, 4958, 5020, 5021) | HIGH | AGENT-SAFE | [row](ai_studio_rows/CE-3.md) |
| **CE-4** | split into CE-4a to CE-4e (5044 to 5048), CE-4a to CE-4c built dark, CE-4d waits on the owner | HIGH | AGENT-SAFE | [row](ai_studio_rows/CE-4.md) |
| **CE-5** | open | STD | AGENT-SAFE | [row](ai_studio_rows/CE-5.md) |
| **CE-6** | open | STD | AGENT-SAFE | [row](ai_studio_rows/CE-6.md) |
| **CE-7** | open | STD | AGENT-SAFE | [row](ai_studio_rows/CE-7.md) |
| **CE-8** | open | STD | AGENT-SAFE | [row](ai_studio_rows/CE-8.md) |

### Group ONE — One Studio (D255, §6.7)

Epic: task 5271. §6.7 holds the slices ONE-0 to ONE-8, Demo A and Demo B, with the task, the tier, the needs and the fence of each. They have no row files.

### Group MCP — An outside agent publishes an app (§6.9)

Epic: task 6502. §6.9 holds the slices S0 to S4, with the task, the tier, the needs and the fence of each. They have no row files.

### Group LOGO — The logo of an app (task 5588)

**STU-LOGO.** 🔨 **BUILT**, dark behind `STUDIO_ORGS` and `STUDIO_LOGO_ORGS` (task 5588, STU-LAND task 5554). An app gets a logo from the Console tier `tier-image`, which bills one picture.

**STU-PLAN-CARD.** 🔨 **BUILT**, dark behind `STUDIO_CODE_FIRST_ORGS` (task 5554). The plan card of a code-first org reads in five seconds. It has one title, "Build <name>?", the purpose, and a row each for screens, data, connections and audience. Connections, workflows, a skill, server code and each warning stay in view, and `Details` holds the rest in plain words. The buttons read "Build it" and "Not now". Fence: `StudioPlanBody.test.tsx` and `test_studio_plan_card.py`.

- **Store.** The gateway keeps a 256 px and a 64 px PNG in `studio_package_logos` (migration 675). The table is tenant-scoped with FORCE RLS. The same migration adds the partial index `app_audit_logo_generates` on `app_audit (at)`, for the daily cap.
- **Manifest.** The optional key `logo` holds a 12-digit stamp. It never holds a URL. `manifest_hash` leaves the key out, so a logo voids no plan card. A save of the manifest or of the folder that names no logo keeps the stamp. A revert and a rollback keep the stamp of the draft (`packages_store._keep_logo`), because the store holds only the logo of now.
- **Routes.** `GET`, `POST` and `PUT` on `/studio/packages/{id}/logo` (`routes/studio/logo.py`). Only the owner writes.
- **The bounds of a generate** (PR 4187 review).
  - The owner check comes before the one picture call.
  - One generate of a package runs at a time, and a cooldown of 15 s follows it. After an outage or a timeout the cooldown starts again, because the Console can have billed the picture. Only a refusal of the Console, which billed nothing, clears it.
  - A member makes at most 20 logos in 24 h in one org (`DAILY_GENERATE_CAP`). The cap counts the `app_audit` rows with the op `package.logo.generate` of the member in the org, for each package, also a deleted one. The route takes an advisory lock of the member first, then counts, then writes one row, in one transaction before the picture call.
  - The client waits 750 s (`console_resolve.IMAGES_TIMEOUT_SECONDS`), longer than the worst case of the Console: 3 steps, 2 tries each, 120 s each.
  - The fetch of the BFF stops at 300 s with no headers. Then the BFF answers `logo_pending`, the menu says "Still making the logo. It shows here when it is ready.", and the draft poll shows the new logo.
  - A refusal shows words, never the text of the Console. A 402 says that the org is out of AI credits. Each other refusal says that the logo could not be made now.
- **Tool.** `studio_logo` is the one tool of the dark pack `studio-logo`. The pack follows no other pack, because a Studio turn is at its tool budget. The owner adds `studio-logo` to `TOOL_PACKS` to turn it on.
- **Flag.** `STUDIO_LOGO_ORGS` is empty by default. Off, each logo route answers 404, and the run drops the pack and its tool (`_tool_injection._without_closed_logo`). The reader is `gateway.routes.studio.flags.logo_allowed`. The shell read answers it as `studio_logo` (`routes/admin/me.py`), and the IDE bar shows the logo menu only when it is true.
- **Screens.** The IDE bar logo opens a menu to generate, regenerate or upload. Regenerate, and an upload over a logo, ask first in `ConfirmDialog`, because the old logo cannot come back. Regenerate also names its cost. While a write runs, a spinner and its verb show beside the logo. The package card shows the logo, the name on two lines and the purpose on two lines. `PackageLogo` is the one component that draws a logo.
- **Fences.** `test_studio_logo.py`, `test_studio_logo_tool.py` and `test_studio_logo_r8.py` (R8).
- **Open gap.** Production needs the Console binding of `tier-image` and a vendor key. The Console refuses an org with no credits only when `CUSTOMER_CONSOLE_SPEND_GATE` is set. The owner sets it before the flip of `STUDIO_LOGO_ORGS`.

### Group ART — Graphics of an app (task 6523)

The owner (2026-12-23): "We should also have the ability to create app icons, graphics, etc., using the image tier." STU-ART builds on the STU-LOGO seam: the same Router call, the same daily cap, the same audit and one image path. Each rung ends in a demo. Rung 1 is ART-1 to ART-3: Mira gives a new app its own icons. Rung 2 is ART-4: the member changes them in the IDE. Rung 3 is ART-5 and ART-6.

**The model.** A graphic is a named asset of one app. The bytes are immutable, and the manifest holds the names.

| Part | Rule |
|---|---|
| Store | `studio_app_assets`, one row for each distinct image of a package: package, `stamp` (64 hex, the SHA-256 of the stored bytes), `kind`, `mime` (`image/webp`), the bytes, width, height, `source`, maker, time. FORCE RLS, composite foreign key to `apps`. A row is never updated. |
| Names | The optional manifest key `assets`: `{ "<name>": { "stamp": "<64 hex>", "kind": "<kind>" } }`. A name matches `[a-z][a-z0-9_]{0,39}`. At most 40 names. It never holds a URL. Only the graphics routes, a revert and a rollback change the map. A save of the manifest or of the folder keeps the stored map and ignores its own, because the `based_on` hash cannot see a graphic made after the read. |
| Checks | A new package names no picture. A release to the app store and a template install refuse the key, because neither carries the bytes. |
| Kinds | `icon` 256x256, `illustration` 768x768, `banner` 1024x341, `cover` 1024x1024. Each one is a centre crop of the one 1024 px picture that the model returns, so nothing is scaled up. Each stored image is at most 600 KB. |
| Caps | At most 40 names and 120 stored images for each package. At the cap, the route first deletes the images that the draft, no version and none of the newest 10 draft revisions names. If none is free, it refuses. Both caps are checked BEFORE the billed call. An upload checks the cap again under the row lock, and it is refused while a picture of the app is being made. |
| Versions | `manifest_hash` leaves `assets` out, as it leaves `logo` out, so a picture voids no plan card. The three places that compare by hash to decide "did anything change" (the revision writer, revert and the folder save) also compare `assets`. A revert and a rollback copy the map of the old version, so the old pictures come back. A name whose picture was deleted leaves the map. An old version with no map keeps the current map. |
| Who reads which map | The owner reads the draft map. An installed viewer reads the map of the LIVE version. |
| Consent | `assets` asks for no new consent, because a picture opens no access. |
| Money | One picture is one generate of the logo seam: the same `app_audit` op, so the cap of 20 each day counts logos and graphics together. One generate of a package runs at a time, and the lock is shared with the logo. The 15 s cooldown is for each package and name. |
| Prompt | The image call takes text only. So the prompt names the main colours of the app logo, read from the stored 256 px PNG, and the house style of the kind. |
| Flag | `STUDIO_ART_ORGS`, empty by default. It also needs `STUDIO_ORGS`. Off, each asset route answers 404, a save that changes the key is refused, and the run drops the pack `studio-art`. |

**Not in this group.** A price in words or numbers: the price of a picture is Console data, and the tenant plane does not read it. So each act says that it uses one picture of AI credits.

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **ART-1** | built, dark | HIGH | AGENT-SAFE | [row](ai_studio_rows/ART-1.md) |
| **ART-2** | built, dark | STD | AGENT-SAFE | [row](ai_studio_rows/ART-2.md) |
| **ART-3** | built, dark | STD | AGENT-SAFE | [row](ai_studio_rows/ART-3.md) |
| **ART-4** | built, dark | STD | see row | [row](ai_studio_rows/ART-4.md) |
| **ART-5** | built, dark | LOW | AGENT-SAFE | [row](ai_studio_rows/ART-5.md) |
| **ART-6** | open | LOW | AGENT-SAFE | [row](ai_studio_rows/ART-6.md) |

### Group CF-EX — The reference apps (task 5554)

The owner (2026-12-07): the ready apps of the gallery are not good enough. Ten reference apps, built to the bar of an app that a good designer builds with Claude Code, replace the template gallery. They are also the example library of Mira.

**STU-CF-EX slice 1.** 🔨 **BUILT** (2026-12-12, branch `stu-ref-apps-1`), dark behind `STUDIO_CODE_FIRST_ORGS`. Two reference apps: the quote builder and the team leave planner.

- **The seam.** A template stays `<id>.json`, the one manifest shape (D205). `CODE_TEMPLATE_IDS` names a reference app. Its folder `<id with _>/` beside the manifest holds its draft files: `screens/<name>/`, with the tests in `screens/<name>/tests/`. `get_template_files` reads them. The install route saves them with the package in one session, through `store.save_draft_files`, so the code-right gate and the draft checks apply. Then it publishes with their hash. A resumed draft with other files gets 409 `package_exists`. `_template_served` serves a reference app to an org on `STUDIO_CODE_FIRST_ORGS` only. No table and no migration.
- **The gallery.** The reference apps come first. All ten are built now (STU-CF-EX-13 is the last). Two of them have no block template: the quote builder and the leave planner. The other eight each replace one through `REPLACED_BY`. A block template stays for each org off the flag.
- **The lines are hot.** The back field of each lines relation is `hot`, such as `quote_line.quote`. The screen reads the lines of one record by that field. The store refuses a filter on a field that is not hot above 5,000 records, and then no record opens. An app that a member installed before 2026-12-22 keeps its cold field. Its owner sets the field hot in the draft and publishes.
- **Mira.** `kit_zip.studio_examples()` reads each reference app from the registry, so the kit and Mira read the files that a member installs.
- **The approval card of a write reads in words** (task 6727). `external_agent_access.md` §19.5 holds its rules.
- **The limits of the frame that the apps work around.** Each screen write asks for its own approval card, under the frame, and a frame takes at most 5 cards for each page load. A click on Save can store at once (L1e), at most 30 times. A dialog and a toast of the kit draw in a frame as tall as its content, so they can be out of sight. The frame maps each `--cat-*` slot to the muted ink. So each app saves in one write, and it warns before the last change that fits (STU-CF-EX-8). Each app shows each result and each form in the page, and fills by status hues.

Fences: `tests/unit/test_studio_templates.py`, `tests/unit/test_studio_templates_r8.py` (R8), `tests/unit/test_studio_outside_kit.py`, `tests/unit/test_ops_listings.py` and `src/lib/studio/referenceApps.test.ts`. The last one runs the tests of each app, compiles each screen as Studio does, and checks the types against the kit.

**STU-CF-EX-3 (task 6415).** 🔨 **BUILT** (2026-12-21, branch `stu-ref-purchase`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app `purchasing`, "Purchase requests", replaces the block template `purchase-requests`.

- **The app.** A request holds its items with an estimate, and the quote of each vendor, with GST, delivery days, payment terms and a valid date. The approver compares the quotes side by side. The page marks the lowest valid price, the fastest delivery and each expired price. Approve gives the next PO number of the year (`PO-2026-0001`) and records the vendor and the amount. Reject needs a reason. An approved request is marked received when the goods arrive. The pages are Requests, Approvals and Vendors, with four stat tiles, search, a Mine filter, status filters, real empty states and marked samples.
- **The writes.** One save writes the request, its items and its quotes in one write (two lines fields). An approval, a rejection and a received mark are one write each.
- **The replace.** `studio_templates.REPLACED_BY` maps `purchase-requests` to `purchasing`. `_template_listed` leaves the block template out of the list and the install for an org on `STUDIO_CODE_FIRST_ORGS`, and that org sees the reference app. Each other org keeps the block template, unchanged. The publish asks `_publish_served`, so a package made from the block template still publishes.
- **The stale check.** Just before each save and each decision, the screen reads the request again. When another member decided it, or changed any field that a save writes, the screen writes nothing. It shows the request as it is now, and says "This request changed. Check it, then try again." The edits of the member are not kept, and the notice says so. A save writes `status` only when it changes. An approval also writes nothing when another approval took its PO number.
- **The limits.** The write still waits for its approval card, and the platform has no stale check for a screen write. So a change in that short window can still land under the write. The store has no counter that a screen can call, so two approvals in that window can give one PO number twice. The app holds no file, so a quote PDF is not attached. A role cannot hold the approval: each member who opens the app can approve, and the app only says when the approver raised the request.

**STU-CF-EX-4 (task 6419).** 🔨 **BUILT** (2026-12-21, branch `stu-ref-expense`, cut from `stu-ref-purchase`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app `expenses`, "Expense claims", replaces the block template `expense-claims`.

- **The app.** A member files a claim with a title, a note and up to 30 expenses. Each expense has a day, a category, an amount in rupees and a reason. The receipts are photos or PDFs of the claim. Another member approves the claim, or rejects it with a reason. Finance then marks it paid, with the day and the reference of the payment. The pages are My claims, Approvals and To pay. My claims has four stat tiles, search, a filter for each status, and a sort. Approvals and To pay have a search. Each page has a real empty state. Marked samples show while the app holds no claim, and the app saves nothing of a sample.
- **The writes.** One save writes the claim, its expenses (the lines field `lines`) and its receipts in one write. An approval, a rejection and a payment are one write each.
- **The receipts.** `receipts` is a `many` file field of the claim, so it holds at most 20 files. "Add a receipt" calls `door.pickFile`: the parent page opens the picker, uploads the file and gives the screen its id. The save claims each id in the same one write. A saved receipt opens in `FileView`, and a PDF downloads. The screen owns the pick. Save and Send wait while a receipt uploads, and Skip this file ends the wait. The file goes only to the claim that was open at the click. With `STUDIO_FILE_UPLOAD_ORGS` off, the SDK of the frame has no `pickFile`, and the page says that it cannot attach a file. The draft preview keeps a pick on the screen only, and the save leaves it out.
- **The stale check.** Just before each save and each decision, the screen reads the claim and its expenses again. Another member can change a field that the save writes, an expense or a receipt id. Then the screen writes nothing. It says "Claim CLM-2026-0001 changed. Check it, then try again.", with the number of the claim. It says that the edits and the added receipts are not kept. Each update also names `receipts`, also with no change. So the platform keeps the `updated_at` of the claim that the card read (STU-FILE Q3). It refuses the write with 409 `record_changed` when the claim moved before Approve. That closes the window that STU-CF-EX-3 leaves open, for each write that this app makes.
- **The stored sums.** A save writes `total` and `line_count`, so the stale check compares the stored values too.
- **The own claim.** The screen refuses a decision and a payment of the person who filed the claim. It compares the email of `useMe()` with `claimant_email`, and it shows no button then. A viewer with no email can decide nothing. Approvals lists no claim of the viewer.
- **It fails closed.** A claim with no `claimant_email` cannot be decided, and the screen says so. Only the person who filed an open claim can change it. A viewer with no email cannot file or change a claim.
- **The skill.** The chat skill finds claims (`find_claims`). No skill pack serves a `get`. It files no claim, because a claim from the chat could name no person.
- **A new send.** A send clears the old decision and its reason, also when an earlier save made the claim a draft.
- **The fields wait too.** The fields of the editor and of the decision are off while a write waits for its card, because the card already holds the values. The list shows 2,000 claims at most, and then the page says so.
- **The limits.** The store does not enforce the own-claim rule, so another app or the API can still write the decision. A role cannot hold the approval or the payment. A receipt belongs to the claim, not to one expense. A staged receipt of a save that did not go stays in the store until the sweep (48 hours). The local stack has no object store (STU-FILE slice 10), so the upload was not run end to end on it. Two members who make a claim at once can get one claim number.

**STU-CF-EX-5 (task 6422).** 🔨 **BUILT** (2026-12-21, branch `stu-ref-desk`, cut from `stu-ref-expense`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app `helpdesk`, "Support desk", replaces the block template `support-desk`.

- **The app.** A ticket has a number (`TKT-2026-0001`), a subject, a customer, a contact email, a channel, a priority, an owner, a due time and a status. The owner is a `person` field, so it holds the lower-case email of a member. The ticket also holds what the customer asked, and its replies and notes (`ticket_reply`, the lines field `replies`). An entry is a reply to the customer, a note for the team, or a later message of the customer. The pages are Queue, Mine and Overdue. Each page has a search, a status filter, a priority filter and a sort. The Queue has four stat tiles and a filter for the tickets that nobody owns. Each page has a real empty state. Marked samples show while the app holds no ticket.
- **The ticket page.** It shows the replies and notes, oldest first. The owner, the priority and the status each change in one step, as one write. "Assign to me" takes the viewer. A reply to a new ticket opens it. A message of the customer opens a ticket that waits or that was solved. A note changes no status.
- **No mail.** The app sends no mail and no message. The reply box says so, and it tells the member to send the reply from the mail or the WhatsApp of the team first. The chat skill must never say that a reply was sent.
- **The writes.** A save of the editor is one write. Each one-step change is one write. A new entry is one write, with the count of entries, the time of the last one, its files, and the status only when it changes. The editor never writes the owner or the status of a saved ticket. Each new entry names its `slot`, the ticket and its place, and the rule `one_entry_at_a_time` takes one entry for each slot. So an entry whose answer was lost and its second try never both land (task 6735). The page keeps each lost try of an entry. When one of them lands during another change, the page empties the reply box and says so. When the page cannot read the ticket after a good write, it says that the write is saved. It then closes the ticket after a new entry, and keeps the ticket and the typed reply after another change. A page that was loaded again does not know the lost tries of before. When a new entry of the same member lands during another change, that page keeps the typed text and tells the member to look first. When it landed before the change, the stale check above stops the change, and its words name the new entry (task 6888). The page flows have a browser test, `e2e/studio-desk-lost-reply.spec.ts`.
- **The stale check.** Just before each write, the screen reads the ticket and its entries again. When any field, an entry or a file changed, the screen writes nothing. The words name nobody, because the change can be an earlier save of the same member. It shows the ticket as it is now and says "Ticket TKT-2026-0001 changed. Check it, then try again.", with the number of the ticket. It says that the typed edits, or the typed reply and its files, are not kept. When the screen cannot read the ticket again, it says that nothing was written. Back, a page change and Edit ask first while the reply box holds text or a file. They ask also while a file uploads. A new entry waits for that file, and Skip this file ends the wait. The fields are off while a write waits for its card. Each update names `files`, so the platform refuses a write with 409 `record_changed` when the ticket moved before Approve (STU-FILE Q3).
- **It fails closed.** "Mine" compares the owner with the email of `useMe()`, and an empty email on either side never matches. A viewer with no email sees no ticket on Mine, and the app writes nothing in that name.
- **The samples.** "Copy to a new ticket" takes the subject, the channel and the priority of a sample. It takes no customer, contact, person, reply or words of a customer, so the member types the real customer before the save. A change of a sample changes the page only.
- **The skill.** The chat skill finds tickets (`find_tickets`). It logs no ticket, because a ticket from the chat could take no number.
- **The limits.** The kit gives a screen no list of members. So the owner box offers the viewer and each member who owns a real ticket, and takes the email of another member as typed text. It never offers the made-up person of a sample. The app cannot check that the email is a member. The files belong to the ticket, not to one entry. The local stack has no object store (STU-FILE slice 10), so the upload was not run end to end on it. Two members who log a ticket at once can get one ticket number. One read takes at most 2,000 tickets, and the page says so when the store holds more.

**STU-CF-EX-6 (task 6445).** 🔨 **BUILT** (2026-12-22, branch `stu-ref-hiring`, cut from `stu-ref-desk`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app `recruiting`, "Hiring", replaces the block template `hiring`.

- **The app.** An opening has a title, a team, a location, a status, its seats, a day to fill it by and the job description as files. A candidate has a name, an email, a phone number, an opening, a source, an owner (`person`), a stage and the resume as files. The pages are Pipeline, Mine and Openings. The Pipeline is a board by stage on a wide page, and a list by stage on a phone. It has four stat tiles, a search, an opening filter, a sort and a filter for the candidates who wait too long. The rejected candidates show when the member asks for them. Each page has a real empty state. Marked samples show while the app holds no opening and no candidate.
- **The stages.** A candidate goes to the next stage in one step, on the page or by a move of the card. A move on the board also works with the keyboard. An offer needs an amount and a joining date of today or later. A rejection needs a reason. A hire needs an offer first. A candidate who stays too long in a stage stands out, with the number of days. The limits are 5 days in Applied and in Screening, 10 in Interview and 7 in Offer.
- **The seats.** Each hired candidate takes one seat of the opening. The page says when the opening is full. The app does not close it, and it does not refuse one more hire.
- **The interview notes.** A note holds the day, the interviewer, a score from 1 to 5, a recommendation and the text. The day is never after today. A member adds a note as one write, with no save of the candidate. The page shows the average of the scores.
- **Personal data.** The scores, the offer amounts and the rejection reasons are on `candidate_note` only, the lines field `notes`. No row of `candidate` holds one. So a list, a search and a chat answer that read candidates show none. The app reads the notes when a member opens the candidate. The app has no field for age, gender, caste, religion, marital status or a photo. It joins no company search.
- **Who reads it.** The notes, the offers and the reasons are not private inside the app. Each member who can open the app can read them, also through the chat. The page says so at the notes, at the offer note and at the reason.
- **No mail.** The app sends no mail and no message. The offer form and the reject form say so, and so does the notice after each of them. The chat skill finds candidates and openings only, and it must never say that a message was sent.
- **The writes.** Each save and each step is one write. The editor never writes the stage or the owner of a saved candidate. The fields and the New, Edit and Copy buttons are off while a write runs, and a list page says why.
- **The words while the page works.** The page asks for an approval only while a card waits. New candidate is off until a read of the list succeeds.
- **The typed text.** A write keeps each other typed text on the page. When the page must drop typed text, the notice names each one. An owner email in the open box is saved when it is whole. It stops the save when it is not. A card that does not move says so.
- **The stale check.** Just before each write, the screen reads the one record by its id and its notes again. So a record outside the first 2,000 rows of a list also passes the check.
- **A changed record.** When another member changed it, the screen writes nothing, names the record and shows it as it is now. Each update names its file field, so the platform refuses a write with 409 `record_changed` when the record moved before Approve (STU-FILE Q3). A write that ends late never replaces another open record. When a write landed and the read after it failed, the page closes the record and says so.
- **It fails closed.** A viewer with no email sees no candidate on Mine, and the app writes nothing in that name.
- **The limits.** The store does not enforce the reason, the offer or the seats, so another app or the API can write past them. Each member who opens the app can read each note, because no role hides one. The chat instruction names the rule for the notes, and no code of the chat enforces it. The kit gives no list of members, so the owner box takes the email of another member as typed text. The offer amount is for a year, in rupees only. The board and the list show the first 50 candidates of a stage. One read takes at most 2,000 records. When the store holds more, each list and each record page says so. The seats count only the candidates of that read. Two members who hire at once can go over the seats. The local stack has no object store (STU-FILE slice 10), so the upload was not run end to end on it.

**STU-CF-EX-7 (task 6499).** 🔨 **BUILT** (2026-12-23, branch `stu-lost-answer`, cut from `stu-ref-hiring`). One save makes one record, also when its answer is lost. The apps and the field `unsure` are dark behind `STUDIO_CODE_FIRST_ORGS`. The card and the click write have no check of that flag, so they change for each org with custom screens. The click write runs only behind `STUDIO_SCREEN_CLICK_WRITES_ORGS`.

- **The fault.** A write that lost its answer looked like a refusal. The app said "is not saved", and a second save could store the record twice.
- **The result.** `ActionResult` has the field `unsure`. It is true when nobody knows if the write ran, and `ok` is then false. A refusal never has it. L1c and L1e in `ai_studio_rows/L1.md` hold the rules of the card and of the click write.
- **The apps.** Each reference app sends each write through `sendOnce` of its own `lost.ts`. After a lost create, the page looks for the new record by its identity fields and opens it. When it finds none, it says "may not be saved" and keeps the typed text. The next save looks again before it sends. When it cannot look, it sends nothing.
- **One form.** A lost write belongs to the form or the record that sent it. It never counts for another one, and it never replaces the lost write of another one.
- **The author.** The identity fields hold the author of a claim, a purchase request, a ticket and a candidate. A quote has no author, so each text of its head must match. An opening, a leave request and a person of the leave planner have no author.
- **An update.** The app reads the record again and compares it. The leave planner compares nothing for a person or a decision. It loads its lists again, and it says that the change may not be saved. When the record changed, the page shows it as it is stored now, and says that later text is not kept. When the page cannot read it, it says that the change may be saved.
- **A failed read after a good save.** The editor closes and the page says that the record is saved, because a second save would store it twice.
- **The index.** The first identity field of each object is `hot`, so the look also works above 5,000 records. An app that a member installed earlier keeps its cold field. There the look fails above 5,000 records, and the page then sends nothing (task 6448).
- **The limits.** A create that lands after the second look can still make a second record. A form that the member closes and opens again is a new form, so it looks for nothing. Above 2,000 records the page does not hold each id, so an older record with the same identity fields can match. A copy of an app with its own `access` rules can hide a stored record or an identity field from the member who made it. The look then finds nothing, and the page can store a second one. When the first identity field is `restricted`, the store refuses the look for each member. The form then sends nothing until the member opens it again.
- **Fence.** `referenceApps.test.ts` compares the copies of `lost.ts`, refuses a direct `door.run` in an app, and proves the one record. `screenAskModel.test.ts` holds the card and the click write.

**STU-CF-EX-8 (task 6459).** 🔨 **BUILT** (2026-12-23, branch `stu-page-changes`, cut from `stu-lost-answer`), dark behind `STUDIO_CODE_FIRST_ORGS`. The page tells an app how many changes it can still send.

- **The fault.** Each reference app counted 5 changes and then stopped. The page allows 5 cards and also 30 clicked saves where `STUDIO_SCREEN_CLICK_WRITES_ORGS` is on. So an app stopped at 5 saves and named an approval that nobody asked for.
- **The door.** `cc.door.changes()` of the screen SDK answers `{left, card}`. `left` is the sum of the cards and the clicked saves that the page can still take. `card` is true while a card waits for the member. The dispatcher of the frame holds both counts. The two caps do not change (L1c D5, L1e D6).
- **The kit.** `useChangesLeft(door, busy)` reads it at the start, after each write, and each second while a write waits. A preview, a test door and an old page have no limit.
- **The apps.** No app holds a count. Each one warns when one change is left, and turns its buttons off at none. The words "Approve the change in the card" show only while a card waits.
- **A late answer.** In Quote builder, Purchase requests and the Leave planner, New, Edit and the other records do not open while a change is on its way, and the open form is off. Each list says why. So the end of a save never replaces another form. A record that loads slowly does not replace a form that opened after it.
- **The limit.** When the 5 cards are used and clicked saves are left, a write that no click started is refused. The app then shows the words of the page, which say that the screen is busy.
- **Fence.** `ccBridge.test.ts` holds the two counts. `changesLeft.test.ts` holds the times of the looks. `test_studio_templates.py` refuses a count in an app.

**STU-CF-EX-9 (task 6678).** 🔨 **BUILT** (2026-12-23, branch `stu-ref-spares`, cut from `stu-page-changes`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app Spares (`spare-parts`) replaces the block template `spares` for a code-first org.

- **The objects.** `part` holds the stock, the reorder level and the open order. `part_move` holds one line for each change of the stock.
- **One change, one write.** Receive, Use and Count each send one update of the part. That update holds the new stock and its history line. So the stock and the history cannot disagree.
- **Two members at once.** Each line names its place in the history in `slot`, and `slot` is unique. The store refuses the second of two changes that rest on one stock. The page then shows the new stock and keeps the typed text, on a click and on a card. The screen reads the sentence of the rule, with no place before it (`ruleSentence` in `screenMemberWords.ts`). `ruleSentence` checks no flag. So a custom screen of an org that is off `STUDIO_CODE_FIRST_ORGS` also gets the sentence of a rule without the place of its line.
- **The rules of the store.** A part number is unique, and a stock is never below 0. The store refuses a break of either rule, also from another door.
- **The scanner.** Enter in the search opens the part with that number. With no such part, the page offers to add it.
- **The reorder list.** It groups by supplier the parts that are low or out and not on order. A receipt takes its quantity off the order, closes the order, or leaves it.
- **A lost answer.** The line at the place of the change says whose change the store holds. The page says that your change is stored, or that another change came first and yours is not saved. With no line at that place, the change can still land. The page then says that it may not be saved, and it looks for the line at each next read. When it finds the line of an earlier click, it names that change and keeps the text that you typed after it. An edit stays open when only the stock or the order moved.
- **The same values from two members.** The app sends nothing when the part holds the same order or edit already. The page cannot know who saved the values, so it names nobody. For an order it says to check that it did not go out twice.
- **A phone.** The page brings the result of a press into the view. A good order on the reorder list moves nothing, so the member goes on down the list.
- **A long history.** The page reads the newest 100 lines, and more on a click.
- **The skill.** The chat finds parts only (`find_parts`). It sends the member to the app for a change of the stock.
- **The limits.** The lists, the counts and the value cover the first 2,000 parts. A scan still opens any part. Money is in rupees. The app sends nothing to a supplier. It cannot delete a part. An edit or an order mark from a click has no guard in the moment between the stale check and the write. A change of the stock from a click also writes the list of files that the page read. So a file that another member adds in that moment can be lost. Two equal changes of one member in one second look the same. After a lost answer, the page then takes the line of one for the other. A reload of the page forgets a write that is still on its way, and the history of the part then shows if it landed.
- **Fence.** `test_studio_templates_r8.py` holds the slot, the unique number, the floor of the stock and the long history. `tests/parts.test.ts` and `tests/data.test.ts` of the app hold the rules.

**STU-CF-EX-11 (task 6713).** 🔨 **BUILT** (2026-12-23, branch `stu-ref-ship`, cut from `stu-ref-spares`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app Shipments (`shipments`) replaces the block template `shipment-tracker` for a code-first org. The gallery keeps the name "Shipment tracker", because a fence holds the two names equal.

- **The objects.** `shipment` holds the stage, the open problem and the delivery. `shipment_event` holds one line for each change.
- **One change, one write.** A move, an update, a problem, a solve, a delivery and an opening again each send one update of the shipment. That update holds the change and its history line. So the stage and the history cannot disagree.
- **The stages.** They are booked, picked up, in transit, customs, out for delivery and delivered. The page offers the next stage first, and another stage by choice. It never offers customs as the next one. A time is now by default, and never in the future.
- **An update.** It holds a place, a new delivery day and a note, with no new stage. Each one is optional, and one of them is needed. The line of a new day also holds the old day. A late shipment opens on this form, except when a problem is open.
- **The due date.** The editor sets it for a new shipment only. After that, only an update changes it, so a late shipment never loses its late day with no trace in the app.
- **An open problem.** It needs a reason, and a solve needs a note. The stage stays as it was. The shipment can still move, and the page says that the problem is open.
- **The delivery.** It needs the name of the receiver. The proof is optional, and the page says when it is missing. An opening again needs a reason.
- **The proof of an earlier delivery.** The store ties a file to one field of one record, so a proof never moves to the documents. An opening again leaves it in `proof`. A second delivery sends the earlier files and the new ones, and `earlier_proof` holds the ids of the earlier ones. The page shows the two apart, and it says when the new delivery has no proof of its own.
- **A move that happened earlier.** It still sets the stage, and its line keeps its place. The last place does not change when a newer line names a place. The page of the change says both, also after a lost answer.
- **Two members at once.** Each line names its place in the history in `slot`, and `slot` is unique. The store refuses the second of two changes that rest on one shipment, on a click and on a card. The page then shows the new stage and keeps the typed text. The pressed stage stays in the box, so a second press never sends a move that the member did not read.
- **The rules of the store.** They hold from each door. A reference is unique. A shipment holds 1 package or more. A delivered shipment has a receiver, also after a later edit.
- **The lists.** Tiles and filters count Moving, Late, Problem, Due today and Delivered. The Today page shows late first, then problems, then due today, each with the next step. Late starts the day after the due date, in the day of the member.
- **The scanner.** Enter in the search opens the shipment with that reference or that tracking number. When two shipments share a tracking number, the list shows them.
- **The text for the customer.** It is one to three sentences in a box that the member selects. It leaves out the problem and the notes. The app sends nothing.
- **A lost answer.** The page follows the rules of STU-CF-EX-9. It looks for the line of the change before it sends one more.
- **The skill.** The chat finds shipments only (`find_shipments`). It sends the member to the app for a change.
- **The limits.** The page reads 2,000 shipments with work left, the first due day first, and the newest 500 finished ones. A count is exact up to that limit, and the store counts the finished ones. A scan still opens any shipment. The store cannot say that a package count is whole, so only the app holds that. A history line keeps the time that the member typed, and the time of the save. Another door can still change a due date with no line, because the grammar cannot tie the two. `proof` holds 20 files for all deliveries together. The approval card shows `earlier_proof` as "2 ids", and its fold shows the ids (task 6727). A delivery opened again by mistake turns a right proof into an earlier one. When another door delivers without `earlier_proof`, the old proof looks new. The page finds the newest place in the lines that it read, so a place in an unread older line does not count. The app cannot delete a shipment. An edit from a click has no guard in the moment between the stale check and the write. A change from a click also writes the list of files that the page read. So a file that another member adds in that moment can be lost. Two equal changes of one member in one second look the same. A reload of the page forgets a write that is still on its way, and the history then shows if it landed.
- **Fence.** `test_studio_templates_r8.py` holds the slot and the proof files, on a click and on a card. It also holds the three rules, the long history and the edge of the due date. `tests/shipping.test.ts` and `tests/data.test.ts` of the app hold the rules.

**STU-CF-EX-12 (task 6730).** 🔨 **BUILT** (2026-12-24, branch `stu-ref-visits`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app Field visits (`visits`) replaces the block template `field-visits` for a code-first org. An engineer uses it on a phone at the site. A coordinator uses it at a desk to plan the week.

- **The objects.** `visit` holds the customer, the site, the plan, the step and the report. `visit_line` holds one line for each change.
- **One change, one write.** Each step, new plan, draft and report sends one update of the visit, with its history line inside. So the visit and its history cannot disagree.
- **The visit number.** The page makes a number such as `V-7K3QD` when the form opens. The number is unique. A member can say it on the phone and type it in the search. After a lost answer, the page finds the new visit by this number, so it never plans a visit twice.
- **The plan has one owner.** The time, the length and the engineer of a saved visit change only through "Change the plan" or "Plan it again". Both leave a line with the time of before, and both clear `arrived_at`. The editor holds no plan, and it says so.
- **Two visits at one time.** The page names the other visit of the engineer. It does not refuse the save.
- **The steps.** They are planned, on the way, on site and done. The page shows one big button for the next one. A missed or cancelled visit needs a reason, and it can be planned again. "Change the plan" takes a started visit back to planned, so a wrong press has a way back.
- **The report.** It holds what was done, the parts, the photos, the follow-up work and the name of the person who accepted it. A visit cannot be done with no words of what was done. A draft saves the report while the visit stays on site. A correction after done leaves a line with the words of before. A photo that landed with a lost answer goes out once. When another member removed it, it leaves the box and the page says so.
- **Typed text.** The words of a report stay on the page when the visit takes another step, and the page says so. A planned or missed visit with a saved draft says that the draft is there. A member who leaves with typed text gets a question first.
- **The follow-up.** "Plan the follow-up" opens a new visit with the customer, the site and the contact filled in. The new visit names the first one in `follows`. The page reads the follow-up as planned from that link, so no second value can disagree. A cancelled follow-up waits again.
- **The pages.** My day shows the visits of the member in order, with the next one first. A visit that started before its day is in it too. Week shows each engineer from Monday to Sunday. To plan shows late, missed, no engineer and open follow-ups, each visit once. All visits has the search and the filters.
- **Late.** A visit is late 15 minutes after its start when nobody is on site. For a visit on site, the start is the time of arrival. It is late on a later day than that start, after its planned length is over. So a night visit is not late in its hours. Longer work on the same day is not late, and neither is a visit that began a day after its plan. Each day is the day of the member.
- **The rules of the store.** They hold from each door. They keep the order of the steps, the report of a done visit, the reason of a missed one and the engineer of a started one. A visit has 5 to 1,440 minutes and at most one follow-up. `slot` refuses the second of two changes that rest on one visit.
- **The text for the customer.** It is the report in a box that the member copies. Its day is the day of arrival (`arrived_at`), and the planned day when no press gave one. It holds no note of the team. The app sends nothing, and it says so.
- **The skill.** The chat finds visits only (`find_visits`). It sends the member to the app for a change.
- **The customer is text.** An app that reads the CRM saves nothing for a member who does not own it (`outside_reads`). So the page offers the sites of earlier visits, and it does not link to a CRM company.
- **No call link and no map link.** The frame of an app opens no link. A press on the phone number or the address selects it, so the member can copy it.
- **The limits of the lists.** The page reads 2,000 open visits, the newest 500 closed ones, 500 reports with follow-up work and 500 visits of a week. It says when a list is cut. A visit number still opens any visit. The warning about two visits at one time covers the visits that the page read. The plan form reads an old list again when it opens, and it says when the check can miss a visit.
- **The other limits.** The time of a step is the time of the press, and nobody can type an earlier one. A done visit stays done. A visit that is marked missed before its day shows in My day only on its planned day, and To plan lists it at once. The app tells nobody about a new plan. The app cannot read the members, so an engineer who is not in the list is a typed email. A reload loses text that the member did not save. The approval card shows the report text. It shows an added photo by its file name alone. A removed photo stands after the word "Removes", with its name when the store has it. A kept photo reads "A file that the record holds". The card shows no id.
- **The gap between check and write.** An edit from a click has no guard in the moment between the stale check and the write. A change also writes the list of photos that the page read. The slot covers each step and report, but an edit has no slot.
- **The App Store listing.** `store/field_visits.json` stays as it is. Its install still gives the block template.
- **Verify.** Run `test_studio_templates.py`, and `test_studio_templates_r8.py` with a database. Then run `npx vitest run src/lib/studio/referenceApps.test.ts`.
- **Fence.** `test_studio_templates_r8.py` holds the slot, the rules, the week edge and the way from a plan to its follow-up, on a click and on a card. `tests/visiting.test.ts` and `tests/data.test.ts` of the app hold the days, the lists and the writes.

**STU-CF-EX-13 (task 6746).** 🔨 **BUILT** (2026-12-24, branch `stu-ref-survey`), dark behind `STUDIO_CODE_FIRST_ORGS`. The reference app Site survey (`surveys`) replaces the block template `site-survey` for a code-first org. It is the last of the ten. A surveyor uses it on a phone at the site. A lead uses it at a desk to plan and to review.

- **The objects.** `survey` holds the site, the plan, the status and the reason. `survey_check`, `survey_reading`, `survey_photo` and `survey_line` hold one item, one measurement, one photo and one line of the history. A survey holds them in four lines fields.
- **Why one Save holds many answers.** A surveyor who answers 20 items must not need 20 approval cards. So the answers, the measurements and the photos stay on the page until one Save. That Save is one update of the survey with one history line. The store takes all of it or none.
- **What a survey costs.** The least is three changes: the plan, the finish and the review. "Start the survey" is one more, and it is optional, because the first save starts a survey too. Each extra Save on the site is one more.
- **The size of a Save.** The store takes 49 lines in one save, and a card holds 32 KB. So the page takes at most 48 changes, 15 new photos and 28,000 bytes before a Save. It counts at each press. It refuses the change that does not fit, at the control that refused it, and it keeps all work of before.
- **When the size changes later.** A change of another member can make waiting work larger, because the history line holds the old values. The page then cuts the end of that line, and the line says so. If the rows alone pass one save, the page says it and the member undoes some of the work. The editor checks the bytes too, because 4,000 letters of Hindi take 12,000 bytes. It names the text to make shorter.
- **The size of a survey.** A checklist holds 40 items, so a new survey with its checklist fits one save. An answer that became an item of its own can take a stored list past 40. The editor then still takes other changes, and it asks to remove only the new lines. A survey holds 200 measurements and 100 photos, with the ones that were taken out.
- **The checklist.** Four ready lists start it: general site, solar roof, telecom tower, and shop or office. A member can add, change, remove and order each line. An item with an answer or a photo stays, and its words stay. At the site a member can add an item that is not on the list.
- **On the site.** The items to do stand first, each with three wide buttons: OK, Problem and Not applicable. An item stays in its place until the Save, so no row moves under a thumb. After a measurement, the focus goes back to the label and the unit stays.
- **A correction.** A new value of a measurement keeps the old one beside it, with the name of the member who changed it. The history line holds the old value too. A changed answer leaves its old value in the history.
- **The finish.** The page names each open item. The store holds the rule: a rollup counts the open items, and `finish_needs_each_answer` refuses a finish while one is open. A problem needs a note.
- **The review.** A finished survey waits for a review. The lead accepts it, or sends it back with a reason. The surveyor sees that reason first. The app does not stop a member from accepting their own survey, because a rule of the store cannot see who writes. The page says so, and the history names it.
- **The problems.** An accepted survey can have open problems. Each one waits under Needs action until a member writes how it was solved. A solved one can open again.
- **The pages.** My surveys shows the work of the member, with a survey that came back first. Needs action shows the review, the late ones, the ones with no surveyor and the ones that were sent back, each survey once. Each open problem stands under them. All surveys has the search and the filters.
- **Late.** A survey is late when its day is over and nobody finished it. Each day is the day of the member. A survey that was sent back is not late, because it has its own list.
- **Work that is not saved.** The page counts it, and it says that a reload or a closed app loses it. Leaving a survey asks first. When another member finishes, accepts or cancels the survey, the work shows under Not saved as a text to copy. It goes out again when the survey is open. The frame has no store of its own, so work that is not saved cannot live through a reload.
- **Two members at once.** `slot` refuses the second of two changes that rest on one survey. The work of the second member stays on the page. The page names each value that both changed, with the value of the other member. An edit of the details has a slot too.
- **An answer belongs to the words of its item.** The editor renames rows and uses the row of a removed item again, so a new list fits one save. The page therefore keeps the words of the item with each answer and each photo. The case and the spaces of the words do not count.
- **When an item leaves or gets other words.** The answer becomes an item of its own, with its note. Its photo waits with no item, or at its stored item. The notice names each one. One press puts the answer and its photos on the item in its place. When the old words come back, they go back to their item. That holds until the next save, which ends the wait of a moved photo.
- **What the store does about it.** The store itself knows the row only. Three things keep a stored answer true. An item with an answer or a photo keeps its words in the editor. The slot refuses each change of this app that rests on an old survey. Each answer goes out with the words of its item, and the history line names them. Another door that knows the row id can still change the words of an answered row. The history line then still says what was answered.
- **Planned again.** A cancelled survey that is planned again loses its start, its finish, its review and its reason. The history keeps them, so the report never says the day of the first visit.
- **A lost answer.** The page looks for the line of the Save before it sends one more. What is stored leaves the page, and what the member changed after it stays. So no answer, measurement or photo goes out twice.
- **An own save that the page does not know** (task 6940). A save can land after a reload, or from the phone of the same member. The next Save then writes nothing. The page says that the change is of the member, and it names what is stored. It knows this from the email on the new lines of the history. With a line of another member too, it says so, and it leaves out the new photos and each corrected measurement. Field visits does the same. An edit of the details of a visit has no line, so the page says that it does not know whose edit it is. Fence: `e2e/studio-own-save.spec.ts` and the tests of both apps.
- **The text of the report.** It holds the checklist, the measurements and the problems. It holds no email, no note of the team and no reason of the review. The app sends nothing, and it says so.
- **The size of the app.** An installed app holds at most 5 MiB of files, and its own tests count (STU-CAP-1). This app uses about 240 KiB. The measure is the bytes of the files as JSON text, as the store counts them. Most of its tests stand in `studio_templates/_checks/surveys/`, which no install takes. `referenceApps.test.ts` runs them.
- **The limits of the lists.** The page reads 2,000 open surveys, the newest 500 closed ones and 500 open problems. It says when a list is cut. A survey number still opens any survey.
- **The other limits.** One load of the page takes 20 files, and the page says so. The approval card shows a changed row by its id, and by its words beside it. The customer is text, as in STU-CF-EX-12. The frame opens no phone and no map. The app cannot read the members, so a surveyor who is not in the list is a typed email. The app tells nobody about a plan or a review.
- **A photo of an item.** The wait, a failed upload and a full list show at the item whose button asked. A full list says why no photo goes in. Fence: `surveyPhotoButton.test.ts`.
- **An open editor.** It closes when the survey is in review, accepted or cancelled, and the page says that the edits are not kept.
- **The skill.** The chat finds surveys, problems and measurements. It sends the member to the app for a change.
- **Fence.** `test_studio_templates_r8.py` holds a save of 49 lines, the finish rule, the slot and the files, on a click and on a card. The tests of the app and `_checks/surveys/` hold the days, the lists, the sizes, the writes and the lost answers. `merge.test.ts` meets 8 kinds of unsaved work with 18 changes of another member.

**STU-LIB-1 (task 7366).** 🔨 **BUILT** (2026-12-30, branch `stu-lib-1`), dark behind `STUDIO_CODE_FIRST_ORGS`. A screen may import `@xyflow/react`, `@dagrejs/dagre` and `@dnd-kit/utilities` (owner request).

- **The list.** `SCREEN_VENDOR_IMPORTS` holds them at exact pins. `@dnd-kit/core` and `@dnd-kit/sortable` now need `@dnd-kit/utilities`, because their files read it from the frame.
- **The look.** `lib/studio/kit/xyflow-bridge.css` points the colours of React Flow at the app tokens. The package sheet and the bridge sit in the `components` layer, so a class of the screen wins.
- **The limits.** The CSP does not change. A screen imports no stylesheet, because the frame holds it. React Flow draws its credit link, and the frame opens no window from it.
- **Fences.** `screenVendors.test.ts` ("each vendor file") and `e2e/studio-flow-frame.spec.ts`.

**STU-LIB-2 (task 7367).** 🔨 **BUILT** (2026-12-31, branch `stu-lib-2`), dark behind `STUDIO_CODE_FIRST_ORGS`. Twenty-three more libraries for rich screens (owner request). `SCREEN_VENDOR_IMPORTS` holds each one at an exact pin.

- **The list on demand.** Mira reads it with `studio_describe(part="libraries")`. The pack rules and the refusal of an import name that call, and no library. `lib/studio/libraryHints.ts` holds the one line for each library.
- **One seam.** A vendor file says that it is an ES module, so a default import works. It shares a package only at the same version. `provides` registers the subpaths of FullCalendar and Konva for the other files.
- **Not taken then.** tiptap, because the version of the app had known advisories. STU-LIB-3 adds it.
- **echarts is version 6.** The app keeps version 5, which has a known advisory.
- **Fences.** `screenVendors.test.ts` and `e2e/studio-library-frame.spec.ts`.

**STU-LIB-3 (task 7378).** 🔨 **BUILT** (2026-12-31, branch `stu-lib-3b`), dark behind `STUDIO_CODE_FIRST_ORGS`. A screen can build a rich text field.

- **Libraries.** `@tiptap/react` and `@tiptap/starter-kit`, both 3.30.6 and MIT. No paid part and no part that needs a server.
- **One core.** The vendor file of `@tiptap/react` holds Tiptap and ProseMirror for the frame. The starter kit reads them.
- **Paste guard.** `kit/tiptap-guard.ts` adds `PasteGuard` to each editor of the frame (GHSA-c8x8-7fp4-3x9w). Here the
  rules apply only to the nodes and marks of the starter kit. A declared `validate` wins, and a node of the app gets no rule.
- **A text that does not load.** The editor is read-only and says so, and `getJSON` and `getHTML` throw. So a save cannot
  write an empty text over the record. `isEmpty` gives `false` and `getText` gives the stored words, so a render is safe.
  A later text that loads and holds something opens the editor. A clear or an empty document does not.
- **Saved text.** A screen saves `JSON.stringify(editor.getJSON())` in a `longText` field, and shows it with a read-only
  editor. The field holds 20,000 characters, about 6,000 of text. No field type holds more.
- **Links.** A click on a link does not move the frame. The page opens an in-app path and refuses each other target
  (`ccBridge.test.ts`). No test clicks a link inside the editor.
- **Fences.** `screenVendors.test.ts`, `pasteGuard.test.ts`, `kit/tiptapGuard.test.ts` and `e2e/studio-library-frame.spec.ts`.

### Group BRAIN — Studio apps join the company brain (task 6529)

The owner (2026-12-23): Mira must know that the apps exist, read their data beside the other apps, and run and configure them from the chat. **The demo that ends the group:** a member asks "how many open claims over ₹10,000 do we have, and which customers are they for?". Mira answers from a Studio app joined with CRM, and the member does not name the app.

Each slice extends a present seam: the action door, the `studio` search source, the D128 graph writer and `chat_parity.py`. None adds a second one. BRAIN-0 was a read, and its result is on the task: the packs `studio-approvals`, `studio-workflows`, `studio-views` and `studio-share` are off because only the owner writes `TOOL_PACKS`.

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **BRAIN-1** | 🔨 BUILT, dark behind `STUDIO_APP_INDEX_ORGS` (2026-12-23, task 6533) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/BRAIN-1.md) |
| **BRAIN-2** | 🔨 BUILT, dark behind `STUDIO_RECORD_SUMS_ORGS` (2026-12-23, task 6534) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/BRAIN-2.md) |
| **BRAIN-2b** | 🔨 BUILT, dark behind `STUDIO_RECORD_SUMS_ORGS` (2026-12-23, task 6558) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/BRAIN-2b.md) |
| **BRAIN-3** | 🔨 BUILT, dark behind `STUDIO_CHAT_RENDER_ORGS` (2026-12-23, task 6535) | HIGH | AGENT-SAFE. After BRAIN-2 | [row](ai_studio_rows/BRAIN-3.md) |
| **BRAIN-4** | open (acts 1 and 2 built, dark) | HIGH | AGENT-SAFE. One PR for each act | [row](ai_studio_rows/BRAIN-4.md) |
| **BRAIN-5** | open (5a to 5f-3c and 5g-1 to 5g-3 built, dark, 2027-01-01, task 6856) | HIGH | AGENT-SAFE. The flip is OWNER-GATE | [row](ai_studio_rows/BRAIN-5.md) |
| **BRAIN-6** | 🔨 BUILT, dark behind `STUDIO_SEARCH_DEFAULT_ORGS` (2026-12-23, task 6539) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/BRAIN-6.md) |
| **BRAIN-7** | open | HIGH | AGENT-SAFE, flip OWNER-GATE. Part 2 after ONT-3e | [row](ai_studio_rows/BRAIN-7.md) |
| **BRAIN-8** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/BRAIN-8.md) |
| **BRAIN-8a** | 🔨 BUILT, dark behind `STUDIO_CORE_READS_ORGS` (2026-12-23, task 6541) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/BRAIN-8a.md) |
| **BRAIN-8b** | 🔨 BUILT, dark behind `STUDIO_CORE_READS_ORGS` (2026-12-23, task 6611) | HIGH | AGENT-SAFE. After BRAIN-8a | [row](ai_studio_rows/BRAIN-8b.md) |
| **BRAIN-8b-2** | 🔨 BUILT, dark behind `STUDIO_CORE_READS_ORGS` (2026-12-30, task 6649) | HIGH | AGENT-SAFE. After BRAIN-8b | [row](ai_studio_rows/BRAIN-8b-2.md) |
| **BRAIN-8c** | 🔨 BUILT, dark behind `STUDIO_CORE_WRITES_ORGS` (2026-12-23, task 6612) | HIGH | AGENT-SAFE. After BRAIN-8b. The flip is OWNER-GATE | [row](ai_studio_rows/BRAIN-8c.md) |
| **BRAIN-9** | 🔨 9a BUILT, dark (2026-12-23, task 6542). 9b BUILT, dark (2026-12-24, task 6660) | HIGH | AGENT-SAFE, flip OWNER-GATE | [row](ai_studio_rows/BRAIN-9.md) |
| **BRAIN-9b** | 🔨 BUILT, dark behind `STUDIO_APP_EXPORTS_ORGS` (2026-12-24, task 6660) | HIGH | AGENT-SAFE. After BRAIN-9a | [row](ai_studio_rows/BRAIN-9b.md) |
| **BRAIN-9c** | 🔨 BUILT, dark behind `STUDIO_APP_EXPORTS_ORGS` (2026-12-26, task 6672) | HIGH | AGENT-SAFE. After BRAIN-9a | [row](ai_studio_rows/BRAIN-9c.md) |
| **BRAIN-9d** | 🔨 BUILT (2026-12-25, task 6777) | STD | AGENT-SAFE. After BRAIN-9a | [row](ai_studio_rows/BRAIN-9d.md) |
| **BRAIN-9e** | 🔨 BUILT (2026-12-26, task 6872) | STD | AGENT-SAFE. After BRAIN-9f, before the flip | [row](ai_studio_rows/BRAIN-9e.md) |
| **BRAIN-9f** | 🔨 BUILT (2026-12-26, task 6885) | STD | AGENT-SAFE. After BRAIN-9c, before the flip | [row](ai_studio_rows/BRAIN-9f.md) |
| **BRAIN-9g** | 🔨 BUILT (2026-12-28, task 6942) | HIGH | AGENT-SAFE. After BRAIN-9e, before the flip | [row](ai_studio_rows/BRAIN-9g.md) |
| **BRAIN-10** | BUILT, dark behind `STUDIO_SEARCH_MEANING_ORGS` (2026-12-28, task 6773) | HIGH | AGENT-SAFE to build. The flip is OWNER-GATE | [row](ai_studio_rows/BRAIN-10.md) |
| **BRAIN-11** | 🔨 BUILT, dark (2026-12-26, task 6597) | HIGH | AGENT-SAFE, flip OWNER-GATE. After E9c-1 | [row](ai_studio_rows/BRAIN-11.md) |
| **BRAIN-12** | BUILT, dark behind `CRM_MERGE_APP_LINKS_ORGS` (2026-12-31) | HIGH | AGENT-SAFE. The flip and the repair run are OWNER-GATE | [row](ai_studio_rows/BRAIN-12.md) |

### Group O — Apps for the outside world, and apps over any system (§20)

| Id | Status | Tier | Gate | Row |
|---|---|---|---|---|
| **O1** | open | HIGH | see row | [row](ai_studio_rows/O1.md) |
| **O2** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O2.md) |
| **O3** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O3.md) |
| **O4** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O4.md) |
| **O5** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O5.md) |
| **O6** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/O6.md) |
| **O7** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O7.md) |
| **O8** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O8.md) |
| **O9** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/O9.md) |
| **O10** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/O10.md) |
| **O11** | open | STD | AGENT-SAFE | [row](ai_studio_rows/O11.md) |
| **O12** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O12.md) |
| **O13** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O13.md) |
| **O14** | open | STD | AGENT-SAFE | [row](ai_studio_rows/O14.md) |
| **O15** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O15.md) |
| **O16** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O16.md) |
| **O17** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O17.md) |
| **O18** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O18.md) |
| **O19** | open | STD | AGENT-SAFE | [row](ai_studio_rows/O19.md) |
| **O20** | open | HIGH | AGENT-SAFE | [row](ai_studio_rows/O20.md) |
| **O21** | open | HIGH | OWNER-GATE | [row](ai_studio_rows/O21.md) |

---

## 15. Stages and dependencies

| Stage | Slices | What a member gets | Depends on |
|---|---|---|---|
| **1 · Studio opens** (M1, dark) | A1, A2, B1, D1, E1, F1, F2a, F2b, F2c, G1 | One Studio pane in preview, the skill creator for private skills, the catalog, and the manifest | None. D146 answered STU-Q1 and Q2 |
| **2 · First apps** (M2) | A3, A4, A5, B1c, B2a, B2b, B2c-1, B2c-2a to B2c-2d, C1, C1b, C2a, C2b, C6, C7, C8, D2, D3, D4, D11, D12, F3, F5, F10, G1c, G2, G3, G4, G5, H1, J1, J2, K1, K3 | Build, preview and publish an S2 app in chat. Tables, forms, boards and charts. The typed object store with rules. The inventory and procurement template | J1 waits on STU-Q4. F3 needs WS-67 live |
| **3 · Automations and rich blocks** | B1b, B4, B6, B7, C3, C4, C5, C9, C10, C11, D5 to D9, D13, E2 to E6, E8, F4, F6, F7, H2, I1, I2, I3, I4, J3, J4, J6, K4, K5 | S1 and S3 in full, connector apps, calendar, timeline, mind map, playbooks, first-party logic and the MRP-lite template | H-328 for unattended runs. WS-67 for F3 |
| **4 · Code, outside agents, scale** | B3, B5, B8, C12, D10, F8, F9, G6, G7, H3, K2, L1, L2, M1 | Member logic modules, the code block, MCP access, pinned answers | MCP-P1b, SBX-9, CA-14 (#1042), MCP-P5 (#869) |
| **5 · Outside world** | O1 to O14, with CRM-M8 and CRM-M11 | Public forms and kiosks, WhatsApp flows, payments and bookings, apps over any outside system, and insights (§20) | Stage 2 apps live. STU-Q16 to STU-Q23. H-328 and B6 for unattended runs |

**The three waves of D202.** The use-case brainstorm of task 2326 ordered the new rows in three waves, and the owner answered "looks good" (D202.5). The waves map onto the stages as this table shows. Each row of §14 names its wave.

| Wave | What a member gets | Stage | New rows | Starts after |
|---|---|---|---|---|
| **1 · Trackers, registers and procedures, with no code** | Line items, template and run, the guided step player, photo, signature and scan fields, auto-number, SLA timers, the Knowledge link, record history and the version lock, Mira inside each app, and AI fills that a person confirms | Stage 3, first | C13, C14, C15, C16, C17 (with C4), C21, D14, D19, D22, D24, D25, E9, F11, I5, B9, B10, B11, then the templates K6, K7 and K8 | Stage 2 delivers its first apps (A5, B2c-1, D2b, D11b, PKG-8, F10). D4 to D11 finish first |
| **2 · Documents and reach** | Print layouts (D13), versioned documents with e-signatures, offline capture, translation, video to steps, the 3D viewer, generated images, the channel rows, git save history, and the blocks and the template of the clinic study | Stage 3, second. O15 to O21 join Stage 5 | C18, C19, C20, C22, C23, C24, C25, C26, D16, D17, D18, D20, D21, D23b, D26, D27, D30, E10, E11, E12, G14, G17, H4, B12, B13, B14, B15, J8, J9, J10, O15 to O21, and the clinic rows B17, D31, I6, K9 and K9a (D202.8) | Wave 1. Group O keeps its own order (§20.8) |
| **3 · Code and extension** | The full code IDE with the UI kit and custom screens, the diagram canvas, 3D scenes, then server code after SBX-9 | Stage 4 | L3 first, then J7, L4, G8, G16, L1, L5, L6, G9, G10, G11, G12, G13, G15, G18, G19, G20 to G26, D15, D28, D29. After SBX-9: B5, B8, L7, B16, G7 | L3 passes. If L3 fails, every code row waits for SBX-9 (D202.4) |

**Rows outside the waves.** B18, I7 and K10 serve HR, and the owner put them later on 2026-11-08 (D202.7). G27, the VS Code extension, comes later too (D202.10). `package_host.md` PKG-14c is the slot row of D202.7, in Phase P3 of that spec.

**Build on a connection (D220).** The ladder puts I1, I2, I8 to I11, B1b, IN-9 to IN-11 (`integrations_console.md`) and the CSV import of C11 in rung 7. The demo is task 3167. I3, mail merge, moves to rung 9, the apps for the outside world. IN-12 comes later. IN-3 is an owner gate (task 3176), and §8.1 rule 10 holds until it lands.

**The app frame (D219).** Group AF sits outside the three waves. The ladder puts AF-1 to AF-6, AF-8 and AF-9 in rung 4, after the approval workflow of rung 3. AF-7, AF-10a and AF-10b join rung 6, and AF-11 joins rung 8. AF-1 waits on D4c (task 2955).

**The floor view (D23a, task 3328).** The ladder puts D23a in rung 6, with AF-7 and AF-10b. It changes only how the app frame draws, so it waits on no O3. Its part of the demo of rung 6 is an app that opens with `?floor=1` on a tablet. D23b, the member session on a paired tablet, stays in wave 2, after O3.

**The first dispatchable slice is B1.** It waits on no owner question, writes nothing, and every later group reads it.

---

## 16. Current file paths

Each path was read on `82157e5fd`. A3 and C1 added their paths after that commit. On 2026-11-08 a script checked that each path still exists at `4439b200f`.

**Backend**

- `apps/services/gateway/gateway/routes/workflows/` — `catalog.py` (`_integration_entries`, `_tool_entry`), `tools.py` (`WorkflowToolSpec`, `list_tools`), `core.py` (the router pattern), `search.py`, `triggers.py`, `scheduler.py`, `copilot.py`, `engine/graph.py`, `engine/runner.py`, `engine/handlers.py`, `engine/modules.py`
- `apps/services/gateway/gateway/db.py` (`tenant_session`), `gateway/main.py` (the router mounts), `gateway/push/flags.py` (an `*_ORGS` reader)
- `apps/services/gateway/gateway/studio/skills_store.py` — the F1 skill store, the one writer of `studio_skills` and `studio_skill_versions` (migration `infra/postgres/320_studio_skills.sql`)
- `apps/services/gateway/gateway/studio/packages_store.py` — the A3 package store, the one writer of a Studio package in `apps` (migration `infra/postgres/322_apps_format.sql`). A3 added it after `82157e5fd`. A4 added `publish_version`, `rollback`, `list_versions` and `get_version`, over `app_versions` and `app_audit` (`infra/postgres/114_custom_apps.sql`)
- `apps/services/gateway/gateway/routes/apps/_common.py` (`load_app`, `workspace_dir`, and `record_app_audit_bound`, the audit writer of B2a), `lifecycle.py` (`list_apps`), `pins.py` (`list_pinned_apps`), and `routes/workspace.py` (`_app_workspace_for`) — the App Workshop readers that skip a package
- `apps/services/gateway/gateway/studio/objects_store.py` — the C1 object store, the one writer of `studio_objects`, `studio_object_fields`, `studio_records` and `studio_record_hot` (migration `infra/postgres/323_studio_objects.sql`)
- `packages/acb_skills/acb_skills/hidden_text.py` — the F1b rule of a hidden character in owner text: `find_hidden`, `strip_hidden`, `hidden_problem` and `body_hidden_problem`. The store, the skill routes and the skill tools call it. F1b added it after `82157e5fd`
- `packages/acb_common/acb_common/studio_rules.py` — the C1b grammar of a rule and its pure checks. It holds no SQL
- `packages/acb_common/acb_common/studio_access.py` — the C8a grammar of roles and row rules, the viewer and its scope. A2 and the store call it, and it holds no SQL
- `packages/acb_common/acb_common/studio_fields.py` — the C1 field types and the one check of a spec and of a value. `studio_manifest.py` (A2) imports it
- `packages/acb_common/acb_common/studio_consent.py` — the J6 consent of a manifest: `consent`, `widens` and `consent_hash`. It reads only the manifest. `routes/studio/packages.py` (`install_consent` and `install_package`) calls it
- `apps/services/gateway/gateway/routes/studio/` — `actions.py` (B1, `GET /studio/actions` and `catalog_rows`), `flags.py` (the `STUDIO_ORGS` reader), `skills.py` (F2a, the skill routes on the same router) and `invoke.py` (B2a and B2b-1, the action door on the same router). B2a added `invoke.py` after `82157e5fd`
- `packages/acb_common/acb_common/settings.py`, `env_guard.py` — where an `*_ORGS` flag is declared and guarded
- `packages/acb_common/acb_common/app_manifests/__init__.py` (`every_app`, `door_ops`)
- `infra/postgres/132_workflows.sql` (`workflows`, `workflow_versions`)
- `apps/services/gateway/gateway/routes/apps/runtime.py` — the `window.cc` bridge routes
- `apps/services/gateway/gateway/connections/mcp.py`, `connections/store.py` — org connections and MCP servers
- `apps/services/orchestrator/orchestrator/workflow_tools.py`, `app_tools.py`, `_tool_injection.py`, `_maf_mcp.py`
- `apps/services/ingestion/ingestion/event_hooks.py` — `register_event_sink`, `emit_event`
- `packages/acb_common/acb_common/app_manifests/base.py`, `knowledge.py` — the D136 manifest classes A, B, C and X
- `packages/acb_skills/acb_skills/tool_packs.py`, `skill_families.py`, `integrations.py`, `ask_tools.py`, `write_artifact.py`
- `packages/acb_skills/acb_skills/studio_tools.py` — the chat tools of the `studio` pack. G1c added `studio_save`, `studio_publish`, `manifest_hash` and the approval record of a plan (`PLAN_NAMESPACE`)
- `infra/postgres/114_custom_apps.sql` (`apps`, `app_versions`, `app_grants`, `app_audit`, `app_data`), `123_app_templates.sql`

**REL-R4a, the CRM names of a core relation (read on `a9be664a4e`)**

- `packages/acb_common/acb_common/studio_fields.py` — `CORE_RELATION_TARGETS`, `CORE_CRM_TARGETS`, `CORE_TARGET_ALIASES`, `core_kind_of`, and the closed list in `_check_to`
- `apps/services/gateway/gateway/routes/studio/invoke.py` — `_relation_ids`, `_relation_names`, `_CorePending` and `_core_names`. `_run_executor` calls `_core_names` after its session closes
- `apps/services/gateway/gateway/routes/studio/flags.py` (`core_names_allowed`) and `packages/acb_common/acb_common/flag_registry.py` (`studio_core_names_orgs`)
- `apps/services/gateway/gateway/retrieval/sources.py` — `REGISTRY["crm"].open_refs`, the one CRM read. REL-R4a does not edit it
- `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r8.py` — the fences

**REL-R4b and REL-R4b-2, the CRM name and the CRM picker of a core relation (read on `511ffca14`)**

- `workbench/control_plane/src/lib/studio/coreTargets.ts` — the closed lists of the core targets, and `crmTargetOf`. It has no import. `src/lib/studio/draftProblems.ts` re-exports the lists
- `workbench/control_plane/src/lib/studio/blocks.ts` — `relationText`, the one rule of the words of a relation
- `workbench/control_plane/src/lib/studio/corePick.ts` — the CRM search of a core relation, through `api.listRecords` of `src/app/crm/lib/api.ts`
- `workbench/control_plane/src/lib/studio/relationPick.ts` — `pickTarget` and `pickerOf`, the one choice of a picker
- `workbench/control_plane/src/components/ui/SearchPicker.tsx` — the one search picker of a record, and `src/components/studio/StudioForm.tsx` (`PickedControl`)
- `workbench/control_plane/src/components/studio/relationNames.test.ts`, `relationPick.test.ts` and `src/lib/studio/corePick.test.ts` — the fences

**REL-R4c-3, the picker of a task, a person and a project (read on `e17832aad`)**

- `workbench/control_plane/src/lib/studio/coreTargets.ts` — `CORE_BARE_TARGETS` and `coreKindOf`, the twin of `studio_fields.core_kind_of`
- `workbench/control_plane/src/lib/studio/relatedPick.ts` — the search of a task (`projectsApi.search`), a person (`peopleApi.directory`) and a project (`projectsApi.tree`). R4c-3 added it
- `workbench/control_plane/src/lib/studio/realDoor.ts` — `getPackage` gives `objectNames`, the names of all the objects of the manifest
- `workbench/control_plane/src/lib/studio/relationPick.ts` (`pickTarget` with `declared`) and `src/components/studio/StudioForm.tsx` (`PickedControl`)
- `workbench/control_plane/src/app/studio/package-preview/page.tsx`, `AppFrame.tsx`, `src/components/studio/StudioRecord.tsx` and `StudioNewButton.tsx` — the surfaces that pass `declared`
- `workbench/control_plane/src/lib/studio/relatedPick.test.ts`, `src/components/studio/relationPick.test.ts`, and the `core_kind_cases` of `tests/fixtures/studio_relation_target_cases.json` — the fences

**REL-R4c-1, the names of a task and a person (read on `82c8ddeae`)**

- `apps/services/gateway/gateway/routes/studio/invoke.py` — `CORE_NAME_SOURCES`, `_relation_ids`, `_relation_names`, `_core_names`, `_core_by_source` and `_core_read`
- `apps/services/gateway/gateway/retrieval/sources.py` — `REGISTRY["tasks"].open_refs` (`_tasks_opened`) and `REGISTRY["people"].open_refs` (`_people_opened`). REL-R4c-1 does not edit it
- `apps/services/gateway/gateway/routes/projects/search.py` (`open_tasks`, `MAX_OPEN`) and `routes/people/directory.py` (`open_people`) — the two open readers
- `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r4c_r8.py` — the fences

**REL-R4c-2, the names of a project (read on `4e34a1bd0`)**

- `apps/services/gateway/gateway/routes/studio/invoke.py` — `CORE_NAME_SOURCES` (`project`), `_sources_of_kinds` and `_core_source`
- `apps/services/gateway/gateway/retrieval/sources.py` — `PROJECTS_OPEN` and `_projects_opened`, held out of `REGISTRY`
- `apps/services/gateway/gateway/routes/projects/search.py` (`open_projects`) and `routes/projects/core.py` (`Visibility.project_clause`, `load_visible_project`) — the project reader and its rule
- `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r4c_r8.py` — the fences

**J2, the share (read on `7eade1dd0`)**

- `apps/services/gateway/gateway/package_host/viewer.py` — J2a added it: the read of an app by a viewer, `installed_app` and `InstalledApp`
- `apps/services/gateway/gateway/package_host/resolve.py` — `visible_installs`, the one install read of the sidebar and of J2a, over `INSTALLS_SQL`, `read_installs` and `widest_per_app`. J2a added the column `version` of `InstallRow`
- `apps/services/gateway/gateway/routes/studio/packages.py` (`get_package`, the read of a viewer) and `routes/studio/invoke.py` (`_check`, `refusal_for`, `_reader_slot` and `READ_ONLY`)
- `apps/services/gateway/gateway/package_host/sharing.py` (`SHARE_ROW`) and `package_host/flags.py` (`package_host_allowed`)
- `tests/unit/test_studio_package_viewer.py` and `tests/unit/test_studio_package_viewer_r8.py` — the J2a fences
- `workbench/control_plane/src/app/studio/package-preview/page.tsx`, `src/lib/studio/packagePreview.ts` (`previewControls`) and `src/lib/studio/realDoor.ts` (`packageAccess`, `readActions` and `READ_ONLY_SENTENCE`) — the page of a viewer (J2a fix round 1)
- J2b-1 calls the approval functions of `studio/packages_store.py` (PR 1919, on `main`). J2b-2 reads `package_host/promotion.py` (PKG-11a, on `main` in 14cfbddf7)

**I8a, Connect in place (read on `db3a95eb9`)**

- `apps/services/gateway/gateway/routes/studio/connections.py` — I8a added it: `GET /studio/packages/{id}/connections` and `connection_rows`
- `apps/services/gateway/gateway/routes/integrations_connections.py` — `_SETUP_HREF`, `_app_of`, and the provider-level map `setup_href_for` with `may_connect` (I8a)
- `apps/services/gateway/gateway/package_host/resolve.py` (`connection_names`, `met_connections`) and `gateway/connections/store.py` (`met_providers`) — the one read of I1a
- `packages/acb_common/acb_common/connector_list.py` and `connector_list.json` — the connector list of IN-11, the source of `label` and of the scope of a provider
- `workbench/control_plane/src/lib/studio/connect.ts` (the lines and the link) and `src/lib/studio/returnPath.ts` (`safeStudioReturn`, the one guard of `return`)
- `workbench/control_plane/src/components/studio/ConnectSheet.tsx` (`ConnectLines` and the sheet) and `src/app/studio/build/components/ProblemsPanel.tsx`
- `workbench/control_plane/src/app/integrations/page.tsx`, `components/AddMcpModal.tsx` and `lib/connections.ts` (`addMcpAsk`, `prefilledMcpForm`) — the console half of the return

**I8b-1a, Ask an admin**

- `infra/postgres/449_integration_attention.sql` — the table `integration_attention` (the number at build, R1)
- `apps/services/gateway/gateway/connections/attention.py` — the one module that runs SQL on the table
- `apps/services/gateway/gateway/connections/store.py` (`_clear_asks`) — the hook that the six registry writers call
- `apps/services/gateway/gateway/routes/studio/connections.py` — the two routes of an ask, and `asked` on the read of I8a
- `apps/services/gateway/gateway/routes/admin/members.py` (`connection_asks`) and `gateway/jobs/worker.py` (`prune_hooks`) — the purge and the retention

**J7-UI, the page "Who can write code" (task 4868)**

- `workbench/control_plane/src/lib/studio/codeRightModel.ts` — the pure half: the type of the setting, `checkWriter`, `listAfterAdd`, `listAfterRemove`, `ifMatchOf` and `failureWords`
- `workbench/control_plane/src/lib/studio/codeRightApi.ts` — the one client of the four admin routes of `routes/studio/code_settings.py`
- `workbench/control_plane/src/components/studio/CodeRightCard.tsx` — the card, and `src/app/studio/settings/page.tsx`, the page `/studio/settings`
- `workbench/control_plane/src/app/api/studio/[[...path]]/route.ts` — forwards `If-Match` for a PUT to `settings/code`, and for nothing else

**Frontend** (`workbench/control_plane/src/`)

- `components/GenerativeUINode.tsx`, `components/genUITemplates.tsx`, `components/SandboxedHtml.tsx`, `components/SandboxedReact.tsx`
- `components/board/Board.tsx`, `lib/charts/kinds.mjs`
- `app/calendar/components/TimeGrid.tsx`, `MonthGrid.tsx`, `app/projects/components/TimelineView.tsx`, `TableView.tsx`
- `app/build/apps/lib/ccBridge.ts`, `app/workflows/`
- `lib/nav.ts`, `lib/nav.test.ts`, `lib/shell/AssistantDock.tsx`, `lib/shell/registry.ts`, `lib/shell/seams.test.ts`
- `lib/useCachedResource.ts`, `lib/dataCache.ts`
- `app/api/workflows/[[...path]]/route.ts` (the proxy that F2b copied), `app/api/projects/[...path]/route.ts` (the PATCH precedent), `lib/gatewayPath.ts` and `lib/gatewayPath.test.ts` (the sweep of every catch-all proxy)
- `app/studio/page.tsx`, `app/studio/components/WorkflowsGallery.tsx` (the model of `SkillsGallery`), `components/AppTopBar.tsx`
- F2b added: `app/api/studio/[[...path]]/route.ts`, `app/studio/components/SkillsGallery.tsx`, `SkillForm.tsx` and `SkillStateBadge.tsx`, the pages `app/studio/skills/new/page.tsx` and `app/studio/skills/[id]/page.tsx`, and `lib/studio/skillStarter.ts`, `skillErrors.ts`, `skillForm.ts` and `skillsApi.ts`

**Read for D202, on `9cbfea6a2`**

- `workbench/control_plane/src/lib/compileArtifact.ts` and `app/api/artifacts/compile/route.ts` — chat artifacts compile on the server with esbuild, and alias React to `preact/compat`. Member code does not use this route (§5.4)
- `workbench/control_plane/src/lib/artifactUi.tsx` — the kit `@cc/ui`, which L4 grows
- `workbench/control_plane/src/components/studio/` — `StudioBoard.tsx`, `StudioTable.tsx`, `StudioForm.tsx`, `StudioDetail.tsx` and `StudioPage.tsx`, the blocks that the kit exports
- `workbench/control_plane/src/components/Tabs.tsx`, `components/VoiceInputButton.tsx`, `components/AccessTree.tsx` and `components/MarkdownImage.tsx`
- `workbench/control_plane/src/app/studio/build/page.tsx` — the IDE of G3a
- `apps/services/gateway/gateway/package_host/field_values.py` — `HOST_RECORD_KINDS`, which PKG-14c grows
- `workbench/control_plane/package.json` — React 19.2.4, `@xyflow/react`, `@monaco-editor/react` and `lucide-react`. No three.js

**Tooling**

- `scripts/dev_up.sh` and `tests/unit/test_dev_up.py` (the local stack on one PC, which F2b gives `STUDIO_ORGS=*`)
- `packages/acb_skills/acb_skills/chat_parity.py` (F2d moved the six `DEBT` rows of the skill creator to `COVERED`)

---

## 17. Verification commands

Each slice names its own test files. These commands bind every Studio PR:

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"   # R8 needs a database
uv run python scripts/affected_tests.py --run
uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_genui_catalog_lockstep.py tests/unit/test_workflows_engine.py -q
uv run pytest tests/unit/test_studio_packages_store.py tests/unit/test_studio_packages_versions_r8.py tests/unit/test_studio_packages_r8.py -q   # A3 and A4
uv run ruff check apps packages
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/nav.test.ts src/lib/shell/seams.test.ts src/lib/theme/conformance.test.ts
bash scripts/ci_local.sh
```

A slice that changes UI also runs the `visual-review` skill in light mode, at compact density, under a changed accent and at four widths.

---

## 18. Fences (R7)

| Rule | Fence |
|---|---|
| A new table is tenant-scoped | `tests/unit/test_tenant_coverage.py` |
| An admin of each org holds `studio:publish`, and no other role holds a row of it | New with J1-2: `tests/unit/test_studio_publish_seed_r8.py` (R8) |
| The renderer's node list matches the backend's | `tests/unit/test_genui_catalog_lockstep.py` |
| No app mounts its own palette, bell, assistant rail or ⌘K | `src/lib/shell/seams.test.ts` |
| The live pane count changes only on purpose | `src/lib/nav.test.ts` |
| No colour literal or px font in UI code | `src/lib/theme/conformance.test.ts` |
| A manifest names no colour, px size, unknown block or class X action | New with A2 and D12: `tests/unit/test_studio_manifest.py` |
| The server holds the one join of the app folder, and a split and a join keep `manifest_hash` (D255) | New with ONE-3: `tests/unit/test_studio_folder.py` |
| No MCP tool and no CLI command publishes (D255) | New with ONE-5: `tests/unit/test_mcp_edge_studio_folder.py` |
| The consent comes from the manifest only, and a form that it cannot read widens. An install that the installer did not agree to writes nothing. A role that gets the right to change the records of a table has its own line, also with the first `access` list of the table (task 6814) | New with J6a and J6b-1: `tests/unit/test_studio_consent.py`, `tests/unit/test_studio_package_install.py` and `tests/unit/test_studio_package_install_r8.py` (R8) |
| A connection name has the grammar of I1a, and a field key names no secret. In an org that `STUDIO_CONNECTION_GATE_ORGS` lists, an install with a missing connection is `needs_setup`, and the door refuses each action of it. In any other org, nothing changes | New with I1a: `tests/unit/test_studio_manifest.py`, `tests/unit/test_package_host_resolve.py`, `tests/unit/test_studio_action_door.py`, and the R8 suites `test_package_host_resolve_r8.py`, `test_studio_action_door_r8.py` and `test_studio_run_as_r8.py` |
| A workflow names its connections in the config of its trigger, with the grammar of I1a. In an org that `STUDIO_CONNECTION_GATE_ORGS` lists, a publish, a rollback and an enable refuse a trigger with a missing `member` connection. An `org` connection fails closed until I9b-2, even with a connected org row | New with I1b: `tests/unit/test_workflows_connections.py` and `tests/unit/test_workflows_connections_r8.py` (R8) |
| A skill names its connections in its body, with the grammar of I1a. In an org that `STUDIO_CONNECTION_GATE_ORGS` lists, a skill with a missing connection of the member of the turn does not load. An `org` connection fails closed until I9b-2 | New with I1c: `tests/unit/test_studio_skills_routes.py` and `tests/unit/test_skill_packs_r8.py` (R8) |
| Studio copies no connect flow. It sends the browser to the server's `setup_href`, and a return goes only to a path of this site under `/studio/` | New with I8a: `src/components/studio/ConnectSheet.test.ts`, `src/lib/studio/connect.test.ts`, `src/app/integrations/components/mcpConnect.test.ts` and `tests/unit/test_studio_connect_in_place.py`. R8: `tests/unit/test_studio_connect_in_place_r8.py` |
| One module runs SQL on `integration_attention`, and it names no credential column. Each of the six registry writers clears the asks of a provider only for a `connected` org row, in a savepoint, and only while the gate holds the org. An ask of org A never reaches org B | New with I8b-1a: `tests/unit/test_studio_connection_ask.py` and `tests/unit/test_studio_connection_ask_r8.py` (R8) |
| A draft never runs on real records: each real door reads the published version, for the owner too (§6.3, "Draft and Live") | New with STU-RUN-2: `tests/unit/test_studio_draft_live_r8.py` (R8) |
| A package reaches data only through a declared catalog action | New with B2a: `tests/unit/test_studio_action_door_r8.py` (R8) and `tests/unit/test_studio_action_door.py` |
| The class of an object action has one source, and its verbs are the verbs of the A2 grammar | New with B2a: `OBJECT_OP_CLASSES`, pinned by `test_the_object_verb_table_holds_the_five_verbs_of_the_grammar` in `tests/unit/test_studio_action_door.py` |
| The door opens only the object get, the object list and, behind `STUDIO_DOOR_OPS_ORGS`, a class A door op | New with B2b-1, and B2b-2b adds the door op: `test_the_door_opens_the_object_get_the_object_list_and_the_door_op` in `tests/unit/test_studio_action_door.py` |
| A list body takes only the keys of the one input schema | New with B2b-1: `test_the_accepted_keys_are_the_properties_of_the_input_schema` in `tests/unit/test_studio_action_door.py` |
| Only a Studio package owns an object | New with B2a: `test_r8_a_code_app_owns_no_object` in `tests/unit/test_studio_objects_r8.py` |
| A catalog row never carries class X | New with B1: `tests/unit/test_studio_catalog.py` |
| A package is private to its org and its owner, and its manifest passes A2 before each write | New with A3: `tests/unit/test_studio_packages_r8.py` (R8) and `tests/unit/test_studio_packages_store.py` |
| A template is a valid manifest, names only declared blocks and fields, holds no colour, px size or credential, and installs in one step for its member only | New with K1a: `tests/unit/test_studio_templates.py` and `tests/unit/test_studio_templates_r8.py` (R8) |
| The format of an app never changes | New with A3: the trigger `apps_format_fixed`, pinned by `tests/unit/test_studio_packages_r8.py` |
| No App Workshop list, slug route, pin, agent tool or session workspace shows a package | New with A3: `tests/unit/test_studio_packages_r8.py` and `tests/unit/test_studio_packages_store.py` |
| An empty `workspace_path` never means the working directory | New with A3: `tests/unit/test_studio_packages_store.py` |
| Only `packages_store.py` writes a package | New with A3: `test_only_the_package_store_writes_a_package` in `tests/unit/test_studio_packages_store.py` |
| A publish validates the draft against the catalog, and writes a version, the pointer and the audit row in one transaction | New with A4: `tests/unit/test_studio_packages_store.py` (group h) and `tests/unit/test_studio_packages_versions_r8.py` |
| A publish or a rollback never edits a version row. A package never meets the App Workshop review step, and the store never calls `record_app_audit` | New with A4: `test_a_version_row_is_never_updated_or_deleted_and_no_review_is_proposed` in `tests/unit/test_studio_packages_store.py`, and `test_r8_a_publish_after_a_rollback_never_edits_an_old_row` |
| Two publishes of one package get N and N+1 | New with A4: `test_r8_two_writers_on_two_connections_get_n_and_n_plus_1` |
| One field-type module. No other module holds a tuple, a list or a `Literal` of the type names | New with C1: `tests/unit/test_studio_fields.py::test_one_field_type_module` |
| One writer. Only `gateway/studio/objects_store.py` runs SQL against the four object tables | New with C1: `tests/unit/test_studio_fields.py::test_one_writer_of_the_four_tables` |
| Only the triggers on `studio_records` write the gauge `studio_org_usage`, and only `objects_store.py` reads it, bound to the org | New with C10a: `test_one_reader_of_the_org_gauge` in `tests/unit/test_studio_fields.py`, and `test_every_statement_on_the_gauge_is_bound_to_the_org` in `tests/unit/test_studio_org_caps.py` |
| A write past an org cap is refused, a delete always passes, and the gauge stays exact for each writer | New with C10a: `tests/unit/test_studio_org_caps_r8.py` (R8) |
| The object query binds each field key and each value, and its SQL text takes a column and an operator from a constant map only | New with C2a: `test_no_fstring_in_the_query_sql_takes_a_value` and `test_a_hostile_key_or_value_never_reaches_the_sql` in `tests/unit/test_studio_query.py` |
| A query reads one object of one package of one org. A filter on a field that is not hot runs on at most 5,000 records, and a timeout leaves the session usable | New with C2a: `tests/unit/test_studio_query_r8.py` (R8) |
| A hot sort reads its index in order, and a Sort node takes only the rows of one page, on 50,000 records | New with C2a: `test_r8_a_hot_sort_reads_its_index_in_order_and_sorts_only_the_page` in `tests/unit/test_studio_query_r8.py` |
| One statement reads a page and its total, so a write between two reads never puts a record on a page twice | New with C2a fix round 1: `test_r8_a_write_between_two_reads_never_puts_a_record_twice` in `tests/unit/test_studio_query_r8.py` |
| A filter on a field that is not hot reads `data` only for the candidates of the hot filters, and no count or page scans a table | New with C2a fix round 1: `test_r8_a_cold_filter_after_a_hot_filter_reads_at_most_5000_records` and `test_r8_a_count_reads_the_candidates_of_the_page_and_no_table_scan` |
| A checkbox has two states, and `is_empty` alone tests for no value | New with C2a fix round 2: `test_r8_a_checkbox_has_two_states` in `tests/unit/test_studio_query_r8.py` |
| The guard and the check of the hot fields read the snapshot of the page | New with C2a fix round 2: `test_r8_a_bulk_insert_during_a_query_cannot_pass_the_guard` and `test_r8_a_field_that_turns_cold_during_a_query_gives_the_right_page` |
| An aggregate reads hot fields only, and one statement reads its groups, its total and the currency of a money sum. A sum never adds two currencies | New with C2b: `test_r8_a_money_sum_of_two_currencies_is_refused` and `test_r8_a_group_or_a_measure_on_a_field_that_is_not_hot_is_refused` in `tests/unit/test_studio_query_r8.py`, and `test_one_statement_reads_the_groups_the_total_and_the_currency` in `tests/unit/test_studio_query.py` |
| An aggregate keeps at most 50 groups, and the rest fold into `other` | New with C2b: `test_r8_fifty_groups_stay_and_the_rest_fold_into_other` in `tests/unit/test_studio_query_r8.py` |
| An aggregate of 50,000 records reads the hot index, and a hot filter reads no table | New with C2b: `test_r8_an_aggregate_of_50000_records_reads_the_hot_index_and_no_table_scan` and `test_r8_an_aggregate_with_no_filter_reads_each_record_of_its_object_once` in `tests/unit/test_studio_query_r8.py` |
| A constraint name is in the refusal, a batch holds at most 50 writes and an object at most 16 rules. The rules module holds no SQL | New with C1b: `test_rules_module_holds_no_sql` and `test_batch_cap_is_50` in `tests/unit/test_studio_rules.py` |
| No single record call skips a rule. The three record functions call the batch core, and only it runs their SQL | New with C1b: `test_every_record_write_path_runs_the_checks` in `tests/unit/test_studio_rules.py` |
| The store never commits or rolls back. A batch rolls back only its own SAVEPOINT | New with C1b: `test_store_never_commits_or_rolls_back` in `tests/unit/test_studio_rules.py` |
| A batch writes all its rows or none, two writers cannot both pass a rule, and no write crosses an org or a package. The checks need READ COMMITTED | New with C1b: `tests/unit/test_studio_objects_batch_r8.py` (R8), with `test_isolation_is_read_committed` |
| The SQL of a rule check binds each key and each value | New with C1b: `build_group_sum` falls under `test_no_fstring_in_the_query_sql_takes_a_value` in `tests/unit/test_studio_query.py` |
| A sum reads hot rows only: no Seq Scan and a bounded read on 50,000 ledger rows | New with C1b: `test_r8_a_sum_reads_the_hot_rows_of_its_group_on_50000_rows` in `tests/unit/test_studio_objects_batch_r8.py` |
| A wait for the org lock stops at 1 s with `store_busy` for every caller, also on a deadlock at the lock, and a full pool of waiters leaves another org a connection | New with C1b fix rounds 1 and 2: `test_r8_each_caller_of_the_org_lock_gets_the_bound`, `test_r8_a_deadlock_at_the_lock_gives_store_busy` and `test_r8_a_full_pool_of_waiters_leaves_another_org_a_connection` in `tests/unit/test_studio_objects_batch_r8.py`, and `test_every_lock_of_the_org_goes_through_the_bound` in `tests/unit/test_studio_rules.py` |
| On a floor of 0 or less, a write that does not lower a group never reads the group. A floor above 0 holds from the first row. A key with rows and no amount sums to 0 | New with C1b fix rounds 1 and 2: `test_r8_a_write_that_does_not_lower_a_group_reads_no_sum`, `test_r8_a_floor_above_zero_holds_from_the_first_row` and `test_r8_a_group_with_rows_and_no_amount_sums_to_zero` in `tests/unit/test_studio_objects_batch_r8.py` |
| A rule that the store cannot read fails closed | New with C1b fix round 1: `test_r8_a_stored_rule_that_the_checks_cannot_read_refuses_each_write` in `tests/unit/test_studio_objects_batch_r8.py` |
| The hot budget: 16 for each object and 96 for each org, also under two writers at once | New with C1, raised by C10c: the trigger `studio_object_fields_hot_budget` and `tests/unit/test_studio_objects_r8.py` |
| A record is company data, so the member purge deletes none | New with C1: `tests/unit/test_admin_member_purge.py::test_the_records_of_studio_objects_stay` |
| `studio_describe` output equals the live manifest schema, the committed schema, the field module and the block list | New with G1b: `tests/unit/test_studio_describe.py` |
| A skill text holds no hidden character. The store refuses it, a publish refuses an old row, and a chat read leaves it out. | New with F1b-1: `tests/unit/test_hidden_text.py`, `tests/unit/test_studio_skills_r8.py` (R8), `tests/unit/test_studio_skills_routes.py`, `tests/unit/test_studio_skills_routes_r8.py` (R8) and `tests/unit/test_studio_skill_tools.py` |
| Only `hidden_text.py` holds the rule. `skills_store.py` and `studio_tools.py` hold no code point list of their own, but the names that F1b-3 removes. | New with F1b-1: `test_the_store_and_the_tools_hold_no_code_point_list_of_their_own` in `tests/unit/test_hidden_text.py` |
| A chat publish needs the approval record of the plan of the exact stored draft, for the member of the run. A fault, another member and a changed draft refuse with no publish | New with G1c: `tests/unit/test_studio_package_tools.py` (fences 1 to 5) and `tests/unit/test_studio_chat_build_r8.py` (R8) |
| A chat save with an id needs the `based_on` of the stored draft, and no result holds stored manifest text | New with G1c: `test_a_save_with_an_id_needs_the_based_on_of_the_stored_draft` and `test_no_result_holds_the_text_of_a_stored_manifest_of_100_kib` in `tests/unit/test_studio_package_tools.py` |
| A refused publish gives the names inside « » and a fix line that the tool owns, never the text of the server | New with G1c: `test_the_problems_are_framed_with_one_fix_line_for_each_kind` in `tests/unit/test_studio_package_tools.py` |
| Only `delete_package` deletes a package from `apps`, and the versions go by the cascade | New with A5c-1: `test_only_delete_package_deletes_a_package` and `test_the_versions_go_by_the_cascade_and_no_statement_names_them` in `tests/unit/test_studio_package_delete.py` |
| The sandbox rules for each org, each person and each version (D202) | §19.10 names one fence for each rule |
| A skill loads only in the state `published`, and only when the member owns it or the org shares it. Org B's skill never loads for org A | New with F3: `tests/unit/test_skill_packs_r8.py` (R8) |
| A skill pack takes a place of the 3 packs, loads in a fixed order, and fails to load with an unresolved variable, an action with no chat tool or a tool that the run does not hold. TOF-1b: a `tool:` action brings its pack last, in the room that is left. Else the skill fails with `pack_cap`, `pack_off` or `chat_tools_off` | New with F3 and TOF-1b: `tests/unit/test_skill_packs.py` |
| A record and its lines are one batch of at most 50 writes, and a line names a parent of its own package and org only | New with C13: `tests/unit/test_studio_lines.py` and `tests/unit/test_studio_lines_r8.py` (R8) |
| Each call of the six record functions, of `read_tree` (D18-2a), of `aggregate_records` (C2d-a) and of `record_titles` (REL-R1) pass a `viewer`. Each takes it as a required keyword. The test lists each reader path | New with C8a: `test_each_call_of_the_six_passes_a_viewer` and `test_the_six_take_viewer_as_a_required_keyword` in `tests/unit/test_studio_row_rules.py` |
| A viewer reads only the rows of its grants, and a hidden key leaves each answer. A change or a delete of a record that the viewer cannot read answers not found | New with C8a: `tests/unit/test_studio_row_rules_r8.py` (R8) |
| Each part of a page statement holds the row rule, and a check of a rule reads every record | New with C8a: `test_a_page_with_a_row_rule_holds_it_in_each_part` and `test_a_check_of_a_rule_reads_every_record` in `tests/unit/test_studio_row_rules.py` |
| The door builds the viewer from the session's member only | New with C8a: `test_the_door_builds_the_viewer_from_the_session_member_only` in `tests/unit/test_studio_row_rules.py`, and `test_the_door_passes_the_owner_of_the_session_as_the_viewer` in `tests/unit/test_studio_action_door.py` |
| The second list of hot types in `draftEdit.ts` equals `studio_fields.HOT_TYPES` | New with C8a: `test_the_second_list_of_hot_types_in_draft_edit_equals_the_first` in `tests/unit/test_studio_row_rules.py` |
| A hierarchy refuses a cycle, a parent of another object or org, and more than 20 levels. A tree reads in one statement | New with C18: `tests/unit/test_studio_hierarchy.py` and `tests/unit/test_studio_hierarchy_r8.py` (R8) |
| A delete locks the `apps` row and then the org lock, holds no lock between two steps, and writes its audit row in the transaction of the delete | New with A5c-1: `tests/unit/test_studio_package_delete_r8.py` (R8), and `test_the_lock_order_is_in_the_source` in `tests/unit/test_studio_package_delete.py` |
| A viewer reads only the installed version, through the one install read of the sidebar. A draft never reaches a member who is not the owner. A viewer writes nothing, and the answers to the owner do not change | New with J2a: `tests/unit/test_studio_package_viewer_r8.py` (R8), and `test_the_sidebar_and_the_viewer_read_share_one_install_read` and `test_each_caller_reads_the_owner_first` in `tests/unit/test_studio_package_viewer.py` |
| A read of a viewer past the cap gets 503 `store_busy` and holds no connection. A read of the owner takes no slot | New with J2a: `test_a_viewer_read_past_the_cap_is_503_and_opens_no_second_session` and `test_the_owner_read_takes_no_slot` in `tests/unit/test_studio_package_viewer.py` |
| A field, a rule or a value that a newer version adds never reaches a viewer of the older version, and a filter or a sort on it is refused | New with J2a fix round 1: `test_r8_a_field_of_a_newer_version_never_reaches_a_pinned_viewer` in `tests/unit/test_studio_package_viewer_r8.py` (R8), and section 6b of `tests/unit/test_studio_package_viewer.py` |
| The app page offers a viewer no write, no delete and no IDE | New with J2a fix round 1: `src/app/studio/package-preview/page.test.ts` and `src/lib/studio/realDoor.test.ts` |
| A lookup reads one row of a table of its own package and org, by hot keys that are binds. No row is `lookup_missing`, never a zero, and a key of the table stays hot | New with C19: `tests/unit/test_studio_lookup.py` (with `build_lookup` under `test_no_fstring_in_the_query_sql_takes_a_value` in `tests/unit/test_studio_query.py`) and `tests/unit/test_studio_lookup_r8.py` (R8) |

---

## 19. Native apps: the contract, the runtime, the data and a full HRMS

**The rule of this section: a Studio app gets no private power.** It gets what a built-in app gets, through the same seams. So a valid app is a native app.

**An HRMS needs no sandbox, no Node and no package.** Rules and first-party actions cover it (§19.8). Sandbox code is the last resort, because no off-box sandbox exists today.

Owner ask, 2026-11-02, in chat. The design is agent-proposed, and it changes no decision. The facts were read at `c793ff0a0`. §12 holds the questions that the owner decides.

### 19.1 The native contract

| What a member does | The seam | State |
|---|---|---|
| Opens the app from the sidebar, ⌘K, the bell, Home or search | `contributes` of the package: `nav`, `jobs`, `needs`, `cards`, `search` | Spec. No point works for an installed package until PKG-8 |
| Types in chat: "apply for leave on Friday" | Each published action is a chat tool (F10) | Not built |
| Enters data in chat | The Form block draws as a chat card and asks for each missing field (F5). A file goes to `attachments`, then a draft record | Not built. `genui_refusal` refuses a bound action in chat today |
| Sees one look | One renderer. The A2 validator refuses a colour, a pixel size and an unknown block | Built |
| Reads another app | `<app>.<op>` through the door, as the viewer | Knowledge only (§19.6). Built dark (B2b-2b), behind `STUDIO_DOOR_OPS_ORGS`. Ten CRM and Projects reads are built dark too (BRAIN-8a) |
| Gets a task or a reminder | A human step is a task in `pm_tasks` (E4). A need goes to the bell | Not built |
| Starts other work when a record changes | `studio.record.*` events (C3) start a workflow | Not built |

**Chat parity by construction.** A view can only call an action that the package declares in `uses`. F10 turns each declared action into a tool of the package's pack. So a UI action with no chat path cannot exist, and no second list holds them. This meets the owner's chat-first rule with one mechanism.

**A record value is untrusted text.** A leave reason can hold an instruction to Mira. Each record value that reaches a model carries the untrusted mark of WEB-1. A class B or C action still needs the member's card, so such a text cannot start a write.

### 19.2 The guardrails, stage by stage

The same gates bind a skill (a tool set), a workflow and an app.

| Stage | The gate | State |
|---|---|---|
| **Build** | The A2 validator, catalog actions only, no class X, the secret scan, the caps, the plan card (G2) | Built |
| **Build** | Preview on sample data (G4), dry-run tests with no real write (F4) | G4: server built, client built (G4b). F4a (the test shape, the pass rule, the hold-and-record middleware, the carry-forward of `tests`) built 2026-11-18. F4b (the run, the caps, the route, the flag) built 2026-11-19, dark behind `STUDIO_SKILL_TESTS_ORGS` with no credit cap set. The F4b UI is not built |
| **Publish** | One immutable version (A4). A review of the manifest diff by a holder of `studio:publish` (J2) | Version built, review not built |
| **Install** | The consent screen (J6): what the app reads, what it writes, what it sends, who sees it, its runtime kind and its sensitive fields | The model (J6a) and the route (J6b-1) are built dark. The route serves the consent, and a version that widens asks again. The screen (J6b-2) is built: `InstallConsent.tsx` on the package page, shown to the owner only, and it draws each row of the answer |
| **Run** | One door, the viewer's rights, approval by action class, the trust ladder (D131), a credit cap, the kill switch (J3), the audit row | Door and audit built for class A. The stop of a package is built dark (J3a). The reads of a run with no viewer are built dark (B6a). The rest are not built |
| **Data** | Row rules, field sensitivity, retention and org caps (§19.7, C8 to C10) | The org caps are built dark (C10a). The rest are not built |

**A package with no chat run has one named human.** A scheduled run has no viewer. A holder of `studio:publish` names a `run_as` member at install, not an admin (D180.3). The run holds the rights of that member, cut down to the `uses` of the package. Each write carries `system:package:<id>` and the name of that member. B6a built that rule, because the right to name the member is the right that installs the app.

### 19.3 How an app says what it needs to run

A new `runtime` key names one of four kinds. No key means `none`. The builder picks the lowest kind that works.

| Kind | Runs where | For | Review |
|---|---|---|---|
| **`none`** | The platform | Manifest, rules, workflows, first-party actions and modules (B4). No member code | The usual review |
| **`browser`** | The viewer's browser, in the sandboxed frame: `allow-scripts`, `connect-src 'none'` | A custom screen, a scanner, a bespoke chart (L1). Each call goes through the door | `studio:publish` reads the code |
| **`sandbox`** | A sandbox with no network, on the standard image | Member Python or Node (B5) | A holder of `studio:publish` reads the code and approves one version (D130.3, D187). The author may run a private version on sample data first |
| **`packages`** | The same sandbox, plus one frozen package layer | Code that needs a package outside the image (B8) | The same, and the reviewer reads the package list. Approval comes before the first real run |

```json
"logic": [{
  "id": "late_mark_report",
  "runtime": {
    "kind": "packages",
    "language": "python",
    "packages": {"num2words": "0.5.13"},
    "limits": {"seconds": 120, "memory_mb": 512}
  }
}]
```

**How the kind gets chosen.** Mira asks four questions in order, and the first yes wins.

1. Can a rule do it (a formula, a roll-up, a state machine, a constraint)? Then `none`.
2. Can a workflow or a first-party action do it? Then `none`.
3. Is it only a screen, with no server work? Then `browser`.
4. Does the standard image hold what the code imports? Then `sandbox`. If not, `packages`.

**How the build proves it.** The validator scans the imports of the code against the lock of the image. An import outside the lock and outside `packages` is an error with a JSON path and one sentence that a model can act on. A dry run on sample data then runs at the declared kind. The plan card names the kind and the cost.

**Run-time rules that do not bend.**

- **No network at run time.** D130.2 says that a step that can read Metorite data never gets a host. So `runtime` has no `hosts` key. A call to an outside API goes through `integration:<action>` or an MCP tool, and the platform holds the credential.
- **Input in, held writes out.** The code gets one JSON input through the door. It holds no database credential and no token. (Amended 2026-11-27, task 3802, answer `55b542fc`.) It sends each write as a row of the door batch, `POST /sandbox/v1/batch`. The door holds the rows for the member's card. The gateway runs each approved row as the member, one by one (`agent_sandbox.md` §12.5).
- **A restricted field does not enter a sandbox** unless the logic names it and the reviewer approves that name.
- **The limits are ceilings, and they are the broker's** (`settings.py:1418-1436`): 1 CPU, 1 GiB of memory, 300 s, 256 processes, 2 GiB of disk. New: at most 5 MiB of input and 5 MiB of output. Writes follow the door: at most 25 rows in a batch, and 600 door calls in a step (`agent_sandbox.md` §12.5).
- **Cost.** A step costs at least 1 credit (D130.4). No sandbox meter exists yet, so sandbox runs stay off until one does.

**⚠️ Where it runs today: nowhere.** BH-3 and SBX-9 are on the same box, and SBX-9 is an owner gate. The true off-box step is SBX-10, on a hosted microVM service. It needs an account (SBX-G3) and a data processing agreement before tenant data goes there (SBX-Q7). Each box has 2 vCPU, about 7 GB and no `/dev/kvm`. So plan each Stage 2 and Stage 3 template at kind `none`.

### 19.4 The standard image

A member installs nothing to use these. A change to this list is a Metorite PR with a measured size. The image stays at or below 1.2 GB on disk. It measures 1.05 GB to 1.13 GB today (`maf_coding_engine.md`).

| Layer | Contents | State |
|---|---|---|
| **Runtimes** | Python 3.12, Node 22 and npm, git, bash, procps | In `Dockerfile.coding-sandbox` |
| **Python data** | pandas, numpy, scipy, duckdb, networkx | In the lock |
| **Python files** | openpyxl, xlsxwriter, python-docx, python-pptx, pypdf, pdfplumber, reportlab, fpdf2, pillow | In the lock |
| **Python charts and text** | matplotlib, seaborn, jinja2, markdown, tabulate, pyyaml, python-dateutil, beautifulsoup4, lxml, requests | In the lock. `requests` has no network at run time |
| **Python, to add** | pydantic, babel, num2words, qrcode | Proposed |
| **Node, to add** | date-fns, decimal.js, zod, csv-parse, exceljs, pdf-lib | Proposed. The image holds no npm package today |
| **Browser** | react 18.3.1, react-dom 18.3.1, lucide-react 1.17.0 | In the T2 vendor cache |
| **Left out** | LibreOffice, Pandoc, Tesseract | Left out on purpose, for size. OCR and documents go through first-party actions |

### 19.5 What a member may install, and how much

**An install happens once, at build time, never at run time.** The build step has a network that reaches the registry proxy only. It writes one layer, which the store freezes by hash and ties to one package version. A change of a package is a new version and a new review.

(Amended by `agent_sandbox.md` §12.6 decision 5.) The layer store of B8 does not exist yet. Until it does, the run step of a sandbox-built tool reinstalls the packages of its lock. It uses the lock hashes and the package hosts only. It installs no package that the lock does not name.

| Rule | The limit |
|---|---|
| **Sources** | PyPI and npm through one proxy (`pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org`). No git URL, tarball URL, private index or local path |
| **Pinning** | An exact version and a hash for each package, also for each indirect one |
| **No build code** | Python takes wheels only (`--only-binary :all:`). npm runs with `--ignore-scripts` |
| **No system packages** | No `apt`. A need for one goes to the standard image or to a first-party module |
| **Age** | A version is at least 14 days old, so that the community has time to find a poisoned release |
| **Known risk** | No version with a high or critical advisory. A licence outside MIT, MIT-CMU, BSD, Apache, ISC and MPL goes to the reviewer. Until `agent_sandbox.md` SBX-6 adds that reviewer, a sandbox-built tool with such a licence is refused (`agent_sandbox.md` §12.6 decision 7) |
| **Count** | At most 20 direct packages and 150 with their dependencies |
| **Size** | One download at most 50 MiB. One layer at most 300 MiB unpacked, the cap of T2 today (`install_t2_deps.mjs`). An org holds at most 2 GiB of layers. A layer that two orgs share by hash counts once for each |
| **Time** | An install takes at most 180 s, the T2 limit |
| **Who** | The builder proposes the list. A holder of `studio:publish` approves it (D187) |

**Owner decision, 2026-12-08 (task 5539).** `MIT-CMU`, the licence of Pillow, is on the allowed list. The one list is in `packages/acb_skills/acb_skills/user_tool_pkgcheck.py`. The fence is `test_mit_cmu_is_on_the_list_and_nothing_else_is`.

### 19.6 Data: existing, new, outside and searchable

**No app runs SQL.** Every route below goes through the door or the store.

| Data | The route | State |
|---|---|---|
| **Existing Metorite data** | `<app>.<op>`, as the viewer. A relation field stores an id, and the read goes through the owning app | Knowledge has a door. Studio reads CRM records and project tasks (BRAIN-8a, dark). The CRM door of outside agents waits on MCP-P2a, and Email on P2b, People and Calendar on MCP-P4. Attachments, documents and notes have no plan (I4). `people_absences` has no write op |
| **New data** | A typed object (D146.4). A member sees a new table. Each record is a row of shared tables under FORCE RLS. No tenant gets DDL, now or later | C1 built, no route (A5) |
| **Another package** | Off by default. A package names what it `exports`, and a reader needs its install and the viewer's rights (C12) | Built dark. BRAIN-9a is the server half, and BRAIN-9b opens the list and the get to a code screen. With BRAIN-9c, a package can allow a copy of an export. A `table` view shows no export |
| **An outside database** | An HTTP MCP server in front of it, after B1b, read-only by default. Metorite ships no direct Postgres or MySQL connector, and stdio MCP stays refused | Not built |
| **A file** | A `file` field holds a `studio_record_files` id (migration 523). A member upload stages the bytes in the one object store, and the write claims them (`ai_studio_rows/STU-FILE.md`, task 5760) | Part built, dark: the store, the upload route, the claim, the serve route, the picker and the card (STU-FILE slices 1 to 4 and 6 to 9) |

**Search by meaning.** An object opts in:

```json
"search": {"fields": ["title", "notes"], "semantic": true}
```

- **The store (C5b).** `studio_record_vectors`, a new table with one row for each record and field, `vector(1536)` and an HNSW index, under FORCE RLS. `kb_chunks` refuses a new `source_kind`, and `knowledge_base.md` already puts vectors in the app's own table.
- **The pipeline is the Knowledge one.** A NULL vector on write, an embed after the session, a sweep each 120 s, `text-embedding-3-small` on `tier-embed`, chunks of about 600 tokens. The vector row cascades from the record.
- **The seam.** One `Source` in `retrieval/sources.py` calls `query_records` as the member, so `search_company` finds records with no second search path. It applies C8, so a search never shows a record that the viewer cannot open. C5a built the lexical half. The vectors and `studio_record_vectors` are C5b.
- **The caps.** At most 4 searchable fields on an object and 50,000 vectors for an org at first. An embed costs 0 credits today, because the card is absorbed, so this cap is the only brake.
- **A restricted field is never embedded**, because the embed sends its text to a vendor.

**Use the right tool for the question.** "How many leaves did Priya take?" is a structured query (C2a, C2b). "Who asked about relocation?" is a meaning search (C5). Mira gets both, and the tool text says which is which. A vector search never answers a number.

### 19.7 Access inside an app, and sensitive data

Today each viewer of a shared app would see every record, and the store holds no sensitivity. An HRMS cannot ship on that. J2a (§14) ships this state, dark: a viewer reads every record of an app until C8 is built.

**A second gap of J2a (fix round 2).** A stored value of a formula or a roll-up follows the rule of the newest version. A viewer of an older version sees the older rule. It needs a changed formula or roll-up while the object holds no records. The J2a row of §14 names the R8 case that closes it.

**App roles and row rules (C8).** A package names roles. An install maps each role to a `group:<slug>` or to named people, so D12 stays the one grant grammar.

```json
"roles": ["hr", "manager", "employee"],
"objects": [{"name": "payslip", "access": [
  {"role": "hr", "read": "all", "write": "all"},
  {"role": "manager", "read": {"where": "manager = $me"}},
  {"role": "employee", "read": {"where": "employee = $me"}, "hide": ["bank_account"]}
]}]
```

- **A closed grammar.** A `where` is `<person field> = $me`, and that field must be hot. Nothing else in v1.
- **One place.** The store applies the rule in its one reader and its one writer, and `viewer` becomes a required input. So the door, chat, search and workflows inherit it, and none can skip it.
- **A residual risk.** RLS stays org-only, so a row rule is an app-level check. The one-reader fence and an R8 suite hold it.
- **`person` has query ops (C8a).** A person field may be hot, and it takes eq, ne, in and is_empty. It takes no sort and no group.
- **The state (2026-11-11).** C8a built the grammar and the one reader and writer, dark. SHARE-1a built the role map of an install and the direct writes of a member (2026-12-23), dark behind `STUDIO_APP_ROLES_ORGS`. SHARE-1c-1 built the ask and the spend of a member (2026-12-29), dark behind the same flag. SHARE-1b and SHARE-1c build the rest of C8b. C8c, C8d and C8e bind search, workflows and the MCP door (§14).

**Field sensitivity (C9).** A field takes a `sensitivity`.

| Level | Example | Effect |
|---|---|---|
| `normal` | Leave type | None |
| `personal` | Phone, address, punch logs | Left out of logs and search snippets. Not embedded unless the object says so. It stays hot and filterable, because attendance queries it |
| `restricted` | Salary, bank account, PAN, Aadhaar | Encrypted in `data` with a per-org key. Never hot, never filtered, never embedded. Each read writes an audit row with no value. Left out of exports. A package with such a field must declare `access` |

**A formula over a restricted field.** Its result is restricted too. It runs in the gateway, and a total for a pay review is added in Python, because SQL cannot read the ciphertext. Only a role with `read: all` gets a total.

**A model never sees a restricted value.** A tool result holds `[restricted]`. The card takes the value from the door straight to the viewer's browser. So Mira can show a member their pay and never read it. The fence: a test runs every chat path over a restricted field and greps what reaches the model.

**Biometric data.** Metorite stores a punch: employee code, device, time and direction. It never stores a fingerprint or a face template. The template of K5 holds no such field, and review refuses one.

**Retention (C10).** An object takes `retention_days`, and a sweep deletes older records (C10b). The org caps are built (C10a): 1,000,000 records and 2 GiB of JSON for an org. C10c measured the write cost of a hot field. The owner then raised the hot budget to 16 for each object and 96 for each org (2026-12-01). 200 people with 4 punches a day make about 250,000 records a year, and an HRMS with inventory passed the old 24 hot fields.

**⚠️ The law.** `people_center_app.md` keeps pay out of the directory, and says that it belongs "in a payroll module with its own access model". C8 and C9 are that model. WS-37 (DPDP) has no spec yet, and no purge reaches a record. A lawyer reads this design before real HR data goes in (STU-Q11).

### 19.8 The worked example: an HRMS that an HR team builds

Kind `none` for the whole app. K5 ships it as a first-party template, so the HR team starts from it and changes it.

**Objects:** employee, shift, punch, attendance day, leave type, leave balance, leave request, salary structure, statutory rate (with its dates), pay run, pay line, payslip.

| Step | The member's view | Built on | Missing |
|---|---|---|---|
| 1. Build | HR describes it in chat, and Mira plans it. HR previews it on sample data | G1, G2, G3, G4, K5 | **A5**: no route creates a package, an object or a publish. Without it, nobody builds anything |
| 2. Attendance | The device pushes punches, or HR uploads a CSV | An object with `retention_days`, the org token | **C11** (a signed ingest and a CSV import). **H-328**: webhooks read `workflows` unbound under FORCE RLS |
| 3. Leave request | "Apply for leave on Friday" in chat, or the form | Form card (F5), state machine (C6), balance as a roll-up (C7), a rule against a negative balance (C1b) | F10, F5, C6, C7 |
| 4. Leave approval | The manager gets a card and approves | Human step (E4) | E4. A named approver: the approval node files an inbox proposal today |
| 5. It shows everywhere | Approved leave appears in Calendar and in Out today | A People door that writes `people_absences` | **I4** and MCP-P4 |
| 6. Pay run | HR opens the month, and each person gets a pay line | Schedule trigger (E3), formulas and roll-ups (C7), statutory rates as data | E3 and H-328, C7 with exact money rounding, **E8** (a batch), **B6** (no viewer) |
| 7. Pay review | HR sees totals and each line, and approves once | State machine (C6), one card for the run | STU-Q14 |
| 8. Slips | Each line gets a PDF slip from one template | `render_pdf`, a template block | **D13c** (built, dark): `object:<name>.render` makes one PDF of one record, with no template and no lines. D13a built the record layout, with a lines table, a logo on page 1, and PNG or JPEG. D13b built the file store, and D13c is its first writer. **D13d** (built, dark) adds the `recordPdf` block: one button makes the PDF of the picked record, and one link opens it. No template exists. **D13c-2** (built, dark) prints the lines of the first lines field in the one table |
| 9. Email | Each person gets one mail with one attachment | The Email door, the throttle of `whatsapp.broadcast` | **I3**: no bulk send, no merge, no org sender, no send limit. STU-Q13 |
| 10. Self-service | An employee asks "show my last slip", and only their slip shows | Row rule, a chat card | **C8**, **C9**. STU-Q12 for a person with no seat |
| 11. Native | Sidebar, ⌘K, the bell ("3 leaves wait"), a Home card | PKG-8, H1, H2 | PKG-5b part 2, PKG-6, PKG-7, PKG-8 |

**A pay run is a batch.** C1b caps one batch at 50 writes, and a lock serves one writer for each org. So 300 lines cannot be one transaction. E8 gives one approval, then chunks of 50, with a key for each item, so a stopped run resumes and pays no one twice. The same primitive serves the slips and the mail.

**Money.** C7 holds money as whole minor units, and it names the rounding of each step. It has no float. A pay line keeps the rates that it used. A correction is a new adjustment line, because an approved run never changes. Metorite calculates what HR configures, and it does not certify statutory compliance. The template says so.

**This calculates pay and sends slips. It does not move money.** A bank file is a later act, and D131.7 keeps it on Ask each run.

### 19.9 What is missing, in build order

| # | Missing | Slice | Blocks |
|---|---|---|---|
| 1 | Routes that create a package, define objects and publish | **A5** (new) | Every app |
| 2 | The door runs an op of an app, and the catalog lists the actions of a package | B2b-2, B1c | Every app |
| 3 | Each action is a chat tool, and a form works in chat | **F10** (new), **G1c** (new), F3, F5 | Native chat |
| 4 | Install and the shell points | PKG-5b part 2 to PKG-8 | Native shell |
| 5 | Rules | C6, C7 | Business logic |
| 6 | Roles, row rules and sensitivity | **C8**, **C9** (new) | Any data on people |
| 7 | Unattended runs that bind the tenant, and a run with no viewer | H-328, E3, **B6** (new, B6a built dark) | Every schedule |
| 8 | Direct writes from the app's screen, and delegated writes with approval (§20.4) | **B2c-1**, B2c-2 after MCP-P1b-1 | Every write |
| 9 | Ingest, batch, documents and mail merge | **C11**, **E8**, **D13**, **I3** (new) | HR, finance, operations |
| 10 | Doors for People and Calendar, and a plan for the rest | MCP-P4, **I4** (new) | Reach into built-in apps |
| 11 | Retention, caps, consent and search | **C10**, **J6** (new), C5 | Scale and trust |
| 12 | Code: the runtime key and custom screens in the browser, then the sandbox, its meter, layers and warm runtimes | **B7**, L3, J7, L4, L1, then SBX-9, B5, **B8**, L7 (D202) | Member code only |
| 13 | Data shared between packages | **C12**, built by BRAIN-9 | App suites |
| 14 | The template that proves all of it | **K5** (new) | The owner's example |

**Fences for this section.** Each slice names its own when it lands. The first four are: a UI action with no chat tool fails (F10), a member reads no record of another member past a row rule (C8), a restricted value reaches no model (C9), and the validator refuses a `hosts` key in `runtime` (B7).

### 19.10 The sandbox, per organization and per person (D202.3)

The owner accepted choice 3 of task 2326 on 2026-11-08. Before it, the rules sat in §19.3, §19.5, §19.7, D130, D187 and `agent_sandbox.md`. This table holds them in one place, and the owning text of each rule stays where the table names it. Each rule names its fence (R7). "New with X" means that slice X builds the fence, so the rule is advisory until X lands.

| # | Rule | Owner | Fence |
|---|---|---|---|
| | **Each organization** | | |
| 1 | No org shares a run with another org. A warm runtime, a build and a container each serve one org | L7, `agent_sandbox.md` §4.6 | New with L7: `test_a_runtime_of_one_org_never_runs_a_call_of_another` |
| 2 | Metorite stores a package layer once only when the hash is the same. The layer counts against the cap of each org that uses it | §19.5 | New with B8: `test_a_shared_layer_counts_for_each_org` |
| 3 | Each org owns its secrets, connectors, credits and caps | D4, `connections/store.py`, D19.3 | `tests/unit/test_tenant_coverage.py` for each table. The rest is advisory |
| 4 | One admin switch stops all code of the org: each screen within 10 s, and each server run before it starts | J7 | New with J7: `test_the_org_code_switch_stops_each_code_path` |
| | **Each person** | | |
| 5 | Writing code is off by default. An admin turns it on for a group (`group:<slug>`, D12) in Studio settings. **D258 (2026-12-07):** for an org on `STUDIO_CODE_OPEN_ORGS`, each holder of `feature:studio` writes code until an admin restricts code to named people. The pause switch still stops all code. The code right is a Studio setting, not a permission: the access model gives a permission to a role or a person only (D180.4), and Studio adds no permission past `feature:studio` and `studio:publish` (D180.5). The owner confirmed the label on task 2326 (D202) | J7, D258 | `test_studio_code_right.py::test_the_code_right_is_off_by_default` (the flag off) and `test_studio_code_right.py::test_the_open_flag_lets_each_studio_holder_write_code` (the flag on) |
| 6 | Every Studio member still builds with blocks | D180.1 | `tests/unit/test_studio_route_gate.py`. New with J7: a member without the code right saves a manifest |
| 7 | A holder of `studio:publish` approves each version with code, and each package list, before it reaches anybody but its author | D180.3, D187.2, B8 | New with SBX-6 and B8: `tests/unit/test_studio_code_approval_r8.py` |
| 8 | Code reads and writes with the rights of the viewer, never of the author | §9 item 2, D187.2 | `tests/unit/test_studio_action_door_r8.py` for the door. New with L1: `test_a_screen_call_runs_as_the_viewer` |
| 9 | A restricted field never enters a sandbox, unless the logic names it and a reviewer approves that name | §19.3, C9 | New with C9 and B5: `test_a_restricted_field_never_enters_a_sandbox` |
| 10 | A run with no viewer runs as one named member, cut down to the `uses` of the package | B6, §19.2 | `tests/unit/test_studio_run_as_r8.py` for the reads (B6a). The writes stay advisory until a later slice of B6 |
| 11 | **AI output on a restricted field is always a suggestion that a person accepts (C21).** It never writes to a record by itself, and it never prescribes. The AI reads such a field only after an admin opened it to the AI (D174.6) | C21, C9, task 2327 | New with C21: `test_ai_output_on_a_restricted_field_is_a_suggestion`. New with K9a: `test_no_delegated_write_reaches_a_prescription` |
| | **Each version** (Dynamic Apps, §11.2) | | |
| 12 | Build once in a throwaway sandbox. Serve the version from warm runtimes with limits, kept for each org and each version. A call never starts a build | L7 | New with L7: `test_a_second_call_of_one_version_starts_no_build` |
| 13 | **An atomic switch.** The live pointer moves only after a complete build and a smoke test that passes. A failed build never replaces the live version | A4, L7 | `test_r8_a_failure_after_a_write_rolls_back_the_version_and_the_audit` (A4). New with L7: `test_a_failed_build_never_moves_the_live_version` |
| 14 | **Host functions are the only way out.** A screen calls the `window.cc` bridge, and server code calls the door client (SBX-13). No token, key or database link enters the code | §19.3, SBX-2, SBX-13 | New with L1: `customScreenFrame.test.ts`, the policy of the frame. New with SBX-2: `SANDBOX_ROUTES` and its coverage fence (`agent_sandbox.md` SBX-2). B7 refuses a `hosts` key |
| 15 | The server stores the source of a screen, and never a bundle that a browser sent. Each viewer compiles the approved source | L1, §5.4 | New with L1: `test_a_version_stores_source_and_no_bundle` |
| 16 | Each version obeys the limits table below | L6 | New with L6: one refusal test for each limit |
| 17 | Each failure gives one code from a fixed set, with one sentence | L6 | New with L6: `tests/unit/test_studio_code_error_codes.py` and `src/lib/studio/codeErrors.test.ts`, both golden |
| 18 | Member code runs only in the off-box sandbox (server code) or in the viewer's browser (screens). A capture of a screen (G13) and a compile (L1, L3) run in the member's browser | D127.2, D146.1 as D202.4 amends it | Advisory. The review of each code slice checks it |
| 19 | **A large app of one organization does not hold another one (STU-ISO-1).** Each check of a large app runs in a confined child process, with limits, a share for each organization and a total for the box. A check with no answer never counts as a pass | "The check of a large app" below | `test_studio_child.py`, `test_studio_checks_off_the_loop.py` and `test_studio_app_isolation_r8.py` |

**The limits for each version (proposed).** Dynamic Apps sets 64 MB of heap, a 30 s run, a 1 MiB request and a 4 MiB response. It also sets 4 MiB of source, 2,000 files and 256 dependencies. The numbers below stay inside the ceilings that the spec already holds. They stay proposals until L6 measures them.

**Status (L6a, task 2417).** The limits and the codes are data only, in `studio_limits.py`, `limits.ts` and `codeErrors.ts`, with a golden file. Only the source size has a refusal test today. The other limits wait on L1, L7, SBX-9 and B5. The code still holds `writes_per_call` 5000 until task 4085 changes it.

| Limit | Screen (kind `browser`) | Server code (kinds `sandbox` and `packages`) | Ceiling today |
|---|---|---|---|
| Source of one version | 5 MiB in at most 2,000 files | 5 MiB in at most 2,000 files | `app_versions.files` holds 5,242,880 bytes, and the manifest 1,048,576 (STU-CAP-1, task 7349) |
| Compile or build time | 10 s in the browser | 180 s for a build | 180 s for an install (§19.5) |
| Memory | The limit of the browser | 256 MiB for each runtime | 1 GiB (§19.3) |
| One call | No limit of its own. Each door call keeps the limits of the door | 30 s | 300 s (§19.3) |
| Input of one call | 1 MiB for each door call | 1 MiB | 5 MiB (§19.3) |
| Output of one call | 4 MiB for each door answer | 4 MiB | 5 MiB (§19.3) |
| Writes of one call | The class rules of the door (§3.2) | 25 rows in a batch | 25 rows in a batch, and 600 door calls in a step (`agent_sandbox.md` §12.5) |
| Queue | 20 door calls a second for each frame | 16 calls for each runtime | None yet |
| Warm runtimes | None | 1 for each org, and an idle runtime stops after 10 minutes | 1 container of this target for each org (`agent_sandbox.md` §5.6) |
| Packages | The standard set only (§5.4) | 20 direct and 150 in all | §19.5 |

**The unit of the source limit (G8a, task 4857).** The binding unit is the text of the files as jsonb, because the database CHECK counts that text. JSON escapes make it larger than the raw source. One file has no limit of its own. It stays inside the limit of the version. The same limit holds for the draft files of a package.

**The check of a large app (STU-ISO-1, task 7363).** Status: 🔨 BUILT, 2026-12-30. The gateway is one process for all organizations, so a long check in it slows each of them. `acb_skills.studio_child` holds the numbers and the gates. There is no flag.

| Limit | Value |
|---|---|
| An app is large | More than 128 KiB of manifest, or more than 1 MiB of files, or the same weight of both. For the import check of the screens, more than 256 KiB of files. A folder weighs its JSON text with the paths, and 64 bytes more for each file |
| Files of one folder | 3,503: the 2,000 stored files, and 1,503 parts of the manifest. A folder over it cannot pass. The check refuses it by the count, with the numbers, and names no other paths |
| Small checks at the same time | 4 threads for each process, and at most 2 of them for one organization. A small check waits at most 15 s, and at most 50 of them wait for each organization |
| Problems of one folder | The join places the first 500. A route shows 25, and one more line that says how many more there are |
| Memory and CPU time of one check | 320 MiB and 12 s, on Linux. The largest legal app needs at most 128 MiB |
| Deadline of one check | 20 s, and then the gateway kills the child |
| Checks at the same time | 1 for each organization, and 3 for each process. On production the orchestrator runs in the gateway process, so 3 is the total |
| Wait for a slot | 15 s, with at most 4 waiting checks for each organization |
| All checks of one save or publish | 45 s, with each wait for a slot |
| One write | 5 s of wait for a lock, and 30 s for a statement |

1. A small app stays in the gateway process, in a thread pool of the Studio checks only. The time of a bad small app is linear in its weight: at most 0.3 s on Linux for the worst input found. Work that only visits each file runs in the same threads when the folder is over the number of files. A thread has no deadline, because nothing can stop it.
2. No database session is open while a large check waits or runs, or while a small check waits for a thread. The store stops at the check and closes its session. Then the child runs, and the store starts again. It compares the revision of the draft again under the row lock.
3. The outcome belongs to the hash of the whole input. So a draft that changed in between is checked again.
4. The organization comes from the session, never from the request.
5. Each refusal saves nothing, and nothing tries again by itself.
6. An outside agent waits at most 22 s for a Studio save or publish. After that it reads that Metorite is busy, and the gateway can still end the write. `tree_sha` refuses a second save, and a second publish of the same draft makes no version.
7. On Windows and macOS the memory, CPU and file limits do not exist. A dev box uses the deadline only, as for the attachment readers. A Linux box with no Landlock refuses each large app.

| Code | Status | When |
|---|---|---|
| `app_check_busy` | 503 | The organization has its share of the slots or of the threads, or the box is full |
| `app_check_timeout` | 503 | A check, or all checks of a save, ran past the deadline |
| `app_check_stopped` | 503 | The child ended with no answer |
| `app_check_unavailable` | 503 | The child cannot start, or it cannot confine itself |
| `app_check_too_long` | 422 | The check used its CPU time |
| `app_check_too_large` | 422 | The check used its memory |
| `store_busy` | 503 | A write waited too long for a lock, or ran too long |

**A refusal over a limit says why (STU-CAP-4, task 7368, 🔨 BUILT 2026-12-30).**

- **The check.** `studio_check` answers a problem with the code `limit_exceeded`. Its message names the counted size, the limit, which files count and the three largest files. A folder never gets the general error of the MCP.
- **The push.** `studio_push` says the same. The edge builds the text from the numbers of the gateway, so no text of the gateway leaves.
- **What counts.** Each code file counts at its stored path, and the tests of a page count too. The parts of the manifest have a limit of their own, 1 MiB.
- **The kit counts as the server does.** `npm run check` prints the size, and it fails over the limit. `outsideKit/codeSize.ts` picks the files, and `filesSize.ts` counts them. `tests/fixtures/studio_code_size_cases.json` holds both sides equal.
- **A hidden character.** A code file with a character that no person sees, such as U+FEFF, gets the code `hidden_character`, with the file, the line and the column. The escape `\uFEFF` passes. The rule does not read the parts of the manifest. A byte order mark at the start of one of them gives a problem at its line 1.
- **One call.** One MCP call holds at most 1 MiB, and the door refuses a larger body with 413 before any tool runs. For an organization on `STUDIO_LARGE_PUSH_ORGS`, a zip carries a whole app in one save (§6.9, STU-CAP-2, task 7360).

    timeout 900 uv run pytest tests/unit/test_studio_code_size.py tests/unit/test_mcp_edge_studio_folder.py tests/unit/test_mcp_edge_studio_folder_r8.py -q

**The error codes (proposed).** L6 fixes the set. Each code has one sentence that says what happened and what to do next.

| Code | When |
|---|---|
| `compile_failed` | A screen does not compile. The console names the file and the line |
| `build_failed` | A server build fails. The live version stays |
| `limit_exceeded` | A version or a call passes a limit of the table above |
| `timeout` | A call runs past its time |
| `door_refused` | The door refuses a call, for the reason that the door gives |
| `not_approved` | The version waits for a holder of `studio:publish` |
| `code_off` | The member has no code right (J7) |
| `code_paused` | An admin stopped the code of the org (J7) |
| `runtime_busy` | The queue of a runtime is full. Try again in a few seconds |
| `bad_output` | The output does not match the output schema |
| `contract_unsupported` | A folder pins a version of the Studio API contract that the server does not serve (G20) |

**Health data (task 2327).** D174.6 (STU-Q21) binds each clinical field. C9 restricts it by default, and real patient data waits on WS-37 and a lawyer (STU-Q11). Rule 11 applies to each clinical field. This section does not reopen D174.6.

### 19.11 The clinic record (K9, D241)

**Status: SPECIFIED, 2026-11-30 (FO-7, task 4465).** Nothing of this section is built. WS-STU owns it. The plan that orders it is `front_office_apps.md` §2.2 and its Rungs 2 to 4 (WS-FO, epic task 4425). The source is the pilot clinic use case (task 4414).

**What changed.** D241.1 removes "Not an EMR". The Clinic preset now includes the patient record, and K9 holds it. D241.2 lifts nothing: D174.6 holds, and real patient data waits on WS-37 and a lawyer (STU-Q11). Every demo uses sample data.

**Anchor.** `origin/main` at `adddd7cfbb`, read on 2026-11-30. Each path below exists on that commit, unless the text says "planned".

#### 19.11.1 Scope and non-goals

**In scope.**

- The record objects, their fields and the sensitivity of each field (C9).
- The roles of the doctor and named staff (C8b).
- Restricted files (FO-G1) and the read audit.
- Sign, lock and addenda.
- The patient copy and the FHIR export.
- The hold-out of clinic objects from each AI and automation path.
- The shell manifest of the "Patient records" app.

**Non-goals.**

1. **No booking engine, inbox, calendar or payment system** (§20.1). The booking is the store of BK-0 (FO-1). The channel is the org number (O6). The payment is O10.
2. **No "Online consultations" manifest here.** That app is the booking side, so BK-0 (FO-1) owns its manifest.
3. **No patient object.** The patient is the CRM contact (O5, D174.7). Contacts read "Patients" through the label seam (D238.6, PRN-1 to PRN-3).
4. **No new table for a record kind.** Each record kind is a Studio object (D238.3). Clinical data never goes in `package_field_value`, because an uninstall cascades it away (`front_office_apps.md` §2.2).
5. **No AI write.** An AI value on a clinical field is a suggestion that a person accepts (C21, §19.10 rule 11). The AI never prescribes. The consultation scribe (B17) comes later, outside the rungs.
6. **No skill and no chat action.** The record package declares no `skill`. So the chat runs no action of it (D238.5, task 3762).
7. **No drug interaction check.** The drug list is a lookup table of the clinic (C19).
8. **No ABDM link, no DICOM viewer, no video and no in-person visit flow.** The ABDM link is an owner gate of I6. A video waits on FO-68 (Rung 6). In-person visits stay out of the pilot (use case §4).
9. **No real patient data** before WS-37 and a lawyer clear it (D174.6).

#### 19.11.2 The record objects

Each object below is a Studio object of the "Patient records" package. Each one has the field `patient`, a required `relation` to `crm.contact`. That relation is the link of D238.3. `studio_fields.RELATION_TO_PATTERN` already takes the form `<app>.<object>`. O5 (task 1510) makes the target `crm.contact` resolve to a CRM contact.

| Object | What one record holds | Its fields: type, then the sensitivity of C9 | Who writes it |
|---|---|---|---|
| `history` | The medical history of one patient. One record for each patient | `patient` (relation, normal, hot). `conditions`, `medicines`, `allergies`, `surgeries`, `family_history` (longText, restricted). `updated_on` (date, normal, hot) | A doctor. Record history (C4a-1) keeps each change |
| `intake` | The answers of one intake form, for one booking | `patient` (relation, normal, hot). `booking` (text, normal, hot: the id of the BK booking). `complaint` (longText, restricted). `since` (text, restricted). `answers` (longText, restricted). `consent_ref` (text, normal: the id of the O16 consent row). `source` (select, normal: `whatsapp_form`, `signed_link` or `staff`). `doctor` (person, normal, hot). `received_on` (date, normal, hot) | The form door of FO-G9, or the front desk. No model reads an answer |
| `media_set` | The photos and the earlier reports of one booking | `patient` (relation, normal, hot). `booking` (text, normal, hot). `kind` (select, normal: `photo` or `report`). `files` (file, many, restricted, §19.11.4). `caption`, `body_site` (text, restricted). `taken_on` (date, normal, hot) | The patient through the form door, or the front desk |
| `consult_note` | The doctor's note of one consultation | `patient` (relation, normal, hot). `booking` (text, normal, hot). `doctor` (person, normal, hot). `findings`, `assessment`, `plan`, `prescription` (longText, restricted). `diagnosis` (coded, many, restricted, C23a). `state` (select, normal: `draft` or `signed`). `seen_on` (date, normal, hot). The four sign-off fields | A doctor only |
| `addendum` | A later change to a signed note (FO-G2) | `note` (relation to `consult_note`, normal, hot). `text` (longText, restricted). The four sign-off fields | A doctor only |
| `outcome` | The result of one consultation | `patient` (relation, normal, hot). `booking` (text, normal, hot). `doctor` (person, normal, hot). `result` (select, personal: `completed`, `no_show`, `in_person` or `follow_up`). `follow_up_on` (date, normal, hot). `reason` (longText, restricted) | A doctor |

**The four sign-off fields.** `signed_by` (person, normal), `signed_at` (datetime, normal), `meaning` (text, normal) and `content_sha256` (text, normal). They are fields on `consult_note` and on `addendum`. This section decides it, so FO-14 and FO-15 add no object and no table.

**Rules of the objects.**

1. **Each object declares `clinical: true`.** FO-63 adds the key to the manifest grammar (`studio_manifest.py`) and reads it on each path of §19.11.8. A package with a `clinical` object must declare `access` (C9) and `roles` (C8b). The owner of the package gets no pass on a `clinical` object (§19.11.3).
2. **Hot fields carry no clinical value.** C9 refuses a hot restricted field. A list view filters by patient, booking, doctor and date only.
3. **The outcome `result` is personal, not restricted.** A front desk card reads it for the refund rules of `front_office_apps.md` §2.1a. A person still decides each refund on a card (O10).
4. **The prescription is text that a doctor writes.** A drug name may come from the lookup table of the clinic (C19). No delegated write sets it (§19.11.11, the fence of K9a).
5. **Consent is not an object here.** The consent rows live in the one consent store (O16, CRM-M11). An intake keeps only the id of its row.
6. **A copy request is not an object here.** It is a task in the one task store (§19.11.7).
7. **The settings fill the clinic.** The template ships no consent text, no retention period and no named person (§19.11.9).

#### 19.11.3 Who opens a record

The package names three roles: `doctor`, `doctor_own` and `front_desk`. The install maps each role to named people or to a `group:<slug>` (C8b, D12). A member in no mapped role reads nothing. An org admin gets no role by default.

| Object | `doctor` | `doctor_own` | `front_desk` |
|---|---|---|---|
| `history` | Read and write all | Read and write all | No access |
| `intake` | Read all | Read `doctor = $me` | Read and write all |
| `media_set` | Read all | Read all | Read and write all |
| `consult_note` | Read and write all | Read `doctor = $me`. Write | No access |
| `addendum` | Read and write all | Read and write all | No access |
| `outcome` | Read and write all | Read `doctor = $me`. Write | Read all. `reason` is hidden |

**Two roles give two reaches.** A clinic with one doctor maps that doctor to `doctor`. A clinic where each doctor sees only their own patients maps each doctor to `doctor_own`. The grammar of C8a holds both (`studio_access.py`). `history`, `media_set` and `addendum` have no `doctor` field, so `doctor_own` reads all of them. A write has no row rule in v1, so the door refuses a write that the role does not hold, and nothing more.

**A `clinical` object drops the owner pass (owner decision, 2026-11-30, task 4465).** C8a lets the owner of a package pass every row rule (`studio_access.py`, `scope_for`). That rule stays for every other object. For a `clinical` object, the owner reads a record only through a mapped role. The owner still edits the package. So an admin or a front desk member who installs the package reads no patient note.

FO-63 adds the rule to `scope_for`, beside the `clinical` key. K9a still installs the sample package as the sample doctor.

**The door holds the roles.** The one reader and the one writer apply the rules (C8a). The door resolves the roles of the member at each call (C8b). No role comes from a request body. `routes/studio/files.py` builds a `Viewer` with no roles today, so C8b (FO-9) also passes the roles there.

#### 19.11.4 Restricted files

A file of `media_set.files` is a restricted file (FO-G1, FO-10, task 4431).

1. **Encrypted at rest.** The bytes are encrypted with the per-org key of C9 before they reach the store. This rule covers the original and each copy.
2. **The original stays at full resolution** (D241.7). FO-67 (task 4481) removes GPS and the other location tags with no new encode. The display copy is the D24a capture, 2048 px on its long side. It is encrypted too.
3. **Only the door serves a file.** The serve route of migration 523 (`GET /studio/packages/{id}/objects/{name}/records/{rid}/files/{fid}`, `routes/studio/files.py`) checks the role of the viewer. No file has a public link, and no thumbnail skips the door.
4. **No file reaches a model,** an embed, a search index or a log.
5. **Each serve writes a read audit row** (§19.11.5).
6. **The upload.** The render of D13c and the picture of a product (OI-6b-5a) call `files_store.put_file` today. Both are dark. FO-10 and FO-67 depend on D13c.
7. **The store today.** `studio_record_files` keeps the bytes in a BYTEA column (`infra/postgres/523_studio_record_files.sql`, `gateway/studio/files_store.py`). It takes PDF, PNG and JPEG only, with a cap of 10,000,000 bytes. A CHECK holds `size_bytes = octet_length(content)`.
8. **FO-10 encrypts in that store.** It does not wait for task 701. Ciphertext is longer than the plain file, so the CHECK must change. In an expand step (R6), `size_bytes` keeps the plain size. A new nullable column keeps the stored size. The cap stays on the plain size.
9. **The move.** Task 701 (MT-1g) moves files to the one object store (`acb_common/object_store.py`, D108). No slice of MT-1g names `studio_record_files` yet. FO-10 adds that row to MT-1g in `saas_multitenancy.md`. The move keeps the ciphertext. After the move, the largest file follows the plan of the seat (PLN-14).
10. **The purge keeps the files.** A member purge keeps the clinic records and their files (FO-11, task 4432).

**STU-FILE (task 5760), on items 7 to 9.** Under D108 the bytes are in the object store, so FO-10 encrypts before the put (`ai_studio_rows/STU-FILE.md`).

#### 19.11.5 The read audit

C9 writes one audit row for each read of a restricted field, with no value (FO-8, task 1417). The clinic needs four more facts. The C9 row holds the first three (`ai_studio_rows/C9.md`), and K9a builds the fourth.

1. **The row names the path.** It is one of `card`, `file`, `export` or `copy`. A copy row also names the task of the request.
2. **A file serve writes a row,** as a field read does.
3. **The audit has no delete path.** Retention (C10b, C25) never deletes an audit row before its record.
4. **A doctor sees the reads of a record.** The record page shows "Who opened this record" to the two doctor roles. Each line gives the member, the time and the path. Nobody else sees the list.

C9 owns the table and its writer. This section adds no second audit store.

#### 19.11.6 Sign, lock and addenda

1. **A note starts as a draft.** A doctor edits it freely, and record history (C4a-1) keeps each change.
2. **A doctor signs the note** (FO-14, task 4467). One dialog states the meaning of the signature, and the doctor confirms it. The sign-off fills the four sign-off fields. `content_sha256` is the SHA-256 hash of the note fields in a fixed order. The board audit dropped J8 under D206.4, so this dialog replaces the second sign-in of J8 for now.
3. **A signed note locks** (C17, FO-13, task 4466). The store refuses an edit and names the lock. It refuses a delete of a signed note too.
4. **A change after the sign is an addendum** (FO-15, task 4433). It links to the note. It has its own author, time, sign-off and hash. It never changes the note. A signed addendum locks too.
5. **The outcome does not lock.** Record history keeps each change to it.
6. **An AI draft stays a suggestion** (C21). It becomes the note only when a doctor accepts it and signs.

#### 19.11.7 The patient copy and the FHIR export

**The law.** IMC Regulations 2002, 1.3.2: a copy within 72 hours of a request (`front_office_apps.md` §7). FO-16 (task 4434) builds this.

1. **A request makes a task.** A request by the patient makes a task in the one task store, for the holders of the `front_desk` role. It is due 72 hours after the request.
2. **A named staff member approves the export.** The export is the one exception to "left out of exports" of C9. Only this path exports a restricted value, and each export writes a `copy` audit row.
3. **The copy has three parts.** A PDF, a FHIR bundle for each consultation, and the original files.
4. **The PDF.** The record layout of `render_pdf` (D13a) prints the fields of each record. That layout prints no photo.
5. **The original files.** They go beside the PDF, at full resolution and with no GPS (FO-67).
6. **The FHIR bundle.** `acb_common/studio_fhir.py` (I6) builds one bundle for each consultation, because `export_visit` builds one Encounter for each call. Today I6 maps four resources: Patient, Encounter, Observation and Condition. FO-16 binds the contact to Patient, and the intake with its outcome to Encounter. Each note field becomes an Observation with a fixed code. `consult_note.diagnosis` (coded) becomes a Condition. The text of `history` stays in the PDF only.
7. **Consent.** `export_visit` exports nothing without a live consent row of the purpose `fhir_export`. The request of the patient writes that row in the one consent store (O16). With no request, nothing leaves.
8. **The residency guard runs first.** Each outbound path calls `require_path` of `acb_common/studio_residency.py` (J10, FO-12).
9. **Delivery.** In Rung 3, staff download the copy. A send to the patient goes through O4 or O9. The first live send to a real person is an owner act.

#### 19.11.8 The hold-out (FO-63)

Until a path binds the row rules, a `clinical` object gives no hit on that path (FO-63, task 4477). FO-63 also refuses a manifest that opens a `clinical` object to a path before its lift. It removes the owner pass on a `clinical` object too (§19.11.3).

| Path | The code on `main` | Today | Lifted by |
|---|---|---|---|
| Studio search: `search_company` and chat retrieval | The `studio` source of `retrieval/sources.py`, through `gateway/studio/search.py` | It reads through `query_records` with a `Viewer`, so C8a binds. It reads only the objects of `shell.search`. The K9a manifest names no object there | FO-64 (C8c, task 4478) |
| The command bar | `routes/shell/search.py` | `BAR_APPS` holds no `studio` key, so no Studio record shows | FO-64 (C8c, task 4478) |
| The MCP edge | `search_company` and `get_entity` of the edge, through `agent_oauth.search_apps_open` and the retrieval registry. The app door (`agent_oauth.door_apps`) serves `app_manifests.APPS` only, and no Studio package | It reaches Studio records only through Studio search | FO-66 (C8e, task 4480) |
| The chat runs an app action | D238.5 (task 3762) | Not built. The record package declares no `skill` | No lift planned. A later row decides it |
| A workflow step | The action door in `routes/studio/invoke.py`, and the `studio_write` node (U9) | Open | FO-65 (C8d, task 4479) |
| A record trigger | `RECORD_EVENT_TYPES` in `routes/studio/invoke.py` | Open | FO-65 (C8d, task 4479) |
| A timer | `due_timer_records` in `gateway/studio/objects_store.py` | Open | FO-65 (C8d, task 4479) |

`front_office_apps.md` §10 names `routes/workflows/scheduler.py` for the timer. The function is in `gateway/studio/objects_store.py`, and FO-63 reads it there.

**After a lift,** C9 still binds. A model sees `[restricted]`, and the AI reads a field only after an admin opened it (D174.6).

#### 19.11.9 Settings, not code

The law sets values, and the code reads them as settings (`front_office_apps.md` §7).

| Setting | Default | Owner of the mechanism |
|---|---|---|
| The people or groups of each role | None. The install asks | C8b |
| The reach of a doctor | The role that the install maps: `doctor` or `doctor_own` | §19.11.3 |
| The consent text versions | None. A lawyer writes them | O16, CRM-M11 |
| The retention period | Keep. No sweep deletes a clinic record | C10b, C25 |
| The minimum period | 3 years (IMC 1.3.1) | C25 |
| The fields open to the AI | None (D174.6) | C9 |
| Who answers a copy request | The `front_desk` role | §19.11.7 |

#### 19.11.10 Shell manifest (R9)

The "Patient records" app is an installed Studio package. It joins the one shell through its manifest keys (`studio_manifest.schema.json`) and the per-org entry of H1 (§4, `navigation_shell.md` §5, D89).

| Field | Value |
|---|---|
| `purpose` (the blurb) | "Patient history, photos, notes and outcomes" |
| `team` | Not set. The sidebar entry shows only to a member who holds a role |
| `shell.jobs` | `{verb: "New intake", view: "intake_form"}` and `{verb: "New note", view: "note_form"}`. Each view is a form view of the package |
| `shell.search` | Empty. The hold-out keeps each `clinical` object out until FO-64 |
| `shell.needs` | `{object: "consult_note", where: {"state": "draft"}}`, for the doctor roles |
| Copy requests | Tasks of the task store. They show in "Needs you" through the task store, not through this manifest |
| `cards` | None in v1 |
| `agent` and `skill` | None. The one assistant serves it, and it sees `[restricted]` |
| Its own palette, bell, rail or ⌘K handler | None. `src/lib/shell/seams.test.ts` holds this |
| The gate | An org that `STUDIO_ORGS` lists, and the feature of the install (H1) |

#### 19.11.11 Slices, rungs and fences

**New row K9a (Rung 2, task 4516).** It writes the "Patient records" package of §19.11.2 and §19.11.3, the "Who opened this record" view of §19.11.5, and a sample seed. The demo org comes from the first BK slice (FO-2).

**The seed runs on the dev stack (`scripts/dev_up.sh`) and in tests only.** A seed in a production org is a production act. So are the flips of `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and `PACKAGE_HOST_ORGS` for the demo org. Each one needs the owner or a dated grant (`CLAUDE.md` §3a).

K9 itself stays the full template, and FO-21 (task 4438) lists it on Rung 4.

| Row | Rung | What | Task | Depends on |
|---|---|---|---|---|
| FO-8 | 2 | C9: sensitivity, encryption, the read audit with its path, `[restricted]` | 1417 | none |
| FO-9 | 2 | C8b: the role map at install, also in `routes/studio/files.py` | 1416 | J2 (task 1200) |
| FO-10 | 2 | Restricted files, and the CHECK change of migration 523 | 4431 | FO-8, D13c |
| FO-11 | 2 | The purge keeps the records and their files | 4432 | FO-2, FO-10 |
| FO-12 | 2 | J10: the residency guard on each outbound path | 2408 | FO-8 |
| FO-63 | 2 | The hold-out, the `clinical` key, and no owner pass on a `clinical` object | 4477 | FO-7 |
| **K9a** | 2 | The record package, the audit view and a sample seed | 4516 | FO-8, FO-9, FO-63, O5 (task 1510), FO-2 (the demo org) |
| FO-13 | 3 | C17: the version lock | 4466 | C4a-1 |
| FO-14 | 3 | The sign-off of a note | 4467 | FO-13 |
| FO-15 | 3 | Addenda | 4433 | FO-14 |
| FO-16 | 3 | The patient copy and the FHIR export | 4434 | FO-8, FO-9, FO-67, D13a, I6, O16 and CRM-M11 (task 1439), K9a |
| FO-67 | 3 | Media originals | 4481 | Task 701, FO-10, D13c |
| FO-64 | 4 | C8c: search binds the row rules | 4478 | C5, FO-9, FO-63 |
| FO-66 | 4 | C8e: the MCP edge binds the row rules | 4480 | FO-9, MCP-P2, FO-63 |
| FO-65 | 5 | C8d: workflows bind the row rules | 4479 | FO-57, FO-9, FO-63 |
| FO-21 | 4 | The apps in the App Store | 4438 | FO-7 to FO-16, FO-18 |

**The demos (R10).** Rung 2 (task 4457): the doctor and one named staff member open the history and photos of a sample patient. A third member cannot. The third member finds nothing in search or in chat, and each read shows in the audit.

Rung 3 (task 4458): the doctor signs a note, and a change shows as an addendum. The copy downloads as a PDF, the FHIR bundles and the original photos.

**Verification of K9a.** Start the R8 database first, or the R8 files skip and the run still shows green:

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 600 uv run pytest tests/unit/test_studio_clinic_record_r8.py tests/unit/test_studio_row_rules_r8.py -q
```

Each other row runs the command of its own row (`front_office_apps.md` §10a).

**Fences (R7).**

| Rule | Fence |
|---|---|
| The record package passes the manifest checks. Each object is `clinical`, and no hot field is restricted. Each role reads what §19.11.3 says | `tests/unit/test_studio_clinic_record_r8.py` (planned, K9a) |
| No delegated write sets a prescription. A `studio_write` node, a run with no viewer (B6) and a chat action (D238.5) each get a refusal on a write to `consult_note.prescription`. A path that is not built yet adds its case when it lands | `test_no_delegated_write_reaches_a_prescription` in `tests/unit/test_studio_clinic_record_r8.py` (planned, K9a) |
| A member in no mapped role reads no clinic record | `tests/unit/test_studio_row_rules_r8.py` with the C8b cases (FO-9) |
| A restricted file is never stored in clear, and each serve writes an audit row | `tests/unit/test_restricted_record_files_r8.py` (planned, FO-10) |
| A clinic object gives no hit on a path of §19.11.8 before its lift | `tests/unit/test_clinic_objects_held_out_r8.py` (planned, FO-63) |
| The owner of a package reads no record of a `clinical` object through the owner pass. The owner reads it only through a mapped role | `test_the_owner_gets_no_pass_on_a_clinical_object` in `tests/unit/test_studio_row_rules_r8.py` (planned, FO-63) |
| A signed note never changes, and an addendum links to it | `tests/unit/test_studio_signoff_r8.py`, `tests/unit/test_studio_addenda_r8.py` (planned, FO-14, FO-15) |
| An export of a restricted value goes only through the copy path, with an audit row | `tests/unit/test_patient_copy_export_r8.py` (planned, FO-16) |
| No app adds a byte store | Advisory. The reviewer of each slice checks it (`front_office_apps.md` §9) |

---

## 20. Apps for the outside world, and apps over any system

The owner asked on 2026-11-03 for full apps that extend Metorite from inside Metorite. Such an app joins user and access management and the other apps, and serves people outside the org. Three examples set the bar:

1. **A hospital.** A patient messages a WhatsApp number. The app collects the details, books a slot, sends a Razorpay link, and confirms after the payment.
2. **An event.** A visitor fills a form on a tablet at a stall. The lead goes into a campaign of the CRM app.
3. **Any outside system.** An org connects Salesforce, Odoo or any API. It gets a full app around that system, with no screen made in advance.

All data that these apps collect must also reach the wider AI of Metorite, so that Mira can answer questions and find insights on it. This section maps each need onto what exists on `origin/main` (read at `12d930cac`), names each gap, and adds the slices of Group O (§14).

### 20.1 What exists, and what does not

The facts below came from a full read of the code on 2026-11-03.

| Area | What exists | What is missing for these apps |
|---|---|---|
| **WhatsApp** | Meta posts to `POST /whatsapp/webhook`. The route splits the batch by `phone_number_id`, finds the org with the SECURITY DEFINER function of migration 230, and binds the tenant. Sends go through the `cloud_api` provider, and a template is used outside the 24-hour window | Each number belongs to **one member** (`wa_accounts.user_id`). The bot answers only a phone linked to a member, and an unknown phone gets a fixed reply. No workflow event for a message, no conversation state, and no unattended send to a person outside the org |
| **Public routes** | `PUBLIC_ROUTES` (`gateway/main.py`) holds only machine endpoints, and each one carries its own auth. CRM-M10 already specifies a public form door | No public form, kiosk, signed link or captcha. Every rate limiter runs in one process. Three specs decline anonymous links |
| **Payments** | Razorpay code serves Metorite's own seat billing only (`customer_console/payments.py`), and it is dark | No payment account of an org, no payment link, no payment event |
| **Inbound events** | `/workflows/hooks/{token}` and the event bus (`emit_event`, `dispatch_event`) with the `pm.*`, Zoho and Gmail topics | The hook reads FORCE RLS tables with no tenant, so it fails for a tenant (H-328). No event for WhatsApp, CRM, Calendar, forms or Studio records |
| **Connections** | `integration_connections` (FORCE RLS, encrypted secrets, one reader in `connections/store.py`). MCP servers over HTTP. A custom API definition table | No OpenAPI import, and no native Salesforce, Odoo or HubSpot connector. Nothing reads the stored custom API keys |
| **CRM** | Leads, contacts, companies, deals and generic modules, with full writes in Native mode | No campaigns (CRM-M8), no public forms (CRM-M10, owner-gated by OPEN-1), and no consent record (CRM-M11). A Mirror org refuses a create |
| **Calendar** | The CE-4 event store, dark behind `CALENDAR_EVENTS` | No bookable slots, no resources, no availability, and no Google or Outlook sync yet |
| **AI over data** | One search seam (`retrieval/sources.py`). A new source is one `Source` row. The knowledge graph of D128 | C5a searches records lexically at query time. C5b (vectors) is open. No "ask my app data" path, and no scheduled insight |
| **Identity** | Members, roles, groups and the grant grammar (`org`, `group:<slug>`, an email). The one entitlement intersect | No identity for a person outside the org. Outside people exist only as rows of each app: `crm_contacts`, `wa_contacts` and `email_contacts` |
| **Outbound** | The Action Broker runs each outward write, with approval where needed | Mail leaves only from a member's own mailbox. No SMS provider. No workflow step sends to a person outside the org |

**An app builds no inbox, calendar or payment system of its own (D202, the clinic study of task 2327).** A clinic app uses the WhatsApp number of the org (O6) and its shared mailbox (task 733). It also uses the Calendar door (O11) and its own Razorpay account (O10). The study found three gaps, and O17, O18 and O19 close them. They are email as a channel, a policy for automatic replies, and conversation threads on the record timeline. O20 adds one team inbox over the same seams.

### 20.2 How an app joins the rest of Metorite

An app is a package (WS-PKG, D147). It joins each system through the seam that the system already owns. It never gets a second user list, a second permission model or a second search.

| Concern | The seam | Slice |
|---|---|---|
| Sign-in and seats | The one member session. A Studio app has no login of its own | None |
| Who may build and publish | `feature:studio` and `studio:publish` through the one entitlement seam. Answered (STU-Q4 and STU-Q4b, D180): each member builds and publishes for themselves, and `studio:publish` gates the share to others | J1 (J1-1 built, J1-2 built, J1-3 built dark behind `WORKFLOW_STUDIO_GATE_ORGS`) |
| Who may use an app, and which records | App roles bind to members and groups through the one grant grammar (`org`, `group:<slug>`, an email). Admins manage people and groups in Settings, as today. Row rules such as `owner = $me` | C8, J2 |
| Sensitive fields | Restricted fields are encrypted, never embedded, and never sent to a model | C9 |
| The sidebar, ⌘K, the bell, Home and settings | The WS-PKG contribution points `nav`, `jobs`, `needs`, `cards` and `settings`, read from one run-time registry | PKG-6, PKG-8 |
| Chat | Each action is a chat tool, and a form works in chat | F10, F3, F5 |
| Search and the wider AI | One `Source` for Studio records, vectors in `studio_record_vectors`, aggregates for numbers | C5, C2b, O14 |
| Other apps' data | A relation field stores an id. Reads and writes go through each app's door, as the viewer | MCP-P2a, MCP-P2b, MCP-P4, I4 |
| Outside agents | A published app's actions join the D136 door | B3 |
| Outside systems | A package names its connections. Credentials stay in `integration_connections` | I1, I2, B1b, O12 |
| Audit, kill switch and cost | `app_audit`, a pause that stops actions within 10 s, credit caps and `usage_event` | J3, PKG-9 |

So an app looks and acts like a built-in app. It uses the one renderer and the one look. It shows in the same sidebar, palette, bell and Home. Mira can use it from chat, and outside agents can reach it over the MCP. Each action runs as the viewer.

### 20.3 Three audiences

| Audience | Who | Identity | What they reach |
|---|---|---|---|
| **Members** | The org's own people, in the shell | The member session | The app's views and actions, as the viewer (C8) |
| **Guests** | A person on a public link, a QR code or a kiosk | None, or the token of a signed link | Only the actions that the surface declares (O2) |
| **Contacts** | A person on a channel: WhatsApp, mail or SMS | A CRM contact, found by phone or email (O5) | Only the steps of the flow (O8), and their own records through a signed link (O4) |

**A guest or a contact is never a member.** They get no session and take no seat. They never see the shell, and they never read a record that the surface or the flow does not give them. Each act of a guest or a contact runs as the install's service identity (B6), limited to the declared actions. The audit names the surface or the flow as the actor.

**Only an org-scope install may face the outside.** A private app or a group app cannot hold a surface or a channel, because WS-PKG §6.1 limits who can see it. An admin turns on each surface and each channel, and can pause it in one step.

### 20.4 Direct acts and delegated acts (a correction to B2c)

The B2c row said that every class B or C action runs only after the member's card. Read as written, a member's own Save in an app's own form would raise a card. Built-in apps do not work that way. In Projects, a member's own edit saves at once, and only a write that Mira proposes waits on a card.

- **A direct act** is a member's own click in the app's screen: Save, a board move, Delete. The click is the approval. A delete asks in the page first. **B2c-1** opens these writes, and it does not wait on MCP-P1b.
- **A delegated act** is a write that Mira, a workflow, a skill or an outside agent starts. It waits on the member's card, through the one approval store of MCP-P1b-1. **B2c-2** opens these writes.

The door must know which kind of caller it serves. A header that any caller can set does not prove it. Two internal tokens cannot do it either. The orchestrator runs inside the gateway process, and every caller holds the same `GATEWAY_INTERNAL_TOKEN`.

B2c-1 uses a signed proof instead. The workbench BFF signs the header `X-Studio-Direct` under a second key, `STUDIO_DIRECT_KEY`, that only the workbench env file and the gateway env file hold. The gateway checks it before it reads the body, and it treats the call as direct only for a member session with no agent scope. A missing or bad proof gives the same 403 `approval_required` as a delegated call. A fence holds that only the proof module and the settings read the key, and that no other code names the header.

### 20.5 The new building blocks (Group O)

Each block reuses the seam that exists, and §14 Group O holds the rows.

1. **One public door (O1).** CRM-M10 already specifies it, and this section adopts that design for every public surface. An opaque token leads to a SECURITY DEFINER lookup, then `tenant_session(org)`. The door sits on its own host with no cookies, and the browser never names the org. It uses a shared rate limiter in Redis, through the prefix wrapper. It also uses a bot trap, an optional captcha, size caps and a flat 404 for any bad token. **CRM forms and Studio surfaces are two users of one door,** and neither one builds a second door.
2. **Surfaces in the manifest (O2).** `surfaces: [{id, kind, view, audience, actions, closes_at?}]`. The kind is a form, a page or a lookup. The audience is `public`, `link` or `kiosk`. It is a new WS-PKG point, `surfaces`, with one owner for each surface id. A submission can land in a state such as `new`, so that a member reviews it.
3. **Kiosk devices (O3).** An admin pairs a tablet with a QR code. The device holds a revocable token for one surface. It shows the surface full screen with no shell, and it clears after each visitor and after an idle time. It takes no seat.
4. **Signed record links (O4).** A link to one record, or to the records of one contact, for "see your booking", "pay" or "cancel". It has one purpose and an expiry. The link holds no org name and no record id in plain text.
5. **Outside people (O5).** `crm_contacts` is the one store for each person outside the org: a patient, a visitor, a customer. A Studio `relation` field can point at a CRM contact. Consent is the record of CRM-M11. A contact found by phone or email is reused, never copied.
6. **Org channel numbers (O6).** An org owns a WhatsApp number that answers outside people. The member numbers of today stay. A package claims a number and an entry keyword through a new WS-PKG point, `channels`. Each pair has one owner. It reuses the webhook split and the SECURITY DEFINER lookup of migration 230.
   - **Amended 2026-11-30 (`whatsapp_bots.md` §7.2).** A route claims the number and a purpose, and one route holds each keyword.
7. **Channel events and conversation runs (O7).** An inbound message on an org number starts each published `channel.message` workflow of the org, with ids only. A conversation run on the workflow engine keeps its state for each chat and each flow. The state is the step, the values so far and a timeout. `whatsapp_bots.md` §14.3 WB-46 holds the design.
8. **Conversation steps (O8).** These are workflow nodes:
   - **Ask:** a field type from `studio_fields`, with the same checks.
   - **Choose:** WhatsApp lists and buttons.
   - **Form:** a WhatsApp Flow.
   - **AI step:** Mira with only the flow's skill and actions. She reads free text such as "a skin doctor on Friday evening" and fills fields. She never acts outside the flow.
   - **Call an action, wait, hand off and end.** A run can wait for a payment or a person, and a hand-off becomes a task for the purpose team (amended 2026-11-30, `whatsapp_bots.md` §9.2).
   - Inside the 24-hour window a reply is free text. Outside it, a reply is an approved template.
9. **Sends to outside people (O9).** The Action Broker gets three handlers: a WhatsApp template, a mail from an org sender, and an SMS. STU-Q13 and STU-Q20 decide the senders.
   - A send that the manifest declares is approved once, by an admin at publish (D131, STU-Q17). An example is the booking confirmation to that booking's contact.
   - Each other send asks.
   - Each send path checks the suppression list of CRM-M11, and honours opt-out and quiet hours.
10. **Payments (O10).** An org connects its own payment account (Razorpay first) as a row of `integration_connections`.
    - The actions are `payments.create_link` (class B), `payments.get` (class A) and `payments.refund` (class C, always a card).
    - A signed webhook of the provider emits `payment.paid` or `payment.failed`.
    - Metorite never holds money. It never reuses the Customer Console seam, because that seam writes Metorite entitlements.
11. **Bookings (O11).** A pattern, a `slots` block and a template:
    - Resources and their schedules, with the slots computed on read.
    - A hold with an expiry (C6 and an E3 schedule), and no double booking (a C1b `unique` rule on the resource and the start).
    - The booking goes on the member's calendar through the Calendar door (CE-4, MCP-P4).
    - A reminder goes to the member (WS-66) and to the contact (O9).
12. **Apps over any outside system (O12):**
    - **An OpenAPI import.** It grows `custom_api_definitions` into a connection with actions. A GET is class A, another verb is class B, and a DELETE is class C, and an admin may raise a class.
    - **Each call** goes through `outbound_guard.py` with the stored credentials of `connections/store.py`. It has a size cap, and every value carries the untrusted mark (#1444).
    - **A remote object.** An object with `source: {connection, list, get, create?, update?}`. Blocks, the door and F10 treat it as an object, with no local rows.
    - **A mirror.** A scheduled sync of a remote object into the store, with a cursor and a cap, so that search and the AI see it (C5).
    - **The generator.** I2 builds the app from the tool list, and B1b covers an MCP server.
13. **Inbound events for each connection (O13).** `/workflows/hooks` grows into one inbound route for each connection, which binds the tenant (after H-328). Provider events reach a trigger through it, for example Razorpay, Salesforce, Odoo and Shopify.
14. **Insights over app data (O14).** A scheduled insight run for each package (B6) reads aggregates (C2b) and searches (C5). It writes a Home card or a bell item through the WS-PKG points `cards` and `needs`.
    - It never reads a restricted field (C9), and a credit cap binds it (J3).
    - In chat, Mira answers "how did no-shows change this month" with the same tools (F10).

### 20.6 The three examples, mapped

**The hospital: booking by WhatsApp, with payment.**

| Step | What happens | Blocks | State |
|---|---|---|---|
| 1 | A patient messages the hospital number | An org number (O6), a channel event (O7) | New |
| 2 | The flow finds or makes the patient, and asks for consent | A CRM contact (O5), consent (CRM-M11) | New, owner-gated |
| 3 | "Which doctor and which day?" The AI step reads the answer | Conversation steps (O8), objects (C1) | New |
| 4 | The flow offers free slots as a list, and holds one | Bookings (O11), state machine (C6), `unique` (C1b) | Partly built |
| 5 | The flow sends a Razorpay link, and waits | Payments (O10), a wait step (O8) | New, owner-gated |
| 6 | The payment event confirms the booking, and a template confirms to the patient | The provider webhook (O13), sends (O9) | New |
| 7 | The booking is on the doctor's calendar, with a reminder the day before | The Calendar door (CE-4, MCP-P4), WS-66 | Partly built |
| 8 | The front desk sees the day's board, and Mira answers "who did not show this week" | Board (D3), table (D2), F10, aggregates (C2b), insights (O14) | Partly built |
| 9 | Clinical notes stay restricted, and no model reads them | C9, STU-Q21 | Planned |

**The event: a kiosk form into a CRM campaign.**

| Step | What happens | Blocks | State |
|---|---|---|---|
| 1 | A member makes the form in chat, with a live preview | The builder (G1, G2), the Form block (D2a) | Built |
| 2 | An admin turns the surface on and pairs a tablet | Surfaces (O2), kiosk devices (O3) | New (STU-Q16 decided, D174.1) |
| 3 | A visitor fills the form and the screen clears | The public door (O1) | New |
| 4 | The lead joins the campaign, and a duplicate links to the existing person | CRM campaigns (CRM-M8), the CRM door (MCP-P2b), contacts (O5) | Planned |
| 5 | A thank-you mail goes out, with an unsubscribe link | Sends (O9), CRM-M11, CRM-M12 | New, owner-gated |
| 6 | Sales sees the leads in the CRM app, and Mira summarises the day | The CRM app as it is, C5, O14 | Partly built |

**Any outside system: an app around Odoo or Salesforce.**

| Step | What happens | Blocks | State |
|---|---|---|---|
| 1 | An admin connects the system: an MCP server, or an OpenAPI document with a key | Connections, B1b, OpenAPI import (O12) | Partly built |
| 2 | Studio reads the tools and proposes a list, a detail and a form for each object | The generator (I2), remote objects (O12) | Planned |
| 3 | Members open "Odoo stock" in the sidebar and approve stock orders on a card | PKG-8, B2c-2, the approval store (MCP-P1b-1) | Planned |
| 4 | A mirror keeps a copy in the store, so search and Mira see it | The mirror (O12), C5 | New |
| 5 | Odoo events start workflows | Inbound events for each connection (O13) | New |

### 20.7 Use cases by kind of organisation

These are the apps an org will ask for first. Each row names its audiences and the Group O blocks it needs beyond Stages 2 and 3.

| Org | App | Audiences | Group O blocks |
|---|---|---|---|
| Hospital or clinic | WhatsApp booking with payment, intake form, report link | Contacts, guests, members | O1 to O11 |
| Diagnostic lab | Home sample pickup booking, report by signed link | Contacts, guests | O4 to O11 |
| Event or expo | Kiosk lead capture into a campaign, check-in by QR, session feedback | Guests, members | O1 to O5, O9 |
| Real estate | Lead qualification on WhatsApp, site-visit booking, token payment | Contacts | O5 to O11 |
| School or coaching | Admission enquiry form, fee payment links, parent updates | Guests, contacts | O1, O2, O4 to O10 |
| Hardware maker | Public warranty registration, service tickets by WhatsApp, install scheduling, spare-part orders with payment | Guests, contacts, members | O1 to O11 |
| D2C retail | Order status on WhatsApp over Shopify, returns form, COD confirmation | Contacts, guests | O1, O2, O5 to O9, O12, O13 |
| Restaurant or hotel | Table booking, feedback kiosk, banquet enquiry | Guests, contacts | O1 to O3, O5 to O11 |
| Salon or gym | Bookings, memberships, renewal reminders with payment links | Contacts | O5 to O11 |
| Field service | Technician jobs on the phone, customer sign-off by signed link | Members, guests | O4, O9 |
| NGO | Donations with receipts, volunteer sign-up | Guests | O1, O2, O9, O10 |
| Hiring | Public job application, interview booking (beside the HRMS of §19.8) | Guests, contacts | O1, O2, O5, O9, O11 |
| Finance team | Invoice reminders with payment links on WhatsApp | Contacts | O5, O6, O9, O10 |
| Logistics | Delivery proof by drivers, a tracking link for the customer | Members, guests | O4, O9 |
| CA or law firm | Client intake, document collection by signed link, a compliance calendar | Guests, contacts | O1, O2, O4, O9 |
| Any org on Odoo, Salesforce, Tally or HubSpot | A screen and a chat over the system of record | Members | O12, O13 |

### 20.8 Order

Group O starts after Stage 2 delivers its first apps (A5, B2c-1, D2b, D11b, PKG-8, F10). The waves follow the examples:

1. **Public forms and kiosks:** O1, O2, O3, O4 and O5, with CRM-M8 and CRM-M11. This is the event example, after STU-Q16.
2. **WhatsApp flows:** O6, O7, O8 and O9. O7 is WB-46a and WB-46b (`whatsapp_bots.md` §14.3).
3. **Money and bookings:** O10, O11 and O13. This is the hospital example, after STU-Q18.
4. **Any outside system:** O12, with I1, I2 and B1b.
5. **Insights:** O14, with C5 and C2b.

Each wave ships dark and needs an admin to turn on each surface or channel.

---

## 21. Built-in skills (SKL)

> **Status:** 📝 **PROPOSED (task 4730, SKL-0, owner ask 2026-12-01).** A plan only. Nothing is built. Each row has a Backlog task, 4750 to 4770.

**The question.** Which built-in Studio skills does the AI chat need for business and engineering work? This section answers it. It lists what we read, ranks a plan of skills, and names the gates.

**The rule.** A built-in skill is a first-party Studio skill of shape S0 (§3.5). Metorite writes it, and a company does not. At run time it is one WS-67 tool pack, and `tool_packs.choose` loads it only on a turn that needs it. It adds no second registry.

The built-in tool families of `skills_registry.md` stay tools, and the admin page calls them "Built-in tools" (D238.4). The word "skill" in the UI means a Studio skill only. The output of a skill goes to a card, the artifact kit (`acb_skills/artifact_kit.py`) or the one file builder (`make_document`). A skill never returns an HTML page.

### 21.1 What we learned

We read two public collections on 2026-12-01: the Claude Code system prompts (Piebald-AI) and the Anthropic skills repository. We read each file as data. The token counts are estimates (characters divided by 4).

| Source | Skill | What it teaches | Fits cards? |
|---|---|---|---|
| Claude Code | artifact diagramming (about 1.1k tokens) | Draw the mechanism, not its name. Label each arrow. One figure, one claim. Theme with the current colour. | Partly. The rules fit, and the inline SVG does not. A diagram card takes nodes and edges. |
| Claude Code | artifact design: page contract and direction cards (about 3k tokens) | A page skeleton, a CDN allow-list, theme tokens, and a pool of font and colour directions | No. We have one look (DESIGN_SYSTEM). Only the light and dark rule carries over. |
| Claude Code | data visualization (trigger text only, 0.4k) | A form heuristic, one palette, light and dark, stat tiles | Yes. A chart card takes the palette rule. |
| Claude Code | code review: angles and severity (about 0.7k) | Angles: line scan, removed behaviour, cross-file trace. Three severities, then a two-sentence summary with "Fix:". | Yes. A findings card ranked by severity. |
| Claude Code | debugging (about 0.5k) | Turn on the debug log, reproduce, read the log | Partly. It debugs Claude Code itself. The method (reproduce, then read the log) carries over. |
| Claude Code | security review command (about 2.7k) | Find vulnerabilities a person can exploit, with a confidence bar and exclusions | Yes. A findings card. |
| Anthropic | docx (about 1.9k) | Build a Word file in code, edit its XML, keep tracked changes | Partly. The file goes through `make_document`, and the card shows it. |
| Anthropic | xlsx (about 2.4k) | Formulas, not values. Recalculate. Check for errors. Financial model colours. | Partly. DOC-6 builds the file. The formula rules fit. |
| Anthropic | pptx (about 7k) | Deck flow, a palette, layout, a QA pass on each slide | Partly. The deck goes through the one builder. The flow and QA rules fit. |
| Anthropic | pdf (about 2k) | Read, merge, split and fill PDF files in Python | Partly. `read_attachment` already reads a PDF. |
| Anthropic | doc co-authoring (about 4k) | Three stages: gather context, draft section by section, then test with a fresh reader | Yes. Each stage is a chat turn with a card. |
| Anthropic | internal comms (about 0.4k, plus examples) | Formats for 3P updates, newsletters, FAQ answers and incident reports | Yes. A card with the update text. |
| Anthropic | MCP builder (about 2.8k) | Plan tools from the API, build, test, then write evaluations | Partly. It needs the sandbox (`agent_sandbox.md`). |
| Anthropic | brand guidelines (about 0.6k) | One company's colours and fonts on every output | Yes, as a rule. The org brand kit (CON-3) replaces the hard-coded values. |
| Anthropic | canvas design (about 3k) | Art posters from a design philosophy | No. It is art, not business work. |

Deep research is not in the Anthropic repository. `web_research.md` already owns the research job. We did not read algorithmic art, Slack GIF, frontend design, web artifacts builder or theme factory. Their names show that they make pages or art, not business output.

**Three lessons.**

1. The method carries over, and the page mechanics do not. We keep each method in short instructions, and the card owns the look.
2. Each outside skill costs 1k to 7k tokens. A built-in skill keeps its instructions near 1.5k tokens, because the card and the builder carry the format.
3. The best skills end with a check: recalculate, QA each slide, test with a fresh reader. Each SKL row names its check in "done when".

### 21.2 The ranked plan

The rank follows the gratification ladder (D211): a low tier, a seam that exists, and a demo the owner can use. "Today" is what the chat does now, read from the code or a spec. "Unknown" means we did not find it. Context cost is an estimate of the instructions only.

| id | Skill | The member asks | Today, and what it adds | Seam | Tier | Context (est.) | Done when | Eval (prompt, then the expected shape) | Task |
|---|---|---|---|---|---|---|---|---|---|
| SKL-1 | Charts and dashboards | "Chart pipeline value by stage" | Today: a CRM bar chart and the report card. Adds: a form heuristic, one palette, light and dark, stat tiles, and number sense (`number_sense.md`). | chart card, report card | STANDARD | 1.2k | Each chart card names its form, uses the theme palette, and passes the number-sense check. | "Revenue by month this year" gives a line chart card. "Top 5 accounts by deal value" gives a sorted bar card. "How are we doing?" gives 3 stat tiles. | 4750 |
| SKL-2 | Diagrams | "Draw our order-to-cash process" | Today: unknown. §5 lists the process flow and mind map blocks. Adds: draw the mechanism, label each arrow, one claim. Covers architecture, process flow, org chart and decision tree. | process flow block, mind map block | STANDARD | 1k | A diagram card shows labelled edges and a one-line caption, in light and dark. | "Org chart of the sales team" gives a tree card from People. "Decision tree for refunds" gives a flow card with yes and no edges. | 4751 |
| SKL-3 | Documents | "Draft a proposal for Acme" | Today: `make_document` makes a report as a PDF. Adds: shapes for memo, proposal, SOP and contract draft, a reader check, and the brand kit. Word waits for DOC-2 and DOC-3 (`chat_parity.md` §6.6). | report card, `make_document`, CON-4 | STANDARD | 1.5k | A document card opens as a PDF with the org brand kit, and the reader check lists open points. | "Write an SOP for goods receipt" gives a report card with numbered steps. "A one-page memo on the price change" gives a memo card and a PDF. | 4752 |
| SKL-4 | Status and leadership updates | "Write my weekly update" | Today: the projects-reports pack reports on projects. Adds: the 3P format (progress, plans, problems) from real tasks. | projects-reports pack, update card | LOW | 0.6k | The update card cites each task it names, and the chat shows a draft only. | "Weekly update for the CEO" gives 3P sections with task links. "Incident summary for yesterday" gives an incident card. | 4753 |
| SKL-5 | Meeting notes and minutes | "Turn these notes into minutes" | Today: the notes pack saves a note. A minutes shape is unknown. Adds: decisions, owners and dates, and proposed tasks on a confirm card. | notes pack, task card | LOW | 0.7k | The minutes card lists decisions and actions, and each task waits for the member's confirm. | "Minutes from this transcript" gives decisions plus an action table. "Who owns what from today's call?" gives a task proposal card. | 4754 |
| SKL-6 | Spreadsheets | "Make a sheet of open deals with a weighted value" | Today: DOC-6 builds an Excel file from a CRM or Projects query. Adds: formulas, not values, a recalculation check, and a clean pass. Edit waits for DOC-3. | `make_document` spreadsheet | STANDARD | 1k | The file opens with live formulas and no error cell. | "Open deals with weighted value" gives an xlsx card with a formula column. "Clean this upload" gives a cleaned sheet and a change list. | 4755 |
| SKL-7 | Analysis over connected data | "Why did margin drop in March?" | Today: unknown beyond the CRM chart. Adds: narrow first (WS-48, `data_narrowing_pipeline.md`), the semantic model (`semantic_model.md`), and a number-sense check. | report card, connector reads | STANDARD | 1.5k | Each claim cites its query, and the totals reconcile. | "Margin by product, last quarter" gives a table and a finding. "Which customers pay late?" gives a ranked list with the rule used. | 4756 |
| SKL-8 | Deep research with citations | "Research the solar inverter market in India" | Today: web search and the reader, dark behind `WEB_RESEARCH_ORGS`. The research job is not built (WEB-11). Adds: a goal, a cap on rounds and cost, and a report with a citation on each claim. | `web_research.md` job, report card | HIGH (spends credits) | 1.2k | A confirm card shows the cost cap before the job starts, and each claim links a source. | "Compare 3 HRMS vendors for us" gives a cost card, then a report with sources. "Market size of X" gives figures with a citation each. | 4757 |
| SKL-9 | Slide decks | "Make a 6-slide deck from this report" | Today: `make_document` makes a deck as a PDF. Adds: deck flow, one idea per slide, a QA pass, and the brand kit. pptx waits for CON-5. | deck format, CON-4, CON-5 | STANDARD | 1.5k | The deck PDF passes the QA list on each slide and uses the brand kit. | "Board deck for Q3" gives a deck card. "Pitch for a new client" gives a deck with an agenda and a close. | 4758 |
| SKL-10 | Co-author a document, in my voice | "Help me write the spec for returns" | Today: unknown. Adds: three stages (context, section drafts, a fresh-reader test), and the member's voice from samples the member picks. Covers spec writing. | report card, Knowledge draft | STANDARD | 1.5k | Each stage ends with a card that the member approves, and the voice uses only samples the member chose. | "Co-write a policy on leave" gives a question card, then section drafts. "Write this in my style" asks for samples first. | 4759 |
| SKL-11 | Sales work | "Prep me for the call with Acme" | Today: the crm-records pack reads and writes records. Adds: account research, call prep, a follow-up draft and a proposal outline. | crm-records pack, mail draft card | STANDARD | 1k | The prep card cites the CRM record, and a follow-up stays a draft until the member sends it. | "Call prep for Acme" gives a brief card. "Follow up on yesterday's demo" gives a mail draft card. | 4760 |
| SKL-12 | Support work | "Triage today's tickets" | Today: unknown. Adds: triage by urgency, a reply draft, and a Knowledge article from a closed ticket. | ticket card, mail draft card, Knowledge draft | STANDARD | 1k | A reply waits for the member's send, and an article lands as a Knowledge draft. | "Triage my queue" gives a ranked list. "Make an article from ticket 123" gives a Knowledge draft card. | 4761 |
| SKL-13 | Contract summary with risk flags | "Summarize this NDA" | Today: `read_attachment` reads the text of a PDF or a docx. Adds: key terms, dates, money, and risk flags ranked by severity. It never gives legal advice. | report card | STANDARD | 1k | The card states that it is not legal advice, and each flag cites its clause. | "Summarize this MSA" gives terms plus flags. "Is this contract OK to sign?" gives flags and "ask your lawyer". | 4762 |
| SKL-14 | People work | "Write a job description for a QA lead" | Today: the people pack reads the people records. Adds: a job description, an interview kit, and a review summary. | people pack, report card | STANDARD | 0.8k | A review summary reads only the reviews that the member may read. | "JD for a QA lead" gives a JD card. "Interview kit for this JD" gives questions with a rubric. | 4763 |
| SKL-15 | Marketing copy | "Three LinkedIn posts for our launch" | Today: unknown. Adds: campaign copy, social posts and an SEO brief in the brand voice. Drafts only. | report card | LOW | 0.7k | The card holds drafts only, and nothing posts. | "SEO brief for our pricing page" gives a brief card. "Email copy for the sale" gives 2 variants. | 4764 |
| SKL-16 | Finance: invoices and reconciliation | "Match these invoices to the Tally ledger" | Today: no reconciliation. `operations_apps.md` plans a voucher export. Adds: invoice extraction, a match against Tally or Zoho Books, and GST notes. | attachment read, connector reads, table card | HIGH (money) | 1.2k | The match card shows each match and each gap, and no entry posts. | "Extract these 5 invoices" gives a table card with GSTIN and tax. "Reconcile March" gives matched, missing and mismatched rows. | 4765 |
| SKL-17 | Code review by angle | "Review PR 42" | Today: GitHub code search only (`github_integration.md`). Adds: review angles, ranking by severity, and a "Fix:" line for each finding. | GitHub connector, findings card | STANDARD (read only) | 1k | Each finding names the file and line, and posting a comment waits for a confirm. | "Review this PR for bugs" gives a ranked findings card. "Only the security angle" gives fewer findings, with a confidence each. | 4766 |
| SKL-18 | Incident triage from logs | "Why did checkout fail at 10:05?" | Today: unknown. Adds: reproduce, read the log window, give a timeline and the likely cause. | connector reads, timeline card | STANDARD | 0.8k | The card cites each log line it uses and marks a guess as a guess. | "Errors since the deploy" gives a grouped list. "Root cause of this stack trace" gives cause, evidence and the next check. | 4767 |
| SKL-19 | SQL and API queries | "Write a query for unpaid invoices over 60 days" | Today: `api_connections.md` is ACTIVE. Its build state is unknown. Adds: a read-only query over a connected source, with the query shown. | connector, table card | STANDARD (read only) | 0.8k | The card shows the query and its rows, and the skill refuses a write query. | "SQL for top customers" gives the query plus a table. "Delete old rows" gives a refusal card. | 4768 |
| SKL-20 | Security review | "Check this change for security holes" | Today: none found. Adds: exploitable findings only, a confidence bar, and a list of exclusions. | GitHub connector, findings card | STANDARD (read only) | 1.2k | Each finding names the attack path and the file, and the card hides findings under the confidence bar. | "Security review of PR 42" gives a findings card. "Is this endpoint safe?" gives findings or "none found". | 4769 |
| SKL-21 | MCP connector builder | "Connect our inventory API" | Today: the sandbox spec builds a user tool (`agent_sandbox.md`), and the Integrations catalog is dark (task 4698). Adds: plan tools from the API, build, test, and write evaluations. | sandbox, Integrations catalog | HIGH (writes code, touches secrets) | 2.5k | A built connector passes its evaluations in the sandbox, and an admin approves it before use. | "Make a connector for this OpenAPI file" gives a plan card, then a test report. | 4770 |

**Merged and dropped.**

- **Brand kit on every output** is not its own skill. It is a rule of SKL-1, SKL-2, SKL-3 and SKL-9, through CON-3 and CON-4 (`company_context.md` §16).
- **Writing in my voice** joins SKL-10. **Spec writing** joins SKL-10 too.
- **Project plans** need no new skill. The projects-plan pack does it today. SKL-4 reports on the plan.
- We drop **canvas design** and the page-design skills. Metorite has one look.

### 21.3 Top five for a demo

1. **SKL-1 Charts and dashboards.** A member gets a correct chart in one sentence, in the company look.
2. **SKL-2 Diagrams.** A member sees a process or a team as a picture, with no drawing tool.
3. **SKL-3 Documents.** A member gets a proposal or an SOP as a branded PDF to send.
4. **SKL-4 Status and leadership updates.** A manager gets the weekly update from real tasks, not from memory.
5. **SKL-5 Meeting notes and minutes.** A meeting ends with decisions and owned tasks on the board.

### 21.4 Gates

1. **A send waits for a confirm.** A skill that sends to a person shows a draft card. The member sends it (`generative_ui_2.md`).
2. **A cost waits for a confirm.** A skill that spends credits that the member did not ask for shows its cost cap first (SKL-8).
3. **A write outside Metorite waits for a confirm.** A comment on GitHub, a ledger entry or a connector install each shows a card first.
4. **Real data waits for the privacy rules.** Patient data, payroll and reviews wait for the owner's privacy rules (D174.6) where they apply. Until then those skills run on sample data.
5. **Ship dark.** Each skill ships behind the Studio and tool-pack flags (`STUDIO_ORGS`, `TOOL_PACKS_ORGS`), default off.
6. **Fence (R7).** Advisory until SKL-1 builds. Each SKL row names its test when it builds. The eval prompts of §21.2 become its F4 test cases.

### 21.5 Open questions for the owner

1. **SKL-Q1. Where does a built-in skill live?** Recommended: as an S0 skill of a first-party package in the one template registry (`app_marketplace.md`). An org admin can then pause one, and the §7 states apply.
2. **SKL-Q2. Does a built-in skill count against the limit of 3 packs per turn?** Recommended: yes. Keep each skill at about 1.5k tokens or less, and let `tool_packs.choose` drop the lowest match first.
3. **SKL-Q3. Who sees the engineering skills (SKL-17 to SKL-21)?** Recommended: only an org with a GitHub or API connection. No member sees them before that.
4. **SKL-Q4. Does SKL-16 read real books before a privacy rule exists?** Recommended: no. Build it on sample Tally and Zoho Books data. Open real data with the owner's privacy rule (D174.6).
