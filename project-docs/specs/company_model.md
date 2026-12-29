# The company model: one ontology of each company, built with its members, used by every AI surface

> **Product:** Metorite · **Workstream:** WS-ONT · **Updated:** 2026-12-29 · **Owner:** vjvarada

> **Status: ACTIVE (D257). The owner confirmed it in chat on 2026-12-06.** The owner first answered the plan of task 5296 with "okay, set up the plan on Metorite". Then the owner wrote "confirm all seven, go ahead". That confirms the seven recommendations O-1 to O-7. The answer is recorded on epic task 5304.

> **Built:** ONT-1a (task 5312): the core types and the model validator, `company_types.py`. No code calls it yet. ONT-0 (task 5311) wrote this spec. ONT-3a and ONT-4a wrote the designs of rung 3 and rung 4 on 2026-12-29 (§11.1, §11.2, D281).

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
6. **It finds and forecasts.** A pack declares patterns that follow links across areas. One late purchase order gives ONE finding, and the owner of each affected customer order gets it. Forecasts come last, and only with a measured hit rate.
7. **It keeps up.** A weekly re-read, company events and conflicts between people and data give short questions to the right holder. Each certify makes a new version, with a change log in plain words.

**The order (D257.7, amended 2026-12-28 by D276).** ONT-1a starts now, beside CI rung 2. CI rung 1 is done. The designs of rung 3 and rung 4 came early (D281, 2026-12-29). Their build rows still wait for the demo of the rung before.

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

A binding names a certified part of a source model (SEM-21) or an object of a manifest (ONT-3e). For a first-party API template, it names an entity of that template, and the pack drafts it (§11.1.2). The binding of a link type names the field that holds the link. A binding never names a record.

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
- Item *is bought from* Supplier. It is read through the purchase orders (§11.1.3), and the lead time is a measure.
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
2. **The model is like a schema.** Every member of the org can read the certified model. A draft is for the admin and the holders. One exception: a part that names data of the books is private, also in a draft (§11.1.5).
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
3. The split is a proposal. The holder of the Finance area certifies it in the review (§4.6). A change makes a new version (§8). The split is a rule part with a table (§11.1.5).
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
- The admin can certify any part, with one exception. Only the member who connected the books certifies a private part (§11.1.5).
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
| Actions and the door | Amended: the resource `metorite://company/model` and a typed `get_entity`. Each new chat tool has its chat-parity row | ONT-3f, ONT-1e |
| Proposals and approvals | Amended: the waiting kind `company_model_changes`, one row for each batch | ONT-1g |
| Signals and delivery | Amended: pack patterns are finding kinds, `ENTITY_TYPES` takes core and pack types that are no kind of person, and a My Day card for each holder | ONT-4b, ONT-2d |
| Connections | Amended: SEM-20 v1 maps a source to core and pack types. ONT-5b adds company types | SEM-20 (task 4186), ONT-5b |
| Machines and accounts | No change | none |
| Import and mapping | Amended: the first import that makes an object asks "is this the same as your <type>?". No import does so today (§11.1.6) | A later import row, with `nearest_type` of ONT-3e |
| AI calls and credits | Amended: new usage names for the seed and the interview, each under one budget key | ONT-1d, ONT-2b |
| Payments | No change | none |
| The public door | No change. The model never shows on a public page | none |
| Change record | Amended: each certify writes one row | ONT-2f |
| Number checks | Amended: a company measure has one definition that every figure uses | ONT-3d |
| Setup items | Amended: a coverage gap is a setup item | ONT-5e |
| The manifest | Amended: the field `objects[].company_type`, as a proposal for a binding. Pack patterns are pack data, and code registers them as kinds (§11.2.1) | ONT-3e, ONT-4b |

**The cohesion map** (`building_blocks.md` §10.1) gains one row: "What the company is: types, links, rules, measures and role questions" lives in the company model. The row "Company terms and rules" splits as the Memory line above says.

---

## 6. How each surface uses the model

| Surface | What it reads, and what changes |
|---|---|
| Chat (Mira) | Maps words to types by synonyms, picks sources by bindings, follows links, and names the path it read (ONT-3d). Asks one question when a part is missing (ONT-3b) |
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

These are the levels of a **finding**. The "hypothesis" of KG-26 is a level of a chat **answer** about a cause, and no finding has it.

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

**The first version of patterns 1, 4 and 6 is §11.2.4.** Pattern 1 skips the work order, because no store links it to a sales order. Pattern 6 starts at a new BOM version, because no store links an engineering change to a BOM. The people of pattern 1 follow §11.2.6.

### 7.3 The forecast method

No source of the research proved a forecast method for a small company. This is our design, and we measure it.

1. **Date propagation.** Take the promised date of a purchase order. Add the observed lead time of that supplier and item (the median and the spread). Then walk the links to the orders.
2. **Run rates.** Days of stock from consumption history, with a simple seasonal baseline.
3. **Cycles.** The interval between repeat orders of a customer.

Code computes each one in `compute_run`, with no model. Each forecast kind runs 4 weeks in shadow (`proactive_loop.md` §7.6). It goes live only when its hit rate passes the owner's floor (ONT-Q1). Each card shows its track record. An outside prediction model is a later test, and only if it beats this baseline.

### 7.4 Against alert fatigue

1. One finding for each root cause. The root is the upstream record, and the batch key names it (§11.2.3).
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

**Rows ONT-3 to ONT-6 need the design section of their rung first** (§11). The sections of rung 3 and rung 4 are written, and they fix the "done when" and the fence of each row. Rows ONT-5 and ONT-6 stay drafts until their sections merge.

**D281 (2026-12-29) moved the two designs, not the build.** ONT-3a and ONT-4a no longer wait for a demo. Rows ONT-3b to ONT-3g wait for the Rung 2 demo (task 5306). Rows ONT-4b to ONT-4f wait for the Rung 3 demo (task 5307).

### 9.1 ONT Rung 1: see how Aroh thinks your company works (demo task 5305)

| Row | Task | Outcome | Tier · gate | Flag | Fence (R7) | Depends on |
|---|---|---|---|---|---|---|
| ONT-0 | 5311 | This spec, its INDEX row, D257, the research note, the cohesion-map rows, the pointer lines | LOW docs · AGENT-SAFE · spec-auditor | none | `test_index_completeness.py`, `test_decision_ids.py`, `test_cohesion_map.py`, and ste-lint on the added lines | none |
| ONT-1a | 5312 | **BUILT (2026-12-29).** The core types in `company_types.py`, and one validator for core, pack and company types (§3.3) | STANDARD · AGENT-SAFE | none | `test_company_types.py` (new) | ONT-0 |
| ONT-1b | 5313 | The store `company_models`, its one writer (§3.5) and its one body reader, with the private-part rules (§11.1.5) | HIGH (migration, tenancy) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_store_r8.py` (new), `test_company_model_one_body_reader.py` (new) | ONT-1a |
| ONT-1c | 5314 | The Manufacturer pack as data (§3.6) | STANDARD · AGENT-SAFE | none | `test_company_packs.py` (new) | ONT-1a |
| ONT-1d | 5315 | The seed job `company_model.seed` (§4.1) | HIGH (model calls, credits) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_seed_r8.py` (new) | ONT-1b, ONT-1c, SEM-20b, SEM-20c |
| ONT-1e | 5316 | The read seam: the route, the `org_facts` provider, the chat tool | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_read_r8.py` (new), `test_chat_parity.py` | ONT-1b |
| ONT-1f | 5317 | The model view v1 in AI Studio, the Map tab and the turn-on screen | STANDARD UI · owner preview before the nav entry | `COMPANY_MODEL_ORGS` | a Vitest of the page (new), the UI conformance suite | ONT-1e |
| ONT-1g | 5318 | Areas and holders, the waiting kind, the review and the certify (§4.2, §4.6). An admin who did not connect the books sees no table of a private part, and cannot certify it | HIGH (fact writes, permission) · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_certify_r8.py` (new), `test_shell_feed.py` | ONT-1e, ONT-1f, SEM-21 |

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
| ONT-2e | 5323 | The session summary and the claim-against-data row. A save of a draft by another admin leaves a private part as it was, byte for byte | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_conflict.py` (new) | ONT-2b, ONT-2c |
| ONT-2f | 5324 | The Changes tab and the change-record row. A change of a private part shows its sentence, and no old or new row of the table | STANDARD · AGENT-SAFE dark | `COMPANY_MODEL_ORGS` | `test_company_model_change_log_r8.py` (new) | ONT-1g |

### 9.3 ONT Rung 3: ask across functions (demo task 5307)

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| ONT-3a | 5325 | The design section of rung 3 in §11 | LOW docs · spec-auditor | none (D281) |
| ONT-3b | 5326 | The chat reads the model, and `org_facts` serves it | HIGH (who reads a private body) · dark | ONT-3a, the Rung 2 demo (5306) |
| ONT-3c | 5327 | Typed graph, link types to edge codes, supply-side edges, cards by area | HIGH (graph writes, visibility) · dark · owner approval: the shared Studio store | ONT-3a, KG-6, the Rung 2 demo (5306) |
| ONT-3d | 5328 | Path answers that name their path, the join in `compute_run`, one definition per measure | HIGH · dark · owner gate: the `compute:` flip | ONT-3a, ONT-3c, KG-25, KG-27, the Rung 2 demo (5306) |
| ONT-3e | 5329 | The manifest field `objects[].company_type`, and the builder ask. The import ask waits for an import that makes objects | STANDARD · dark · owner approval: the Studio store is a shared seam (`docs/contributor_playbook.md` §6) | ONT-3a, the Rung 2 demo (5306) |
| ONT-3f | 5330 | `metorite://company/model` and a typed `get_entity` | STANDARD · dark | ONT-3a, ONT-3c, the Rung 2 demo (5306) |
| ONT-3g | 5331 | `evals/company_model/`: coverage and accuracy of the role questions | STANDARD | ONT-3a, ONT-3d, the Rung 2 demo (5306) |

### 9.3a Money measures (D263, demo task 5825)

