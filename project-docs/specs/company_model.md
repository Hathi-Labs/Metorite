# The company model: one ontology of each company, built with its members, used by every AI surface

> **Product:** Metorite · **Workstream:** WS-ONT · **Updated:** 2026-12-29 · **Owner:** vjvarada

> **Status: ACTIVE (D257). The owner confirmed it in chat on 2026-12-06.** The owner first answered the plan of task 5296 with "okay, set up the plan on Metorite". Then the owner wrote "confirm all seven, go ahead". That confirms the seven recommendations O-1 to O-7. The answer is recorded on epic task 5304.

> **Built:** ONT-1a (task 5312): the core types and the model validator, `company_types.py`. No code calls it yet. ONT-0 (task 5311) wrote this spec.

> **Verified against code on 2026-12-05** at `origin/main` `35cc7e6b0e`, for each path of §14.

> **Board:** project "Company Model (Ontology)" under Metorite Application. Epic task 5304. Demo tasks 5305 to 5310. Slice tasks 5311 to 5346. Plan and research: task 5296. Umbrella: WS-CI (task 4507).

> **Money measures (D263, owner in chat 2026-12-09).** The Finance area and the money measures are §3.9. Their slices FIN-1 to FIN-5 (tasks 5820 to 5824) and their demo (task 5825) are §9.3a. The slice prefix FIN-n did not occur on `main` before D263 (R2).

> **Names.** WS-ONT, the slice prefix ONT-n, the flag `COMPANY_MODEL_ORGS`, the table `company_models` and the module `company_types` did not occur on `main` before this spec (R2).

> **Gate summary.** Each build row is AGENT-SAFE and ships dark. The owner gates are named in §12.3.

> **Research first.** `project-docs/research/company_ontology_2026-12.md`, and the comment "Research notes, 2026-12-05" on task 5296.

---

## 0. The answer in one screen

**The owner's ask (2026-12-05, paraphrased).** Make a formal company ontology a core part of Metorite. Mira asks the members by role, and builds the model with them. The model covers sales, operations, after-sales, inventory, procurement, bill of materials and product design. The AI uses it to find and forecast risks and opportunities across silos. The model changes when the company changes.

1. **One company model for each org.** It holds types, links between types, shared attributes, life cycles, rules, measures and role questions. Each part binds to the source parts that hold its data. It is the ontology.
2. **It sits on what exists.** The source models of WS-SEM say what each source means. The graph of WS-KG says which records are the same thing and how they link. The company model adds the level above them. It adds no second graph, store, question engine or nudge engine.
3. **Types in three layers (O-1).** The core types stay in code. An industry pack adds types as data. A company adds its own types, and a person certifies each one.
4. **Mira learns it from people by role (O-2 to O-4).** She drafts a first model from a pack, the website and the connected data. Then the holder of each area teaches her in short sessions. Each answer is a proposal. The admin, or the holder of the area, certifies it.
5. **Every AI surface reads it.** The chat, search, My Day, Reach, AI Studio, workflows and the MCP door read it through one seam.
6. **It finds and forecasts.** A pack declares patterns that follow links across areas. One late supplier gives ONE finding to the owner of each affected customer order. Forecasts come last, and only with a measured hit rate.
7. **It keeps up.** A weekly re-read, company events and conflicts between people and data give short questions to the right holder. Each certify makes a new version, with a change log in plain words.

**The order (D257.7, amended 2026-12-28 by D276).** ONT-1a starts now, beside CI rung 2. CI rung 1 is done.

MEM-12 of CI rung 4 blocks ONT-2b. ONT-1 takes the place of CI rung 3 and absorbs SEM-16, SEM-20 and SEM-21 only. Their own blockers come with them: SEM-19 (task 4185, built dark), SEM-13 (task 3743), CSY-9 (task 3409) and task 4573. Then the six ONT rungs follow, each with its demo on the Fracktal pilot.

---

## 1. Scope and non-goals

### 1.1 In scope

- The company model: its parts, its store, its versions and its read seam (§3).
- How Mira learns it: the seed, the role interview, the question card, routing, the budget and the certify (§4).
- What changes in each building block of `building_blocks.md` §2 (§5).
- How each AI surface uses it (§6).
- Patterns, findings and forecasts over it (§7).
- How it keeps up with the company (§8).
- The ladder, the slices and their tasks (§9).

### 1.2 Non-goals

1. **No second store of records.** The apps keep the records (`building_blocks.md` §10.0). The model holds definitions and bindings, not rows. D247 may allow a value where a measurement shows a gain (§3.7).
2. **No second graph, index, question engine or nudge engine.** Each new part extends one seam (§5).
3. **No new grant subject.** An area holder is a member. Roles route, and they never open a read (D12, D235.3).
4. **No score for a person.** A question about how work flows never rates a person (ALN-Q5).
5. **No causal claim** below the hypothesis level of KG-26. Causal answers stay KG-28, Later.
6. **No statutory accounting.** `operations_apps.md` §1.2 holds.
7. **Later:** an outside prediction model, CAD and PLM sources, the OSI export, and more packs (distributor, service business).

---

## 2. What exists, and the gap

The full review is the plan of task 5296. "Dark" means built behind a flag that is off.

| Part of an ontology | Its home today | State | The gap that this spec closes |
|---|---|---|---|
| Entity types | `knowledge_graph.md` §3.1a: a closed list of 10 object types | In the spec. No code list found (a search of `*.py` and `*.ts` on 2026-12-05). `crm_sync/catalogue.py` `SLOT_PURPOSES` is a CRM purpose map, not this list | No item, supplier, purchase order, BOM, work order, machine or warranty. A company cannot add a type. SEM-20 leaves a table that fits none of the 10 unmapped |
| Attributes | WS-SEM source models (SEM-12, SEM-13, SEM-18) | Built, dark | Meaning lives per source. Nothing joins "credit terms" of the CRM and of Books as one attribute of one type |
| Links | `kb_links` with the closed `RELATIONS` of `edge_vocabulary.py` | Built for CRM, mail, tasks | Edges are record codes. No link between types, with a meaning and a count. No supply-side edges |
| Identity | `kb_entities`, KG-20 to KG-23 | In part, dark | Covers customers only |
| Events | `kb_facts` typed signals (KG-30) | Open | The closed list of event types has no source |
| Rules | `crm_business_rules`, org memory (not live), Studio rules per object | In part | No rule across types. No rule becomes a check |
| Measures | SEM-7 per source, `operations_apps.md` §8 | In part, dark | No company measure over several sources |
| Questions it must answer | SEM-8 verified queries, `evals/semantic/` | In part, dark | No role question at company level. No coverage number |
| Learn from people | OB-12, OB-13, PZ-32, `studio_interview`, SEM-23, SEM-9b | In part, dark | No interview by role that writes a model |
| Risks and nudges | `finding_contract`, LOOP-28 to LOOP-34 | In part | No pattern follows links across areas. No forecast |
| Change over time | SEM-12 versions, SEM-13e, SEM-21, SEM-HX2 | In part, dark | No company change log. No re-ask. `kb_links` has no `valid_from` column yet (§13.1 of `knowledge_graph.md` is a target) |

