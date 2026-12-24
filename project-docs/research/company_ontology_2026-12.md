# Company ontology: how others build and keep a company model (2026-12-05)

**Status: research record.** It owns no work and no status. `specs/company_model.md` (WS-ONT, D257) owns the plan, and Metorite holds the state (D118). Epic: task 5304. Plan: task 5296.

**Who did the research.** Two research agents of metorite-78, on 2026-12-05, for the owner. Most items come from search results and a few full pages. The comment "Research notes, 2026-12-05" on task 5296 holds the same notes, with each URL.

**Check each fact against its source first.** A record describes the products at its date. Each "Not verified" mark stays.

---

## 1. The question

The owner asked on 2026-12-05 for a formal company ontology. Mira asks the members by role and builds it with them. It covers sales, operations, after-sales, inventory, procurement, bill of materials and product design. The AI uses it to find and forecast risks and opportunities across silos. The owner asked how other companies collect this, how the UX should work, and how the model changes with the company.

This record extends `research/company_intelligence_2026-11.md` (task 4150) and `semantic_model.md` §16 (helix-foundry, task 4964).

## 2. Vendors

| Source | What it does | Source type | We take | We skip, and why |
|---|---|---|---|---|
| Palantir Foundry Ontology and AIP | Object types, link types, action types, functions. Built by hand in Ontology Manager, with bootcamps of 1 to 5 days. A change goes on a branch, and a proposal works like a pull request. A merged proposal has no undo | Vendor doc | The words objects, links and actions (SEM-20 already took them). A branch, then a reviewed proposal. An alert opens its data and records a verdict | The services-led build. A small company cannot pay for it |
| Microsoft Fabric IQ ontology (preview) | Entity types, properties, typed relationships, rules in plain words, metrics, data bindings. Made from scratch, from Power BI models, by an agent that proposes changes for review, or from RDF and OWL | Vendor doc, preview | Rules in plain words and metrics as parts of the model. Proposal first. A binding from each type to its data | Bootstrap from a BI model. A small company has none. Gartner notes such models can be incomplete |
| Snowflake semantic views, Autopilot, OSI | Tables, relationships, facts, metrics, verified queries. Autopilot proposes from query history, and nothing applies itself. OSI is an open YAML shape | Vendor doc | Verified queries (SEM-8). A queue of suggestions. OSI as a later export | Inference from query history. A small company has little SQL |
| Databricks Genie, knowledge store, Genie Ontology | Three channels: learned, imported and modeled. "Modeled knowledge is more authoritative than learned knowledge" | Vendor doc | The authority order of `company_model.md` §3.8 | Learned items that nobody can edit |
| Salesforce Data 360, Tableau Semantics | A semantic model from prompts in plain words | Vendor marketing | Nothing new | Mechanics Not verified |
| SAP knowledge graph and Joule | RDF, OWL, SPARQL, SHACL. A view of the ontology for each domain. Acts run as the end user | Vendor doc and marketing | A view for each area. Acts as the member (we already do this) | A triple store |
| ServiceNow Knowledge Graph | A designer with no code over existing tables | Vendor doc | Nothing new | Not verified past the designer |
| Celonis Process Intelligence Graph | Orders, purchase orders, invoices and their events, as one object-centric model | Vendor doc | Events on objects as the base of process risk. Our timeline (KG-30) is the seam | OCEL 2.0 detail Not verified |
| o9 and Aera | A supply chain graph. Aera ships measures and decision templates | Vendor marketing | Packs that ship with measures and patterns | Claims Not verified |
| Kumo AI (KumoRFM) | A pre-trained model that predicts over joined tables, with no hand-built ontology | Paper, docs | A later test of an outside prediction model, only against our baseline | A new vendor before our own baseline exists |
| Glean | A graph of content, people and activity | Vendor marketing | Nothing new | Documents, not business rules |
| Atlan, Collibra | Agents draft descriptions and maps, and people govern | Vendor marketing | Draft, then a person certifies (D235.4, already ours) | Acceptance claims Not verified |
| Ontora (YC 2026), Sona8 (YC 2026) | An AI interviews each employee and maps how work gets done. The output is insights and process maps | YC launch pages | Proof that people accept an AI interview at work | Neither shows a typed model, data bindings or upkeep |

