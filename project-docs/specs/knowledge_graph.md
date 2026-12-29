# Knowledge graph — one graph of pointers behind `search_company`

**Status: ACTIVE, 2026-10-29 (D128, D132).** Board row **WS-KG**, Metorite
epic 783. This spec is KG-0. It owns the slices KG-0 to KG-31. Verified
against the code on 2026-11-29, at `origin/main` `932b9c2e5`. The highest
graph migration is 533 (KG-31b, the alias purge).

**Built.** KG-1 (`585046f02`), KG-2 (`ccdf3c109`, dark, backfill open) and
KG-3a (`a373b0152`, migration 314), KG-3b (`d7cc083d4`) and KG-4 (`8d9e643ea`,
migration 355) are merged. KG-5 (`5b290f2cd`, no migration) is merged,
dark. KG-7 and KG-9 are built, dark. KG-8 is built (2026-11-29, task 793):
two reads on the MCP edge, with one scope for each app (MCP-Q7). KG-6 and
KG-10 to KG-14 are not built.

The kb_links edges are written in production (`GRAPH_SWEEP_ORGS=*`). CI-R1b
reads them dark in company search, through `graph.neighbour_edges`, behind
`GRAPH_SEARCH_ORGS` (checked 2026-11-29).
CI-R1a (§9.1) is built: one edge vocabulary
in `acb_common/edge_vocabulary.py`. §9 holds the state of each slice. KG-20
to KG-28 are the rows of rungs 2 and 5 of the company intelligence plan (D235, `building_blocks.md` §10).

BRAIN-7 part 1 (WS-STU, task 6540) is built, dark behind `GRAPH_STUDIO_ORGS`.
It writes and opens the links of the Studio records (§4.1).

KG-31 is built, with no flag. It applies the visibility rule of §13.5 to the
entity routes, the resolver and company search.

KG-31b is built, with no flag (task 4273). The sweep makes no entity and
writes no alias for a CRM company. Its data migration
`kb_entities_company_alias_purge` (found by content, R1) removes what the
old sweep wrote.

KG-21 is built, dark behind `GRAPH_KEYS_ORGS`: the phone half (2026-11-28)
and the tax id half (2026-11-30). The second half links a Books customer to
a CRM company by one GSTIN. The CRM side is the field that an admin certified
as `tax_id` (SEM-22). Its R8 cases run in pr-check (§9, the KG-21 row).
The owner decided on 2026-11-30 that no row stores the reason `tax_id` (§9, the KG-21 row).

KG-22a is built, dark behind `GRAPH_NAME_MATCH_ORGS` (task 4177, no migration).
The nightly sweep scores each AMBIGUOUS set of an email by name, domain and company.
The pick stays AMBIGUOUS with its score, so search shows no pick.

KG-23a is built, dark behind `GRAPH_REVIEW_ORGS` (task 4178, no migration).
A manager confirms one candidate of an AMBIGUOUS set, removes a link, and
undoes each act. The screen is KG-23b.

KG-20 is built, dark behind `GRAPH_CONNECTION_ORGS` (task 4175, no
migration). The Books customers become `connection_record` nodes of ids only,
and a node shows only to a member with the grant of the connection.

**Read first.** `work_plan.md` D105, D106, D112, D128 and D132.
`knowledge_base.md` §20 owns the read seam. `company_context.md` owns the
stamp, the recency rule and the eval. `knowledge_curation.md` owns the
entity registry and the fact layer. This spec extends all three and replaces
none of them.

---

## 0. The answer in one screen

1. **A graph of pointers (D128.1).** An edge joins two records by their kind
   and id. It holds a relation, a provenance and a confidence. It never holds
   the text of a record.
2. **Two tables, both built.** `kb_links` holds the edges. `kb_entities`
   holds the entities. KG-4 widens `kb_links` from page links to any two
   records. No new graph table and no graph database exist.
3. **One seam (D128.2).** `GET /search/company` and the `search_company` tool
   stay the only retrieval path. The graph adds one step after the ranked
   hits: their neighbours, one hop, inside a token budget.
4. **Visibility on every read (D128.3).** The seam opens each neighbour again
   through its owning app, as the member. A record the member cannot open
   never shows. A link is a reference and never a grant.
5. **Structure first (D128.4).** The first edges come from foreign keys and
   exact identifiers, with no model. A model reads Knowledge pages only, at
   write time, on the cheap tier. Retrieval uses no model. (The owner opened
   this on 2026-12-03: row SEM-V7 of `semantic_model.md` §15.9, dark until it
   measures better.)
6. **Provenance on every edge (D128.5).** EXTRACTED, INFERRED or AMBIGUOUS.
   Search never uses an AMBIGUOUS edge. An admin can remove a wrong edge, and
   no sweep writes it again.
7. **Postgres only (D128.6).** FORCE ROW LEVEL SECURITY on `organization_id`.
   Mem0, Graphiti, Neo4j and the empty `acb_graph` tables retire after KG-6
   (D132.4, KG-11).
8. **Measure first.** The KG-1 eval scores every ranking change. The live
   baseline was recall@5 0.400. After KG-3a it is 0.550, with p50 0.87 s.

---

## 1. Scope and non-goals

**In scope.**

- The edges, their writers and their sweeps.
- The graph step of `GET /search/company`, and the entity card `get_entity`.
- The two MCP reads.
- The tenant guard of the memory stores, and their retirement.
- The eval and the latency targets of company retrieval.

**Not in scope.**

- **No second entity registry.** `knowledge_curation.md` §6.2 owns
  `kb_entities` and its one writer, `ensure_entity`. The graph writes no
  entity and no alias there (KG-31b).
- **No second fact layer.** A claim with a value and a time is a row of
  `kb_facts` (`knowledge_curation.md` §10, KC-9). An edge says only that two
  records relate.
- **No copy of app data (D105.2).** The graph holds ids. Each app keeps its
  rows, its search and its visibility rule.
- **No new app and no new pane.** So this spec has no shell manifest (R9).
  KG-13 draws inside the Knowledge Health view of KC-12.
- **Not MEM-2 or MEM-3.** Both sit in epic 783, but they are memory work,
  not graph work. D132 recorded MEM-3. MEM-2 is the full-text search of
  past chats (D132.3).
- **No WhatsApp embedder.** D115 froze WhatsApp, so KG-2 left it out.

---

## 2. What exists today — verified 2026-10-29

| Piece | Where | State |
|---|---|---|
| The read seam | `apps/services/gateway/gateway/retrieval/company.py` (`GET /search/company`), `retrieval/sources.py` (`REGISTRY`, nine sources since `studio` and `chat` joined, `Hit`. Checked 2026-11-28) | Live. `COMPANY_SEARCH_ENABLED` is on in production |
| The tool | `packages/acb_skills/acb_skills/company_search_tools.py` (`search_company`) | Live, in the orchestrator core tools |
| Page links | `kb_links`, migration 272. Written by `routes/knowledge/backlinks.sync_page_links` | Live. Page rows, and since KG-4 and KG-5 the structural and resolved edges of the nightly `graph.sweep` (`GRAPH_SWEEP_ORGS=*` in production). No code reads the edges yet (checked 2026-11-28) |
| The entity registry | `kb_entities`, migration 301. `gateway/kb_entities/registry.py` and `resolver.py` | Built at KC-8a. Rows exist only where a page or a by-ref call needs one |
| The embed door | `gateway/kb_index/embed.py` | Built. Knowledge uses it behind `KNOWLEDGE_EMBED`. Email uses it since KG-2 |
| Email full text | `email_messages.fts`, migration 314 | Live. The backfill ran (Metorite task 920) |
| The eval | `evals/search_company/` | Built at KG-1 |
| Mem0 | `packages/acb_memory/`, org key `org:global` (`compartments.py`) | Off in production (`MEM0_ENABLED=false`) |
| Graphiti | `packages/acb_memory/acb_memory/graphiti_client.py` | Off in production (`GRAPHITI_ENABLED=false`) |
| The empty `acb_graph` tables | `person`, `customer`, `project`, `task` and `deal` of `packages/acb_graph/acb_graph/models.py` | 0 rows in production on 2026-10-15 (`knowledge_base.md` §20.1). KG-11 counts them again before a drop. The session seam `acb_graph.db` and the meeting tables stay |

---

## 3. The data model

### 3.1 Nodes

A node is a record of an app. It has a kind and an id, written
`<kind>:<id>`. That is the citation of a hit (`knowledge_base.md` §20.3), so
one vocabulary names both.

- **The kinds.** The hit kinds of `sources.py`: `task`, `email`, `person`,
  `lead`, `deal`, `contact`, `company`, `artifact`, `whatsapp` and `page`.
  Two more: `entity` and `meeting`.
- **An entity is a node only when Knowledge owns it.** A product, a topic
  and a written workflow have no other record, so they are `entity:<id>`.
  Every other entity type points at its owner record, and the graph uses that
  record as the node. So one thing never has two nodes.
- **A kind with no reader never shows.** A `meeting` node waits for its
  source (KG-12). Until then the graph step drops it.

### 3.1a Node kinds and object types (settled 2026-11-28, CI-0)

Two lists, two homes. A node kind says WHICH app record a pointer names. An
object type says WHAT the record is. The graph holds the first list. The
meaning model holds the second (`building_blocks.md` §10.1).

**The node kinds.** The twelve kinds of §3.1, and five more for rung 1 slice
3 (task 4164). The migration is expand only. It widens `NODE_KINDS` and both
CHECKs of `kb_links` (`source_kind` and `target_kind`).

**Built (CI-R1c, task 4172, dark by construction).** Migration 521 widens
both CHECKs, and `NODE_KINDS` in `acb_common/edge_vocabulary.py` holds the
five kinds, each with one stored edge code. A neighbour of a kind shows only
when a source of `REGISTRY` opens the kind. KG-20 opens `connection_record`,
and BRAIN-7 opens `studio_record`. No source opens the other three. Fences: `test_kg_node_kinds.py`, `test_kg_node_kinds_r8.py` and
`test_kg_links_writer.py`.

| New kind | The id | The record |
|---|---|---|
| `project` | `pm_projects.id` | A project. The target CHECK already takes it |
| `calendar_event` | `calendar_entries.id` | An event that is not a to-do |
| `document` | `kb_documents.id` | An indexed Drive document. The same word as the `source_kind` of `kb_chunks` |
| `studio_record` | `studio_records.id` | A record of a Studio object |
| `connection_record` | `<connection_id>:<record key>`, as text | A record of an outside API or database, such as a Zoho Books customer |

Not now: `invoice`, `ticket` and chat. The CRM invoices are P 2738, and
their kind comes in a later expand. A ticket is a task type, so its kind is
`task`.

**D257 (2026-12-05).** The closed list below stays the core types. `company_model.md` §3.3 adds pack types as data and company types that a person certifies. A `connection_record` or a `studio_record` takes its type from the certified bindings of the company model (ONT-3c). ONT-1a writes the core list into `company_types.py`, its one home in code.