FIN-2, FIN-4 and FIN-5 need the design section of rung 3, and §11.1 is written. FIN-2 and FIN-5 wait for ONT-3d. The demo waits on the ONT Rung 3 demo (task 5307). Tag: `Money measures`.

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| FIN-1 | 5820 | The Finance area of the Manufacturer pack: its types, its role questions and the six measure definitions, as data (§3.9) | STANDARD · AGENT-SAFE | ONT-1c |
| FIN-2 | 5821 | Debtor, creditor and stock days, and customer concentration, in `compute_run` from the books, for the admin who connected them | HIGH (books access, money) · dark | FIN-1, ONT-3d |
| FIN-3 | 5822 | The read that lists the expense ledgers (§3.9), then the cost split: Mira proposes it, and the holder of the Finance area certifies it | HIGH (fact writes, money) · dark | FIN-1, ONT-1g, ONT-3b |
| FIN-4 | 5823 | Margin by product family and by customer, from a certified split only | HIGH (money) · dark | FIN-2, FIN-3 |
| FIN-5 | 5824 | Win rate, cycle time and deal size by channel, from the CRM | STANDARD · dark | FIN-1, ONT-3d |

**The demo (task 5825).** On the Fracktal pilot, the admin who connected the books certifies the cost split in one review. Then the admin asks "what is our margin on <a product family>?" in the chat. The answer gives one figure, its definition and its source. A member who did not connect the books asks the same question and gets no figure.

### 9.4 ONT Rung 4: cross-function risks reach the right person (demo task 5308)

| Row | Task | Outcome | Tier · gate | Depends on |
|---|---|---|---|---|
| ONT-4a | 5332 | The design section of rung 4 in §11 | LOW docs · spec-auditor | ONT-3a (D281) |
| ONT-4b | 5333 | Pattern kinds in the finding contract. `ENTITY_TYPES` takes core and pack types that are no kind of person | HIGH · dark | ONT-4a, the Rung 3 demo (5307) |
| ONT-4c | 5334 | The pattern runner, one finding for each root cause, with `read_inputs` and the first half of `bound_values_sql` | HIGH (reads across the org, visibility) · dark · owner approval: the shared Studio store | ONT-4b, ONT-3c, ONT-3d, KG-29, KG-30, LOOP-30, the Rung 3 demo (5307) |
| ONT-4d | 5335 | Patterns 1, 4 and 6, and the "rule broken" kind | HIGH (reads across the org) · dark · owner approval: the shared Studio store | ONT-4c, ONT-3d, RE-11, the Rung 3 demo (5307). For the demo: OPM-3, OPM-4, OPM-5 and OPM-11 |
| ONT-4e | 5336 | The insight card with its chain and the verdict buttons | STANDARD UI · dark | ONT-4b, ONT-4c, ONT-4d, LOOP-32, NDG-3, the Rung 3 demo (5307). For the demo: OPM-3, OPM-4, OPM-5 and OPM-11 |
| ONT-4f | 5337 | A workflow trigger on a life-cycle event of a type | STANDARD · dark | ONT-4a, ONT-3c, ONT-4c, KG-29, KG-30, the Rung 3 demo (5307). For the demo: OPM-3, OPM-4, OPM-5 and OPM-11 |

**The Rung 4 demo (task 5308) waits on OPM-3, OPM-4, OPM-5 and OPM-11** (§11.2.4). The build of the rows does not, because the tests use a fixture package.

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

ONT-3a, ONT-4a, ONT-5a and ONT-6a write the design of their rung here, with each anchor re-read on `main` and its SHA. Until a section merges, no build row of its rung starts. A merged section does not start the rung: the demo of the rung before comes first (D281).

### 11.1 Rung 3 (ONT-3a, task 5325)

**Read at `origin/main` `b9615bfc78` on 2026-12-29.** "New, from ONT-n" marks a thing that no file on `main` holds yet. The prefix `G/` stands for `apps/services/gateway/gateway/`, and `P/` for `packages/acb_common/acb_common/`.

**The result.** A member asks a question that crosses areas. The answer follows the links of the certified model and names the path. It opens each record as the member, and it computes the figures with the one definition.

#### 11.1.1 The chat brief takes a slice of the model (ONT-3b)

1. **One seam.** The module `G/company_model/facts.py` (new, from ONT-1e) registers the app `company_model` in `PROVIDER_MODULES` (`G/org_facts.py:48`). ONT-3b adds no second read of the model.
2. **The slice is a block at the end of the prompt.** It sits after the CRM facts block (`_add_crm_facts_block`, `apps/services/orchestrator/orchestrator/_tool_injection.py:2489`). The stable part of the prompt stays the same, byte for byte.
3. **The cap is 12 lines and 1,600 characters.** Code measures both. The CRM block has its own cap of 13 lines (`BLOCK_LINES`, `packages/acb_skills/acb_skills/org_facts_tools.py:49`).
4. **Code picks the lines, with no model.** It matches the words of the last member message with the type names, the measure names and the certified synonyms. It takes the matched types first, then their link types, then the rules and measures on them.
5. **The last line names the tool.** It says "Call `org_facts` with the app `company_model` for more". The tool pages the rest at `MAX_FACTS` (`org_facts_tools.py:45`).
6. **No match gives one line.** It holds the number of certified types and the tool line. No certified version gives no block.

**The gates of the tool.** Today `org_facts` is a CRM tool, and five places hold it back. ONT-3b changes each one. `COMPANY_MODEL_ORGS` alone then opens `org_facts`, with no CRM flag and no CRM tool in the run.

| Gate today | Where | The change |
|---|---|---|
| It loads with the `crm` family only | `_tool_injection.py:3442` | It loads for an org on the flag without the family |
| It leaves the scope off `CRM_QUESTIONS_ORGS` | `_facts_withheld` (line 2582) | It stays for an org on the flag |
| It leaves the run when no CRM fact came back | `_add_crm_facts_block` (line 2489) | It stays when the run has a company-model block |
| The count of the pack cap leaves it out | `_facts_removed` (line 6111) | The count takes it in |
| The addendum hides its name | `_dark_tools` (`packages/acb_skills/acb_skills/addendum.py:810`) | It shows the name for an org on the flag |

The flag opens `org_facts` only. `crm_answer_question` and `crm_propose_rule` keep their gates. The CRM facts keep their flag in the gateway. The default `app` stays `crm`, so the block names the app. A `no_egress` run still reads nothing.

**A word with no type.** Mira asks one question, and the question names the closest certified types. The answer names its path from ONT-3d on (§11.1.5).

#### 11.1.2 How a record gets its type (ONT-3c)

The type of a record is **read, and never stored** in `kb_links`. So a new certified version changes each type at once, with no backfill. The function is `type_of` in `G/company_model/typing.py` (new, ONT-3c).

| Node | How code finds the type |
|---|---|
| A core node (task, deal, company and so on) | The table of `company_types.py` (new, from ONT-1a) |
| `studio_record` | `record_places` (`G/studio/objects_store.py:4320`) gives the package and the object. The certified binding of that pair gives the type |
| `connection_record` | The node id gives the connection and the entity (below). The certified binding of that pair gives the type |

**The manifest never gives the type alone.** `objects[].company_type` (§11.1.6) is a proposal for a binding (D235.4). A record with no certified binding has no type. A walk, a rule or a pattern that needs the type then skips the record.

One object can have two certified types, as a CRM product is both a Product and an Item (§5). Then `type_of` gives both, and a step needs one match.

**The entity of a connection record.** Today the node id is `<connection id>:<record key>`, and it names no entity (`split_node`, `G/kb_entities/graph_connections.py:400`). Only customers have nodes.

ONT-3c adds a prefix to the key: `vendor-`, `item-`, `po-` and `so-`. The key pattern `_RECORD_KEY` (line 114) allows it. A key with no prefix stays a customer, so no row changes. `title_of` (line 450) then takes the entity too, because it names each Zoho Books node a customer today.

**The third form of a binding.** SEM-20 writes no type for Zoho Books, because the profiler makes no model call for an API connection (`G/connections/profiler_api.py`). So the pack names the entity of a first-party API template, such as `zoho_books` purchase orders. This binding has the basis `pack`, and the admin certifies it in ONT-1g like each other part.

#### 11.1.3 Link types and edges (ONT-3c)

**Two lists, two jobs.** `CODES` (`P/edge_vocabulary.py:120`) holds one edge code for each node kind, and it stays as it is. The code says which KIND of record the link ends at. The relation says what the link MEANS. One table in `G/company_model/links.py` (new, ONT-3c) maps each pack link type to one relation and one direction.

ONT-3c adds these relations to `RELATIONS` (`P/edge_vocabulary.py:68`) and to the table of `knowledge_graph.md` §4.1, in one pull request. `tests/unit/test_kg_links_writer.py` holds the two lists equal.

| Relation (new) | Meaning | From Zoho Books | From the Operations apps |
|---|---|---|---|
| `order_supplier` | Purchase order → supplier | `vendor_id` of `list_purchase_orders` | `purchase_order.party_id`, a text id of a CRM company. It needs OPM-3 |
| `order_item` | Purchase order → item | The lines of `get_purchase_order` | `purchase_order.lines`, the item. It needs OPM-3 |
| `receipt_order` | Goods receipt → purchase order | None. The template has no receipt read | `goods_receipt.purchase_order`. It needs OPM-3b |
| `bom_product` | Active BOM version → the item that it makes | None | `bom.product`, on an `active` version only. It needs OPM-4 |
| `bom_item` | Active BOM version → the item that it uses | None | `bom.lines`, the component item, on an `active` version only. It needs OPM-4 |
| `work_product` | Work order → the item that it builds | None | `work_order.product`. It needs OPM-5 |
| `item_product` | Stock item → catalog product | None. Books has one item record | `item_stock.product`, a relation to `crm.product` (built, OPM-1) |
| `sales_customer` | Sales order → customer | `customer_id` of `list_sales_orders` | `sales_order`. It needs OPM-11, which lists no field yet |
| `sales_item` | Sales order → item | The lines of `get_sales_order` | `sales_order`. It needs OPM-11 |