---

## 3. The company model

### 3.1 The name and where it sits

- **The name is "company model".** Customers see "Company model", and the page title "How <company> works" (O-6). "Ontology" is the Technical Name in specs and code comments. "Map" is not used: it already names the mapping plan, the cohesion map and the Agents map.
- **The block.** The model is the company level of the block "Data meaning" (`building_blocks.md` §2). It adds no new block (O-5). The source models of WS-SEM are the level below it.
- **The page.** AI Studio, "Company model". Every member reads it. The admin and the area holders change it.

### 3.2 The parts

| Part | What it holds | Example | Who writes it |
|---|---|---|---|
| Area | A function of the company and its holder | Procurement, holder Ravi | The admin |
| Type | A kind of thing the company tracks, its meaning, its "kind of" and its area | Purchase order, kind of none, area procurement | Code (core), the pack, or a certified proposal |
| Attribute | A property of a type, in the one field vocabulary of `studio_fields.py` | Promised date, a date | The pack, the seed, or a certified proposal |
| Link type | A named link between two types, with a direction and a count | Purchase order *orders* Item, one to many | The pack, or a certified proposal |
| Life cycle | The ordered states of a type | Draft, Sent, Part received, Received, Billed | The pack, the source, or a certified proposal |
| Rule | A constraint over types, in plain words, and a checkable form where code can test it | A purchase order over ₹5 lakh needs the approval of the head of procurement | A certified proposal |
| Measure | One definition of a figure that every surface computes the same way | On-time delivery % | The pack, or a certified proposal |
| Role question | A question that the company must answer, with its owning area | Which purchase orders are late, and which customer orders do they hold up? | The pack, a session, or the admin |
| Binding | The source parts that hold a type, an attribute or a measure | Purchase order → Zoho Books purchase orders | The seed, SEM-20, or a certified proposal |
| Synonym | The company's word for a type, an attribute or a measure | "Vendor" means Supplier | A certified proposal |

Each part carries its basis (pack, website, data, or a named member), a confidence, and the version that certified it. A part traces to what it serves: a role question, a link, or a rule. A part that serves nothing is refused at certify (HX-1, extended to the company level).

**The body shape (ONT-1a, `company_types.validate_model`).** A body is plain JSON. Each top-level key is an optional list. The validator takes a `pack` body or a `company` body.

| Key | Item keys | Optional item keys |
|---|---|---|
| `areas` | id, name | core_types (core ids that the area uses) |
| `types` | id, name, meaning, area | kind_of (a core id or null), attributes, states |
| `links` | id, name, from, to, count | attributes |
| `rules` | id, text, area, types (1 or more) | |
| `measures` | id, name, meaning, area, types (1 or more) | |
| `questions` | id, text | area |

- Each id has the shape `[a-z][a-z0-9_]{0,39}`. A new type cannot take a core id or `unmapped`.
- `count` is `one_one`, `one_many`, `many_one` or `many_many`. A state is text.
- An attribute is a field spec of `studio_fields.py`. It takes no `hot`, `lines`, `fill` or `sensitivity`. A relation names a known type id.
- Caps: a name 80 characters, a meaning or a text 500, a list 200 items, 40 states, and `MAX_FIELDS_PER_OBJECT` attributes.
- Each part can hold `basis`, `confidence` and `version`. ONT-1a does not check their values (ONT-1b).
- The caller gives the type ids and area ids of the lower layers. A company type can take the id of a pack type, and it wins (§3.8).

**Duplicates and names (ONT-1a).**

- The validator refuses a second use of a type name, or of a part id in one list.
- It refuses a second use of a state in one type, or of an attribute key in one part.
- It also refuses a second link with the same `from`, name and `to`.
- Two area names can be equal. Two measure names can be equal.
- Before it compares two names, the validator applies NFKC and casefold. It also reads each run of white space as one space.
- A name or a state holds no control character and no invisible format character (Unicode Cc and Cf). The two zero-width joiners are legal between two letters of a script that is not Latin, because names in Hindi or Persian can need them. Marks can stand on each side of the joiner, as in Bengali. They are also legal at the end of a word after a virama, as older Malayalam writes it. The name comparison ignores them.
- The validator gives at most 100 problems, and then one entry that says that more exist. A problem path cuts a long key.

**Not in the body yet.** The validator refuses each of these until a slice extends the check.

| Part of §3.2 | The slice in §9.1 that extends the check |
|---|---|
| The `holder` of an area | ONT-1g (areas and holders) |
| `bindings` | §9.1 names none |
| `synonyms` | §9.1 names none |
| The checkable form of a rule | §9.1 names none |

`layer` changes no check today. The validator only refuses a layer that is not `pack` or `company`.

### 3.3 Types in three layers (O-1)

1. **Core types, in code.** The 10 object types of `knowledge_graph.md` §3.1a: person, company, deal, invoice, thread, task, page, project, event and document. ONT-1a writes them into `company_types.py`. That module is their one home in code. Code, detectors and fences rely only on core and pack types.
2. **Pack types, as data.** An industry pack adds types such as item, supplier, purchase order and BOM. A pack type names the core type it is a kind of, or none. A Supplier is a kind of company. A Work order is a kind of task.
3. **Company types, certified.** A company adds its own type, such as "Site" or "Dealer". A person certifies it. A rule or a detector that needs a type it does not know skips the record.

**SEM-20 v1** maps a source to the core types and to the types of the pack that the admin chose. It does not read company types. A company type exists only after a certify (ONT-1g), and ONT-1g waits on SEM-21 and SEM-20. ONT-5b adds the certified company types to the map.

With no pack chosen, SEM-20 maps to the core types only. When the admin picks a pack (ONT-1f), SEM-20 proposes a new map for each source, and an admin certifies it again (SEM-21). A table that fits no type stays unmapped, and its gap becomes a question (§4.3).

### 3.4 Bindings

A binding says where the data of a part lives. A type can bind to several sources. Customer binds to the CRM company and to the Books customer. Item binds to the Operations-app item and to the Tally stock item.

Identity (KG-20 to KG-23) says which records of those sources are the same thing. The binding says which sources hold the same kind of thing. Both are needed, and neither copies the other.

A binding names a certified part of a source model (SEM-21) or an object of a manifest (ONT-3e). It never names a record.