**What nobody fills, as far as we found:** an interview by role that writes a typed model bound to data. A check of what people say against what the data shows. Tally, Zoho Books, WhatsApp and spreadsheets as sources. Drift detection. Forecasts grounded in a model that the customer confirmed. Industry packs with BOM and after-sales.

## 3. Methods (papers)

- **OntoChat** (arXiv 2403.05921, follow-up 2408.15256). Stories become competency questions, and the questions test the draft. A blank chat failed. Fixed templates worked. **We take:** start each session from a role story, and keep each question as a test (`company_model.md` §4.3).
- **IDEA2** (arXiv 2604.01344), **OE-Assist** (arXiv 2507.14552), and papers on competency questions (arXiv 2504.17402, 2604.23090, 2604.16258). Experts rate questions that an LLM drafts. Human accuracy fell when the LLM guided them wrongly. **We take:** show the evidence and the confidence, and tick no box for the person.
- **Elicitation techniques** (Southampton eprints 252310). Laddering gives a hierarchy. Card sorting gives groups. A grid gives attributes. **We take:** each one as a chat turn. **Not verified:** the best number and order of questions.
- **Graphiti and Zep temporal model** (arXiv 2501.13956). Valid-from, valid-to and recorded-at. A contradiction closes the old fact. **We take:** versions with a valid-from date (ONT-5d). `kb_links` has no such column yet.

## 4. UX and alerts

- **Palantir alerting pattern** (vendor doc). Ranked alerts. Each opens its data. One button records the verdict with the reason. **We take:** LOOP-32 holds the verdict.
- **ThoughtSpot Monitor** (vendor doc). Each subscriber sees only the rows that they can read. **We take:** the same as D236.2.
- **AWS Well-Architected alert guidance** (vendor doc). Tie an alert to a measure, group related alerts, route by owner, and review the alerts that nobody acted on. **We take:** LOOP-31 to LOOP-33, and one finding for each root cause.
- **Supplier risk tools** (Interos, Resilinc, Everstream). Risk moves along supplier tiers. Vendor claims only. **Not verified:** a method for lead-time propagation through a BOM. We design it and measure our own hit rate (`company_model.md` §7.3).
- **Dropped:** the Perspective AI onboarding figures. `onboarding.md` §12.1 already rejects that source.

## 5. Sources

One source on each line:

- palantir.com/docs/foundry/ontology/core-concepts/
- palantir.com/docs/foundry/ontologies/ontologies-proposals
- palantir.com/docs/foundry/ontologies/branching-ontology
- palantir.com/docs/foundry/use-case-patterns/alerting-workflow/
- learn.microsoft.com/en-us/fabric/iq/overview
- learn.microsoft.com/en-us/fabric/iq/ontology/overview
- gartner.com/en/insights/gartner-first-takes/microsoft-fabric-iq
- docs.snowflake.com/en/user-guide/views-semantic/autopilot
- snowflake.com/en/developers/guides/getting-started-with-apache-osi/
- docs.databricks.com/aws/en/genie/genie-ontology
- tableau.com/products/tableau-semantics
- architecture.learning.sap.com/docs/ref-arch/e15602
- servicenow.com/docs/r/intelligent-experiences/exploring-knowledge-graph.html
- docs.celonis.com/en/process-intelligence-graph.html
- o9solutions.com/resources/a-guide-to-the-o9-enterprise-knowledge-graph
- aeratechnology.com/decision-intelligence-faq/
- arxiv.org/pdf/2604.12596
- docs.glean.com/security/knowledge-graph
- collibra.com/blog/let-ai-do-the-mapping-introducing-collibra-s-semantic-agents
- ycombinator.com/launches/PyU-ontora-read-your-company-like-a-book
- fondo.com/blog/sona8-uses-voice-agents-to-uncover-how-employees-actually-work
- arxiv.org/abs/2403.05921
- arxiv.org/html/2408.15256v3
- arxiv.org/html/2604.01344v1
- arxiv.org/html/2507.14552v1
- eprints.soton.ac.uk/252310/
- blog.getzep.com/beyond-static-knowledge-graphs/
- docs.thoughtspot.com/cloud/latest/monitor
- docs.aws.amazon.com/wellarchitected/2023-10-03/framework/ops_workload_observability_create_alerts.html