**Two links that no edge holds.**

- **Item → supplier.** No store holds it. The walk reads it through two edges: item ← purchase order → supplier. The words say "bought from", with the dates. They never say "supplied by" as a standing fact.
- **Work order → sales order.** `operations_apps.md` §7.2 gives the work order no such field. So the path goes through the finished item: item ← sales order. ONT-Q4 asks for the field.

**The rules of an edge.**

1. Both ends are of one store: one connection, or the Studio records of one package. Two exceptions exist: a party that is a CRM company, and a catalog product of the system package `crm`.
2. Each edge is EXTRACTED, because a key in the source gives it. A match by name gives no edge.
3. A line is not a node. The line of an order folds into its order, so an order and an item have one edge.
4. The relation field of a Studio link is the one that the certified binding of the link type names. Code guesses no field.
5. **Only an active BOM version gives an edge.** The sweep reads the status of the version. A `draft` or `archived` version gives no edge, and the next sweep deletes an old one. `open_records` also gives no names for such a version. So a version that was archived today ends the path today.

**No migration.** `kb_links.relation` has no closed CHECK (`infra/postgres/355_kb_links_graph_edges.sql:108` asks only that a graph row names one). The node kinds exist already.

**A Studio edge keeps the live-evidence rule.** A new relation can start at a Studio record or at a connection record. So `_names_other` (`G/kb_entities/visibility.py:171`) tests the source end, not only the name of the relation. For a `studio_record` source, the record as the member reads it must still name the other end. For a `connection_record` source the test is skipped, because such a record has no `names`. Without the skip, each Books link of the new relations hides.

`open_records` (`G/studio/graph_records.py:128`) adds the ids of the lines to the names of the parent. It also adds the ids of each field that a certified link binding names, on the record and on its lines. The target can be a core or a Studio record. The bound `party_id` is one of these fields. It reads them under the row rules of the member. Without this, `core_refs` gives core targets only, and a link such as `bom.product` hides.

**In the chat, a Studio record opens only when its object is in `shell.search`** with a declared read. An object that is not there ends the path for each member. Today `operations.json` names `item_stock` only. So OPM-3, OPM-4, OPM-5 and OPM-11 must each name their documents there: the purchase order, the BOM, the work order and the sales order. The stock ledger never goes there. A finding does not use this rule (§11.2.6).

The catalog product has no such app, so ONT-3c makes `open_records` ask the catalog read of `/crm/products` for it.

**The seam.** ONT-3c changes the read of `G/studio/graph_records.py` and the sweep SQL of `G/studio/objects_store.py`. Both are the shared Studio store, so ONT-3c has the gate of ONT-3e (§12.3).

#### 11.1.4 The sources of the edges (ONT-3c)

**Studio.** New forms join the nightly sweep (`sweep_org`, `G/kb_entities/graph.py:1277`), beside the `studio_relation` form of BRAIN-7. They run only for an object with a certified binding, under `GRAPH_STUDIO_ORGS`. The tests use a fixture package, because OPM-3, OPM-4, OPM-5 and OPM-11 are not built.

**Zoho Books.** A new job `graph.supply` in `G/kb_entities/graph_supply.py` (new) runs at 22:00 UTC, one hour after `graph.connections`. A new flag `GRAPH_SUPPLY_ORGS` turns it on, default off. It also needs the switches of `pass_allowed`.

1. It reads through `org_read` (`G/connections/api_org_read.py:140`). ONT-3c adds this file to `ORG_READ_CALLERS` (`tests/unit/test_api_org_read.py:279`), which allows one caller today.
2. **The budget.** The share of the org read is 125 calls a day for Zoho Books. The customer pass uses 40 at most. `graph.supply` uses 80 at most.
3. It lists the purchase orders and the sales orders first. Then it reads the lines of each open order. The calls that are left read closed orders, and the day number picks which ones. So no cursor is stored.
4. From ONT-4d on, 20 of the 80 calls are kept for the stock of the items on late orders (§11.2.4).
5. The job replaces the edges of an order only when it read that order in full. It deletes the edges of a missing order only after a full list.
6. A refused call, a spent budget or a passed time limit ends the job. It keeps what it wrote, and it marks the pass `partial` in its log line.
7. Its effect is `own_rows` (`tests/unit/test_job_effects_fence.py`).

**When a company has no such store.** The link type stays in the model, and the binding is empty. The Map tab says "No source yet". The role question that needs it counts as not covered (ONT-2a). A question in the chat gets the sentence "Your company model has no source for BOM yet". Nothing fails.

**Two anchors to confirm at build.** The repository holds no field list for the lines of `get_purchase_order` and `get_sales_order`. It also holds no list of the `status` words. ONT-3c records one invented fixture of each answer from the public Zoho pages. It adds a projection that keeps the ids, the quantities and the dates. A line with no item id gives no edge.

**Cards by area.** The graph step of company search and the entity card group the neighbours of a record by the area of their type. A neighbour with no type stays in the group "Other".

#### 11.1.5 A path answer (ONT-3d)

**The walk.** `walk` in `G/company_model/paths.py` (new, ONT-3d) takes a start record and a list of certified link types. It calls `neighbour_edges` (`G/kb_entities/graph.py:2358`) on each hop. The function reads 10 nodes at most in one call, so the walk sends groups of 10.

**The read must say when it stops.** Today `neighbour_edges` gives 30 edges for each node and kind, with no mark that more exist. The cap also counts edges that the member cannot open. ONT-3c adds three optional arguments and one output:

- `relations`: a list of relations, applied before the cap.
- `after`: the place from which the next page of a node starts.
- The read takes one edge more than the cap. It returns `truncated` for each node that has more.

A caller that gives none of them gets the answer of today.

**Closed records do not push out open ones.** The walk opens each page as the member. It reads the next page of a node until 30 edges are open, the edges end, or 5 pages are read.

| Limit | Value for a member |
|---|---|
| Hops | 6 |
| Start records | 25 |
| Opened records on one hop | 50 |
| Time for the whole walk | 2 seconds |

**Two marks, and only one shows.**

- `cut` means that OPENED records filled a limit, or that the time ended. The answer says "I read the first part only", and it has no total. A slow read can also end the time, so the sentence tells nothing about a closed record.
- `unread` means one thing only: the 5 pages of a node ended before its edges did. Closed records can cause this, so the answer shows no special sign. The log line holds it.

**One fixed sentence ends each path answer:** "This covers the records that I opened for you. There can be more." It is the same in each case, so it tells nothing about a hidden record. A total always reads "over the records that I opened".

`knowledge_graph.md` §13.4 allows 2 hops for a free neighbourhood read. A typed path is a different read, because the model names each step. That section now points here.

**The start (ONT-3d).** `company_model_path` takes a type and ONE start: the result reference (`tr_…`) of a list tool, or one record that the chat has open. Mira calls the list tool first, as the member:

| The type binds to | The tool that lists the start records | One page |
|---|---|---|
| A Studio object | `studio_record_list` (`packages/acb_skills/acb_skills/studio_tools.py:6868`), with a filter | 25 records |
| A Zoho Books entity | `api_read` on the list operation, such as `list_purchase_orders`, with a filter | The page of the operation |
| A core type | The list tool of its app | The page of that tool |

Called with no start, `company_model_path` gives the binding: the tool, the package or connection, and the object or operation.

**Code reads the list, and the model never copies ids.** The tool reads the stored result with `peek_entry` (`packages/acb_skills/acb_skills/tool_result_spill.py:323`), as `compute_run` does. The key is the org, the member and the chat. One closed table gives a reader for each list tool. The reader takes the ids and the mark of a next page.

- The start is `cut` when the list has a next page or more than 25 records. It is also `cut` when the stored text is not whole, or when the reader cannot tell. Then the walk takes the first 25 and has no total.
- A list of bare ids is refused, because code cannot know whether it is whole. A reference that is gone, or a tool with no reader, is refused too. Mira then calls the list tool again.
- Today `KeepForCompute` (line 715) gives a reference to each small result, only for an org with compute on. ONT-3d attaches it also for an org on `COMPANY_MODEL_ORGS`. So a path answer works with compute off.

**Each hop opens as the member.** After each hop, the walk opens the new records with `open_hits` (`visibility.py:221`) and keeps the links of `shown_links` (line 191). It continues only from an opened record. So a step that the member cannot open ends that branch.

**What that member sees.** The answer gives the records before that step. Then it gives the fixed sentence above. The answer is the same when no record exists. It holds no count, no name and no word such as "hidden" (D236.2). The names of the types come from the model, and each member can read those (§3.7 rule 2).

**The answer names its path.** Code makes the line from the walk, such as "Purchase order orders Item". The model never writes it.

**The values are live.** The walk returns ids, titles and links, and no values. Mira reads the values with the tools of today, such as `api_read` (`apps/services/orchestrator/orchestrator/api_tools.py:663`), as the member. The new chat tool is `company_model_path`, with its chat-parity row.

**The join.** `compute_run` (`packages/acb_skills/acb_skills/compute_run.py:453`) joins the results by their `tr_` references (KG-25). It takes 64 references at most (`MAX_REFS`, line 73), and it refuses a partial input (`PARTIAL`, line 106).

| State | The answer |
|---|---|
| Compute is on, each input is full | The path, the joined table and the figures |
| Compute is off for the org | The path and its records. No total. It says that the totals are not on |
| One input is partial | The path and the records that it read. No total, and it names the partial source |
| The walk or the start list is `cut` | The first part, with no total and no "all" |
| The walk is `unread` | The records that it opened, with the fixed sentence. A total reads "over the records that I opened" |

**One definition for each measure.** A measure part holds an id of a formula from a closed list in `G/company_model/measures.py` (new, ONT-3d), its input attributes and its unit. The model body holds no code. The chat, a finding and the Company map call that one function. The answer names the measure and the version. Each figure passes `number_check` (KG-27).