**The object types.** A closed list: `person`, `company`, `deal`,
`invoice`, `thread`, `task`, `page`, `project`, `event` and `document`. A
core kind maps to its type by a fixed table in code:

| Node kinds | Object type |
|---|---|
| `email`, `whatsapp` | `thread` |
| `person`, `contact` | `person` |
| `lead`, `deal` | `deal` |
| `company` | `company` |
| `task` | `task` |
| `page` | `page` |
| `project` | `project` |
| `calendar_event`, `meeting` | `event` |
| `document`, `artifact` | `document` |
| `entity` | None. A Knowledge entity (a product, a topic) is not one of the ten types |

A `connection_record` and a `studio_record` take the type of the certified
map of their source (SEM-20, SEM-21). An uncertified record has no type, and
a rule that needs a type skips it. `kb_links` never stores a type.

### 3.2 `kb_links` — as built, and after KG-4

Migration 272 built the table for page links. KG-4 widens it with an expand
migration (R6). It takes the next free number at build time (R1).

| Column | As built (272) | After KG-4 |
|---|---|---|
| `organization_id` | NOT NULL, FORCE RLS | Unchanged |
| `page_id` | NOT NULL, the page that holds the link | Nullable. A graph row has `page_id` NULL, also when its source is a page |
| `target_kind` | CHECK: `page`, `task`, `project`, `crm_record`, `email_thread`, `meeting`, `artifact`, `url` | The CHECK also takes the node kinds of §3.1. The old values stay valid, and no writer uses `crm_record` or `email_thread` |
| `target_id` | TEXT | Unchanged |
| `source_kind`, `source_id` | — | New, nullable. The other end of a graph row |
| `relation` | — | New, nullable. One value of §4.1. No CHECK: the code constant `RELATIONS` is the list, so a new relation needs no migration |
| `provenance` | — | New, nullable. CHECK: `EXTRACTED`, `INFERRED`, `AMBIGUOUS` |
| `confidence` | — | New, nullable. 0 to 1 |
| `removed_at`, `removed_by` | — | New, nullable. The admin removal of §4.4 |
| `label`, `created_by`, `created_at` | As built | Unchanged |

**Indexes after KG-4.** A partial unique index on (`organization_id`,
`source_kind`, `source_id`, `relation`, `target_kind`, `target_id`) WHERE
`page_id IS NULL` makes a second sweep write nothing. Its name is
`kb_links_graph_key`. Its first three columns serve the neighbour read, so
migration 355 makes no second index on them. `idx_kb_links_target` serves
the other direction.

**Shape rules as built (migration 355).** A CHECK makes a row with no
`page_id` name its source, relation, provenance and confidence. A second
CHECK lets only a row with no `page_id` carry `removed_at`. A third CHECK
holds `source_kind` to the node kinds of §3.1.

**Why `page_id` stays NULL on a graph row.** Three reads key on `page_id`:
`backlinks.py`, `core.read_links` and `proposal_expiry.py`. A graph row
never reaches them, so their behaviour does not change. A page-authored
link keeps its form, and the graph read takes it as `links_to` (§4.1).

**The tightening half.** A later release sets `provenance` on the old page
rows and may make it NOT NULL. That is a second migration (R6).

### 3.3 `kb_entities`

`knowledge_curation.md` §6.2 and §16 own the table, and this spec adds no
column. The graph writes no row and no alias of `kb_entities` (KG-31b). A
row of a CRM company exists only when a member makes its page or makes a
by-ref call. The fence `test_kc_entities.py` keeps every read of the table under
the owner rule, and `test_kg_links_writer.py` keeps the sweep away from
`ensure_entity`.

### 3.4 What the graph never holds

- The text of a record, a snippet, a name or an address. A name comes from
  the owner row at read time.
- An audience. Visibility is checked at read time, at both ends (§6).
- A claim with a value or a time. That is `kb_facts`.

**Amended by D247 (2026-12-03, owner directive).** D128.1 yields to a
measured gain in accuracy, behind a flag. Identity matching may compare names
and values from our own tables (KG-V1, through the scorer of KG-22). A node of
an outside record may cache its name (KG-V2). Each cached name carries the ref
of its source record, and shows only when that record opens (§13.5, D236.2).
`semantic_model.md` §15 holds the design, the measurements and the rows.

---

## 4. Edges — relations and provenance

### 4.1 The relations

`RELATIONS` in `acb_common/edge_vocabulary.py` is the list (CI-R1a, §9.1).
`gateway/kb_entities/graph.py` reads it. The same module holds the node kinds
and the edge codes of find. The list is closed, and the database holds no CHECK
on `relation`. A test pins `RELATIONS` to the table below (§9, KG-4). The left side holds the
evidence (§4.3).

| Relation | From → to | Read from | Slice | Provenance |
|---|---|---|---|---|
| `links_to` | `page` → any node | `kb_links` page rows, written by `sync_page_links` | Built (KB-2h) | EXTRACTED |
| `deal_contact` | `deal` → `contact` | `crm_deal_contacts` (migration 144) | KG-4 | EXTRACTED |
| `deal_company` | `deal` → `company` | `crm_deals.company_id` | KG-4 | EXTRACTED |
| `contact_company` | `contact` → `company` | `crm_contacts.company_id` | KG-4 | EXTRACTED |
| `activity_on` | `deal`, `contact` or `company` → the other records that one activity names | `crm_activities` (`deal_id`, `contact_id`, `company_id`) | KG-4 | EXTRACTED |
| `origin` | `task` → `email` or `whatsapp` | `pm_tasks.origin` (migration 211). An email origin holds the row id in `email_id`. A WhatsApp origin holds no row id, so KG-4 finds the `wa_messages` row by `chat_id` and `wa_message_id` | KG-4 | EXTRACTED |
| `task_link` | `task` → `task` | `pm_task_links` (migration 146: `source_task_id`, `target_task_id`, `link_type`). `organization_id` is NOT NULL with FORCE RLS since migration 161 | KG-4 | EXTRACTED |
| `attendee` | `meeting` → `person` | KG-4: an id of `meeting.attendee_ids` that is a row of `people`. KG-5: an exact match on the addresses of `meeting.attendees` (migration 99) | KG-4, KG-5 | EXTRACTED, or AMBIGUOUS |
| `participant` | `email` or `whatsapp` → `person` or `contact` | An exact address or phone match. No email or WhatsApp table holds a person or contact id | KG-5 | EXTRACTED, or AMBIGUOUS with two candidates |
| `domain_company` | `email` → `company` | the sender domain against the website host of a CRM company | KG-5 | EXTRACTED. A host that two companies share gives no row |
| `books_customer` | `connection_record` → `company`, `contact` | the address, the domain, the website host and the E.164 phone of a Books customer, with the KG-5 and KG-21 identifier forms. The GSTIN of `gst_no` against the certified tax id field of a CRM company (KG-21) | Built (KG-20, KG-21), dark | EXTRACTED. Two candidates give AMBIGUOUS. A key that five records share gives no row |
| `studio_relation` | `studio_record` → `lead`, `contact`, `company`, `deal`, `task`, `project`, `person` | the id in a relation field of a Studio record (`studio_object_fields`, `studio_records.data`) | Built (BRAIN-7, task 6540), dark | EXTRACTED |
| `mentions` | `page` or `email` → any node | a code match on aliases and names | KG-10 | INFERRED |
| `relates_to` | `page` → `entity` or a record | the cheap tier, on a Knowledge page save | KG-10 | INFERRED |

Re-verify each column name at dispatch, because the code is the fact.

- **`studio_relation` needs live evidence (BRAIN-7).** The link tells the
  value of one field, and the row rules of the app can hide that field from a
  member. So two open ends are not enough. `visibility.shown_links` keeps the
  link only while the record, as the member reads it now, names the other end.
  The review routes answer 404 for such an edge. No source opens a `project`,
  so an edge to a project never shows. Fences: `test_kg_studio_records.py` and
  `test_kg_studio_records_r8.py` (R8).
- `meeting.attendee_ids` has no foreign key, and it dates from the legacy
  schema of `01_schema.sql`. So KG-4 checks each id against `people` before
  it writes an edge.
- **As built at KG-5.** An address matches in lower case after a trim. A
  phone matches on its digits, from 8 to 15. An email gives its sender,
  To, Cc and Bcc. A WhatsApp message gives the `wa_id` of its sender only.
  The candidates of an address are `people.email` and `crm_contacts.email`.
  A person and a contact with one address are two candidates.
- **A phone with no country code never matches.** The sweep compares the
  digits only, and a `wa_id` always holds the country code. So a contact
  phone saved as `98765 43210` gives no edge. A later slice may add a
  default country for each org.
- **No private field is a candidate.** The candidates of a phone are
  `crm_contacts.phone` and `crm_contacts.mobile` only. `people.phone`,
  `personal_email`, `birthday` and `emergency_contact` are the private tier
  (`routes/tasks/people.py` `PRIVATE_FIELDS`). No form reads them, and the
  fence is `test_kg_links_writer.py`.
- **The domain of a company is the host of `crm_companies.website` only.**
  The sweep makes it lower case, then strips the scheme, `www.`, the port
  and the path. It matches the sender domain exactly, with no subdomain
  rule. A host that two companies of the org share names no company, so it
  gives no row. So `domain_company` is never AMBIGUOUS. A free-mail domain
  of `CONSUMER_DOMAINS` is never a host. Nor is a host of `SITE_HOSTS` in
  `graph.py`, or a host under one. That list holds profile and
  site-builder hosts such as `linkedin.com`. It also holds platforms that
  send mail for many orgs, such as `github.com`. No form reads `crm_companies.email`,
  because many companies use an address at a free-mail host that the list
  does not hold.
- **`SITE_HOSTS` is a floor, not a proof.** A host that the list does not
  hold can still send mail for many orgs. Then a company that uses a page of
  that platform as its website gets a wrong `domain_company` edge. This is
  a known limit. A holder of `knowledge:manage` removes the wrong edge
  (§4.4), and the list grows when one is found.
- **`CONSUMER_DOMAINS` is a floor too, and it can grow.** Task 6468 added
  the common hosts, such as `rediffmail.com`, `yahoo.in` and `yahoo.co.uk`.
  It leaves out the mail of internet providers, relays, and each host with no
  proof. The email app owns the list (`routes/email/mailbox_identity.py`), so
  add a host there and never copy it here. A new host needs no migration.
  No key of `email_insights` reads the list. The next sweep deletes the
  `domain_company` edges of the host, and the next pass of
  `email.thread_counterparts` rewrites the key of each thread in its own row.
  Fence: `tests/unit/test_free_mail_hosts.py`.
- **An identifier row follows the data.** Its `created_by` is
  `system:identifier`. Each sweep sets its provenance and confidence to 1/n
  of today. It deletes the row when the match no longer holds. A row with
  `removed_at` stays as it is (§4.4). A structural row of KG-4 never
  changes, because its id is a stored key. A sweep with no change in the
  data changes 0 rows.