### 3.5 The store (ONT-1b)

- **One table `company_models`.** One row for each version of the model of one org. It uses the words of migration 464 (`connection_semantic_models`). The columns are organization_id, version, state, body (JSONB, with a size cap), made_by, approved_role and approved_at. The states are `draft`, `approved` and `archived`. `made_by` is `code`, `ai` or `admin`.
- **Two more columns.** `approved_by` names the member who certified, because a holder certifies as a named member and not by a role. `valid_from` is the date from which the version holds.
- **The word.** In this spec, "certify" is the act that sets the state `approved`.
- **FORCE ROW LEVEL SECURITY**, bound at the `get_db()` seam (D15, R5).
- **One approved version for each org,** by a partial unique index.
- **One writer,** `apps/services/gateway/gateway/company_model/store.py`. No other code inserts or updates a row.
- **The migration is expand only** and takes the next free number at build time (R1, R6).
- **A proposal** is a part of a draft version, with its basis. The waiting seam shows a batch of proposals as ONE row (ONT-1g).

### 3.6 The Manufacturer pack (ONT-1c)

The first pack. The pilot is Fracktal Works. The data is a proposal that the admin certifies part by part.

| Area | Types (core types in bold) |
|---|---|
| Sales | **Customer** (company), **Contact** (person), **Deal**, Quote, Sales order, **Invoice** |
| Operations | Work order (task), Production run, Dispatch |
| Inventory | Item, Location, Stock movement, Batch or serial |
| Procurement | Supplier (company), Purchase order, Goods receipt, Vendor bill |
| Bill of materials | BOM, BOM line |
| Product design | Product, Revision, Engineering change (task), **Drawing or spec** (document) |
| After-sales | Installed unit, Service ticket (task), Warranty or AMC, Spare-part order |
| Finance (D263, §3.9) | Payment, Expense ledger |

**Links (examples).**

- Customer *places* Sales order.
- Sales order *contains* Product.
- Product *has* BOM, for each Revision.
- BOM line *uses* Item.
- Item *is supplied by* Supplier, with a lead time.
- Purchase order *orders* Item *from* Supplier.
- Goods receipt *receives* Purchase order.
- Work order *builds* a Sales order line and *consumes* Items.
- Dispatch *ships* Sales order and *creates* Installed unit.
- Service ticket *is on* Installed unit.
- Engineering change *changes* Revision and BOM.

**Rules (examples).** Every dispatch ties to a sales order. A purchase order over a limit needs the approval of the head of procurement. An item with one supplier, used in 3 or more products, is single source.

**Measures (examples).** On-time delivery %. Supplier lead time, observed from the order date to the receipt. Days of stock. First-time-fix rate. Warranty cost for each unit.

**Role questions (examples).**

| Area | Question |
|---|---|
| Owner | Which risks this week can cost us more than ₹1 lakh? |
| Sales | Which of my orders will ship late? |
| Procurement | Which purchase orders are late, and which customer orders do they hold up? |
| Inventory | Which items run out before the next delivery? |
| After-sales | Which product revision gets the most tickets? |
| Product design | Which open orders does this engineering change touch? |
| Finance | Who owes more than 30 days and has an active deal? |

**Where the pack is chosen.** The Manufacturer preset of `building_blocks.md` §4.2 does not exist yet (`studio_templates/store/presets.json` is empty on `main`). Until it does, the admin picks the pack on the turn-on screen (ONT-1f). When the preset ships, it names the pack.

### 3.7 Visibility and tenancy

1. **One model for each org.** Nothing learned in one org reaches another (D15). A pack is shared data. The answers to it are not.
2. **The model is like a schema.** Every member of the org can read the certified model. A draft is for the admin and the holders.
3. **A value follows read rights.** An example value shows only when the reader can open its source record (D236.2). This holds for a part, a card and a best guess. The value rule of ONT-2c ships under D247, dark and measured.
4. **A finding goes only to a person who can open each evidence record** (LOOP-30, `proactive_loop.md` §8.4).
5. **Model calls go through the Router,** each under one usage name and a credit cap. An eval over USD 0.50 needs the owner.
6. **A model proposes, a person certifies** (D235.4).

### 3.8 Authority rules

1. A certified part outranks a learned one.
2. For a number (a lead time, a count), the data outranks a claim. The review shows both, and a person picks (HX-6).
3. A company type outranks a pack type of the same name in that org.
4. A part that leaves the model is archived, and never deleted. A record reads with the version of its time (ONT-5d).

### 3.9 The Finance area and the money measures (D263)

**The owner's answer (chat, 2026-12-09):** "yes, go with your recommendation". The recommendation was this: the money measures are a Finance area of the company model, and the owner or the accountant certifies the cost split.

**The area (FIN-1).** Finance joins the seven areas of the Manufacturer pack (§3.6). The admin names its holder, as for each area (§4.2). Its types are Payment and Expense ledger. Its first role question is in the §3.6 table.

**The measures.** Each money measure is a measure part (§3.2) with one definition, and every surface computes it that way (ONT-3d). The source column was read in the code on 2026-12-09. No money measure is built.

| Measure | Definition | Source in the code | Gap |
|---|---|---|---|
| Debtor days | Money that customers owe, divided by the sales of one day | Tally `outstanding` (side `receivable`) and the `Sales Accounts` group of `profit_and_loss` in `tally_bridge/tools/reports.py`. Zoho Books: the `outstanding_receivable_amount` of each contact, and the invoices (`connections/api/zoho_books.py`) | MAP-1 reads this stretch first. FIN-2 moves its definition into the model, and the value does not change |
| Creditor days | Money owed to suppliers, divided by the value bought in one day | Tally `outstanding` (side `payable`) and the `Purchase Accounts` group of `profit_and_loss`. Zoho Books: the bills | None known |
| Stock days | The stock value, divided by the cost of goods of one day | Tally `stock_summary` and `profit_and_loss` | Zoho Books: the items read gives `stock_on_hand`, a quantity. A value needs a cost for each item, which is not checked |
| Customer concentration | The share of sales of the top customer, and of the top five, over 12 months | Tally `list_vouchers` (type Sales). Zoho Books: the invoices | `list_vouchers` reads 31 days a page, so a year needs 12 calls or more |
| Margin, by product family and by customer | Sales, less the cost of goods, less the variable costs that the certified split gives to it | Sales as above. Item cost: the rate of Tally `stock_summary`, or the BOM roll-up of pattern 7 (§7.2) | It needs a certified cost split. Zoho Books has no report of the organization |
| Win rate, cycle time and deal size, by channel | Won value over won and lost value. Days from a new deal to won. The mean won value. The channel is the `lead_source` of the deal | `routes/crm/core.py` (`lead_source`, `lost_reason_id`) and `crm_status_changes` | `crm_status_changes` records native moves only. On 2026-12-08 the Fracktal pilot had no lost reason on any deal |