**The cost split (FIN-Q2, decided here).** The split is a **rule part** of the Finance area, with a table in its body. Each row holds a ledger id, a class (`fixed` or `variable`) and a key (`sales value`, `units` or `hours`). A fixed row has no key. A rule fits because it states how the company decides, and a holder certifies it as one part. No new part kind is needed.

**A private body.** A ledger name can be a person or a lender, so the table is a figure of the books (§3.9 rule 2). The part carries `private_to`, the id of the connection that gave the ledgers. Only the member in `connected_by` of that connection reads the table. Each other reader, an admin and a holder too, gets one sentence: "A cost split is certified". It names no ledger and no count.

**One reader.** `readable_body` in `G/company_model/store.py` (new, ONT-1b) is the only function that gives a body to other code. Each surface reads through it: the route, the `org_facts` provider, the chat block, the resource, the draft, the review and the change log. `test_company_model_one_body_reader.py` (new, ONT-1b) reads the source. It fails when another file selects `company_models.body`, or when `store.py` gives the raw body to a new caller.

**One writer, and it never takes the sentence back.** A surface that shows a draft holds the sentence and not the table. So a save from it could put the sentence in place of the table. These rules stop that:

1. A save sends the changed parts only, and never the whole body.
2. `store.py` makes each new version from the raw body of the old one. It copies a private part whole, byte for byte.
3. A save, an archive or a certify of a private part is refused, except from the member in `connected_by`. An admin and a holder get the refusal too (§4.2).
4. A certify of the other parts carries the private part as it is, with the certify that it had.

**Who is `connected_by`.** The value counts only when it is the address of an active member who still holds the grant of the connection.

- A connection that a member made holds that member. This is true for a Tally link too (`save_link`, `G/routes/integrations_connectors.py:298`).
- A server that `migrate_legacy` moved holds the word `migrated-from-mcp-servers` (`MIGRATED_BY`, `G/connections/mcp.py:147`). That is no member.
- With no such member, nobody reads, edits or certifies a private part, and Mira proposes none. The setup page asks an admin to connect the books again. That save writes the address of the admin.
- When another admin connects the books again on the same connection, that admin reads the table from then on. A new connection has a new id, so it needs a new split.

ONT-1b builds the reader, the copy rule and `private_to`. Rungs 1 and 2 build the surfaces, with their tests. FIN-3 writes the first private body, so it waits for ONT-3b.

#### 11.1.6 The manifest field `objects[].company_type` (ONT-3e)

1. `ObjectDef` (`P/studio_manifest.py:581`) gains `company_type`, an optional text with the pattern `[a-z][a-z0-9_]{0,39}`. The model is strict, so the key does not exist before this row.
2. `validate_manifest` (line 2751) gains the argument `company_types`, in the way of `catalog`. With `None`, only the pattern is checked. With a list, an unknown type is a refusal.
3. **Only a publish by a person checks the list.** `publish_version` (`G/studio/packages_store.py:2748`) gains the argument `company_types`, default `None`. It hands it to `_check_publishable` (line 2294). The two publish doors of `G/routes/studio/packages.py` (lines 2445 and 2890) give the core, pack and certified company types. A type that the live version already names on the same object passes.
4. **Nothing else checks the list.** `check_manifest` (line 1262), `make_live`, `rollback`, a draft save, an install, the system sync and a tool repair keep `None`. So an unknown type never stops an undo. An object with an unknown type has no binding, and the question below asks.
5. `P/studio_consent.py` needs a row for each key (`ObjectDef`, line 226). The row of `company_type` is `none`, because the field gives no reach.
6. A publish makes a **proposal** of a binding, on the one waiting row of ONT-1g. An admin or the holder certifies it.

**The ask.** Code compares the name and the fields of a new object with the certified types. The function is `nearest_type` in `G/company_model/nearest.py` (new, ONT-3e), and it calls no model. The nearest type gives one question: "Is this the same as your Purchase order?" The answers are "Yes", "No, it is a new thing" and "Not sure".

"No" can start a proposal for a company type. "Not sure" leaves the field empty.

- **The builder.** The question is a line of the plan card, one for each new object. `studio_plan` (`packages/acb_skills/acb_skills/studio_tools.py:1311`) asks the gateway for the nearest type, and `studio_plan_card.py` shows it.
- **The import.** No import makes an object today. `G/studio/csv_import.py` writes rows into an object that exists, and `G/routes/crm/import_plan.py` maps columns to CRM fields. So ONT-3e builds `nearest_type` for both and wires the builder only. The first import that makes an object calls it.
- **A CRM module.** A person can also make an object as a CRM module (`add_module`, `G/routes/crm/own_modules.py:537`). It is no import and no builder plan, so v1 asks nothing there. The object has no binding until a person certifies one.

**The gate.** The Studio store is a shared seam. The owner approves ONT-3e before its merge (§12.3).

#### 11.1.7 Outside agents (ONT-3f)

The code serves its resources under `metorite://` (`apps/services/agent_edge/agent_edge/resources.py`). So the address is `metorite://company/model`, beside `metorite://company/context` (line 74). Earlier text of this spec said `app://company-model`. D205.9 fixes no scheme for a core resource, and `app://` in `building_blocks.md` §3 is for the resources of a package. The resource is the same read as the route of ONT-1e, as the member.

`get_entity` (`apps/services/agent_edge/agent_edge/tools.py:14004`) gains three optional output fields: the type, the area and the link name of each linked record. They come from `type_of` and the link table. An org with no certified model gets the answer of today.

#### 11.1.8 The eval (ONT-3g)

`evals/company_model/` follows the shape of `evals/semantic/`. `--check` proves that the set is whole, needs no database and runs in CI. `--scripted` runs on a synthetic org with no model.

- **The set.** 24 questions: the 7 role questions of §3.6, then more for each area. Each one has an expected path and an expected answer, or the expected state "not covered".
- **Coverage.** The share of role questions with a full path. It uses the function of ONT-2a and no second count.
- **Accuracy.** The share of right answers. The path, the set of records and each figure must all be right.
- **Four hostile cases.** A member who cannot open step 3, a second org with the same ids, a partial input, and a link with no source.
- **A live run** with a model reports the same two figures. A run over USD 0.50 needs the owner (§3.7 rule 5).

#### 11.1.9 Worked example

The data is invented. Supplier "Nova Metals" has purchase order PO-7 for the item "Rod 8 mm". Its promised date was 20 December, and it is open. BOM B-2 of "Frame A" uses the rod. Sales orders SO-1 and SO-2 are for "Frame A", for the customers "Asha Tools" and "Brill Labs".

The buyer asks: "Which purchase orders are late, and which customer orders do they hold up?"

1. The block of §11.1.1 matches "purchase order" and "customer order". "Customer order" is a synonym of Sales order.
2. The walk goes PO-7 → Rod 8 mm ← B-2 → Frame A ← SO-1 and SO-2 → the two customers. That is 5 hops. A catalog product between the item and the order makes it 6.
3. Mira reads the dates and the quantities, and `compute_run` joins them.
4. The answer: "PO-7 from Nova Metals is 9 days late. It holds SO-1 and SO-2." The path line shows the types and the links.

| Case | What changes |
|---|---|
| The data is in Zoho Books only | No BOM exists there. The path works only when the customer buys the late item itself: PO → item ← sales order. For a made product, the answer names the missing source, "BOM" |
| The orders are in Zoho Books and the BOM is in the Operations app | The walk stops at the item, because no key joins the two items. ONT-Q3 asks for that join |
| The seller may open sales orders and no purchase order, and asks the same question | The list of start records gives no purchase order, so no walk runs. The answer equals the one of a company with no late order. When the seller starts from SO-1, the walk ends at the rod. It shows no hint of PO-7 |

#### 11.1.10 Failure and edge cases

| Case | Result |
|---|---|
| A type is archived in the newest version | Its records have no type. The path through it reads "No source yet" |
| Two certified bindings give one object two types | Both hold. A step of a path needs one of them |
| An edge points to a deleted record | The record does not open, so the link does not show. The next pass deletes the edge |
| A cycle in the links, such as a BOM inside a BOM | The walk keeps the visited records and never enters one twice |
| A sensitive Studio field holds the relation | No edge, as in `relation_links_sql` (`objects_store.py:4292`) |
| The connection is removed | No node of it opens, because `granted` fails (`G/routes/api_connections.py:311`) |

#### 11.1.11 The build rows, with the fixed "done when"

Each row needs the Rung 2 demo (task 5306) first (D281). The flag is `COMPANY_MODEL_ORGS` (new, from ONT-1b) and each other flag that the row names. An org outside the flag gets the output of today.

| Row | Done when | Fence (new) |
|---|---|---|
| ONT-3b | A question with a synonym puts its type in the block. The block stays inside 12 lines and 1,600 characters with a model of 200 types. An org on `COMPANY_MODEL_ORGS` only, in a run with no CRM tool, holds `org_facts` and no other CRM tool. A `no_egress` run sends no request. An org outside the flag has the same prompt, byte for byte. A member, a holder and an admin who did not connect the books find no ledger in the block, in `org_facts` or in the route. With `connected_by` as `migrated-from-mcp-servers`, nobody finds one | `test_company_model_brief.py`, `test_company_model_private_body_r8.py` |
| ONT-3c | On a real database, each relation of §11.1.3 comes from its fixture. A second pass writes nothing. A partial pass deletes no edge of an order that it did not read. The job stops at 80 calls. A Studio link goes when the record no longer names the other end, and a Books link stays. A line item and a `party_id` that a field rule hides are not in the names of the parent. A catalog product opens for a member with the CRM read only. A node with 31 edges returns `truncated`. A draft and an archived BOM version give no edge, and a version that turns `archived` ends the path before the next sweep. The title names a supplier, an item and an order, each by its entity. The card groups neighbours by area. Org B reads no edge of org A | `test_kg_supply_edges_r8.py`, `test_company_model_typing.py`, and extended: `test_kg_links_writer.py`, `test_api_org_read.py`, `test_job_effects_fence.py`, `test_flag_reload.py` |
| ONT-3d | The example of §11.1.9 gives its 5 hops, its two orders and its path line. The two answers of the seller equal the answers with no PO-7, byte for byte. A node with 100 closed and 3 open neighbours gives the 3. A start list with a next page gives no total. A node with more than 5 pages of closed edges is `unread`: the log line says so, and the answer has no other sign of it. A walk that runs out of time over open records is `cut`. A list of bare ids is refused. A partial input gives no total. The chat and a direct call give one figure for one measure. A member who did not connect the books gets no books figure from a measure or a path (§3.9 rule 2) | `test_company_model_path_r8.py`, `test_company_model_measures.py`, and `test_chat_parity.py` |
| ONT-3e | A known type passes and an unknown type is refused at publish. With an unknown type, an install, a draft save, `make_live` and a rollback pass. Each manifest of today stays valid. A publish makes one proposal and no certified binding. The plan card asks once for an object near a certified type, and never for one with no near type | `test_studio_company_type.py`, `test_company_model_nearest.py`, and `test_studio_consent.py` (extended) |
| ONT-3f | The resource gives the text of the route for the same member. A member who did not connect the books gets "A cost split is certified" and no ledger. `get_entity` shows the type and the area. A member with no read of a linked record gets no trace of it | `test_agent_edge_company_model.py` |
| ONT-3g | `--check` passes in CI. `--scripted` passes on each question and each hostile case. A wrong path, a wrong record or a figure changed by one fails | `test_company_model_eval.py` |