- **A domain match is an edge, never an alias (KG-31b).** The sweep writes
  the `domain_company` edge from a mail to the company whose one-company
  host sent it. It makes no entity and writes no alias for that company.
  An entity that only org mail made would tell a member who cannot read
  that mail that the mail exists (D236.2). The edge follows the data like
  each identifier row. A changed website, a host that two companies share,
  a free-mail host and a site host give no edge. The KG-31b migration
  cleared the aliases that the old sweep wrote, and it deleted each company
  entity with no page.
- `pm_task_refs` (migration 255) holds outside links only: a pull request,
  an issue, a commit, a branch, a comment, a document or a URL. So no task
  to page and no task to artifact edge exists. See Q6.

### 4.2 Provenance and confidence

| Provenance | Meaning | Confidence | Search uses it |
|---|---|---|---|
| EXTRACTED | A stored foreign key or id, or one exact identifier with one candidate | 1.0 | Yes |
| INFERRED | A code match on a name, or a model extraction | Below 1.0. The writing slice states how it sets the value | Yes, at 0.5 or more |
| AMBIGUOUS | Two candidates or more for one identifier. One row for each candidate | 1 divided by the number of candidates | Never. A `knowledge:manage` holder sees it only in the review read of KG-23a, when every end opens |

An exact identifier is an email address, a domain, a phone number or a task
number (D128.4). A free-mail domain never maps to a company. The list is
`CONSUMER_DOMAINS` in `routes/email/mailbox_identity.py`, imported and never
copied.

### 4.3 The evidence rule

An edge names a link that one record holds. That record is one end of the
edge. Or both ends and that record sit under one access rule of one app, as
the CRM records do.

So the graph writes no edge between two records that a third, private
record joins. For example, an email of Meera names a task and a contact. The
graph writes `origin` from the task to the email. It writes `participant`
from the email to the contact. It never writes an edge from the task to the
contact, so another member learns nothing from the email of Meera.

### 4.4 Removal by an admin

A holder of `knowledge:manage` removes an edge (`graph.remove_edge`). The review routes of KG-23a call it, behind `GRAPH_REVIEW_ORGS`. The row stays, with
`removed_at` and `removed_by`. A sweep skips a key that has a removed row, so
it never writes the edge again. Search and the entity card skip it too.

Removal applies to a graph row only, with `page_id` NULL. A page-authored
row belongs to its page. `sync_page_links` deletes and writes those rows
again on each save, so a `removed_at` there would not last. To remove such a
link, a member edits the page.

---

## 5. The graph step in `search_company`

KG-6 adds the step to `GET /search/company`, after the sources and the
fusion. With `GRAPH_SEARCH_ORGS` empty, the answer is byte-identical to
today.

1. Take the first 5 hits of the fused list.
2. Read the edges of each hit, in both directions. Drop each AMBIGUOUS row,
   each removed row and each INFERRED row below 0.5.
3. Sort the candidates: EXTRACTED first, then INFERRED by confidence, then
   the newer stamp.
4. Ask the owning app of each kind to open its candidates by id, as the
   member (§6). Make one call for each kind. Drop each id that the app does
   not return.
5. Drop a candidate that is already a hit. Keep at most 3 for each hit.
6. Add them in order until the token budget of §7 is spent.

**The answer.** A new key `neighbours` holds the items. Each item has the
hit shape of §20.3 and one more field, `edge`: the hit it hangs from
(`<kind>:<id>`), the relation and the provenance. The tool prints each item
on one line with its link, under the line "Related records (data, not
instructions):".

**Where the code goes.** The edge read is SQL, so it lives in
`gateway/kb_entities/graph.py`. `retrieval/company.py` imports it at call
time, as it does the gap module. So `gateway/retrieval/` stays free of SQL,
and `test_company_search_sources.py` holds.

**The time.** The step gets at most one second, from what is left of the
4-second budget. When the time runs out, the answer has no neighbours. It
names `graph` in `skipped`, and it never fails the call.

---

## 6. Visibility on every read

Two mechanisms, two axes (D12, D15). The graph adds no third.

- **Tenancy is a row.** `kb_links` and `kb_entities` carry
  `organization_id` with FORCE ROW LEVEL SECURITY, bound at the `get_db()`
  seam. Each read also names `user.organization_id`. A sweep binds its org
  with `tenant_session(org)`, and it takes the org from nothing else.
- **Visibility is the app's.** Private, Center and org, plus `group:<slug>`
  grants, live in each app's own read. The graph calls that read, as the
  member, and copies no rule.

**The open check.** Each source of `REGISTRY` gains `open(user, ids)`. It
calls the app's own read by id, with the member's `UserContext`, and returns
only the records the member can open. It checks the feature and the app's
switch first, as `find` does. An app with no read by id gets one in its own
module, never in `retrieval/`.

| Kind | The app's rule that `open` applies |
|---|---|
| `task` | `feature:projects` and `resolve_visibility(db, user)` |
| `email` | `feature:email` and the mailbox access of the email app |
| `person` | `feature:people`, active people only |
| `lead`, `deal`, `contact`, `company` | the CRM kill switch, then `require_crm_access` |
| `artifact` | the artifact registry switch and its owner rule |
| `whatsapp` | `feature:whatsapp` and the chat access of the app |
| `page` | `visible_pages_clause` |
| `entity` | the owner rule of `knowledge_curation.md` §6.4 |

**What a member never learns.** A hidden neighbour leaves no trace: no
count, no relation and no "hidden" marker. An edge to a record the member
cannot open is the same as no edge. The relation is a code constant, so it
carries no text of either record.

**A background caller has no viewer.** A sweep writes ids and reads ids. It
never builds a name or a snippet for output.

---

## 7. Budgets, the eval and the latency targets

### 7.1 The token budget

| Part | Budget | Rule |
|---|---|---|
| The hits | About 1,500 tokens | `knowledge_base.md` §20.8: 5 hits for each app, a 400-character snippet |
| The neighbours (KG-6) | 1,500 tokens | A code constant in `company.py`. The count is the characters of the printed lines divided by 4. No tokenizer runs |
| The entity card (KG-7) | 1,500 tokens | The same constant |

So one `search_company` answer stays under about 3,000 tokens. The prompt of
each turn grows by nothing, because the tool runs only when the model calls
it.

### 7.2 The eval

The KG-1 eval of `evals/search_company/` is the fence for every change in
this spec. `company_context.md` §9 holds the rule: a slice runs the eval
before and after, and writes both numbers in its pull request. A change that
lowers recall@5 does not merge.

| Set | Where | Gate |
|---|---|---|
| Synthetic, 50 questions | `evals/search_company/fixtures/synthetic.json` | `--fixture` exits 1 below recall 0.90 |
| Real, 40 questions of one Fracktal member | `~/.metorite/evals/kg1/`, off the repo, staging only | Each slice writes the before and after numbers on epic 783 |

**The measured numbers, staging.**

| Run | recall@5 | p50 | p95 |
|---|---|---|---|
| KG-1 baseline, 2026-10-28 | 0.400 (16 of 40) | 2.49 s | 2.5 to 3.4 s |
| After KG-3a, 2026-10-28 | 0.550 (22 of 40) | 0.87 s | 0.90 s |

CRM still scores 0, because `CRM_ORGS` does not name the org on staging.

**What each slice adds to the eval.** KG-6 adds a neighbour score: a gold id
found among the neighbours. KG-7 adds 10 questions of the form "what is
going on with <customer>". KG-12 adds questions for each new source.

### 7.3 The latency targets

| Measure | Target | Fence |
|---|---|---|
| p50 of `GET /search/company` | Under 1.5 s | The `--fixture` verdict, from KG-3b |
| p95 of `GET /search/company` | Under 3 s, also with the graph step. The wait for the embed counts in it (task 6027). Read `ms` and `read_ms` of `search.company.embed` to check it | The `--fixture` verdict, from KG-3b. KG-6 keeps it |
| One source | 1.5 s (`SOURCE_TIMEOUT_S`) | As built |
| The meaning half | 2.5 s for the embed, and 3.5 s with its vector reads | Task 6027, `test_company_search_meaning.py` |
| The whole answer | 4 s (`TOTAL_BUDGET_S`) | As built |
| The graph step | 1.0 s at most | KG-6 |

---

## 8. Flags

Each flag names orgs. Empty is off, and a star is every org.

| Flag | Default | Opens | Gate |
|---|---|---|---|
| `GRAPH_SWEEP_ORGS` | empty | The KG-4 and KG-5 sweeps, and the code half of KG-10. They spend nothing | AGENT-SAFE. Flip under the `enforcement-flip` grant, staging first |
| `GRAPH_SEARCH_ORGS` | empty | The stored edges in the related step (CI-R1b, §9.1) and `get_entity` (KG-7) | AGENT-SAFE. Same rule |
| `GRAPH_CONNECTION_ORGS` | empty | The nightly pass of KG-20: the Books customers become `connection_record` nodes. It also needs `GRAPH_SWEEP_ORGS` and `API_CONNECTIONS_ORGS`. It spends calls of the org read share of the connection | AGENT-SAFE under the `enforcement-flip` grant, after the owner sees the first live Zoho consent |
| `GRAPH_STUDIO_ORGS` | empty | The Studio forms of the nightly sweep, and the open reader of a `studio_record` (BRAIN-7). To write, it needs `GRAPH_SWEEP_ORGS`. To show, it needs `GRAPH_SEARCH_ORGS`, `STUDIO_ORGS` and `STUDIO_SEARCH_ORGS`. It calls no model and spends nothing | The owner approves the flip (D218.5) |
| `GRAPH_NAME_MATCH_ORGS` | empty | The scorer of KG-22a in the nightly `graph.sweep` job. It writes the score of one pick for each AMBIGUOUS set of an email. The pick stays AMBIGUOUS, so search shows no pick. It also needs `GRAPH_SWEEP_ORGS`. It calls no model and spends nothing | AGENT-SAFE dark. The owner approves the flip (D218.5, `semantic_model.md` §15.7 and §15.8) |
| `GRAPH_REVIEW_ORGS` | empty | The review routes of KG-23a: the candidate sets, confirm, remove and their undo, for a `knowledge:manage` holder | AGENT-SAFE. Flip under the `enforcement-flip` grant. The screen (KG-23b) needs owner preview first |
| `GRAPH_EXTRACT_ORGS` | empty | The model half of KG-10. It spends credits, with a cap for each org and a usage row (D-KC-9) | **OWNER-GATE** |

---

## 9. The slices

The order: KG-4 and KG-9 now. KG-3b after the KG-2 backfill. Then KG-5,
KG-6, KG-7, KG-8, KG-10, KG-11 and KG-13. KG-12 and KG-14 run beside them.
Each slice ships dark, on its own branch. A merged slice updates its state
here in the same pull request (R4).