**The cost split (FIN-3).**

1. Mira reads the expense ledgers of the company. **No tool gives them with their totals today** (read on 2026-12-10). Tally `trial_balance` and `profit_and_loss` return one row for each group. `find_ledgers` lists 50 ledgers of one group at most, and it gives a closing balance for the first few only. So FIN-3 first adds a read that lists each expense ledger with its group and its total.
2. For each ledger, she proposes fixed or variable. For a variable cost, she proposes a key that spreads it across product families: sales value, units or hours.
3. The split is a proposal. The holder of the Finance area certifies it in the review (§4.6). A change makes a new version (§8). FIN-Q2 asks which part kind of §3.2 holds it.
4. Zoho Books has no report of the organization yet. So a company on Zoho Books gets no split until that read exists.

**Five rules.**

1. **No margin before the certify.** Before a certified split exists, a surface shows no margin figure and no estimate. It names the step "Certify the cost split". The days and the concentration need no split. Fence: FIN-4 adds the test. Until FIN-4 lands, this rule is advisory.
2. **Option (a) holds for each figure from the books** (D262 item 3, `proactive_loop.md` §8.5). Only the admin who connected the books sees such a figure. Until option (b), that admin is the holder of the Finance area. An accountant who did not connect the books certifies the split only after option (b). Fence: FIN-2 adds the test. Until FIN-2 lands, this rule is advisory.
3. **No second ledger** (D128). The compute run reads the books when a member asks. It keeps the figure, its basis and its time, and never the vouchers.
4. **One definition everywhere.** The rupees at stake on a finding (§7), the chat and the Company map (`proactive_agent.md` §13.10) read these definitions.
5. **Each figure passes the number check** (KG-27, ONT-3d).

**The minimum margin (PW-3).** A minimum margin is a rule part of the Finance area. Its holder certifies it. A draft quote reads it and shows its margin against it (`proactive_agent.md` §13.6a, task 5849).

---

## 4. How the model is learned

### 4.1 The seed (ONT-1d)

When the admin turns the model on, the job `company_model.seed` drafts the first version from three inputs:

1. The pack that the admin picks.
2. Each certified source model, mapped to core and pack types by SEM-20.
3. The company profile of SEM-HX7, when it exists.

The draft shows at once, as the result and not as a form. The admin says which areas apply, and names a holder for each area.

### 4.2 Areas and holders (O-2)

- The model body names one holder for each area. A holder is a member.
- A holder certifies the parts of the holder's own area. A part that two areas use needs the admin.
- The admin can certify any part.
- A part of a source model keeps its own certify: an admin with `integrations:manage` (D-SEM-4, SEM-21). A holder never certifies a source model.
- No new grant subject exists, and the holder role opens no read (D12).

### 4.3 The role interview (ONT-2b)

It reuses the interview seam of `personalization.md` (PZ-26, PZ-32): the sitting, stop and resume, and the one confirm card. It is not a new engine.

**A design check comes first (ONT-2b).** That seam stores member facts in the member profile (`assistant_profile.AREAS`, `user_settings.assistant_profile.interview`). A company-model session writes org proposals. The check decides whether the seam takes an org kind, or whether the session reuses only its card and its stop-and-resume rules.

**The method** comes from the research of task 5296 (OntoChat, competency questions, elicitation techniques):

1. **Start from a story.** "Walk me through the last purchase order you raised." A blank question fails. A template for each area works.
2. **Before and after** (laddering): what happens before this step, and after it?
3. **Sort** (card sorting): are these things the same kind of thing?
4. **Check** (a grid): what do you look at when you pick a supplier?
5. **Capture the member's own questions.** Each one becomes a role question, and Mira offers to watch it (LOOP-34).

**The shape of a session.** At most 8 questions. The member stops at any time and resumes later. The summary lists the proposals, with no box ticked for the member. Each answer is the member's own at once, and the org's only after a certify (the SEM-9b shape).

### 4.4 The question card (ONT-2c)

The card follows the owner rule of 2026-10-18 and the shape of SEM-23:

- The question, as one full sentence.
- Why Mira asks, in one sentence.
- What the answer changes, with an example.
- A best guess with labelled evidence, such as: 41 purchase orders to this supplier took 18 to 25 days.
- Plain options, "Not sure, ask <member>", Skip and Stop.

A best guess with a data value changes one rule of SEM-23. It ships under D247, dark behind `COMPANY_MODEL_VALUES_ORGS`. Its measure is the share of best guesses that the member keeps with no edit. Each value comes only from a record that the member can open.

### 4.5 Routing and budget (O-3, O-4)

- **Routing.** The one resolver of the block "Roles and reporting lines" (LOOP-30) gains one use. A model question goes to the holder of its area, then to the admin. A step that cannot open the evidence is skipped.
- **The budget.** A session that the member starts holds at most 8 questions. Outside a session, a model question counts inside the daily budget of D-PZ-13 (1 question a day, and a 14-day wait after a dismiss). Model questions also have a cap of 2 a week. A setup-coach question keeps D-PZ-13 as it is, with no weekly cap.
- **The My Day card.** "Teach Mira how <area> works", for each holder.

### 4.6 Review and certify (ONT-1g, ONT-2e)

- ONE "Needs you" row for each batch, never one per part.
- The review groups changes by area. Each change shows who said it, its basis and the data.
- A claim and the data side by side, when they disagree. The reviewer picks.
- Before the approve, code runs the role questions on the old and the new version (ONT-5c, the SEM-HX2 mechanism).
- A certify writes a new version and one change-record row in plain words (ONT-2f).

---

## 5. The building blocks: what changes in each

This table answers the owner's ask that other blocks change so that they work with the model. One line for each block of `building_blocks.md` §2.