### 11.2 Rung 4 (ONT-4a, task 5332)

**Read at `origin/main` `b9615bfc78` on 2026-12-29.** The prefixes and the word "new" are those of §11.1.

**The result.** One late purchase order gives one finding. It reaches the person who can act and who can open the evidence. The card shows how the records link. It closes when the problem ends.

**The order of D276 binds.** `account_at_risk` (LOOP-29) is the first kind over several apps. The kinds of this section come after it. They use the router of LOOP-30, and this section adds no second one.

#### 11.2.1 A pattern is a finding kind (ONT-4b)

A pattern is data in the pack file of ONT-1c. It holds:

| Field | Example |
|---|---|
| Kind id, small letters and `_`, 40 characters at most | `late_supplier_order` |
| Root type | Purchase order |
| Path: a list of link types | *orders* Item, *is used by* BOM, *makes* Item, *is sold on* Sales order |
| Conditions on the root, and one named check from a closed list in code | Late, open, and the check `short_item` |
| Level | Fact |
| Point and group | `nudges`, `needs_you` |
| Reach class | `brief` |
| Gate number for the shadow week | 0.5 |
| Title and reason templates | "PO-7 is 9 days late and holds 2 orders" |
| One positive and one negative fixture | Invented records |

**Registration.** `G/company_model/patterns.py` (new, ONT-4b) builds one `KindDeclaration` for each pattern and calls `register` (`G/routes/shell/finding_contract.py:420`). `KindDeclaration` gains the field `level`, with the values `fact`, `association` and `forecast`. A kind of today has no level, and its card stays as it is.

**The point.** A pattern that asks for an act is a `nudges` kind. An `insights` kind has the group `info` and a reach class of `brief` at most (`check_declaration`, line 155). So patterns 1, 4 and 6 and the broken rule are `nudges`. The CHECK of the manifest points (`infra/postgres/324_package_registry.sql`) stays as it is, because pack data is not a package.

**Two fixed tables learn the kinds.** `base` (`G/routes/shell/feed_rank.py`) raises for a kind that it does not know, and `REACH_CLASS` (`G/reach/classes.py:38`) holds one row for each kind. ONT-4b adds a row to each table for each pattern kind. A test compares the two tables with the registry.

**The entity types.** `ENTITY_TYPES` (`finding_contract.py:49`) stays a closed list in code.

- ONT-4b adds `purchase_order`, `item`, `bom`, `sales_order` and `work_order`. LOOP-29 adds `company`.
- A test walks the "kind of" chain of each added id in `company_types.py` and the pack. The test fails when the chain reaches `person`, or when the id is no core or pack type.
- **A type of one company never enters the list.** Code relies on core and pack types only (§3.3). A finding on a company type drops at `check_finding`.

#### 11.2.2 Where a finding lives (ONT-4c)

A finding of a job needs a home, and it lives in the table of its app (`proactive_loop.md` §6.4 rule 3). ONT-4c adds one table, `company_findings`, with FORCE ROW LEVEL SECURITY and one writer. It holds pointers, dates and codes. It holds no name, no title, no quantity and no amount (D128).

| Column | What it holds |
|---|---|
| `organization_id`, `id` | The tenant, and the id of the row |
| `kind`, `root_ref` | The kind, and the root record as `<node kind>:<id>` |
| `inputs` | The refs of EVERY record that decided the condition, 200 at most, as JSONB (§11.2.6). It is whole or empty, and never a first part |
| `gap` | Null, or why the last check could not decide: `missing_number`, `too_many_records`, `cut` or `books_limit` |
| `chain` | The refs and relations of the path, 60 refs at most, as JSONB |
| `affected` | The refs of the affected orders, 60 at most. `affected_cut` is true when the path had more |
| `due_on` | The promised date of the root, or null. With several late lines, the earliest one |
| `rule_part`, `model_version` | The rule part of a broken rule, and the version of the model |
| `routes` | One entry for each recipient: the member, the step of LOOP-30, the affected refs for that member, and the time |
| `opened_at`, `last_seen_at`, `closed_at` | The times of the finding. A row with no `opened_at` is a gap and no finding |
| `close_reason` | `solved`, `root_gone`, `path_gone`, `rule_changed` or `kind_off` |

One partial unique index allows ONE open row for each organization, kind, root and `rule_part`. An empty `rule_part` counts as one value. So two broken rules on one order give two rows. A closed row goes after 90 days. The migration only expands (R6), and it takes its number at build time (R1).

**A gap has a row too.** A check that cannot decide writes its `gap` on the open row of that root. With no open row, it writes one with no `opened_at`. Such a row has no route and gives no card. A gap of a whole pass, such as `books_limit`, has no root. The writer deletes the row after the next full check.

The Questions tab reads the kinds and their gaps from this table. It shows "not covered: too many records", with no root, no name and no number. **Only an admin sees a gap line, and each other member sees nothing.** The line alone can show that hidden records exist.

#### 11.2.3 The runner (ONT-4c)

**One function, three starts.** `evaluate(org, kind, root)` in `G/company_model/runner.py` (new, ONT-4c) checks one root.

| Start | When | What it checks |
|---|---|---|
| Event | After the job of KG-29 for one record | The roots that this record can change. The walk goes back along each path that holds the type of the record. It also checks each open finding that holds the record in `inputs` or `chain`, because a removed line has no path back |
| Zoho Books pass | Inside `graph.supply`, after a full read of the open orders. Books sends no event | Each open purchase order and each open Books finding |
| Nightly repair | One job for each org, after 22:00 UTC | Each open Studio root, and each open Studio finding. From ONT-4f, also the states of the changed records (§11.2.9) |

- An event start is one job on the shared queue (`G/jobs/worker.py`). Its key is the organization, the kind, the root and the rule part. So ten changes of one order give one check. No new bus is made.
- **The job has its own walk, and it reads live fields.** The walk of §11.1.5 needs a member, and its edges can be a day old. So `walk_job` in `G/company_model/runner.py` never reads `kb_links` for a Studio step. It reads the link fields with `bound_values_sql` (§11.2.4), in both directions. A line that changed since the last sweep counts at once.
- For Zoho Books, `walk_job` uses the order lines that `graph.supply` read in the same pass. It uses no edge of an older pass.
- `walk_job` takes 6 hops, 500 records and 20 seconds. It has the path of the pattern and no open step. A step to a BOM takes the `active` version only. The one exception is the root of pattern 6, which is a `draft`.
- No result of `walk_job` leaves the job. The records open later, for each recipient (§11.2.6).
- `walk_job` reads each page of a step until its records end. Only the 500 records or the time make it `cut`. The handler limit of the worker is 240 seconds (`HANDLER_TIMEOUT`, line 142).
- The job opens at most 20 new findings for each kind in one night. The log line gives the number that it left. The next night takes the rest.
- Its effect is `own_rows`. It sends nothing. My Day and Reach read the table.

**One finding for one root cause.** The root is the upstream record: the late order, the single-source item, the new BOM version, or the record that breaks a rule. One late order that holds 12 orders gives one row. Each recipient gets one card.

**The batch key is `root:<root_ref>`.** `Finding.batch_key` exists (`finding_contract.py:93`), but `to_signal` drops it, and no code of Reach reads it today. Reach groups by its 15-minute window only. RE-11 and LOOP-28 do not own this change. ONT-4d puts the key in the facts, and the planner (`G/reach/plan.py`) then puts the cards of one key in one message. So "late" and "rule broken" on one purchase order come together.

The signal id is `<kind>:<row id>`, and it fits `SIGNAL_ID_PATTERN` (`G/routes/shell/state.py:119`).

**The fingerprint.** It is made from `due_on` and the affected refs. Each recipient can open all of them (§11.2.6). It is a new fact, `chain_fp`, in `STATE_FACTS` (`state.py:143`). So a snoozed card comes back when the date moves or a new order joins. A new order that the recipient cannot open ends the card for that person, with no message.

**How a finding closes.** Code closes a row only after a full read of the path shows one of these states:

1. The condition no longer holds: the goods came, the date moved, or the stock covers the need. The reason is `solved`.
2. The root record is gone (`root_gone`), or no path reaches an affected order (`path_gone`).
3. The rule was archived or changed (`rule_changed`), or the kind went to `off` (`kind_off`).

A failed read, a partial pass, a `cut` walk or a missing number never closes a row and never opens one. The same problem that returns later opens a new row. A member's act never closes the row for other members.

#### 11.2.4 The three patterns of ONT-4d

**Pattern 1, `late_supplier_order`.** The root is a purchase order.