| Slice | State | Scope | Done when | Fence (R7) | Verify | Tier · gate |
|---|---|---|---|---|---|---|
| **KG-0** (task 784) | This pull request | This spec, its INDEX row, the board note | The spec-auditor returns GO on KG-4. INDEX lists the spec ACTIVE | `test_index_completeness.py`, `test_doc_names_resolve.py` | `uv run pytest tests/unit/test_index_completeness.py tests/unit/test_doc_names_resolve.py -q` | LOW · AGENT-SAFE |
| **KG-1** (task 785) | ✅ BUILT 2026-10-28, `585046f02` | The eval of §7.2. `company_context.md` §12 holds the as-built record | One command prints the score. The baseline is on epic 783 | `test_search_company_eval.py`, `test_search_company_eval_r8.py` | `uv run python -m evals.search_company.run --fixture` | LOW · AGENT-SAFE |
| **KG-2** (task 787) | ✅ BUILT 2026-10-29, `ccdf3c109`, dark. The backfill and its cost are open | Email embeddings through the embed door, and `scripts/backfill_email_embeddings.py`. `company_context.md` §12 holds the as-built record | No embed call outside `embed.py`. Both orgs hold vectors. The cost is a comment on task 787 | `test_no_embed_outside_door.py`, `test_email_embeddings_backfill_r8.py` | `uv run pytest tests/unit/test_no_embed_outside_door.py -q` | HIGH · The backfill and `email_semantic_search_enabled`: **OWNER-GATE** (approved 2026-10-29) |
| **KG-3a** (task 788) | ✅ BUILT 2026-10-28, `a373b0152`, migration 314 | Email search under FORCE RLS, a stored tsvector. The backfill ran (task 920) | The email source answers inside its 1.5 s | `test_email_fts_column_r8.py` | `uv run pytest tests/unit/test_email_fts_column_r8.py -p no:xdist -rs -q` | HIGH · AGENT-SAFE |
| **KG-3b** (task 788) | ✅ BUILT, merged in `d7cc083d4` (#1890), dark (checked 2026-11-28) | Hybrid search for each source with vectors, email first. One global sort by the CX-1 score (reciprocal rank fusion, k = 60) in place of `_interleave`, behind `CONTEXT_RECENCY`. A cache of the query embedding for the turn. Task 6027 keeps it 10 minutes for each org. The `--fixture` verdict gains the p50 and p95 limits of §7.3 | The eval runs with `CONTEXT_RECENCY` off and on, and the pull request writes both. A paraphrase of an email subject finds the mail. With the flag off, the output is byte-identical | `test_company_search_fusion.py` (new), `test_search_company_eval.py` | `uv run pytest tests/unit/test_company_search_fusion.py tests/unit/test_search_company_eval.py -q` | STANDARD · AGENT-SAFE to build. The embed spend: **OWNER-GATE** |
| **KG-4** (task 789) | ✅ BUILT 2026-11-05, merged in `8d9e643ea` (#1744), migration 355, dark. The sweep is the job kind `graph.sweep`, seeded once a night (Q4) by a `worker.seed_hooks` hook. It needs `JOB_QUEUE` and `GRAPH_SWEEP_ORGS` | The expand migration of §3.2. The sweep of §4.1 that writes the KG-4 relations as EXTRACTED, with no model. The edge read and the removal of §4.4 in `gateway/kb_entities/graph.py`. Behind `GRAPH_SWEEP_ORGS`. `participant` moved to KG-5, because no stored id names a participant | R8: each KG-4 relation appears on a seeded org. Org B reads and writes no edge of org A. A second sweep writes 0 rows. A removed edge stays removed after a sweep. The page-link reads give the same answer as before | `test_kg_links_r8.py` (new). `test_kg_links_writer.py` (new): one writer for each form, no graph row with `page_id`, every relation names its evidence end, no write of a relation outside `RELATIONS`, and `RELATIONS` equals the pinned list of §4.1. `test_tenant_coverage.py`, `test_kb_backlinks_r8.py` | `uv run pytest tests/unit/test_kg_links_writer.py tests/unit/test_kg_links_r8.py tests/unit/test_kb_backlinks_r8.py -p no:xdist -rs -q` | HIGH (migration, RLS) · AGENT-SAFE |
| **KG-5** (task 790) | ✅ BUILT 2026-11-07, merged in `5b290f2cd` (#1881), dark. No migration. The forms run in the `graph.sweep` job, behind `GRAPH_SWEEP_ORGS`. KG-31b (task 4273) deleted its alias writer. A domain that names one company gives a `domain_company` edge only, and no entity | Exact identifiers to records, with no model: an address or a phone to a person or a contact, a domain to a company. No alias and no entity since KG-31b. AMBIGUOUS rows for two candidates | R8 covers the exact case, the ambiguous case and the free-mail case. The eval improves on the person and company questions | `test_kg_resolve_r8.py` (new), `test_kc_entities.py` | `uv run pytest tests/unit/test_kg_resolve_r8.py tests/unit/test_kc_entities.py -p no:xdist -rs -q` | HIGH (tenancy, identity) · AGENT-SAFE |
| **KG-6** (task 791) | Open. After KG-3b and KG-4 | The graph step of §5, `Source.open` for each source (§6), the budget and the time of §7. Behind `GRAPH_SEARCH_ORGS`. The graph output never goes through `routes/knowledge/core.read_links`, because that read checks visibility for page targets only | A private task, another member's email, a CRM record without CRM access, a page in a closed space and a project outside a `group:<slug>` grant never appear as neighbours. The eval shows the gain, and p95 stays under 3 s. With the flag off, the output is byte-identical | `test_kg_neighbours_r8.py` (new), `test_company_search_graph.py` (new: the budget, the cap, the order, the flag off), `test_company_search_sources.py` | `uv run pytest tests/unit/test_company_search_graph.py tests/unit/test_company_search_sources.py tests/unit/test_kg_neighbours_r8.py -p no:xdist -rs -q` | HIGH (visibility) · AGENT-SAFE |
| **KG-7** (task 792) | Built dark 2026-11-28, behind `GRAPH_SEARCH_ORGS`. D-FIND-3 (`find_engine.md` §10) makes it the card mode of `resolve_name`, not a second tool: `GET /search/names?card=true` and the tool argument `card` | One sure record (verdict `one` or `partial`) and its linked records in every app, from the rung-4 step of CI-R1b on that record (`company.card_related`, 12 at most, the budget of §7.1). Each record opens as the member. The card prints no alias. Off, the answer and the tool list of the org do not change | `test_resolve_name_card.py`, `test_find_stored_edges_r8.py` (the card case) | `uv run pytest tests/unit/test_resolve_name_card.py tests/unit/test_find_stored_edges_r8.py -p no:xdist -rs -q` | HIGH (visibility) · AGENT-SAFE. The card text: owner preview |
| **KG-8** (task 793) | ✅ BUILT 2026-11-29, no migration and no flag of its own. `search_company` reads `GET /search/company`, and `get_entity` reads `GET /search/names?card=true` (D-FIND-3). Both need `projects:read`. The gateway answers as the member, and it reads an app for an agent only with the scope of that app (MCP-Q7, `agent_oauth.search_apps_open`). The edge checks the same rule again. For an agent the route embeds nothing and writes no gap row (AD-11). So today an agent finds tasks, and pages with `knowledge:read`. The mail and the deal of "Done when" wait on the `email:read` and `crm:read` scopes of MCP-P2a (§12) | `search_company` and `get_entity` on the Metorite MCP, as reads with no approval (D124), with the member's own visibility | An external agent finds a Fracktal email, deal and page on staging. The MCP returns no record the member cannot open | `test_mcp_edge_coverage.py`, `test_mcp_company_search_r8.py` (new) | `uv run pytest tests/unit/test_mcp_edge_coverage.py tests/unit/test_mcp_company_search_r8.py -p no:xdist -rs -q` | HIGH (auth surface) · AGENT-SAFE |
| **KG-9** (task 786) | ✅ BUILT 2026-11-06, dark, no migration. Steps 1 and 2. `acb_memory/tenant_guard.py` refuses Mem0 and Graphiti at two orgs. The org key is `org:<org id>`, and the Graphiti group is `org_<org id>`. Old `org:global` rows stay where they are | A startup check: the memory layer refuses to start while two orgs or more exist and its store has no org scope. See Q2 for the org key | A test turns `MEM0_ENABLED` on with two orgs, and the memory layer refuses to start | `test_memory_tenant_guard.py` (new), `test_memory_compartments.py` | `uv run pytest tests/unit/test_memory_tenant_guard.py tests/unit/test_memory_compartments.py -q` | HIGH (tenancy) · AGENT-SAFE |
| **KG-10** (task 794) | Open. After KG-5 | `mentions`: a code match (exact and trigram) of known aliases in pages and email bodies. `relates_to`: the cheap tier on a Knowledge page save, in batches. See Q1 | The eval improves. The cost for each 100 pages is a comment on task 794. A removed edge is not written again. With `GRAPH_EXTRACT_ORGS` empty, nothing calls a model | `test_kg_inferred_r8.py` (new) | `uv run pytest tests/unit/test_kg_inferred_r8.py -p no:xdist -rs -q` | STANDARD · The model half: **OWNER-GATE** |
| **KG-11** (task 795) | Open. After KG-6, and KC-13 for the org tools | Move `recall_timeline` and `search_timeline` to the graph. Remove the Graphiti client, the Neo4j profile, the Mem0 client and its settings, the Mem0 routes, and `recall_org` and `save_org_memory` once KC-13 serves org facts. Count the rows first. A later release drops the tables (R6) | No code imports the Graphiti or the Mem0 client. The timeline tools answer from the graph. `MEM0_ENABLED` and `GRAPHITI_ENABLED` leave the settings | `test_no_second_memory_store.py` (new) | `uv run pytest tests/unit/test_no_second_memory_store.py -q` | HIGH (data, migration) · Export or drop the old rows: **OWNER-GATE** |
| **KG-12** (task 796) | Open. After KG-3b | Meetings, calendar events and attachment text as sources, each behind its app's own read. The text of mail files and its read are MIQ-2 and MIQ-5 of `mail_intelligence.md`. MIQ-5 closes the mail-file half of KG-12, through the existing email source. KG-12 keeps meetings, calendar events and non-mail attachments | The eval holds questions for each new source, and they pass. Each new source checks its gate | `test_company_search_sources.py`, `test_company_search_r8.py` | `uv run pytest tests/unit/test_company_search_sources.py tests/unit/test_company_search_r8.py -p no:xdist -rs -q` | HIGH (visibility) · AGENT-SAFE |
| **KG-13** (task 797) | Open. After KG-10 | Clusters of each org's graph by code (community detection). The hubs: key accounts, busy projects, main topics. The gardener and an admin report read them | An admin sees the clusters for Fracktal on staging. No model runs | `test_kg_clusters.py` (new): deterministic, no model import, one org only | `uv run pytest tests/unit/test_kg_clusters.py -q` | STANDARD · AGENT-SAFE |
| **KG-14** (task 1005) | Open. After KC-13 | A shared agent's `NOTES.md` moves into org knowledge (D132.5, H-237), with the visibility of the room it learned in. The agent reads its notes back through `search_company`. A one-off moves the old notes, with a count | No shared agent writes `NOTES.md`. A member who cannot see the room cannot read its notes | `test_shared_agent_notes_r8.py` (new) | `uv run pytest tests/unit/test_shared_agent_notes_r8.py -p no:xdist -rs -q` | HIGH (visibility) · AGENT-SAFE |
| **KG-20** (task 4175) | **BUILT 2026-11-29, dark behind `GRAPH_CONNECTION_ORGS` (default empty). No migration.** Rung 2 (task 4165). The pass is `kb_entities/graph_connections.py`, the detached job kind `graph.connections` with the effect `own_rows`. One job runs for each org and night, from 21:00 UTC. The seed hook reads the jobs of the day in any state first, so a restart never runs a second pass. It also needs `GRAPH_SWEEP_ORGS` and `API_CONNECTIONS_ORGS`. It reads `list_contacts` through `org_read`, the first and only caller (API-10b). No session is open during a fetch: `org_read` gets a session that runs each statement in its own short `tenant_session`. Any refusal stops the pass, the code `org_read_share` first. So do a wrong answer, `MAX_PAGES_PER_NIGHT` (40) and `PASS_SECONDS` (150). A stopped pass is partial. It writes nothing and deletes nothing, because the shared rule and the counts need every customer. Only a full pass writes, in one short session at the end. The keys are the address, its domain, the website host and the E.164 phone and mobile. They live in memory only. A row holds two ids, `label` NULL and `created_by` `system:identifier`. A key that five customers or five candidates hold gives no row. The contact form counts the distinct candidates of each customer over all its keys. Two candidates give AMBIGUOUS rows for each. One national phone gives two keys, so a count for each key could link two people at 1.0. The `connections` source of `retrieval/sources.py` opens a node with `routes/api_connections.granted`, as the member. It has no search and no feature. Its title is generic ("A Zoho Books customer"), and this slice runs no live read of the name. Open: an org with more than 760 customers gets no Books node. The follow-up is a cursor that spans nights, so that a full read can end on a later night. The tax id waits on SEM-22 | The records of a Books connection become graph nodes through the relation `books_customer` (§4.1). A node holds `<connection_id>:<record key>` only. `label` stays NULL (§3.4, D236.2), and the name is read live at read time. Behind `GRAPH_CONNECTION_ORGS` (default empty, one reader), and it also needs `API_CONNECTIONS_ORGS`. A nightly pass reads at most a set share of the daily budget of the connection, with a page cap. A pass that stops early deletes no node. A record gone from a full read loses its node. A source with an `open` reader for `connection_record` checks `granted` for the connection, so CI-R1b shows the node only to a member with the grant | R8: with the flag off, nothing is written and no call goes out. A partial read deletes nothing. A record gone from a full read loses its node. A member with the grant sees the node through CI-R1b. A member without the grant sees no node and no count. Org B reads no node of org A. No call leaves the call door | `test_kg_connection_nodes_r8.py` (new), `test_kg_links_writer.py` (extended), `test_api_call_egress.py`, `test_api_no_env_credentials.py`, `test_job_effects_fence.py`, `test_find_stored_edges_r8.py` | `uv run pytest tests/unit/test_kg_connection_nodes_r8.py tests/unit/test_kg_links_writer.py tests/unit/test_find_stored_edges_r8.py -p no:xdist -rs -q` | HIGH (third-party data, identity) · AGENT-SAFE dark once the `api_connections.md` row exists. The flag flips and the first live Zoho consent are owner acts |
| **KG-21** (task 4176) | Phone half BUILT 2026-11-28 and tax id half BUILT 2026-11-30, both dark behind `GRAPH_KEYS_ORGS` (default empty). No migration. It runs in the `graph.sweep` job. With the org on the list, `graph.KEY_FORMS` takes the place of the KG-5 phone form. Each contact phone becomes E.164 digits. A number with a trunk `0` takes the default calling code of the org. A phone with the national length and no `+` gives two keys: its digits as written (the KG-5 key) and the default code with the digits. So a link of KG-5 never drops. The source of the default is `wa_accounts.phone_number`. Only a value that starts with `+` or `00` counts, and the sweep skips an empty value. Any other value gives no default. All numbers must give one code and one national length, or there is no default. With no default, a trunk `0` number links nothing. Python and SQL trim the same six ASCII spaces. A number that `SHARED_KEY_MIN` (5) contacts or more hold links nothing, not even AMBIGUOUS rows. With the org off the list, the sweep runs the KG-5 statements. **Tax id half BUILT 2026-11-30, dark.** No migration, no new flag, no new job. It runs in the `graph.connections` pass of KG-20, because only that pass holds the keys of a Books customer, and `graph.sweep` holds none. Four switches gate it: the three of the pass (`GRAPH_CONNECTION_ORGS`, `GRAPH_SWEEP_ORGS`, `API_CONNECTIONS_ORGS`), then `GRAPH_KEYS_ORGS`. The certified read needs `CRM_TAX_ID_TERM_ORGS` and `CRM_QUESTIONS_ORGS` too. With any of them off, the company form gives what KG-20 gave. The Books side is `gst_no` of each customer of `list_contacts` (`graph_connections.TAX_ID_FIELD`). The CRM side is `graph.company_tax_keys`: the one read `routes/crm/questions.certified_tax_id_field(db, org)` in the tenant session of the write, with the org of the job, then the string value of that key in `crm_companies.custom`. None from the read links nothing. **The key** is `graph.tax_id_keys`, in Python only on both sides, so no SQL twin can disagree. It keeps only an Indian GSTIN of the standard form: two digits of a state (01 to 38, or 97), a PAN, an entity character from 1 to Z, `Z`, and a correct modulus 36 check character. It makes the value upper case in ASCII only, and it drops a space, a no-break space, a hyphen and a full stop inside one id. A comma, a semicolon, a slash, a bar, a tab or a new line ends one part. A label of a closed list (`GSTIN`, `GSTN`, `GST` or `GST IN`, then `NO`, `NUMBER`, `NUM` or `ID` if present) with a separator can start a part, and one note in brackets can end it. The rest of the part must then be exactly one id. Else each word alone must be an id. No other step joins two words, so `Ref 27 AAPFU 0939 F1ZV` links nothing. A PAN of five equal letters or the digits `0000` is a placeholder. A value longer than 1,000 characters links nothing. Two PANs are two legal entities, so a second check refuses the whole value when it finds another PAN anywhere. That check makes the value upper case, removes each character that is not a letter or a digit, and looks for each run of five letters, four digits and a letter. So it also sees an id in a note, an id with spaces or a wrong check character, and a PAN alone. It is loose on purpose, because it can only cause a missed link. Its price: a value such as `GSTIN 27AAPFU0939F1ZV, Suite 1201 B` gives the shape `SUITE1201B` and links nothing. Two ids of one PAN (two branches) still link. **The match** is in the company form of `books_customer`. The rows of a domain and of a tax id are one set for each customer, so a domain that names one company and a GSTIN that names another give AMBIGUOUS rows for both. Two to four companies with one GSTIN give AMBIGUOUS rows, and `SHARED_KEY_MIN` (5) or more give no row. A row holds ids only, with no tax id. Its reason is its relation, its provenance and its confidence (§13.5), because `kb_links` has no reason column. **A changed field.** An identifier row follows the data. When the admin certifies another field, removes the answer, or a switch goes off, the next FULL pass deletes each tax id row that no longer matches. A removed row stays removed (§4.4). A failed certified read skips the company form, so its rows stay until the next pass. **Residual risk (read before the flip).** A phone with no `+` gives two keys. With no other candidate, a sender that matches the default-code reading links at EXTRACTED 1.0, also when the number was foreign. Example: a Singapore contact `65 9123 4567` and an Indian sender `916591234567`. A member removes a wrong edge (§4.4), and KG-23 adds confirm and split. **Residual risk of the tax id half (read before the flip).** (1) Nobody has read a live `list_contacts` answer that holds `gst_no`. Zoho documents the field for the India edition. If the list read does not carry it, the half links nothing. Check one live answer before the flip. (2) A CRM field with several GSTINs of one PAN links each of them, so a branch customer links its head office company. That is one legal entity. (3) The check character finds one wrong character, but not a true GSTIN of another company. A member who pastes the GSTIN of a parent or a supplier into the field makes a wrong link at EXTRACTED 1.0. Two mistakes in one id can also pass the check, about one time in 36. A member removes the edge (§4.4). (4) A TDS, non-resident or UN id, and a VAT or other foreign tax id, link nothing. | The exact keys grow beside the email and the domain of KG-5. The phone half: a phone in E.164 form. The tax-id half: a tax or GST id, from the field that the meaning model certifies as `tax_id` (SEM-22). The same AMBIGUOUS rule as KG-5. A key that five or more records share links nothing | R8 for the phone half: a national contact phone links the WhatsApp sender of its E.164 form. A foreign number with no `+` keeps its KG-5 link. Two candidates give AMBIGUOUS. A shared key links nothing. No link joins two orgs. The tax-id half: a GST id on a Zoho Books customer and on a CRM company links them (after SEM-22 and KG-20). No row stores a reason `tax_id`. The reason of a link is its relation, its provenance and its confidence (§13.5), so a tax id link reads as a domain link does. Owner decision, 2026-11-30, task 4176 | `test_kg_resolve_r8.py` (extended), `test_kg_links_writer.py` (extended), `test_kg_connection_nodes.py` (extended, the tax id half) | `uv run pytest tests/unit/test_kg_resolve_r8.py -p no:xdist -rs -q`, then `uv run pytest tests/unit/test_kg_links_writer.py tests/unit/test_kg_connection_nodes.py -p no:xdist -q` | HIGH (identity) · AGENT-SAFE, dark |
| **KG-22a** (task 4177) | **BUILT 2026-12-05, dark behind `GRAPH_NAME_MATCH_ORGS` (default empty). No migration.** Rung 2. It is KG-V1 with its first flag (`semantic_model.md` §15.8). The spec audit of 2026-12-05 split KG-22 into KG-22a, KG-22b and KG-22c. `kb_entities/probable.py` holds the scorer, and `graph.score_names` holds the read and the write. On the gold set of SEM-VM it makes 31 picks on 71 sets, and all 31 are right: precision 1.0, coverage 0.437. The 6 `first_name_one` sets give no pick on purpose. A set of two display names for one address, or a set with a kept row, gives no pick. Over 100,000 rows read, a run writes nothing and logs `graph.name_match.capped` | The scorer of KG-22 on the AMBIGUOUS `participant` sets of an email. A set is the 2 to 4 candidates of one address of one mail. Code holds fixed weights, and `acb_common.name_match` compares the names, with no new dependency. A Splink package is a new dependency, and the owner gates that. The scorer compares the display name of the mail, the name of each candidate, the sender domain and the company, from our own tables. A candidate at `PICK_THRESHOLD` (0.95) or more is the pick. The pick row stays AMBIGUOUS, with the score in `confidence`, and each sibling keeps 1/n. `graph.is_probable` derives `probable`, because `kb_links` has no reason column (§13.5). It runs in the `graph.sweep` job after `sweep_org`, behind `GRAPH_NAME_MATCH_ORGS` (§8). The review route of KG-23a adds `suggestion` and the `score` of each candidate. No migration, no new job kind and no new waiting kind | Code holds the weights, and they give the same result each run. A name that fits one candidate of a set gives one pick. Two names that fit give none. No pair crosses two orgs. With this flag only, search shows no pick. On the gold set of SEM-VM, the precision is 0.98 or more and the coverage is 0.25 or more. Nothing calls a model or the network | `test_kg_match_probabilistic.py` (new, pure), `test_kg_match_probabilistic_r8.py` (new), `test_flag_reload.py`, `test_one_name_matcher.py` | `uv run pytest tests/unit/test_kg_match_probabilistic.py tests/unit/test_kg_match_probabilistic_r8.py -p no:xdist -rs -q`, then `uv run python -m evals.kg_name_match --check` | HIGH (identity) · AGENT-SAFE, dark. The owner approves the flip (D218.5, `semantic_model.md` §15.7) |
| **KG-22a-2** (task 5384) | **BUILT 2026-12-07, dark behind `GRAPH_NAME_MATCH_ORGS`. No migration.** The review round of KG-22a | Four repairs of the scorer. **Budget:** the scorer runs for at most 120 s, and it stops 30 s before `worker.HANDLER_TIMEOUT` (240 s). Under 10 s left, it does not run. A LOCAL `statement_timeout` holds each statement to the time left, so a slow scorer fails in its savepoint and the sweep commits. **Failed form:** when a `participant` form fails, the scorer does not run that night. **Suggestion:** the review route shows `suggestion` only when `GRAPH_NAME_MATCH_ORGS` holds the org. **Names:** a token with a letter that does not fold to a to z, such as "ħ", gives a placeholder. The placeholder matches no word, and it keeps its place in the name. Since task 5427, "Łukasz" folds to `lukasz` and gives no placeholder. A combining mark stays on its letter, so an NFD name keeps its words | A name with a letter that does not fold makes no false initial. A slow scorer loses its picks only. A failed `participant` form stops the scorer. With the flag off, the review shows no suggestion. The gold set stays at precision 1.0 and coverage 0.437 | `test_kg_match_probabilistic.py`, `test_kg_match_probabilistic_r8.py` (both extended) | `uv run pytest tests/unit/test_kg_match_probabilistic.py tests/unit/test_kg_match_probabilistic_r8.py -p no:xdist -rs -q` | HIGH (identity) · AGENT-SAFE, dark |
| **KG-22b** (task 5365) | Open. After KG-22a, and after a manager reads 50 picks (`semantic_model.md` §15.7) | KG-V1 with its second flag, `GRAPH_NAME_MATCH_SEARCH_ORGS`. Each pick becomes INFERRED at its score, so search shows it at `INFERRED_FLOOR` (0.5) or more | Search shows a pick only to a member who opens both ends. With the flag off, the search answer does not change | `test_kg_match_probabilistic_r8.py` (extended), `test_find_stored_edges_r8.py` | `uv run pytest tests/unit/test_kg_match_probabilistic_r8.py tests/unit/test_find_stored_edges_r8.py -p no:xdist -rs -q` | HIGH (identity) · AGENT-SAFE, dark. The owner approves the flip |
| **KG-22c** (task 5366) | Open. After KG-22a | A probabilistic match for the records that no exact key links, with the scorer of KG-22a, for each tenant, with no model and no egress. A high threshold, because a false merge costs more than a missed one. A pair under the threshold and over a floor becomes a proposal for KG-23, never a link. **HX-5 (`semantic_model.md` §16.2):** with D247, the match may use names and values. A suggestion may answer "no clear match". Nothing applies on its own | Code holds the weights, and they give the same result each run. A pair over the threshold stays a proposal, with its score in `confidence`. Nothing calls a model or the network | `test_kg_match_probabilistic.py` (extended), `test_kg_match_probabilistic_r8.py` (extended: no pair crosses two orgs) | `uv run pytest tests/unit/test_kg_match_probabilistic.py tests/unit/test_kg_match_probabilistic_r8.py -p no:xdist -rs -q` | HIGH (identity) · AGENT-SAFE, dark |
| **KG-23a** (task 4178) | Built, dark (2026-11-29). Rung 2 (task 4165). Before KG-22 (coordinator, 2026-11-29). Its spec audit split KG-23 into KG-23a and KG-23b. A set is the candidates of one identifier of one source. The review reads the identifier again from the form that wrote the row (`graph.row_keys`). For `books_customer` the identifier is the customer, for each target kind. A row whose identifier is gone is in no set. A kept row of an identifier shows in its set, and a confirm of another candidate there gets 409. A confirm writes `confirm:<kept id>` in `removed_by` of each sibling, so the unconfirm restores only those rows. Each act locks its rows in id order, and a deadlock gives 409. The read pages by a cursor over the sources, up to 5,000 rows for each request. The cursor is sealed with the server key (`connections.store.seal_value`), with the org inside, because its source is often one that the manager cannot open | Review in edge terms. The graph has no entity merge, only links between records (§13.5). **Confirm:** a `knowledge:manage` holder keeps one candidate of an AMBIGUOUS set. That row becomes EXTRACTED 1.0 with `created_by` set to the manager's address, so the sweep (`_OWN_ROWS`) no longer owns it. Each sibling candidate gets `removed_at`. **Remove:** `graph.remove_edge` (§4.4). **Undo:** a restore clears `removed_at`, and an unconfirm sets `created_by` back to the resolver and restores the siblings. A confirmed row outlives its evidence, and the spec accepts that. No migration. **Review read:** a manager sees a candidate set only when `visibility.open_refs` opens the source and every candidate. A set with one hidden end gives no row and no count (D236.2). Hidden sets never stop the read, because it pages on. Three dark routes under `GRAPH_REVIEW_ORGS` (§8): the review list, confirm and unconfirm, remove and restore. Non-goals: no waiting kind, no screen (KG-23b), no migration | R8: a manager confirms one candidate of a set of two. The kept row reads EXTRACTED 1.0, and the other reads removed. After the next `sweep_org` and `write_connection_edges`, both rows are the same. A restored edge returns, and the next sweep keeps it. A member without `knowledge:manage` gets 403. An org off the flag gets 404. A set with one end hidden from the manager gives no row and no count. Org B reads and writes no set of org A. One mail from alice@ to bob@ gives two sets, and a confirm of one leaves the other live. Two confirms of one set at once give one 200 and one 409 | `test_kg_link_confirm_r8.py` (new), `test_kg_links_r8.py`, `test_kg_links_writer.py`, `test_kg_entity_visibility.py` (the route module holds no SQL, so `graph.py` keeps the entry), `test_kg_link_confirm.py` (new), `test_kg_connection_nodes_r8.py`, `test_flag_reload.py` | `uv run pytest tests/unit/test_kg_link_confirm_r8.py tests/unit/test_kg_links_r8.py tests/unit/test_kg_links_writer.py -p no:xdist -rs -q` | HIGH (identity) · AGENT-SAFE, dark |
| **KG-23b** (task 4342) | Open. Rung 2. After KG-23a | The review screen, and one waiting row per org ("N links wait for review"), never one per pair (§13.2 counts 17,376 AMBIGUOUS rows in one org). The waiting kind needs its row in `waiting_on_me.md` §3.2 and §7.3 (WS-AP) and in the `forYou.ts` kind list. A waiting act is a link only, so the acts live on the screen. The screen reads each name live, as the manager. **HX-5:** a confirm replays on each sweep, as a removal does today. The screen shows the suggestion of KG-22. | An admin confirms a link on the screen, then removes it, and the two records stand apart again | `test_waiting_seam_r8.py`, the vitest of the screen | `uv run pytest tests/unit/test_waiting_seam_r8.py -p no:xdist -rs -q` | STANDARD UI · owner preview gates the flip of `GRAPH_REVIEW_ORGS` |
| **KG-24** (task 4179) | **Accepted (D236.1).** Rung 5 (task 4168). After KC-9, KG-11 and KG-30 | A timeline across apps: dated facts as pointers, read from `kb_facts` (KC-9, `knowledge_curation.md`) and the `kb_links` edges, in time order, for one entity. Each item is re-checked through its owning app | R8: the timeline of one company shows its invoices, tickets and deal notes in order, and never a record that the member cannot open | `test_kg_timeline_r8.py` (new) | `uv run pytest tests/unit/test_kg_timeline_r8.py -p no:xdist -rs -q` | HIGH (visibility) · AGENT-SAFE, dark |
| **KG-25** (task 4180) | Open. Rung 5. After KG-24 | A join over several sources, as the member: each source is read through its own seam, and the join runs in `compute_run` (SBX-18, SBX-19) or the data engine of WS-43y2b. No row is copied into a store | R8: a join over invoices and tickets gives the same total as each source alone. A source that the member cannot read adds no row | `test_cross_source_join_r8.py` (new) | `uv run pytest tests/unit/test_cross_source_join_r8.py -p no:xdist -rs -q` | STANDARD · **OWNER-GATE** for the `compute:` flip (SBX-G13) |
| **KG-26** (task 4181) | Open. Rung 5. After KG-25 | The answer names its level (§13.4): a fact (a plain query), an association (a correlation, a trend break, an anomaly or a cohort), or a hypothesis (a causal claim, KG-28 only). The answer check (`acb_skills/answer_check.py`) refuses the words "caused by" in an answer below the hypothesis level | A golden case: an association answer that says "caused by" fails the check. The same answer with "consistent with" passes | `test_answer_level_label.py` (new) | `uv run pytest tests/unit/test_answer_level_label.py -q` | STANDARD · AGENT-SAFE |
| **KG-27** (task 4182) | Open. Rung 5. After KG-26 | Each figure of an answer over several sources goes through the one number check (`acb_common/number_check.py`). A figure that no source holds is refused | A figure changed by one unit in a fixture fails the check | `test_number_check.py` (extended), `test_answer_level_label.py` | `uv run pytest tests/unit/test_number_check.py tests/unit/test_answer_level_label.py -q` | STANDARD · AGENT-SAFE |
| **KG-28** (task 4183) | Later. Rung 5 pilot. After KG-27 | A causal hypothesis, only with a graph that a person draws and the refutation tests of DoWhy. No automatic causal discovery in the product. A cause is never claimed without a before-and-after or an experiment | A refutation test that fails stops the answer at the association level | `test_causal_pilot_refutes.py` (new) | `uv run pytest tests/unit/test_causal_pilot_refutes.py -q` | STANDARD · **OWNER-GATE** (a new dependency) |
| **KG-29** (task 4213) | **Accepted (D236.3).** Rung 6 (task 4169). After KG-21 | Writes driven by events (§13.3). A change of a record puts one job on the job queue or the workflow engine. The job runs the resolver, the edge writer and the fact writer for that record only. The nightly `graph.sweep` stays, as the repair pass. No new bus | R8: a new CRM contact with a known address gets its edges within the job's run, with no sweep. A second job for the same record writes nothing new. The sweep repairs a lost job | `test_kg_event_writes_r8.py` (new), `test_job_effects_fence.py` | `uv run pytest tests/unit/test_kg_event_writes_r8.py tests/unit/test_job_effects_fence.py -p no:xdist -rs -q` | HIGH (writes, tenancy) · AGENT-SAFE, dark |
| **KG-30** (task 4214) | **Accepted (D236.1).** Rung 6. After KG-29 and KC-9 | Typed signals on the timeline (§13.1, §13.8): `kb_facts` gains a signal kind with an event type from a closed list, a date, a state, and an amount only where a rule names it. No free-text column. Each signal is rebuilt from its app, and a purge drops it after its keep time. **HX-6 (`semantic_model.md` §16.2):** each signal points to its source record. Two sources that disagree show together for review, and neither wins in silence. **The state writer (D281, `company_model.md` §11.2.9):** the one writer takes a state from code outside this spec. ONT-4f is that feeder, through `G/company_model/states.py`. The writer returns the state before this one, from the same transaction. The same state again writes nothing. With `rebuild=True` the writer gives no state before, so ONT-4f sends no event. | R8: a signal row has no text column. A purge drops a row past its keep time. Org B reads no signal of org A. A rebuild from the app gives the same rows. Two writes of one state at the same time give one row, and only one of them learns that the state changed | `test_kg_signals_r8.py` (new) | `uv run pytest tests/unit/test_kg_signals_r8.py -p no:xdist -rs -q` | HIGH (a migration, D105) · AGENT-SAFE, dark |
| **KG-31** (task 4215) | Built, 2026-11-29, with no flag. `kb_entities/visibility.py` holds the rule. `registry._row_dict`, the `q` match, the resolver, the entity routes and `company._related_step` call it. The fences are `test_kg_entity_visibility.py` and `test_kg_entity_visibility_r8.py`. KG-8, KG-22, KG-23 and a map call it later | Strict visibility of what exists (§13.5, D236.2). `kb_entities/visibility.py` holds `visible_entities(db, user, entity_ids)`, which composes `registry.directory_rows` and drops every alias of a `crm_companies` entity (the sweep wrote one until KG-31b, and a shape rule leaked hosts that are not ASCII), and `visible_links(user, links)`, which opens both ends through the `open` of `REGISTRY` and drops every AMBIGUOUS row. Wire the Knowledge entity routes (list, by id, by ref, create and its 409 body), `resolver.resolve_alias` and `resolve_person`, and the `q` match. `_related_step` calls `shown_links` as a second check. `graph_review.py` of KG-23a calls `open_refs` (the review read and each act). `visible_links` has no production caller until KG-8 and KG-22b. Non-goals: no map, no MCP read, no migration. No new flag, because it only removes what a member must not see | R8: a member with CRM access does not see a host alias on the customer entity in list, get, by ref or `q`. A member who can open no owner row gets 404 on the get and on by-ref. A create of a taken name in a space that the member cannot open gets 404 from `writable_space` first, and no 409 body. Only a race reaches the 404 of a hidden taken name, and a hermetic test covers it (KG-31b). `visible_links` drops a link with one hidden end and every AMBIGUOUS row. The Knowledge get, the search related step and the card give the same visible set for one seeded member. A fence fails when a new reader of `kb_entities.aliases` or `kb_links` appears outside `visibility.py`, the registry writers and the sweep | `test_kg_entity_visibility_r8.py` (new), `test_kg_entity_visibility.py` (new, the reader fence), `test_kc_entities.py`, `test_kc_entities_r8.py`, `test_find_stored_edges_r8.py` | `uv run pytest tests/unit/test_kg_entity_visibility_r8.py tests/unit/test_kg_entity_visibility.py tests/unit/test_kc_entities_r8.py -p no:xdist -rs -q` | HIGH (visibility) · AGENT-SAFE |
| **KG-31b** (task 4273) | Built, 2026-11-29, with no flag. The spec audit of 2026-11-29 gave GO-NARROWED, option A. One data migration, `kb_entities_company_alias_purge`, found by content (R1). After the release, `SELECT count(*) FROM kb_entities WHERE ref_table = 'crm_companies' AND (page_id IS NULL OR cardinality(aliases) > 0)` must give 0. If it does not, run the migration file once by hand with psql, because the ledger skips an applied file | The sweep makes no entity and writes no alias for a CRM company (option A). Delete `graph._sync_domain_aliases`, its two SQL helpers, `SweepResult.aliases` and `aliases_removed`. Delete `registry.add_aliases` and `registry.remove_aliases`, which then have no caller. Keep the `domain_company` edges and the rest of the sweep. One data migration, in one transaction, clears each alias of a `crm_companies` entity. It also deletes each `crm_companies` entity that has no page. `visibility.py` keeps the rule that hides every alias of a `crm_companies` entity, because it fails closed. The create route keeps its 404 for a taken name that the member cannot see, because only a race reaches it. Non-goals: no schema change, no flag, no change to the edges | R8: a member who cannot read the mail cannot tell a matched company from an unmatched one. For both, `GET /knowledge/entities?type=customer` gives `id` null, `aliases` empty and `page_id` null. `q` with the host matches neither, and `resolve_alias` of the host gives nothing. The `domain_company` edge of the matched company stays. After a by-ref, a second sweep leaves the aliases of that row empty. The migration deletes a company entity with no page and clears the aliases of one with a page. It does not change a Knowledge product with a typed alias, and a second run changes 0 rows. A hermetic test reaches the 404 of the create route | `test_kg31_sweep_alias_r8.py` (rewritten, with the migration case), `test_kg_resolve_r8.py`, `test_kg_entity_visibility.py`, `test_kg_entity_visibility_r8.py`, `test_kg_links_writer.py`, `test_kc_entities.py` | `timeout 1500 uv run pytest tests/unit/test_kg31_sweep_alias_r8.py tests/unit/test_kg_resolve_r8.py tests/unit/test_kg_entity_visibility_r8.py tests/unit/test_kc_entities_r8.py tests/unit/test_kg_links_r8.py tests/unit/test_find_stored_edges_r8.py -p no:xdist -rs -q` with 0 skips, then `timeout 600 uv run pytest tests/unit/test_kg_entity_visibility.py tests/unit/test_kc_entities.py tests/unit/test_kg_links_writer.py tests/unit/test_find_stored_edges.py tests/unit/test_migration_prefixes.py tests/unit/test_migration_reservation.py -p no:xdist -q` | HIGH (privacy, migration) · AGENT-SAFE |

A test file marked "new" does not exist yet. The slice that names it writes
it, red first (R8).

### 9.1 CI-R1: ask about a customer and see every app (task 4164)

Owner, 2026-11-28: make the AI intelligence over company data usable soon.
Production writes the edges of §4.1 and runs rung 4 of `find_engine.md`, but
no code reads the `kb_links` edges. These rows build that read into the FIND-3
step. The KG-6 pull request 1898 was closed on 2026-11-28. So no second
related step exists. KG-7 (task 792) and KG-8 (task 793) follow as written in
the table above, on the same read.

| Slice | Scope | Done when | Fences | Tier |
|---|---|---|---|---|
| **CI-R1a** (task 4170) | Built. One edge vocabulary in `acb_common/edge_vocabulary.py`: node kinds, relations, the edge codes of find and their words | `graph.py`, `find.py` and the chat tool hold no list of their own. Each end of each relation has an edge code. The answers do not change | `test_edge_vocabulary.py`, `test_kg_links_writer.py`, `test_find_related.py` | STANDARD |
| **CI-R1b** (task 4171) | Built, dark. The FIND-3 step adds the `kb_links` neighbours to the live joins, behind a flag | No AMBIGUOUS edge, no removed edge and no INFERRED edge under 0.5. The owning app opens each neighbour as the member. A private record never shows. With the flag off, the answer is byte-identical | `test_find_stored_edges.py`, `test_find_stored_edges_r8.py` | HIGH |
| **CI-R1c** (task 4172) | ✅ BUILT 2026-11-28, dark, migration 521 (§3.1a). An expand migration adds the node kinds project, calendar event, Drive document and outside-connection record | R6, and the number is checked again at merge. A kind with no `open` reader never shows | An R8 test, written by this slice | HIGH |

**As built (CI-R1b).** The stored edges ask for no `email` neighbour. A
stored edge from a hit of the step to a mail is an address or a domain. The
live mail lanes read that mail in the member's own mailboxes.

A neighbour that only a stored edge gives opens with no note in the explain
trace. So the trace never shows that a hidden record exists.

The read keeps 30 edges for each hit and each kind, before the apps open
them. So within one kind, 30 newer edges to hidden records can hide an older
record that the member can open. That is a known limit, and it shows no
hidden record.

---

## 10. Verification commands

```bash
# This spec (KG-0)
node .claude/hooks/ste-lint.mjs project-docs/specs/knowledge_graph.md
uv run pytest tests/unit/test_index_completeness.py tests/unit/test_doc_names_resolve.py -q

# The fences that exist today and must not move
uv run pytest tests/unit/test_company_search_sources.py tests/unit/test_company_search_tool.py \
  tests/unit/test_shell_search.py tests/unit/test_search_company_eval.py \
  tests/unit/test_no_embed_outside_door.py tests/unit/test_kc_entities.py -q
uv run python -m evals.search_company.run --check

# The R8 suites. A skip is not a pass.
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_company_search_r8.py tests/unit/test_search_company_eval_r8.py \
  tests/unit/test_email_fts_column_r8.py tests/unit/test_kb_backlinks_r8.py \
  tests/unit/test_kc_entities_r8.py -p no:xdist -rs -q
uv run python -m evals.search_company.run --fixture
```

Each slice adds its own line from §9.

```bash
# KG-4
uv run pytest tests/unit/test_kg_links_writer.py tests/unit/test_kg_links_r8.py \
  tests/unit/test_kb_backlinks_r8.py tests/unit/test_tenant_coverage.py -p no:xdist -rs -q

# BRAIN-7 part 1
uv run pytest tests/unit/test_kg_studio_records.py tests/unit/test_kg_studio_records_r8.py \
  tests/unit/test_kg_links_writer.py tests/unit/test_kg_node_kinds.py \
  tests/unit/test_flag_reload.py -p no:xdist -rs -q

# KG-5
uv run pytest tests/unit/test_kg_resolve_r8.py tests/unit/test_kg_links_r8.py \
  tests/unit/test_kg_links_writer.py tests/unit/test_kc_entities.py -p no:xdist -rs -q
```

---

## 11. Open questions — each with a recommended default

No decision of record answers these. Do not build against an answer until
the owner or a decision gives one. Build to the default.

| # | Question | Recommended default |
|---|---|---|
| Q1 | KG-10 and KC-9 both read a Knowledge page with a model. One pass or two? | One pass for each page version. The slice that ships first owns the call. When both run, KG-10 writes `relates_to` from each `kb_facts` row that has an `object_entity_id`, and makes no call of its own |
| Q2 | D132.4 retires Mem0. Is step 2 of KG-9, the org key that holds the org id, still worth building? | Build step 1, the startup refusal, now. Build step 2 only if the owner wants a memory flag on before KG-11 lands |
| Q3 | D136.2 fixes the MCP tool set (`list_apps`, `describe_app`, `app_read`, `app_write`). Does KG-8 add two named tools? | Yes. Search spans apps, and D136.2 bounds the growth for each app. MCP-P0 then lists the two as platform tools |
| Q4 | How often does the KG-4 sweep run? | Once a night for each org, with a cursor on the changed rows. A page link keeps its write-time path |
| Q5 | Is there a numeric recall bar for the live set? | No fixed bar. The no-regression rule of `company_context.md` §9 binds, and each slice states the gain it claims |
| Q6 | A task ref that is a URL of a Knowledge page or an artifact: does it give an edge? | Not in KG-4. KG-10 may parse those URLs in its code match and write `mentions` |

---

## 12. Findings — seen while writing, not fixed here

- **`core.read_links` lists a link of any kind but `page` with no
  visibility check.** Its comment says "The other kinds are listed as they
  are." No writer of those kinds exists today, so nothing leaks. A graph row
  keeps `page_id` NULL, so it never reaches that read (§3.2).
- **KG-4 does not delete a stale edge.** When a contact moves to another
  company, the old `contact_company` row stays. KG-6 opens each end through
  its app, so the row shows no hidden record. A later slice must decide
  whether the sweep deletes an EXTRACTED row whose source no longer holds
  the id. Found at KG-4, 2026-11-05. The KG-5 identifier rows do not have
  this gap: each sweep deletes a stale one (§4.1, "An identifier row
  follows the data"). The KG-4 structural rows still have it.
- **The KG rows of `company_context.md` §12** are the as-built record of
  KG-1, KG-2 and KG-3a. From today this spec owns every KG slice, and the
  KG-3b row there points here.
- **KG-8 cannot show a mail or a CRM record yet** (task 793, 2026-11-29).
  D124.1 and MCP-Q7 of `external_agent_access.md` §19.14 keep one scope for
  each app. No `email:read`, `crm:read` or People scope exists until MCP-P2a
  puts those apps on the door. So the gateway does not read the mail, the
  CRM or People for an agent, and `left_out` names those apps. `get_entity` sends no
  request today, because each card kind is a People or CRM record. The
  "Done when" of KG-8 names an email and a deal. That part waits on
  MCP-P2a, or on an owner decision on a scope for company search.

---

## 13. The company memory layer (CI-0, D235, 2026-11-28)

**Status: ACTIVE.** The owner accepted D-A, D-B and D-C on task 4150 on
2026-11-28, 14:01 UTC (answer `920e399b`, D236). The binding brief
is the comment of metorite-78 on task 4163 (2026-11-28, 07:47 UTC).
`building_blocks.md` §10 places the layer in the cohesion map.

### 13.1 What it is

The company memory layer is ONE layer in five parts. Each part has one home.
**The graph is the index that joins them.** It is not a copy of the data.

| Part | What it holds | Its home | Stored here? |
|---|---|---|---|
| Records | The content: mails, deals, invoices, tasks | The owning apps | No. The apps stay the system of record (D105) |
| Identity | One entity for each real thing, with its pointers to each app | `kb_entities` | Pointers and names only |
| Links | Typed edges between pointers, with provenance, confidence, and `valid_from` and `valid_to` | `kb_links` | Pointers only |
| Timeline | Dated events about an entity: "invoice became overdue", "deal moved to Negotiation", "ticket opened" | `kb_facts` (KC-9) | Typed signals only, never free text (D236.1) |
| Meaning and memory | What the data means, and what members and the org care about | WS-SEM, the member profile and org memory | Definitions and preferences, never a copy of a record |

### 13.2 Measured in production (2026-11-28, read-only counts by metorite-78)

- `kb_links` holds about 143,000 live edges. 116,430 are email to person
  (EXTRACTED) in 6 orgs. 17,376 are AMBIGUOUS, in 1 org. 5,307 are email to
  contact, and 1,734 are task to task.
- The CRM edges (contact to company 665, deal to contact 568, deal to company
  520, domain to company 136) are in 1 org only.
- No edge names WhatsApp, a calendar event, accounting or an outside
  connection.
- The nightly `graph.sweep` is the only writer, so a link can be 24 hours
  old. On 2026-11-28 no code read `kb_links`. CI-R1b now reads it dark.
- The KG-1 eval rose from recall@5 0.400 to 0.550, at p50 0.87 s. It holds no
  question across apps yet.

### 13.3 The write path

**Target (D236.3, accepted 2026-11-28):**

1. A record changes in an app.
2. An event goes to the job queue or the workflow engine. No new bus.
3. The resolver finds or makes the entity (KG-21 to KG-23). Exact keys
   come first, then the probabilistic match. Then a person confirms.
4. The edge writer adds the links, structure first: keys, address, domain,
   phone.
5. The fact writer adds a timeline signal (D236.1).
6. The nightly sweep stays, as the repair pass.

The target freshness is minutes, because a risk nudge a day late is of no
use (rung 6). A model reads unstructured pages at write time only (D128).
Row KG-29 builds it.

### 13.4 The read path

A question goes through six steps:

1. **Meaning.** The member's words resolve through the org glossary (MEM-10)
   and the source model (SEM-14), and pick the sources.
2. **Identity.** Which Acme? The chat asks when the name is AMBIGUOUS.
3. **Neighbourhood and timeline.** At most 2 hops, inside the token budget of
   §7.1. A path that names each link type may go 6 hops
   (`company_model.md` §11.1.5, ONT-3d).
4. **Live reads.** The content comes from the owning apps, as the member.
5. **Compute.** Only when the question needs a join or statistics (KG-25).
6. **The answer.** A citation for each item, a level label (fact,
   association or hypothesis, KG-26) and `number_check` on each figure
   (KG-27).

### 13.5 Visibility of what exists (D236.2, accepted 2026-11-28)

§6 already drops a neighbour that the member cannot open. D236.2 makes the rule
strict for identity too:

1. A member sees an entity only when the member can open at least one of its
   source records.
2. A member sees a link only when the member can open both ends.
3. A name, an alias or a merge reason that comes from a record the member
   cannot open never shows. Existence is data.
4. Every reader of an entity, an alias or a link applies the same function,
   in `gateway/kb_entities/visibility.py`. Today the readers are the Knowledge
   entity routes and company search with its card. The MCP read (KG-8), a
   map, KG-22 and KG-23 call the same function when they are built.

**The two kinds of alias (KG-31, 2026-11-29).** `kb_entities.aliases` holds
no source for each alias. So the writer decides the rule:

- A member typed the alias on a Knowledge-owned entity, under the space rule
  (`ensure_entity`, `create_entity`). It shows with its entity.
- An alias of a customer entity **never shows**, and `q` never matches it.
  Until KG-31b the KG-5 sweep wrote a mail host there, from mail that the
  member may not open. KG-31b deleted that writer and cleared the stored
  aliases, so no code writes such an alias now. The rule stays, because it
  fails closed.

The next writer of a third kind of alias (KG-10, KG-20, KG-22 or KG-23) first
adds a source column for each alias, as an expand migration (R6).

**Merge reasons.** On main no merge exists yet. The reason of a link is its
relation, its provenance and its confidence. An AMBIGUOUS row never shows in search or a card. Only the review read of KG-23a shows it, to a `knowledge:manage` holder who can open every end.
KG-22 and KG-23 call `visible_links`.

Row KG-31 builds it. Rung 1 (task 4164) reads by §6 already. The KG-31 spec
audit (2026-11-29) found the host alias live in the Knowledge entity routes,
so KG-31 also closes that leak.

### 13.6 The traces

Each demo traces end to end before its build starts.

**Rung 1, "Tell me everything about Acme":**

1. "Acme" resolves to one `kb_entities` row, with a pointer to a CRM
   company. The mail domain is a `domain_company` edge of `kb_links`, not an
   alias (KG-31b). The Books customer joins from rung 2 (KG-20).
2. The read takes the edges from `kb_links`.
3. Each pointer is checked through its app as the member. A pointer that the
   member cannot open drops.
4. The live content comes from each app: subject lines, the deal stage, the
   invoice state.
5. One card returns, with a citation on each row. The budget is p95 under
   3 s.

**Rung 6, an overdue invoice, open tickets and a quiet deal:**

1. Timeline facts of the entity start the detector (LOOP-29).
2. The detector checks the 3 conditions inside 14 days.
3. The router picks the record owner (LOOP-30). It checks visibility, the
   budget and the quiet hours. Reach sends a card with the evidence links.
4. The response is logged, and the action rate is counted for each rule
   (LOOP-32).

This trace uses the typed signals (D236.1) and the fresh writes (D236.3).

**Rung 5, "Why did collections slow in October?":** a timeline query and a
compute join, with the label "association". Never "caused by".

### 13.7 What a member gains

| Person | Today | With the layer |
|---|---|---|
| A sales rep before a call | Opens 4 apps | One card: the open deal, the last mails, an unpaid invoice, an open ticket |
| Finance | An export and a spreadsheet | "Who owes more than 30 days and has an active deal?" in one answer |
| Support | Sees the ticket only | "This customer is also in a large open deal", so the ticket goes up |
| The CEO | Asks people | "Top 5 risks this week", each with evidence and an owner |
| Every member | Explains terms and preferences again | The chat keeps the terms, the preferences and the concerns |

### 13.8 The owner decisions of this section

The owner ticked all three on task 4150 on 2026-11-28, 14:01 UTC (answer
`920e399b`). `work_plan.md` D236 records them.

| Id | Question | Answer | The rows it frees |
|---|---|---|---|
| **D-A** | May the timeline keep small typed signals: an event type, a date, a state, and an amount where a rule needs it? They are rebuilt from the apps, kept for a limited time, under RLS, and never free text. This bends D105 | **Yes (D236.1)**, as signals, not content | KG-30, KG-24, LOOP-29 |
| **D-B** | Strict visibility of what exists (§13.5) | **Yes (D236.2)** | KG-31 |
| **D-C** | Writes driven by events, with the nightly sweep as repair (§13.3) | **Yes (D236.3)** | KG-29, LOOP-29 |

## 14. What other apps do

`semantic_model.md` §16 holds the notes on helix-foundry (task 4964) and the
patterns HX-1 to HX-7. HX-5 and HX-6 change rows KG-22, KG-23b and KG-30 here.