| Block | Change | Row |
|---|---|---|
| Tenant and session | No change. `company_models` has FORCE RLS | ONT-1b |
| Members, groups, grants | No change. A holder is a member. Certify checks admin or holder | ONT-1g |
| Roles and reporting lines | Amended: the resolver also routes a model question (O-3) | ONT-2d, with LOOP-30 |
| Principals | No change. The interview and the seed run as the member or the org's job | none |
| Audience | No change. The model is internal. No part gets `customer-safe` or `public` | none |
| Records and objects | Amended: a manifest object declares its company type | ONT-3e |
| Outside people | No change. A CRM contact binds to the core type person | ONT-1d |
| Products and prices | No change. The CRM product binds to Product and Item | ONT-1c |
| The task store | No change. Work order, service ticket and engineering change are task types that bind to pack types | ONT-1c |
| Time | No change. A calendar entry binds to the core type event | none |
| Files | No change. A drawing binds to the core type document | ONT-1c |
| Knowledge and retrieval | Amended: the graph step follows link types, and the card groups neighbours by area | ONT-3c |
| Memory | Amended boundary: a rule about how records relate lives in the company model. Terms and prose rules stay in org memory | ONT-0 |
| Data meaning | Amended: the company level above the source models | ONT-1a to ONT-1g |
| Channels and conversations | No change. Mail and WhatsApp threads bind to the core type thread | none |
| Workflows and automation | Amended: a trigger on a life-cycle event of a type | ONT-4f |
| Actions and the door | Amended: the resource `app://company-model` and a typed `get_entity`. Each new chat tool has its chat-parity row | ONT-3f, ONT-1e |
| Proposals and approvals | Amended: the waiting kind `company_model_changes`, one row for each batch | ONT-1g |
| Signals and delivery | Amended: pack patterns are finding kinds, `ENTITY_TYPES` takes company types, and a My Day card for each holder | ONT-4b, ONT-2d |
| Connections | Amended: SEM-20 v1 maps a source to core and pack types. ONT-5b adds company types | SEM-20 (task 4186), ONT-5b |
| Machines and accounts | No change | none |
| Import and mapping | Amended: the plan step asks "is this the same as your <type>?" | ONT-3e |
| AI calls and credits | Amended: new usage names for the seed and the interview, each under one budget key | ONT-1d, ONT-2b |
| Payments | No change | none |
| The public door | No change. The model never shows on a public page | none |
| Change record | Amended: each certify writes one row | ONT-2f |
| Number checks | Amended: a company measure has one definition that every figure uses | ONT-3d |
| Setup items | Amended: a coverage gap is a setup item | ONT-5e |
| The manifest | Amended: the field `objects[].company_type`, and pack patterns through the `insights` point | ONT-3e, ONT-4b |

**The cohesion map** (`building_blocks.md` §10.1) gains one row: "What the company is: types, links, rules, measures and role questions" lives in the company model. The row "Company terms and rules" splits as the Memory line above says.

---

## 6. How each surface uses the model

| Surface | What it reads, and what changes |
|---|---|
| Chat (Mira) | Maps words to types by synonyms, picks sources by bindings, follows links, and names the path it read. Asks one question when a part is missing (ONT-3b) |
| Search and entity cards | The graph step follows link types. A card of a supplier or an item shows its neighbours by area (ONT-3c) |
| My Day and Reach | Pack patterns emit findings, routed by role, inside the Reach budget (ONT-4b to ONT-4e) |
| AI Studio builder | A new object binds to a company type, so a new app never makes a silo (ONT-3e) |
| Workflows | A trigger names a life-cycle event of a type (ONT-4f) |
| Operations apps | The pack binds their objects (ONT-1c, ONT-3e) |
| MCP door | Outside agents read the same model, as the member (ONT-3f) |
| Setup coach | A coverage gap becomes a setup item (ONT-5e) |
| Number checks | One definition for each company measure (ONT-3d) |

The order of cohesion rule 1 (`building_blocks.md` §10.2) holds: the meaning model (now with its company level), then the graph, then search, then a skill.

---

## 7. Insights: patterns, levels and forecasts

### 7.1 Levels

A finding names its level (KG-26):

- **Fact.** A rule is broken, or a plain query shows it.
- **Association.** A trend break or a pattern. It says "consistent with", never "caused by".
- **Forecast.** A projection, with the measured track record of its kind.

### 7.2 Pattern library v1 of the Manufacturer pack

| # | Pattern | Path through the model | Who gets it | Level | Row |
|---|---|---|---|---|---|
| 1 | A late supplier holds customer orders | Supplier → late purchase order → short item (stock plus incoming below need) → BOM → work order → sales order → customer | The owner of each order, then procurement | Fact | ONT-4d |
| 2 | Stock runs out before resupply | Item: days of stock below the observed lead time | Stores, procurement | Forecast | ONT-6c |
| 3 | Account at risk | Customer: overdue invoice, open tickets, quiet deal | The account owner | Association | LOOP-29 (task 4197) |
| 4 | Single-source part | Item with one supplier, used in 3 or more products with open orders | The head of procurement | Fact | ONT-4d |
| 5 | Quality drift by revision | Tickets for each installed unit rise for one revision | Design and service leads | Association | ONT-6d |
| 6 | An engineering change touches open orders | Engineering change → revision → BOM → open work orders and sales orders | Design, and the owners of those orders | Fact | ONT-4d |
| 7 | Margin squeeze | The BOM cost roll-up rises while quoted prices stay | Owner, finance | Association | ONT-6d |
| 8 | Reorder due (opportunity) | The interval between a customer's repeat orders | The account owner | Forecast | ONT-6c |
| 9 | Warranty or AMC renewal (opportunity) | A warranty ends in 30 days, and the unit is active | Service, sales | Fact | ONT-6d |
| 10 | Upgrade the installed base (opportunity) | Units on an old revision, and a new revision is out | Sales | Fact | ONT-6d |

### 7.3 The forecast method

No source of the research proved a forecast method for a small company. This is our design, and we measure it.

1. **Date propagation.** Take the promised date of a purchase order. Add the observed lead time of that supplier and item (the median and the spread). Then walk the links to the orders.
2. **Run rates.** Days of stock from consumption history, with a simple seasonal baseline.
3. **Cycles.** The interval between repeat orders of a customer.

Code computes each one in `compute_run`, with no model. Each forecast kind runs 4 weeks in shadow (`proactive_loop.md` §7.6). It goes live only when its hit rate passes the owner's floor (ONT-Q1). Each card shows its track record. An outside prediction model is a later test, and only if it beats this baseline.

### 7.4 Against alert fatigue

1. One finding for each root cause. The batch key is the upstream record.
2. The Reach budget stays: 3 interrupts a day, quiet hours and a digest by default.
3. Each card has Acted, Already known and Not useful (LOOP-32).
4. A kind with a low action rate for 4 weeks becomes a proposal to retire it (LOOP-33).

---

## 8. How the model keeps up

| Trigger | What Mira does | Who she asks |
|---|---|---|
| A new value in the data: a supplier, a product family, a ticket category (the weekly re-read of SEM-13e) | Proposes where it fits | The holder of that area |
| A field stops being filled, or a source is removed | Marks the parts and role questions that depend on it as at risk | The admin |
| People say one thing, and the data shows another | A conflict card with both values (HX-6) | The holder, then the admin |
| A role question can no longer be answered | A health line on the Questions tab, and a setup item | The admin |
| A company event: a new connection, an installed app, a new role, a changed reporting line, a new product family | A short session for the new area | The new holder |
| A part with no confirm for 6 months | One "Is this still true?" question, inside the budget | The holder |