| Step | Zoho Books | The Operations apps |
|---|---|---|
| Late | `delivery_date` is before today | The promised date of a line is before today |
| Open | The state maps to an open state of the certified life cycle | `status` is `sent` or `part_received` |
| Stock of the item | `stock_on_hand` of `get_item` | `on_hand_qty` of `item_valuation` |
| Incoming on OTHER orders | The quantity not yet received, on the lines of the other open purchase orders | The open lines, less the accepted quantity of the posted receipts |
| Open demand of a product | The quantity not yet shipped, on the lines of the open sales orders | The lines of the open sales orders, less the `issue` entries of `stock_ledger` whose `source` is that order or its delivery. With no such entry, nothing left the stock, so the shipped quantity is 0 |
| Need of the item | The open demand of the item itself | The formula below |

**The need of a component (Operations apps).** All quantities go to the base unit first, through `unit_conversion`.

```text
to_make = max(0, open demand of the product - stock of the product)
gross   = to_make x line_qty x (1 + scrap percent) / basis_qty
need    = max(0, gross - material issued to the open work orders of the product)
```

- `line_qty`, scrap percent and `basis_qty` come from the ONE `active` BOM version (`operations_apps.md` §7.1). A `draft` or `archived` version never counts.
- The issued material is the `consumption` entries of `stock_ledger` whose `source` is an open work order of the product.
- The needs of several products for one item add up. An item that is also sold as it is adds its own open demand.
- A unit with no conversion, or a product with no active BOM, is a missing number.

**The rules of the check.**

- **Short** means: stock plus incoming on other orders is below the need. Without "short", no finding opens. A late order that blocks nothing is no risk.
- **Who reads the numbers.** For Zoho Books, `graph.supply` holds the lines of the open orders in memory. It adds one `get_item` call for each item of a late order, 20 at most. So `org_read` keeps one supply caller. For Studio, `bound_values_sql` serves patterns and rules (below).
- **A number that is missing opens no finding, and it closes none.** The row holds the gap `missing_number` (§11.2.2), and the Questions tab shows the pattern as "not covered".
- The affected orders are the open sales orders that need the short item. The path takes the item itself, or one BOM level in v1.
- No table keeps a quantity. The runner compares the numbers in memory and drops them.
- **The Books limit.** 60 calls serve the lists and the open orders, and 20 serve the items. Each open order takes one call. So pattern 1 runs on Books only for a company with fewer than about 55 open orders. Above that, each pass is partial, and the page says "Too many open orders for this check". A cursor does not help, because the need adds up ALL open orders at one time.

**The read of the bound fields.** `bound_values_sql` in `G/studio/objects_store.py` (new, ONT-4c) serves the org job, as `relation_links_sql` serves the sweep. It gives the record id and the values of the bound fields that a check names. It skips a sensitive field, and a computed field that reads one. A skipped field is a missing number.

| Field | What the job gets |
|---|---|
| Relation, select, checkbox (ONT-4c) | The value. A line object gives its lines and their parent |
| Number, money, percent, quantity, date and datetime (ONT-4d) | The value |
| A value that a formula fills, such as `purchase_order.total` (ONT-4d) | The stored value. A formula is a rule and no field type, and the store keeps its result as money or a number (`objects_store.py:127`) |
| Person (ONT-4c) | The address, for the owner step of the router only. It never goes to a rule or a row |
| Text that the certified binding marks as a record ref (ONT-4c), such as `stock_ledger.source`, `purchase_order.party_id` and `work_order.task` | The ref, only when the whole value has the shape of one: a UUID, or `<object>:<UUID>`. The job can also give exact refs, and get the ids of the records that hold one. A value of another shape gives nothing |
| Each other text | Nothing, so it is a missing number |

So no free text enters the job, and none leaves it. The match is equal or not equal, with no `LIKE` and no part of a word.

**Pattern 4, `single_source_item`.** The root is an item. The item has one supplier over the purchase orders of the last 12 months, and at least 3 products with open sales orders use it. The text says "bought from one supplier in 12 months". It never says "has one supplier". It needs a BOM, so it does not run on Zoho Books alone.

**Pattern 6, `design_change_open_orders`.** The root is a BOM version. No store links an engineering change to a BOM or a revision today. So v1 uses the event that a store holds: a new `draft` version of a product that has an `active` version (OPM-4). The affected orders are the open sales orders and work orders of that product. The engineering change itself joins the path when a store holds the link.

**What each source needs.** The Operations variants need OPM-3, OPM-4, OPM-5 and OPM-11, and the tests use a fixture package. **The Rung 4 demo uses the Operations apps.** So the demo waits until those four are live on the pilot. Zoho Books alone is not a demo source, because of the limit above.

#### 11.2.5 A broken company rule (ONT-4d)

One kind, `rule_broken`, serves every rule. The row names the rule part. A rule becomes a check only when its certified part has a **checkable form**:

```json
{"type": "purchase_order",
 "when": [{"attribute": "total", "op": "gt", "value": 500000}],
 "must": {"attribute": "status", "op": "in", "value": ["approved", "sent", "received"]}}
```