**The rules of change.**

1. Proposal first. Nothing changes the certified model in silence (D235.4).
2. The impact check runs before each certify (ONT-5c).
3. Each version has a valid-from date. A part that leaves the model is archived, and never deleted (ONT-5d).
4. One change log in plain words, on the one change-record shape (ONT-2f).

---

## 9. The ladder and the slices

Each rung ends in its demo on production, on the Fracktal pilot (D211). Each slice blocks its demo, and demo N blocks demo N+1. Tags: `ONT Rung N` and `Demo`.

**The order (D257.7, amended 2026-12-28 by D276).** CI rung 2 (task 4165) no longer blocks ONT-1a, because ONT-1a is pure code. CI rung 1 (task 4164) is done. CI rung 4 (task 4167) does not block it.

MEM-12 (task 4194) blocks ONT-2b (task 5320), and PZ-56 (task 4190) blocks no ONT slice. ONT-1 takes the place of CI rung 3 and absorbs SEM-16, SEM-20 and SEM-21 only (tasks 3746, 4186, 4187). The other rows of CI rung 3 and its demo (task 4166) stay. That demo needs SEM-20 and SEM-21, so it now waits on ONT-1.

ONT-4 builds on the rows of CI rung 6. CI rung 5 stays after them.

**Rows ONT-3 to ONT-6 need the design section of their rung first** (§11). Their "done when" is a draft until that section fixes it.

### 9.1 ONT Rung 1: see how Aroh thinks your company works (demo task 5305)

| Row | Task | Outcome | Tier · gate | Flag | Fence (R7) | Depends on |
|---|---|---|---|---|---|---|
| ONT-0 | 5311 | This spec, its INDEX row, D257, the research note, the cohesion-map rows, the pointer lines | LOW docs · AGENT-SAFE · spec-auditor | none | `test_index_completeness.py`, `test_decision_ids.py`, `test_cohesion_map.py`, and ste-lint on the added lines | none |
| ONT-1a | 5312 | **BUILT (2026-12-29).** The core types in `company_types.py`, and one validator for core, pack and company types (§3.3) | STANDARD · AGENT-SAFE | none | `test_company_types.py` (new) | ONT-0 |
| ONT-1b | 5313 | The store `company_models` and its one writer (§3.5) | HIGH (migration, tenancy) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_store_r8.py` (new) | ONT-1a |
| ONT-1c | 5314 | The Manufacturer pack as data (§3.6) | STANDARD · AGENT-SAFE | none | `test_company_packs.py` (new) | ONT-1a |
| ONT-1d | 5315 | The seed job `company_model.seed` (§4.1) | HIGH (model calls, credits) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_seed_r8.py` (new) | ONT-1b, ONT-1c, SEM-20b, SEM-20c |
| ONT-1e | 5316 | The read seam: the route, the `org_facts` provider, the chat tool | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_read_r8.py` (new), `test_chat_parity.py` | ONT-1b |
| ONT-1f | 5317 | The model view v1 in AI Studio, the Map tab and the turn-on screen | STANDARD UI · owner preview before the nav entry | `COMPANY_MODEL_ORGS` | a Vitest of the page (new), the UI conformance suite | ONT-1e |
| ONT-1g | 5318 | Areas and holders, the waiting kind, the review and the certify (§4.2, §4.6) | HIGH (fact writes, permission) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_certify_r8.py` (new), `test_shell_feed.py` | ONT-1e, ONT-1f, SEM-21 |

**Rows of other specs inside ONT Rung 1.** SEM-16 (task 3746), SEM-20 (task 4186) and SEM-21 (task 4187) keep their rows in `semantic_model.md` and their tasks. Their own blockers come with them, and the board links each one:

- SEM-19 (task 4185), SEM-20b (task 5387) and SEM-20c (task 5388) are built dark. SEM-20d still waits on ONT-1c (task 5314) for the pack data and on ONT-1f (task 5317) for the pack choice. SEM-20 v1 maps to core and pack types only (§3.3).
- SEM-16 waits on SEM-13 (task 3743), CSY-9 (task 3409) and the repair task 4573.
- SEM-21 waits on SEM-16 and SEM-20, and it blocks ONT-1g.

Built today, and dark: the source store (SEM-12), the profiler job (SEM-13e-3), SEM-19, SEM-20b and SEM-20c. ONT-1a is built too. The rest of ONT Rung 1 is new build.

**Design reference for ONT-1f** (owner in chat, 2026-12-09). Page 5 of `specs/mockups/aroh_product_direction.html` draws part of a model. Each area is one coloured band. Each type is a pill with its icon. The revenue chain is one line of green arrows, and the other links are thin grey arrows with their names. The colours come from the categorical ramp (`DESIGN_SYSTEM.md`), not from the mockup.

### 9.2 ONT Rung 2: teach Mira your area (demo task 5306)

| Row | Task | Outcome | Tier · gate | Flag | Fence (R7) | Depends on |
|---|---|---|---|---|---|---|
| ONT-2a | 5319 | Role questions with coverage, and the Questions tab | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_coverage.py` (new) | ONT-1g |
| ONT-2b | 5320 | The role interview (§4.3). It starts with the design check of §4.3 | HIGH (model calls, fact writes) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_interview_r8.py` (new) | ONT-2a, SEM-9b, MEM-12 |
| ONT-2c | 5321 | The question card, and the value rule under D247 (§4.4) | HIGH (values) · AGENT-SAFE dark | `COMPANY_MODEL_VALUES_ORGS` | `test_company_model_card_r8.py` (new) | ONT-2b, SEM-23 |
| ONT-2d | 5322 | Routing and the budget (§4.5) | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_question_budget_r8.py` (new), `test_nudge_route_r8.py` | ONT-2b, LOOP-30 |
| ONT-2e | 5323 | The session summary and the claim-against-data row | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_conflict.py` (new) | ONT-2b, ONT-2c |
| ONT-2f | 5324 | The Changes tab and the change-record row | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_change_log_r8.py` (new) | ONT-1g |

### 9.3 ONT Rung 3: ask across functions (demo task 5307)

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| ONT-3a | 5325 | The design section of rung 3 in §11 | LOW docs · spec-auditor | the Rung 2 demo |
| ONT-3b | 5326 | The chat reads the model, and the answer names its path | STANDARD · dark | ONT-3a |
| ONT-3c | 5327 | Typed graph, link types to edge codes, supply-side edges, cards by area | HIGH (graph writes, visibility) · dark | ONT-3a, KG-6 |
| ONT-3d | 5328 | Path answers, the join in `compute_run`, one definition per measure | HIGH · dark · owner gate: the `compute:` flip | ONT-3a, ONT-3c, KG-25, KG-27 |
| ONT-3e | 5329 | The manifest field `objects[].company_type`, the builder and import ask | STANDARD · dark · owner approval: the Studio store is a shared seam (`docs/contributor_playbook.md` §6) | ONT-3a |
| ONT-3f | 5330 | `app://company-model` and a typed `get_entity` | STANDARD · dark | ONT-3a, ONT-3c |
| ONT-3g | 5331 | `evals/company_model/`: coverage and accuracy of the role questions | STANDARD | ONT-3a, ONT-3d |

### 9.3a Money measures (D263, demo task 5825)

FIN-2, FIN-4 and FIN-5 need the design section of rung 3 (ONT-3a) first. The rows of ONT Rung 3 need it too. The demo waits on the ONT Rung 3 demo (task 5307). Tag: `Money measures`.

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| FIN-1 | 5820 | The Finance area of the Manufacturer pack: its types, its role questions and the six measure definitions, as data (§3.9) | STANDARD · AGENT-SAFE | ONT-1c |
| FIN-2 | 5821 | Debtor, creditor and stock days, and customer concentration, in `compute_run` from the books, for the admin who connected them | HIGH (books access, money) · dark | FIN-1, ONT-3d |
| FIN-3 | 5822 | The read that lists the expense ledgers (§3.9), then the cost split: Mira proposes it, and the holder of the Finance area certifies it | HIGH (fact writes, money) · dark | FIN-1, ONT-1g |
| FIN-4 | 5823 | Margin by product family and by customer, from a certified split only | HIGH (money) · dark | FIN-2, FIN-3 |
| FIN-5 | 5824 | Win rate, cycle time and deal size by channel, from the CRM | STANDARD · dark | FIN-1, ONT-3d |

**The demo (task 5825).** On the Fracktal pilot, the admin who connected the books certifies the cost split in one review. Then the admin asks "what is our margin on <a product family>?" in the chat. The answer gives one figure, its definition and its source. A member who did not connect the books asks the same question and gets no figure.

### 9.4 ONT Rung 4: cross-function risks reach the right person (demo task 5308)

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| ONT-4a | 5332 | The design section of rung 4 in §11 | LOW docs · spec-auditor | the Rung 3 demo |
| ONT-4b | 5333 | Pattern kinds in the finding contract, company types in `ENTITY_TYPES`. A type that is a kind of person never enters it | HIGH · dark | ONT-4a |
| ONT-4c | 5334 | The pattern runner, one finding for each root cause | HIGH · dark | ONT-4b, ONT-3c, KG-29, KG-30 |
| ONT-4d | 5335 | Patterns 1, 4 and 6, and the "rule broken" kind | STANDARD · dark | ONT-4c |
| ONT-4e | 5336 | The insight card with its chain and the verdict buttons | STANDARD UI · dark | ONT-4b, LOOP-32 |
| ONT-4f | 5337 | A workflow trigger on a life-cycle event of a type | STANDARD · dark | ONT-4a, KG-30 |

### 9.5 ONT Rung 5: the model keeps up (demo task 5309)

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| ONT-5a | 5338 | The design section of rung 5 in §11 | LOW docs · spec-auditor | the Rung 4 demo |
| ONT-5b | 5339 | Drift, company events, "still true?" questions, and the certified company types in the source map of SEM-20 | STANDARD · dark | ONT-5a, ONT-2d |
| ONT-5c | 5340 | The impact check at company level | HIGH · dark | ONT-5a, SEM-HX2 |
| ONT-5d | 5341 | Versions in time, archive and never delete | HIGH (possibly a migration) · dark | ONT-5a, ONT-1b |
| ONT-5e | 5342 | Coverage gaps as setup items | STANDARD · dark | ONT-5a, ONT-2a |

### 9.6 ONT Rung 6: forecasts and opportunities (demo task 5310)

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| ONT-6a | 5343 | The design section of rung 6 in §11, and ONT-Q1 | LOW docs · spec-auditor · owner answer | the Rung 5 demo |
| ONT-6b | 5344 | Observed measures: lead time, run rate, reorder interval | STANDARD · dark | ONT-6a |
| ONT-6c | 5345 | Forecast kinds with shadow and hit rate | HIGH · dark · owner gate: the `compute_run` flip | ONT-6b, ONT-4c |
| ONT-6d | 5346 | Opportunity and association kinds | STANDARD · dark | ONT-6b, ONT-4c |

### 9.7 Later

Causal answers with a graph that a person draws (KG-28). A test of an outside prediction model. CAD and PLM sources. The OSI export. Packs for a distributor and a service business. Each one gets a row and a task when it enters a rung.

---

## 10. Measures and targets

| Measure | How it is counted | Target for the pilot |
|---|---|---|
| Coverage | The share of role questions that the model answers (ONT-2a) | 50% at the Rung 2 demo, 80% at the Rung 3 demo |
| Draft quality | The share of drafted parts that the admin keeps with no edit | Reported, no target before the first pilot |
| Interview | Sessions finished, median minutes, "not sure" answers | A session under 10 minutes |
| Answer accuracy | `evals/semantic/` and `evals/company_model/` (ONT-3g) | No drop against the last baseline |
| Insights | The action rate of each kind (LOOP-32), findings for each member each week | Inside the Reach budget |
| Forecasts | The hit rate of each kind, in shadow and live | Over the owner's floor (ONT-Q1) |
| Freshness | The share of parts confirmed in the last 6 months | Reported |

---

## 11. Design sections

ONT-3a, ONT-4a, ONT-5a and ONT-6a write the design of their rung here, with each anchor re-read on `main` and its SHA. Until a section merges, no build row of its rung starts.

### 11.1 Rung 3 (ONT-3a, task 5325)

Not written.

### 11.2 Rung 4 (ONT-4a, task 5332)

Not written.

### 11.3 Rung 5 (ONT-5a, task 5338)

Not written.

### 11.4 Rung 6 (ONT-6a, task 5343)

Not written.

---

## 12. Decisions and owner questions

### 12.1 D257: the seven answers of 2026-12-05

`work_plan.md` §3 records D257. The owner confirmed all seven in chat on 2026-12-06 ("confirm all seven, go ahead"). The answer is recorded on epic task 5304. In short:

| Id | The answer |
|---|---|
| O-1 | Core types in code, pack types as data, company types that a person certifies |
| O-2 | The admin certifies, or the member that the admin names as the holder of an area, for that area only |
| O-3 | The block "Roles and reporting lines" may route a model question |
| O-4 | A session that the member starts holds at most 8 questions. Outside a session, 1 a day and 2 a week, with the 14-day wait |
| O-5 | One owning spec, this one. No new block. One cohesion-map row splits |
| O-6 | Customers see "Company model", page "How <company> works", in AI Studio |
| O-7 | ONT-1 takes the place of CI rung 3 in the D235 order |