- `must` is one condition on an attribute, or `{"link": "<link type>", "exists": true}`.
- The operators are a closed list: `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, `is_empty` and `not_empty`. `G/company_model/rule_check.py` (new, ONT-4d) holds it. No free expression exists.
- The type, the attributes and the link must have a certified binding. The type must be in `ENTITY_TYPES`. A type that is a kind of person is refused at certify (ALN-Q5).
- **The types of v1** are `purchase_order`, `item`, `bom`, `sales_order` and `work_order`. A rule on another type stays prose. "Every dispatch ties to a sales order" (§3.6) is one: no store holds a dispatch, and Dispatch is not in `ENTITY_TYPES`.
- **The read of the attributes.** For Studio it is `bound_values_sql` (§11.2.4). For Zoho Books it is the list row that `graph.supply` holds in memory. An attribute with free text cannot be in a rule. A record ref in a text field serves a `link` condition only.
- An attribute that the job cannot read opens no finding and closes none.
- The rule checks records that were made or changed on or after the `valid_from` of its version. So a new rule does not open a finding for each old record.
- A draft, an archived rule and a rule in prose only give no finding. The review shows "Mira cannot check this rule".
- The finding quotes the certified sentence of the rule and names its version. It never names a member as the cause.

#### 11.2.6 Who gets it

The router of LOOP-30 decides: the owner of the record, then the lead after 2 days with no act, then an admin. ONT-4c calls it once for the root and once for each owner of affected orders.

LOOP-30 knows two owners today: the CRM `owner_email` and `pm_projects.lead`. ONT-4c adds one: the person field that the certified binding of the attribute "owner" names. The LOOP-30 row now says so. `studio_records.created_by` is no owner, because an import writes the importer there.

| Record | Its owner |
|---|---|
| Sales order with a customer that is a CRM company | `crm_companies.owner_email` (`infra/postgres/144_crm.sql:88`) |
| Sales order with no CRM company, purchase order, BOM (Studio) | The bound owner field. `operations_apps.md` §6.2 gives the purchase order no such field, so the admin step takes it until OPM-3 adds one |
| Work order | The lead of the project of its task (`work_order.task`, then `pm_projects.lead`). With no task, the bound owner field |
| An item, a broken rule with no owner | No owner. The router goes to its admin step. ONT-Q2 asks for the area holder |

The name in `salesperson_name` of Zoho Books never routes, because a name is no member.

A message by Reach to a routed person needs RE-11. Without it, the card shows on My Day only.

**The recipient must open each evidence record** (LOOP-30). The evidence is 3 records at most (`EVIDENCE_MAX`, `finding_contract.py:52`): the root, the short item, and the first affected order of that recipient. The `visibility_scope` of the copy is the address of the recipient.

**The evidence is not enough.** A card tells that a condition holds, so it can reveal a record that is not on it. An example: the stock is 40 and SO-1 needs 30. A card then shows that another order exists. So a person gets the card only when BOTH lines hold:

1. The person can open every record in `inputs`, with each field that the check used. For pattern 1, that is ALL open sales orders that the need counts. It is also the root, the item, its stock, the other purchase orders, the receipts, the BOMs and work orders.
2. The person can open each step from the root to each counted order.

Else the router goes to its next step, the admin too. When no step passes, nobody gets the card.

**More than 200 inputs.** The most used item can pass this limit. The rules are fixed:

1. With no open row, no finding opens. The row holds the gap `too_many_records`, and the Questions tab shows it.
2. An open row that grows past 200 stays open. Its `gap` is `too_many_records`, its `inputs` are empty, and its card hides for everybody. No message goes out.
3. No check closes a row from a list that is not whole. When a later check has 200 inputs or less, the gap goes. Then the row closes, or its card comes back.

**The read of an input (ONT-4c).** `open_hits` cannot do this check. It gives a title and no field. It opens a Studio record only when its object is in `shell.search`. `open_records` also swallows an error and stops at its deadline, so `strict=True` never sees the failure of Studio (`G/studio/graph_records.py:128`).

So ONT-4c adds one function, `read_inputs` in `G/company_model/inputs.py` (new). It takes a member, the refs, and the used fields of each ref. A Studio record is read through the door of its object:

1. `running_app` (`graph_records.py:80`) gives the app as the member runs it. No app means not readable.
2. The app must declare a read of the object (`_reads_declared`, `G/studio/search.py:184`). `shell.search` does not count here, and nothing joins it. A card is no search.
3. `query_hidden_keys` (`G/studio/objects_store.py:3750`) gives the fields that the member has no right to. One used field in that list means not readable. So does a sensitive field, and a field that the installed version does not declare. So a hidden value never reads as an empty one.
4. `read_records_by_id` (line 4333) reads the records under the row rules, 200 in one call. A record that does not come back is not readable. The lines of an order are read in the same way, through their own object.

It returns the title and the used fields of each readable record. The link fields are among them, so code checks line 2 above from the same answer. A record of a core app opens with `open_hits` and `strict=True`, because no check uses a field of one.

**A failed read is no answer.** `read_inputs` raises on each error, on a time-out and on a deadline that ends before the last record. It never returns a part of the records. Then the route stays as it is, and the next run tries again. The finding never moves to the next person for that reason.

The router, the feed read and the chat of the card use this one function. It reads the shared Studio store, so ONT-4c has its gate (§12.3).

**Zoho Books data goes to one person.** A finding with a Books ref in its `inputs` or its `chain` routes to the member in `connected_by` of that connection only (`G/connections/store.py`). It goes to no other step, also when another member can open each record. That member must still hold the grant.

`proactive_loop.md` §8.5 also names a wider D12 subject on the connection. No field holds one today, so this design does not use it. So "the owner of each order, then procurement" (§7.2) holds for the Operations apps only (D262.3, D263).

**A second check runs at read time.** The provider runs both lines above again as the member, on each feed read. One closed record drops the whole card with no trace. A read that raises hides the card for that read and changes no route.

#### 11.2.7 The card (ONT-4e)

**The provider.** `G/company_model/needs.py` (new, ONT-4d) registers the source `company_model` with `register` (`G/routes/shell/needs.py:1223`), feed only and gated by `MY_DAY_PROVIDERS`. Its feature is `chat`, as for the provider `org_usage`. It reads the open rows that route to the member. It builds a `Finding`, calls `deliver` (`finding_contract.py:372`) and gives the signal.

**What the card shows, in order:**

1. The title: "PO-7 is 9 days late and holds 2 orders, 1 of them yours".
2. The level as one word: Fact, Pattern or Forecast. "Pattern" is the plain word for an association, and its text says "consistent with".
3. The chain as one line of links: PO-7 → Rod 8 mm → Frame A → SO-1. Each name opens its record. The card shows 6 steps at most.
4. "Seen in Purchase orders, today 03:40": the source and the time of the read.
5. The buttons Acted, Already known and Not useful, and "Open chat".

**The number is honest.** It counts the affected orders that this member can open. When `affected_cut` is true, the text says "at least N", and N is that same count. The card never shows a number from the row. The chain is always whole, because a person who cannot open a step gets no card.

**How the data gets there.** `to_signal` (`finding_contract.py:100`) drops the evidence today. ONT-4e puts `level`, `chain` and `evidence` in the facts of the signal. `build_cards` (`G/routes/shell/feed.py:2150`) passes them to `FeedCard.tsx`. The text comes from code templates, with no model.

**The verdict buttons.**

| Button | What it writes | What it counts as (LOOP-32) |
|---|---|---|
| Acted | The state act `acted` of today | Acted |
| Not useful | The state act `not_useful` of today | Not useful |
| Already known | A new state act `known`. It hides the card until its fingerprint changes | Neither. The rate leaves it out |

**The card does not call `rate_alert`.** That function takes only a rule of `exceptions.RULES`, and only an alert that Reach sent (`G/reach/outbox.py:324`). A pattern kind is no such rule. LOOP-32 counts these kinds from the state acts, and its row now says so.

No store holds "Already known" today. `my_day_card_state.dismiss_reason` allows `dismiss` and `not_useful` only (migration 258). The migration of ONT-4c widens that CHECK with `known` (R6). `Action` (`state.py:122`) and the state map of the feed gain it in ONT-4e.

**One item, one chat (D276, `proactive_reach.md` §19).** The card is the item, and My Day is its home. "Open chat" uses the link and the open route of NDG-3, and it adds no second chat. Code writes the first message from the finding: the title, the chain and the evidence as links. The server reads the finding again as the member on each open.

A message with several items opens My Day. When the row closes, the card goes, and the chat gets one line with the reason.

#### 11.2.8 Shadow, then live

1. Each kind starts at `off`. The modes `PROACTIVE_KIND_MODES` and `PROACTIVE_KIND_ORGS` turn it to `shadow` (`kind_mode`, line 336).
2. In shadow, the runner writes the rows and the routes, and the provider shows nothing. So `company_findings` is the shadow record of these kinds. `shown_of` (`G/routes/shell/finding_shadow.py`) reads it. No second shadow table is needed here.
3. The gate number of each kind is 0.5. Half of the findings must match an act on the record inside 24 hours. The owner can change the number first.
4. The measure needs 5 members or more. A pilot with fewer gives `too_few`. Then the owner reads the list of findings and decides.
5. The flip to `on` stays with the owner (§12.3), with captures first.

#### 11.2.9 A workflow starts on a life-cycle event (ONT-4f)

1. **The trigger names a type and a state,** such as "a Purchase order becomes Received". It is an event trigger with the source `company_model`, the event type `company_model.lifecycle.entered`, and a filter with `type` and `state`. The matcher takes only the keys that it knows (`RECORD_FILTER_KEYS`, `G/routes/workflows/triggers.py:65`). So ONT-4f adds `LIFECYCLE_FILTER_KEYS` for this source, to the matcher and to the save check.
2. **ONT-4f writes the states.** KG-30 gives the signal and its one writer, and its row names no app that feeds it. So `G/company_model/states.py` (new, ONT-4f) reads the state of a record and gives it to that writer.

   | The type binds to | When the state is read |
   |---|---|
   | A Studio object | In the job of KG-29 for that record, and in the nightly repair of the changed records |
   | A Zoho Books order | In `graph.supply`, from the list row |
   | A core type | Not in v1. The CRM topics of today serve a deal |

   When the state changes, ONT-4f sends ONE event after the commit. It adds one row to `EMIT_SITES` (`G/core_events.py:295`), and no new bus. `tests/unit/test_core_app_events.py` holds that table.

   **The writer of KG-30 gives the last state.** It writes the new signal and returns the state before it, in one transaction. The same state again writes nothing and gives no event. So the event job and the nightly repair never send the same change twice.

   **A rebuild of the signals sends no event.** It runs with `rebuild=True`, and the send step then does nothing.

   **The repair finds a change that a lost job missed.** The nightly repair checks more than open roots here, because a record that closed is no open root. It reads each record of a bound Studio life cycle that changed in the last 7 days (`studio_records.updated_at`). A state that differs from the last signal goes to the writer, and the event goes out late. The repair sees only the state of now. So two changes on one day with two lost jobs give one event.
3. **The payload holds ids only:** the type, the state, the record ref and the kind of actor. It holds no name and no value.
4. **The state is the certified one.** The binding of the life cycle maps the words of the source to the states of the model. A word with no map sends no event. A record that is seen for the first time sends no event, so a first import starts nothing. A signal that the purge dropped counts as never seen.
5. **The editor offers it** through `event_topics` (`G/routes/workflows/catalog.py:329`), only for an org on `COMPANY_MODEL_ORGS` and `CORE_EVENTS_ORGS`. `_validate_event_filter` (`G/routes/workflows/crud.py:725`) refuses a filter on this source today. ONT-4f lets it pass, and refuses a type or a state that the certified model does not hold.
6. **The author must be able to open the record.** `_author_may_hear` (`G/routes/workflows/triggers.py`) checks the Studio source only today. ONT-4f adds the source `company_model`: it opens the ref as the author, and a failure starts nothing.
7. **The storm caps of the CRM events hold** for this source too. The code tests the CRM source by name today, so ONT-4f adds this one. `WORKFLOW_UNATTENDED_ORGS` still gates each run.
8. **Zoho Books is late.** Its state changes show after the nightly pass. The editor says "checked once a night" beside such a type.

A type or a state that a new version archives stops the trigger. The workflow then shows "Your company model no longer has this state".

#### 11.2.10 Worked example

The records are those of §11.1.9, in the Operations apps.

The stock is 40 rods and no finished frame. Each frame takes 1 rod, with no scrap. No other order brings rods. SO-1 is for 30 frames and SO-2 for 50. PO-7 has no owner field (§11.2.6), so its step is the admin, Priya. Dev owns "Asha Tools" and Meera owns "Brill Labs".

1. On 21 December, the nightly repair checks PO-7. It is late and open. Stock 40 plus 0 is below the need of 80, so the item is short.
2. One row opens: kind `late_supplier_order`, root PO-7, affected SO-1 and SO-2. The `inputs` are PO-7, the rod, its stock, B-2, Frame A, SO-1 and SO-2.
3. Priya and Dev can read all of them. Each gets a card that says 2 orders. The card of Dev adds "1 of them yours".
4. Meera cannot open purchase orders. Her step is skipped, and her lead is next. The lead can open all the inputs, so the lead gets the card.
5. Priya moves the promised date to 5 January. The event starts a check. PO-7 is not late now, so the row closes with `solved`, and the three cards go.
6. On 6 January PO-7 is late again. A new row opens.

**The hidden order.** A rule hides SO-2 from Dev. The stock covers SO-1 alone, so a card would tell Dev that another order exists. Dev is skipped, and his lead is next.

**The same data in Zoho Books.** "Brill Labs" buys the rods themselves, so no BOM is needed. One row opens after the nightly pass. It reaches only the admin who connected Zoho Books.

#### 11.2.11 Failure and edge cases

| Case | Result |
|---|---|
| 50 roots break at once after an import | 20 new findings on the first night, 20 on the second and 10 on the third, for each kind. One message for each batch key inside the Reach budget |
| The order has no promised date | It is never late. The Questions tab shows the gap |
| Two people own the affected orders | One row, and one card for each person who can open every input |
| No step can open every input | The row stays with no route. The log line counts it, and no person learns of it |
| The model version changes while a row is open | The next check uses the new version. A path that is gone closes the row |
| The event job is lost | The nightly repair finds the root |
| An org leaves the flag | The provider and the runner stop. Open rows close with `kind_off` at the next repair |
| A supplier name in a title holds an instruction | The chat fences text from outside as data (§19.1 of `proactive_reach.md`) |

#### 11.2.12 The build rows, with the fixed "done when"

Each row needs the Rung 3 demo (task 5307) first (D281). Each row needs `COMPANY_MODEL_ORGS`, and each kind has its mode.

| Row | Done when | Fence (new) |
|---|---|---|
| ONT-4b | Each pattern of the pack registers with a level, a gate number and two fixtures. A type with `person` in its "kind of" chain fails. A company type fails. Each kind has its row in the two fixed tables. The kinds of today do not change | `test_company_pattern_kinds.py`, and `test_finding_contract.py` (extended) |
| ONT-4c | On a real database, one root with 12 affected orders gives one row. Two broken rules on one root give two rows. A second check writes nothing new. An event and the nightly repair give the same row. A partial pass and a missing number open and close nothing. A line of an order that changed after the last sweep changes the result of the event check, with no new sweep. Each close reason has its case. **A person who cannot open one input gets no card, and the next step is asked,** also when the three evidence records open. A member with the app opens an input whose object is not in `shell.search`, such as a stock ledger entry. A used field that is hidden from the person counts as not readable, and an empty one as readable. **A Studio read that fails or times out moves no route,** and it shows no card for that read. With 201 inputs, no finding opens and the Questions tab reads "not covered: too many records" for an admin. Another member sees no gap line. An open row that grows to 201 inputs stays open with no card, and its card comes back at 200. `bound_values_sql` gives no free text and no sensitive field. A record ref matches only when it is equal, and a ref field with other text gives nothing. A finding with a Books ref in its inputs or its chain routes to `connected_by` only, also when another member can open each record. Org B reads no row of org A | `test_company_findings_r8.py`, and extended: `test_job_effects_fence.py`, `test_nudge_route_r8.py`, `test_tenant_coverage.py` |
| ONT-4d | The example of §11.2.10 gives its rows and recipients, and the hidden order gives Dev no card. The need passes a case for each term: scrap, `basis_qty`, a unit, a part delivery, issued material, finished stock and a draft BOM. A missing number gives no finding. Patterns 4 and 6 pass a positive and a negative fixture, and a hidden input for each. A rule in prose gives none, a rule on a type outside the five gives none, and an old record gives none. A rule on `purchase_order.total` reads the value that the formula stored. The issued material is found through `stock_ledger.source`. In `shadow`, no feed shows a card. Two kinds on one root give one message | `test_company_patterns_r8.py`, `test_company_rule_check.py` |
| ONT-4e | The card shows the level, the chain and the three buttons, in light mode and at compact density. "Already known" is stored, hides the card and counts in no rate. "Not useful" writes the state act and no Reach row. With `affected_cut`, the text says "at least N" with the count of this member. A member who loses one input loses the card. "Open chat" opens the one chat | `FeedCard.test.tsx` (new), `test_company_finding_card_r8.py`, and the UI conformance suite |
| ONT-4f | A state change starts the workflow once. A first import starts none, and a rebuild starts none. With the event job lost, the nightly repair starts it once, also for an order that is closed now. The event job and the repair of one change start it once. A Studio order and a Books order each write their state. An author who cannot open the record starts none. An unknown state is refused at publish. The payload has no name. The matcher starts a run for the right type and state only | `test_company_lifecycle_trigger_r8.py`, `test_kg_signals_r8.py` (KG-30, extended), and `test_core_app_events.py` (extended) |

**Settle these points in the audit before each build** (from the audit of 2026-12-29).

- **ONT-4d.** `stock_ledger.source` is free input on the movement form. An issue typed "SO-1" has no record ref, so the need would count it twice. Treat such an issue as a missing number. A delivery-note ref also needs a step to its order.
- **ONT-4c.** The `<object>` part of a ref must be a declared object name. State the `Viewer` that `read_inputs` builds, and whether a member needs `feature:studio`. An empty `inputs` list never counts as "can open all".
- **ONT-4f.** A stop after the write commits and before the event goes out can lose that event. The repair then sees the same state.
- **ONT-1f or ONT-1g.** One of them builds the request "connect the books again".
- **ONT-3d.** A "books figure" means a money measure of §3.9.

ONT-4e also needs ONT-4c for its migration and ONT-4d for its provider. It needs NDG-3 for the chat link.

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
| Gate | The Studio store changes of ONT-3c, ONT-3e, ONT-4c and ONT-4d (shared seam) | at each of the four |
| Gate | The `compute:` flip (KG-25) and the `compute_run` production flip | at ONT-3d, ONT-6c |
| Gate | Each production flag flip, with captures first (D218) | at each demo |
| FIN-Q1 | Who holds the Finance area of the pilot | The admin who connected the books, until option (b) (D263) |
| FIN-Q2, closed | The part kind of §3.2 that holds the cost split | A rule part with a table of ledgers, classes and keys. ONT-3a decided it (§11.1.5) |
| ONT-Q2 | May a finding with no record owner go to the holder of its area, before the admin? D257.3 allows the holder for a model question only | Yes, after the same access check. Until the answer, the admin step of LOOP-30 takes it |
| ONT-Q3 | May one equal SKU join an item of Zoho Books and an item of the Operations app? No key joins them today | Yes, as a later row with its own flag. Until then, no path crosses the two stores at an item |
| ONT-Q4 | Does the work order of OPM-5 get an optional link to its sales order? | Yes. Until then, the path goes through the finished item |
| Gate | The flip of each pattern kind from shadow to on (§11.2.8) | at the Rung 4 demo |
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
| A supply edge comes only from a full read of its order, inside one tenant | `test_kg_supply_edges_r8.py` (P, ONT-3c) |
| A path shows nothing behind a record that the member cannot open | `test_company_model_path_r8.py` (P, ONT-3d) |
| One open finding for each root, and a partial read closes none | `test_company_findings_r8.py` (P, ONT-4c) |
| No kind of person is the entity of a finding | `test_company_pattern_kinds.py` (P, ONT-4b) |
| Only the member who connected the books reads the table of a cost split | `test_company_model_private_body_r8.py` (P, ONT-3b) |
| One function reads `company_models.body`, and a save never changes a private part of another member | `test_company_model_one_body_reader.py`, `test_company_model_store_r8.py` (P, ONT-1b) |
| A card reaches only a person who can open every input of its condition | `test_company_findings_r8.py`, `test_company_patterns_r8.py` (P, ONT-4c, ONT-4d) |
| A value shows only from a record the reader can open | `test_company_model_read_r8.py`, `test_company_model_card_r8.py` (P) |

```bash
# ONT-0 (this spec). pr-check runs them. A skip is not a pass.
uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py tests/unit/test_cohesion_map.py -q

# ONT-0 ste-lint: the two new files whole, then the added lines of the changed files
node .claude/hooks/ste-lint.mjs project-docs/specs/company_model.md project-docs/research/company_ontology_2026-12.md
git diff origin/main...HEAD -U0 -- project-docs ':!project-docs/specs/company_model.md' ':!project-docs/research/company_ontology_2026-12.md' | grep '^+[^+]' | cut -c2- | node .claude/hooks/ste-lint.mjs --text --tier strict

# ONT-1a, ONT-1c, and the source test of ONT-1b (hermetic)
uv run pytest tests/unit/test_company_types.py tests/unit/test_company_packs.py tests/unit/test_company_model_one_body_reader.py -q

# ONT-1b, ONT-1d, ONT-1e, ONT-1g (R8: a real database first, see engineering_practice.md §1.1)
uv run pytest tests/unit/test_company_model_store_r8.py tests/unit/test_company_model_seed_r8.py tests/unit/test_company_model_read_r8.py tests/unit/test_company_model_certify_r8.py -p no:xdist -rs -q

# ONT-3b to ONT-3g (the R8 files need a real database)
uv run pytest tests/unit/test_company_model_brief.py tests/unit/test_company_model_typing.py tests/unit/test_kg_links_writer.py tests/unit/test_company_model_measures.py tests/unit/test_studio_company_type.py tests/unit/test_studio_consent.py tests/unit/test_agent_edge_company_model.py tests/unit/test_company_model_eval.py tests/unit/test_company_model_nearest.py -q
uv run pytest tests/unit/test_api_org_read.py tests/unit/test_job_effects_fence.py tests/unit/test_flag_reload.py tests/unit/test_chat_parity.py -q
uv run pytest tests/unit/test_kg_supply_edges_r8.py tests/unit/test_company_model_path_r8.py tests/unit/test_company_model_private_body_r8.py -p no:xdist -rs -q

# ONT-4b to ONT-4f (the R8 files need a real database)
uv run pytest tests/unit/test_company_pattern_kinds.py tests/unit/test_finding_contract.py tests/unit/test_company_rule_check.py tests/unit/test_job_effects_fence.py tests/unit/test_core_app_events.py tests/unit/test_tenant_coverage.py tests/unit/test_flag_reload.py -q
uv run pytest tests/unit/test_company_findings_r8.py tests/unit/test_company_patterns_r8.py tests/unit/test_company_finding_card_r8.py tests/unit/test_company_lifecycle_trigger_r8.py tests/unit/test_nudge_route_r8.py tests/unit/test_kg_signals_r8.py -p no:xdist -rs -q
(cd workbench/control_plane && npx vitest run src/lib/shell/FeedCard.test.tsx)
```

---

## 14. Current file paths (verified 2026-12-05 at `35cc7e6b0e`)

§11.1 and §11.2 name more paths, read on 2026-12-29 at `b9615bfc78`.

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
| New, not on `main`: `packages/acb_common/acb_common/company_packs/`, `apps/services/gateway/gateway/company_model/`, `apps/services/gateway/gateway/kb_entities/graph_supply.py`, `evals/company_model/` | Written by the rows of §9 |

---

## 15. What other apps do

`project-docs/research/company_ontology_2026-12.md` holds the notes, each source with its type, what we take, what we skip, and its "Not verified" marks. In short:

- **The large vendors** build the model from data and use (Snowflake, Databricks), from a BI model (Microsoft Fabric IQ), or by hand with consultants (Palantir). All of them let the AI draft and a person approve.
- **We found no large vendor that builds a typed model by an interview of people.** Two 2026 startups (Ontora, Sona8) interview employees, and they output insights and process maps, not a typed model.
- **The method** (OntoChat and the competency-question papers): start from a role story, and keep each question as a test. Show the evidence, so that a person does not accept a wrong draft.
- **Our opening:** an interview by role that writes a typed model bound to real data. We also found nobody who checks claims against data, reads the small-company stack, detects drift, or forecasts with a measured record.