### 12.2 Earlier decisions that D257 amends

- **D235.3:** the block "Roles and reporting lines" routes a model question too, not only a nudge.
- **D235.5:** ONT-1 takes the place of CI rung 3.
- **D-PZ-13:** a session that the member starts may hold up to 8 questions. Model questions outside a session get a cap of 2 a week. A setup-coach question keeps D-PZ-13 as it is.
- **The closed list of `knowledge_graph.md` §3.1a:** it stays the core, and pack and company types join it as data.

### 12.3 Owner gates and open questions

| Id | Question or gate | Recommended default |
|---|---|---|
| ONT-Q1 | The hit-rate floor of a forecast kind before it goes live | 70% |
| Closed | The owner confirms D257 (O-1 to O-7) before ONT-1a | Confirmed in chat on 2026-12-06, recorded on task 5304 |
| Gate | The nav entry of the model view (owner preview, D145) | at ONT-1f |
| Gate | The Studio store change of ONT-3e (shared seam) | at ONT-3e |
| Gate | The `compute:` flip (KG-25) and the `compute_run` production flip | at ONT-3d, ONT-6c |
| Gate | Each production flag flip, with captures first (D218) | at each demo |
| FIN-Q1 | Who holds the Finance area of the pilot | The admin who connected the books, until option (b) (D263) |
| FIN-Q2 | The part kind of §3.2 that holds the cost split | A rule part with a table of ledgers, classes and keys. ONT-3a decides |
| Gate | A cost split that an accountant who did not connect the books certifies | after option (b), `proactive_agent.md` §13 |

---

## 13. Fences and verification commands

| Rule | Fence |
|---|---|
| A spec enters INDEX in its PR | `tests/unit/test_index_completeness.py` (V) |
| One decision number is defined once | `tests/unit/test_decision_ids.py` (V) |
| Each cohesion-map row names its home and a fence or "advisory" | `tests/unit/test_cohesion_map.py` (V) |
| The model of one org never reaches another | `test_company_model_store_r8.py` (P, ONT-1b) |
| A type is valid, and the core list stays the 10 | `test_company_types.py` (P, ONT-1a) |
| Only the admin or the holder certifies | `test_company_model_certify_r8.py` (P, ONT-1g) |
| A value shows only from a record the reader can open | `test_company_model_read_r8.py`, `test_company_model_card_r8.py` (P) |

```bash
# ONT-0 (this spec). pr-check runs them. A skip is not a pass.
uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py tests/unit/test_cohesion_map.py -q

# ONT-0 ste-lint: the two new files whole, then the added lines of the changed files
node .claude/hooks/ste-lint.mjs project-docs/specs/company_model.md project-docs/research/company_ontology_2026-12.md
git diff origin/main...HEAD -U0 -- project-docs ':!project-docs/specs/company_model.md' ':!project-docs/research/company_ontology_2026-12.md' | grep '^+[^+]' | cut -c2- | node .claude/hooks/ste-lint.mjs --text --tier strict

# ONT-1a, ONT-1c (hermetic)
uv run pytest tests/unit/test_company_types.py tests/unit/test_company_packs.py -q

# ONT-1b, ONT-1d, ONT-1e, ONT-1g (R8: a real database first, see engineering_practice.md §1.1)
uv run pytest tests/unit/test_company_model_store_r8.py tests/unit/test_company_model_seed_r8.py tests/unit/test_company_model_read_r8.py tests/unit/test_company_model_certify_r8.py -p no:xdist -rs -q
```

---

## 14. Current file paths (verified 2026-12-05 at `35cc7e6b0e`)

| Path | Why this spec names it |
|---|---|
| `packages/acb_common/acb_common/company_types.py` | The core types and the one check of a model body (ONT-1a) |
| `packages/acb_common/acb_common/edge_vocabulary.py` | `NODE_KINDS` and `RELATIONS`. Link types map to its edge codes (ONT-3c) |
| `packages/acb_common/acb_common/studio_fields.py` | The one field vocabulary of attributes |
| `packages/acb_common/acb_common/studio_manifest.py` | The one manifest validator (ONT-3e) |
| `packages/acb_common/acb_common/studio_templates/store/presets.json` | Empty on `main`. The Manufacturer preset names the pack when it exists |
| `packages/acb_common/acb_common/number_check.py` | The one number check (ONT-3d) |
| `packages/acb_skills/acb_skills/compute_run.py` | The compute run (ONT-3d, ONT-6c) |
| `packages/acb_skills/acb_skills/chat_parity.py` | A chat-parity row for each new tool |
| `apps/services/gateway/gateway/org_facts.py` | The one read seam of meaning (ONT-1e) |
| `apps/services/gateway/gateway/connections/semantic_model.py`, `profiler.py`, `profile_job.py` | The source models below the company model |
| `apps/services/gateway/gateway/kb_entities/graph.py`, `visibility.py` | The graph and its visibility rule |
| `apps/services/gateway/gateway/routes/shell/finding_contract.py` | `ENTITY_TYPES` (line 49 at this SHA) |
| `apps/services/gateway/gateway/routes/shell/waiting.py`, `feed.py` | "Needs you" and My Day |
| `apps/services/gateway/gateway/routes/workflows/scheduler.py` | The one workflow engine (ONT-4f) |
| `apps/services/gateway/gateway/setup_status.py` | The setup registry (ONT-5e) |
| `infra/postgres/464_connection_semantic_models.sql` | The shape that `company_models` follows |
| New, not on `main`: `packages/acb_common/acb_common/company_packs/`, `apps/services/gateway/gateway/company_model/`, `evals/company_model/` | Written by the rows of §9 |

---

## 15. What other apps do

`project-docs/research/company_ontology_2026-12.md` holds the notes, each source with its type, what we take, what we skip, and its "Not verified" marks. In short:

- **The large vendors** build the model from data and use (Snowflake, Databricks), from a BI model (Microsoft Fabric IQ), or by hand with consultants (Palantir). All of them let the AI draft and a person approve.
- **We found no large vendor that builds a typed model by an interview of people.** Two 2026 startups (Ontora, Sona8) interview employees, and they output insights and process maps, not a typed model.
- **The method** (OntoChat and the competency-question papers): start from a role story, and keep each question as a test. Show the evidence, so that a person does not accept a wrong draft.
- **Our opening:** an interview by role that writes a typed model bound to real data. We also found nobody who checks claims against data, reads the small-company stack, detects drift, or forecasts with a measured record.
