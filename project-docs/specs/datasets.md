# Datasets: the platform fetches, keeps and computes large data, and the model only asks

**Status: ACTIVE (2026-12-06, task 5398, DATA-0).** The owner agreed the
principle in chat on 2026-12-06: rows never pass through the model. The owner
questions of §15 stay open, and each one has a default.

**Caps raised (2026-12-10, task 5890, owner).** Models have 1M-token windows now. The spill
size is 60,000 characters, and one tool result stays at 56,000 characters or less. The rows of
§11.2 that name these caps hold the new numbers.

Seven slices are built, dark behind `DATASETS_ORGS`. DATA-2a (task 5408, migration 646) is the
store. DATA-2b (task 5409) is the fetch and the chat tool `data_fetch`.
DATA-2c (task 5410) is the query and the chat tool `data_query`. DATA-2d
(task 5411) is the `age` bucket of the query (§6.2). DATA-2e
(task 5412) is the file: `make_document` reads a dataset source (§7).

DATA-3b-1 (task 5416) is built, dark behind `SUBAGENT_DATA_TOOLS_ORGS`. A
spawn job may name `data_query`, and no child holds `data_fetch` (§9).

DATA-2f (task 5413) is built for the texts: the "too large" texts and the spill
of `api_read` name `data_fetch` in a run that holds it. The measurement moved
to task 5532.

DATA-2g (task 5414) is the bound table. A `make_document` report table runs a
`data_query` query, and the server draws up to 200 rows into the PDF (§7a).

DATA-3a (task 5415) is built for the types half, dark behind the same flag.
`Projection.types` gives the Zoho Books fields their column types (§6.1). The meaning ref moved to task 5560.

DATA-3a-ref (task 5560) is built, dark behind `DATASETS_ORGS` and
`CONNECTION_MODEL_ORGS`. A column of a set keeps a ref to its field in the
approved meaning model (§6.1). SEM-18b-1 (task 6384) is built, dark: an API connection
gets a draft model from its template, and `with_refs` reads the trust mark.

DATA-3c (task 5417) is built, dark behind `SALESFORCE_MIRROR_ORGS`. The tool
`mirror_count_records` takes `average_field` and gives the mean of one number field (§17.2).

DATA-3e (task 6340) is built. The Salesforce mirror and the dataset store
read a number by one rule and compute a mean with one helper (§17.2).

No other slice is built. The spec holds the state of each slice in §17.

**Tier: INFORMED.** It records a design and its reasons. The slice rows of §17
tell agents what to build.

**Anchor.** `main` at `db0feb88a9`. **V** = verified on `main`, with a path and
a line. **P** = planned, with a slice id. Re-check each anchor at dispatch.

**Owning specs that this spec extends.** Each fact has one home. This spec owns
the dataset at rest, its handle, its query compiler and the ladder. The other
specs own their seams and point here:

| Part | Its home |
|---|---|
| The fetch of an API op into a dataset, its walk and its limits | `api_connections.md` §2.15 |
| The tools that the model sees, and the caps that protect the context | `one_assistant_context.md` §7.2 |
| A dataset as an input of `compute_run` | `agent_sandbox.md` §0c, "Rung 6a′ inputs" |
| The one query grammar, and its `age` bucket | `semantic_model.md` §5.1 |
| The block and the cohesion row | `building_blocks.md` §2 and §10.1 |

---

## 0. The answer in one screen

**The model asks. The platform fetches, stores and computes. The model gets a
small answer, and the member gets a file.**

1. **Fetch at the server.** A new chat tool, `data_fetch`, names a connection,
   an op and its arguments. The gateway walks every page itself, keeps only
   the projected fields and writes the rows to a dataset. The model gets a
   handle, the row count, the columns and a few preview rows.
2. **Keep the rows in Postgres.** A dataset is two tenant tables with FORCE
   RLS. It belongs to one member and one connection grant. It expires after
   a short time (§11.2), and the member purge reaches it. Mail never becomes a dataset.
3. **Query with the one grammar.** A second tool, `data_query`, takes the
   `studio_query` shape (SEM-1b, D-SEM-3). The gateway compiles it to SQL,
   read-only, with a time cap. The model gets the groups and the totals of
   every matched row, never the rows.
4. **The file.** `make_document` (format `spreadsheet` or `csv`) takes a
   dataset as its source. The DOC-6 writer reads the rows on the server and
   writes the file. The chat shows the artifact card.
5. **Code for the long tail.** `compute_run` takes a dataset handle beside its
   `tr_` refs. A saved skill turns a repeated analysis, such as AR aging, into
   one call.
6. **Sub-agents** get the same read tools, under the same grant.
7. **Hot sources** earn a kept dataset with an incremental sync, or the CRM
   mirror when they are CRM records (D247).

**The owner's direct question.** "Does our ability to write code, create skills
on the fly, and tools on the fly improve this situation?" Yes, in three places.
No, in the place where Total Tools failed.

- **Where it helps.** Code computes what the grammar cannot say, such as a
  payment allocation or a trend fit (§8.1). A saved skill makes a repeated
  analysis one call (§8.2). A kept tool makes a long-tail analysis repeatable
  (§8.3).
- **Where it does not help.** Code in the sandbox has no network, no secret
  and no door (`agent_sandbox.md` §5.4 and §5.5). So it cannot fetch. Code
  that pages through the model meets the same 64 KiB cap and the same context
  cost. Code for a standard question gives a plausible wrong answer more often
  than a typed query (D247.5(c), `semantic_model.md` §5.1). So the fix for
  Total Tools is a platform fetch, a store and a typed query. Code sits on top
  of them.

---

## 1. The case (Total Tools, 2026-12-06)

A Total Tools member asked for "all unpaid invoices over 90 days" from Zoho
Books. The chat failed for four reasons. Each one is a fact of the code.

| # | Cause | Where (V) |
|---|---|---|
| 1 | Each answer of an op is at most 64 KiB, and a cut answer is refused. A large Total Tools invoice fills it at 5 to 15 rows | `gateway/connections/api/template.py:180` `MAX_ANSWER_CAP`, `gateway/outbound_guard.py:90` `MAX_ANSWER_BYTES` |
| 2 | The gateway total adds the field that the template marks, `total`. The amount still owed is `balance` | `routes/api_connections.py:378` `_total`, the `Total.field` of the template |
| 3 | On 2026-12-06, a sub-agent could not call an API tool. The job check asked the risk registry, and `api_read` had no entry. The child build attached no API tool. **Fixed** by API-10c-S (task 5435): the registry marks the three API tools read-only, and the spawn worker attaches them as the parent's member | `acb_skills/subagent_contract.py:268` `annotated_read_only`, `acb_skills/tool_annotations.py:257` to `:259`, `orchestrator/_tool_injection.py:8366` `_inject_job_api_tools` |
| 4 | The model paged through the list itself, 49 rows a call, and each page went into its context | `api_tools.py` `api_read`, one op a call |

Task 5396 (API-10c-P, another lane) fixes the case itself. It adds a
projection, 200-row pages, due-date filters, a bounded gateway walk with
`balance` totals by age and customer, and an Excel file. Task 5399
(SBX-PROD-6a′) puts `compute_run` on production through the sandbox box
`aroh-sandbox-1`. This spec builds on both, and re-designs neither. It makes
the fix of 5396 one system for every connection kind.

---

## 2. What exists (verified 2026-12-06)

| Seam | What it does today | Path (V) | State |
|---|---|---|---|
| The API read route and its egress | One class A op through one egress seam. A gateway total walks at most 10 pages | `routes/api_connections.py`, `connections/api_egress.py` | Built. `API_CONNECTIONS_ORGS=*` on production. `API_CHAT_ORGS` holds the beta orgs |
| The background org read | The same egress with no member, a quarter of the daily budget | `connections/api_org_read.py` | Built dark. KG-20 is its one caller |
| The spill | A result over 24,000 characters becomes a preview and a `tr_<8 hex>` handle. In-process, 30 minutes | `acb_skills/tool_result_spill.py` | Built. `TOOL_RESULT_SPILL=shadow` on production |
| `compute_run` | Python in a sealed container over `tr_` refs. 50 runs an org and 20 a member each day | `acb_skills/compute_run.py`, `orchestrator/sandbox_broker.py` | Built dark. Task 5399 opens it |
| The data engine | One fixed script in the sandbox image. It loads CSV and XLSX into `ds_<32 hex>` Parquet datasets in the container | `apps/services/orchestrator/sandbox/data_engine.py:97` | The engine is built. Its six tools (`maf_coding_engine.md` §7.10) are not |
| The DOC-6 writer | The one XLSX writer. It reads rows on the server as the member. The CRM and task routes take at most 10,000 rows (`MAX_EXPORT_ROWS`), complete or refused. A `stored` source takes 200,000 rows and is cut at the bound. The model types at most 5,000 inline rows (`MAX_INLINE_ROWS`). DATA-2e adds the `dataset` source (§7) | `gateway/xlsx_export.py:53`, `sk/spreadsheets.py:37`, `routes/crm/spreadsheet.py` | Built |
| The one grammar | The filter, group and measure shape of Studio objects. The CRM aggregate takes it (SEM-1b) | `acb_common/studio_query.py` | Built. SEM-1b is dark |
| The CRM mirror | A read-only copy of the CRM in Postgres, with an incremental cursor | `gateway/crm_sync/engine.py`, `crm_platform.md` §5.4 | Built. `CRM_MIRROR_ORGS=*` |
| The meaning model | What each field of a connection means | `connections/semantic_model.py`, `semantic_model.md` | Built dark |
| The object store | File bytes, keyed by org, with a key check | `acb_common/object_store.py` (D108) | Built. `OBJECT_STORE_ENABLED` decides |
| The member purge | Removes or purges one member's rows | `routes/admin/members.py:1359` `purge_member_rows` | Built |

**A finding (no change here).** The data engine design of
`maf_coding_engine.md` §7.10 lets the model write read-only SQL over a file in
the sandbox. D247.5(c) later said "A model writes no SQL". This spec uses the
engine for its `load` verb only (§4.5), and never for model SQL. The owner of
WS-43y must settle the conflict. This spec does not reopen D247.

---

## 3. The shape

```text
member asks ──> model calls data_fetch(connection, op, args)
                   │
                   ▼
   gateway: grant ─> walk every page ─> project ─> rows into the dataset
   (one egress seam, its own limiter, bounds on rows, bytes and time)
                   │
                   ▼
   model gets: dset_<32 hex>, 912 rows, complete, 12 columns, 5 preview rows
                   │
     ┌─────────────┼───────────────────────────────┐
     ▼             ▼                               ▼
 data_query     make_document(source=dataset)   compute_run(inputs=[dset_...])
 groups and     XLSX or CSV, rows never          long tail: Python in the
 totals         reach the model                  sealed container
```

The dataset is the hinge. Every connection kind fills it in one way, and every
reader reads it in one way. So a new connection kind adds one fetch, and no new
query, file or compute path.

---

## 4. Fetch at the server

### 4.1 An API template op

`api_connections.md` §2.15 owns the API-side rules. The bounds table of §11.2
holds every number of the fetch, and it is their one home.

- The walk is the walk of 5396, moved to write rows to a dataset. It is not a
  second walk. The gateway total of §2.3a keeps its place for a small list.
- The projection of 5396 runs on each page before the size check. The fetch
  path asks the guard for its own wire cap, through the `max_bytes` argument
  of the guard (`outbound_guard.py` `MAX_ANSWER_CEILING`). The model-facing
  cap of 64 KiB does not change.
- The walk spends its own limiter namespace, `data_fetch`, at the template's
  own rate, and a share of the daily budget of the connection.
- A bound of rows, bytes or time stops the walk. The dataset then says
  `partial` and names the bound.

### 4.2 An MCP server that pages

An MCP tool has no paging mark today. DATA-5a adds one to the connection for
each tool that pages. The mark names three things: the cursor key of the input,
the path of the next cursor, and the path of the items.

The profiler proposes the mark, and an admin certifies it
(`building_blocks.md` §10.2 rule 4). The certify step also asks the admin
"does this tool return mail?". A yes keeps the tool out of every dataset
(§4.4). The walk calls the
tool through the chat's own MCP session and its gate, one call a page. It reads
only a tool with `readOnlyHint`. The same bounds hold.

### 4.3 The CRM

The CRM is in Postgres already, native or mirror. It needs no fetch. Its own
tools keep the grammar (SEM-1b) and the DOC-6 export. A dataset joins a CRM
module only in rung 6 (§10.2).

### 4.4 Mail

Mail never becomes a dataset. Two checks hold it:

1. **The run.** The orchestrator tools `data_fetch` and the spill path of
   DATA-5c call `egress.run_holds_mail` (`acb_skills/egress.py:737`) before
   they ask the store to write. It reads the session mark, so a run that
   holds mail gets the fixed refusal. An unknown mark counts as mail.
2. **The source.** A source of the mail class is refused at any time. The
   class holds each template op with the mark `mail`, and each connection of
   a mail provider (Gmail, Outlook, IMAP). It also holds each MCP tool with
   no certified paging mark. The certify step of §4.2 asks the admin about
   mail. So a Gmail or Outlook MCP tool and a
   mail-like API op never pass.

   The API fetch checks the plain API host of the row before it makes the
   set or spends the limiter (task 5517). A label of a mail word in that
   host is refused. That includes a label that the customer chose for a
   `host_suffix` template, such as `inbox.acme.example` (fail closed). After
   the credential loads, the fetch checks the sealed host again.

   The host rule is a denylist (`MAIL_WORDS`, `MAIL_PROVIDER_HOSTS`). It
   does not know a transactional mail API such as `api.mailgun.net`. Today
   only a reviewed catalog template can fetch, because an org template has
   no paging and no projection. Review the rule again before an org template
   gets paging or a projection.

The store writer `gateway/datasets/store.py` joins the structural fence
`test_each_memory_writer_asks_the_predicate` in
`test_mail_copies_in_chat_stores.py`. Mail stays in the spill (in-process, 30
minutes) and in `narrow_and_read`.

Mail is in Postgres already, in the member's own mail store. So a large mail
question reads that store in place, as the CRM does. DATA-7a gives the mail
lists an offset and totals in SQL. DATA-7b lets the DOC-6 writer read a mail
list of metadata as its source. Neither one keeps a copy in a chat store.

### 4.5 Files

A member's CSV or XLSX file comes in through the `load` verb of the data
engine, in the sandbox. That verb is the one parser of a hostile spreadsheet.
The host reads the rows back in pages and writes them to the dataset. DATA-5b
builds it after task 5399.

---

## 5. The dataset at rest

### 5.1 Where it lives, and why

**In Postgres, in two new tables.** The table below compares the options at
the bounds of §4.1.

| Option | Query | Tenancy | Purge | Cost | Verdict |
|---|---|---|---|---|---|
| **Postgres rows (jsonb)** | The grammar compiles to SQL on the server. One statement gives groups and totals | FORCE RLS at `get_db()` (D15) | A cascade and the member purge reach it | A Total Tools set of 1,000 invoices at about 350 bytes a row is 0.35 MB. A full set at the bound is 100 MB | **Chosen** |
| The Studio object store (Postgres jsonb) | It compiles the grammar already (`studio/objects_store.py:427`, `_q_data` at `:3329`) | FORCE RLS | The member purge does not reach it, because a record belongs to the org | Each record writes hot rows, a change record and a search entry. 200,000 expiring rows would fill each one | Rejected. A Studio object is a lasting record kind of the company (D205.5) |
| Parquet in the object store | Each query needs an engine. DuckDB runs only in the sandbox, one container start a query | The key check of `object_store.py`, no RLS | The object store purge | Cheap bytes. The sandbox box has 2 vCPU and keeps no tenant data at rest (`docs/gcp_aroh.md` §4a) | Rejected for the store. Kept for a compute input (§8.1) |
| The spill (in-process) | Text pages only | The run binding | It expires | Lost at a restart. One process | Rejected. It stays the store of a single result |
| Redis | No query | The prefix wrapper | A TTL | Memory is costly at 100 MB | Rejected |

Postgres also lets a later join run in one statement with the CRM mirror,
which is in Postgres too (§10.2).

**The jsonb casts.** DATA-2c lifts the value casts of `_q_data` (text,
number, money, date, datetime and select) into one pure module,
`acb_common/jsonb_casts.py`. The Studio compiler and the dataset compiler
both import it, and the Studio results do not change. Fences:
`test_studio_query_r8.py` stays green, and `test_data_query_compile.py`
holds the Studio text byte for byte.

The module has two forms of each cast. The code showed that the Studio forms
cannot read a dataset row. A Studio value passed a write check, so the cast of
a date such as `2026-02-30` fails the statement. A dataset row had no write
check.

So the dataset compiler uses the `source` form. A value that does not have
the shape of its type reads as NULL, and never fails the query. The patterns
follow the CRM guards of `routes/crm/field_sql.py`.

**The measurement before `DATASETS_ORGS` flips (D247.3).** A dataset is a
copy, so it stays only when it measures better. The measure is the aging
check of DATA-1a, run again over the recorded fixture. It asks 20 scripted
follow-up questions over one fetch, with the 5396 path and with datasets. The
dataset path must give more exact totals, with fewer context tokens a turn.

Task 5532 (moved from DATA-2f) records the baseline and the result.
The owner approves the flip (D218.5).

The measurement run calls a model, so it stays under USD 0.50
(D247.3(b)). A run that costs more waits for the owner first.

**Why `data_query` is not a read of `gateway/retrieval/` (D105.1).** That
seam finds text and records, top-k, for `search_company`. A dataset query is a
typed aggregate over rows that the member fetched, as the CRM aggregate is
over its own tables. D247.2(a) keeps the one seam for finding things. A
dataset joins search only as a source of that registry. D-DATA-10 asks the
owner to confirm this reading.

### 5.2 The tables (DATA-2a)

- `data_sets`: one row for each dataset. Its columns:
  - `id`, the handle, `organization_id` and `member_email`
  - `source_kind` (`api`, `mcp` or `file`), `connection_id`, `op` and `args` (jsonb)
  - `connection_consent_id`: the `consent_id` of the connection at the fetch
    (§5.3). Each connect writes a new consent id
  - `columns` (jsonb): the name, type, label and meaning ref of each column (§6.1)
  - `row_count`, `bytes`, `state` (`fetching`, `ready`, `partial` or `failed`) and `stopped_by`
  - `thread_id`, `run_id`, `created_at` and `expires_at`
- `data_set_rows`: `organization_id`, `data_set_id` (a cascade on delete),
  `ord` and `row` (jsonb). The key is `(data_set_id, ord)`. The foreign key
  is `(organization_id, data_set_id)`, because a foreign key check skips RLS.
- Both tables are tenant-scoped with FORCE RLS. `organization_id` defaults to
  `app.tenant_id`, as `artifacts` does. One module, `gateway/datasets/store.py`,
  is the one writer. Every statement runs in a short `tenant_session(org)`,
  and no session stays open across a provider call (as `crm_sync/engine.py`
  does).
- The migration is expand-only (R6). Both tables are new, and no old code
  reads them.

### 5.3 The handle, and who can read it

- **The handle** is `dset_<32 hex>`, random. Its prefix differs from the
  in-container ids `ds_<32 hex>` of the data engine
  (`apps/services/orchestrator/sandbox/data_engine.py:116` `_DATASET_RE`). So a
  handle never names a container dataset, and the reverse.
- **The handle is not a key to the rows.** Each read checks four things on the
  server. The org comes from the run binding (RLS does the rest). The member
  is the maker. The member still holds the grant of the connection. The read
  finds the connection row by `connection_id` (`integration_connections.id`),
  never by its name, and then asks `routes/api_connections.py` `granted`. The
  `consent_id` of the row must equal `connection_consent_id`, so a reconnect
  under the same name reads none of the old sets. The
  dataset has not expired. Any failure gives one "not found" text.
- **A dataset is private to its member** (D12). In a shared chat, the fetch
  uses the folded access of the run, which is the intersection of the access
  of the room's members. The dataset belongs to the member who asked. In a
  room run, each later read also checks the folded access of THAT run. The
  room can change after the fetch, so a member who lacks the grant gets "not
  found" and sees no total.
- **A file from a shared chat is private by default.** The file lands in the
  artifact library with the asking member as its owner, and only that member
  reads it. The member can share it by the rules of the library (D162).
- **A sub-agent of the same run** reads the dataset of its parent's member
  (§9).

### 5.4 Life and purge

- **TTL.** The life of a set (§11.2), in the setting `DATASET_TTL_HOURS`. A sweeper job deletes
  expired sets in batches of 50,000 rows, so a delete never holds a long lock.
- **The sweep under FORCE RLS.** The sweeper follows the idiom of
  `gateway/agent_run_sweep.py`. It reads the org ids from the RLS-exempt
  `organization` table, the one unbound read, registered as a tenant-discovery
  site in `test_db_engine_seam.py`. Then it opens one `tenant_session(org)` for
  each org, and one session never binds a second org. Fences:
  `test_db_engine_seam.py` and the sweep case of `test_datasets_r8.py` (the
  sweep of org A deletes no row of org B).
- **Its own loop, for now (task 5437).** The sweep runs its own 15-minute
  loop, started in `main.py`. The jobs worker says that `seed_hooks` is the
  one recurring seam. But a seed hook runs only while `JOB_QUEUE` is on, and
  that flag is off by default. On the seam, no expired set would be deleted.
  So the sweep keeps its loop, as `package_host/expiry_loop.py` does. When
  `JOB_QUEUE` is on in every environment, the sweep moves onto `seed_hooks`,
  and its loop and its `main.py` start go. The `jobs/worker.py` doc names
  this exception.
- **Member purge.** `purge_member_rows` deletes the sets of the member. Its
  fence `test_admin_member_purge.py` gains the case.
- **Org purge.** The cascade on `organization_id` and
  `test_org_purge_tenant.py`.
- **A disconnect** of a connection deletes its sets. A revoked grant gives
  "not found" at once, and the sweeper deletes the rows at the TTL.
- **Quotas.** The live sets of §11.2. A fetch over a quota is refused, and the answer names the oldest set to
  drop.

---

## 6. Query with the one grammar

### 6.1 How a dataset gets a schema

The grammar needs typed fields. A dataset gets them in this order:

1. **The projection of the op** (5396). `Projection.types` of the template
   gives a type to a kept field (DATA-3a). The closed list is the keys of
   `datasets/query.py` `GRAMMAR_TYPES`. A field with no type falls back to
   the summary rule. A summary or total field is `money`. The age date is
   `date`. Each other field is `text`.
2. **The meaning model** of the connection, when it exists
   (`connection_semantic_models`, behind `CONNECTION_MODEL_ORGS`). A column
   keeps a ref to its field there (DATA-3a-ref, task 5560).
   The model gives the label, the synonyms
   and the measure rules, such as "the amount owed is `balance`". The dataset
   copies no meaning (`building_blocks.md` §10.1).

   **The ref.** A matched column holds the key `ref` in its entry of
   `data_sets.columns`: `{"entity": <entity key>, "key": <field key>,
   "version": <approved version>}`. The ref holds these three keys only. The
   column gets no label, meaning, synonym or description from the model.

   **The match rule.** The entity key is `Projection.items` of the op. The
   field key is the projected field name. A column matches when the `fields`
   part of the `code` section of the approved model holds an item with that
   `entity` and that `key`. No match gives no ref. A draft or an archived
   model gives no ref.

   **The trust mark.** A model with `untrusted_origin` true gives no ref.
   A reader that turns a ref into model text also skips such a model, as
   `connections/facts.py` does. So every reader of a model agrees
   (`semantic_model.md` §3.4). Row SEM-18b-1 (task 6384) made `with_refs`
   read the mark. A model with no mark gives no ref too. The fence is
   `test_9_an_untrusted_model_gives_no_ref` in `test_data_fetch.py`.

   **The read.** `fetch._open` calls `semantic_model.read_approved` once for
   each fetch, before the walk, in a short `tenant_session(org)`. The org
   comes from the caller. With `CONNECTION_MODEL_ORGS` off for the org, the
   fetch opens no session and runs no model SQL. A read that fails gives no
   ref, and the fetch continues.

   **The answer.** The answer of `data_fetch` does not change. It keeps
   `columns` as `{name: type}`, so no ref and no model text get to the model.

   **The draft of an API connection.** Row SEM-18b-1 of `semantic_model.md`
   (task 6384) closed the old gap: the profiler made a model only for an
   `mcp:` row. Now `connections/profiler_api.py` makes the draft of an `api:`
   row from the template alone, with the keys verbatim and the types of
   `columns_of` (§10.15 there). An admin approves it through the panel of
   SEM-18b-2. Until that row ships, only a test approves an API draft, so no
   set on production gets a ref yet.
3. **Inference**, for an MCP tool or a file with no projection. The type rule
   of the DOC-6 writer (`xlsx_export.infer_type`) reads the first 1,000 rows.
   An inferred column says `inferred`, and the chat says so in its answer.

### 6.2 The compiler (DATA-2c)

- `data_query(dataset, query)` takes the `studio_query` shape: `filter`,
  `group_by`, `measures`, `sort` and `limit`. The parser is
  `studio_query.parse_query` and `parse_aggregate`, with the dataset columns
  as the field list. No second parser exists (D-SEM-3, Option A).
- The dataset store keeps its own compiler and its own value rules, as Option
  A says each store does. It compiles to SQL over `row` with a cast for each
  type. The values go as bound parameters. The model writes no SQL
  (D247.5(c)). Built in `gateway/datasets/query.py`.
- **The value rules of a dataset (DATA-2c).** Each column type maps to one
  type of the grammar. A `money` cell holds the plain number of the source, in
  major units, as the 5396 summary reads it. It is not the Studio shape
  `{"minor": n}`. A `select` and an `email` column read as text. A column
  whose name is not a grammar key (`studio_fields.NAME_PATTERN`) is not a
  field. A number cell is a JSON number, or a text of the plain shape
  `1250.50`. Each other value that is present counts in `not_numbers`, and
  the sum and the average leave it out.
- The grammar defines the measures `count`, `sum` and `average`. A query
  with `group_by` or `measures` takes no `sort`, because its groups come in
  the order of the first measure, the largest first.
- The statement runs in a read-only transaction with a 5-second statement
  timeout. A dataset is small and short-lived, so the compiler does not ask
  for an index, unlike the hot-field rule of Studio. The read check of §5.3
  runs first, in the same transaction, and the compile runs after it. So a
  set that the caller cannot read gives "not found", and never a grammar
  error. `store.query_set` is the one function that runs the statement.
- **Built: DATA-2d (task 5411).** DATA-2d adds the bucket `age` for the
  dataset store only. The shared `studio_query.BUCKETS` stays `day` and
  `month`. `parse_aggregate`, `check_aggregate_shape` and
  `aggregate_input_schema` take a bucket list for each store, with that pair
  as the default. `datasets/query.BUCKETS` adds `age`. So the Studio store
  and the CRM refuse `age`, with the same error as any unknown bucket.
- **The edges of `age`.** The query gives the edges in days, rising, such as
  `{"field": "due_date", "bucket": "age", "edges": [30, 60, 90]}`. An edge is
  a whole number from 1 to 36,500 (`MAX_AGE_DAYS`). A query takes 1 to 8
  edges (`MAX_AGE_EDGES`). Only a `date` or a `datetime` field takes `age`.
  The age of a row is the day of the query minus its date, in
  whole days. The days are in the zone of the org, or in UTC. The zone is the
  one that `field_sql.crm_zone` reads.
  The groups are then `not due` (an age of 0 or less, a date in the future
  too), `1-30`, `31-60`, `61-90` and `over 90`. An age of exactly 90 is in
  `61-90`. A row with no date goes to `no date`.
- **The zone of `age` (DATA-2d).** The compiler binds the marker
  `store.ORG_ZONE`. `store.query_set` reads the zone with `crm_zone` in the
  same READ ONLY session, after the read check. An org with no CRM mirror
  reads UTC. The query day is `now()` in that zone. A `datetime` value takes
  its day in that zone too. A `date` value is its own day, and no zone moves
  it.
- **The group order of `age` (DATA-2d).** The groups come in the order of the
  ages, rising, and then `no date`. The first measure does not set the
  order. A group with no row is not in the answer. Each edge and each label
  is a bound parameter.
- **The limit of `age` (DATA-2d).** An `age` query shows every age group. Its
  limit is at least the count of edges plus 3, so no age group goes into
  `other`. So overdue rows never mix with rows that have no date.
- `semantic_model.md` §5.1 owns the grammar and holds the rule.

**Why this grammar, and no other (D205, D-SEM-3).** Three query shapes exist
on `main`, and they are one grammar with three callers:

- `acb_common/studio_query.py` is on `main` (SEM-1b, commit `7624d589ab`). It
  is the parser of the Studio object store (`studio/objects_store.py:427`).
- The Studio door (`routes/studio/door_op.py`) reaches that store, so the door
  takes the same shape.
- `crm_aggregate` and `GET /crm/aggregate` take `query` in the same shape,
  behind `SEMANTIC_MODEL_ORGS` (SEM-1b).

The owner chose this shape for every store (D-SEM-3, Option A). So the
dataset store adds a compiler for the shape, and no new grammar.

### 6.3 The answer

- At most 50 groups (`studio_query.MAX_GROUPS`), the rest folded into
  `other`. The totals cover every matched row, not only the groups shown.
  One statement gives the groups and the totals (`GROUPING SETS`).
- The matched row count, the query as it ran, the dataset handle and the
  state of the set (`complete`, or `partial` with its bound).
- A list query gives at most 20 rows. For more rows, the chat makes a file.
- The answer is the evidence of the answer check (`acb_skills/answer_check.py`)
  and of the number check (`acb_common/number_check.py`).
- The values of a set come from an outside system. So the answer of
  `data_query` goes into ONE untrusted `TOOL DATA` frame for each template,
  T1 too. The code disproved the older text, which said that the source
  decides the frame. The gate of `api_read` frames each answer of a live read
  of any template (`_maf_mcp._note_server_answer`), so the dataset keeps that
  rule. `strip_hidden` cleans each value, a text value is cut at 2,000
  characters, and the answer is at most 56,000 bytes (owner 2026-12-10, task 5890).

---

## 7. Files out (DATA-2e)

**Built (task 5412), dark behind `DATASETS_ORGS`.**

- `make_document` takes the source `{"type": "dataset", "dataset": "dset_..."}`
  in format `spreadsheet`, and in the new format `csv`. The sheet shape stays
  the DOC-6 shape: columns, filter (`where`), sort, groups and a totals row
  (`xlsx_export.py`). The spec takes no `query` key and no `limit`. A
  grammar query on the source belongs to DATA-2g.
- **The read has no route.** It runs on the local path of
  `spreadsheets.make_file`, beside the `stored` source, in the gateway
  process. The caller is the run's `Binding` of `orchestrator/data_tools.py`.
  `data_tools.attach` keeps it by the run id of the run context.
  `data_tools.run_caller` gives it back only when the bound artifact context
  names the same run. A delegated run mints its own run id, so it never reads
  the Binding of its parent. No value of the spec names an org, a member or a
  run. A route would lose the folded room check of §5.3, so the read does not
  use one.
- **The order of the read.** `store.read_set` gives the metadata and the row
  count. The size check runs next, and it reads no row. Then `store.read_rows`
  reads the set in pages of `MAX_ROWS_PER_READ`, and each page runs the read
  check of §5.3 again. A failed check gives "not found".
- **Complete or refused.** A dataset source never cuts rows, as a `stored`
  source does (`spreadsheets.py`, `_stored`). A set over the XLSX cap of
  §11.2 is refused whole, and the refusal offers `"format": "csv"`. A set that
  gives fewer rows than its count is refused.
- **The size check counts three things before the read.** It counts the rows,
  the cells and the bytes (`DataSet.bytes`) of every dataset sheet of the
  file. A sheet that repeats a set counts again. A set that names no columns
  takes the columns of its rows. A sheet shows at most `MAX_COLUMNS` (100) of
  them, so the check counts 100 columns for that set.
- **A partial set says so.** The last line of the sheet, or of the CSV file,
  says `Partial` and names the bound of `stopped_by`. The tool answer holds
  `partial` with the sheet and the bound, and the note tells the model to say
  it. So a file is never quietly short.
- **The column types.** The writer type of each column type of a set:

  | Column type | Writer type |
  |---|---|
  | `money` | `currency` |
  | `number` | `number` |
  | `date`, `datetime` | the same |
  | `text`, `select`, `email`, any other | `text` |

  A `type` in the spec wins over the column type. A money column of mixed
  currency writes no currency code. `spreadsheets.DATASET_TYPES` holds the map.
- **No total over two currencies.** The writer reads the currency of a row
  from `currency`, else from `currency_code`. Each Zoho Books op names
  `currency_code` as `Total.currency`. A dataset sheet names its currency
  column (`Table.currency_key`). A total or a group total of a money column
  over more than one currency writes `mixed currencies`, and no sum. A group
  by the currency column gives one total for each currency. This is the rule
  of the API path (§11.2 row 4). The `stored` source gets the same fix,
  because it uses the same writer.
- **The rows win over a guess (task 5523).** Three rules close the gaps of
  the shared writer. A fence in `test_xlsx_export.py` holds each one.
  - A column whose spec names a `currency` still gets the check. Its format
    shows the code only when the rows agree with it.
  - A number column with no type from the spec or the source is a guess. Its
    total over more than one currency writes `mixed currencies` too, because
    a `stored` money field such as `total` infers as a number. A column
    `type` in the spec keeps a sum of counts.
  - A blank code is unknown. Rows with no code beside INR rows keep the sum,
    and the column shows no INR format.
  - Each currency field of a built-in template must be in `CURRENCY_KEYS`.
    An org template that names another field is not covered yet.
- **The `csv` format.** It takes one sheet whose source is a dataset, with
  `columns` and `where`. It writes the set page by page through the one CSV
  writer (`csv_export.csv_lines`), so one page of rows is in memory at a time.
  So it takes no `sort`, `group_by` or `totals`, and the file keeps the order
  of the set. The bound is the bound of a set, `bounds.MAX_ROWS_PER_SET`
  (200,000 rows), so a CSV file of a set is always complete. Each header
  goes through `csv_cell` too, because a set names its own columns. The
  docstring of `make_document` names the format and its one dataset sheet.
- **The memory slot.** A large file takes a slot of the writer before the
  read (`xlsx_export.held_slot`). So the read and the build are one build of
  the memory budget.
- The file lands in the thread's outputs and in the artifact library (D162),
  through `documents.save_outputs`. The model sees the name, the row count,
  the headers, the filters and the cap, and no cell. The quota of the chat
  dir (2,048 MB) takes a CSV file of a whole set. A dir over its quota gives
  its own refusal.
- **Not built here.** `columns_of` types a projected field with no
  `Projection.types` entry and no summary rule as `text`. So a number column
  of that kind gets no total, unless the spec gives the column a `type`.
  Only the Zoho Books template can fill a set today. A second template needs
  paging and a projection on its op first: `fetch_for` gives `NO_FETCH` for
  each Salesforce op. Inference for an MCP tool or a file is DATA-5.

## 7a. Tables (DATA-2g)

**The design of the audit of task 5414 (GO-NARROWED, 2026-12-07).** Before
this slice, the model typed each row of a report table. The SVG table of
`whatsapp_render.table_svg` refuses more than 20 rows (`MAX_ROWS`) and more
than 6 columns. `pdf_render._report` puts one visual in a box of at most
420 pt, so one SVG cannot show 200 rows. The chat card of a report caps a
table at 20 rows too (`write_artifact.genui_report_refusal`, `lib/report.ts`).

- **The shape.** A section of `make_document` format `report` takes a bound
  visual: `{"kind": "table", "dataset": "dset_...", "query": {...},
  "columns": [...], "title"}`. The query is the one grammar of §6.2. The
  `columns` are at most 6 names. A list query needs them, and each one must
  be a column of the set. An aggregate query can leave them out. Then the
  table shows the group and each measure.
- **The checks come first.** `make_document` checks the shape of each bound
  table, and a list table must name its `columns`. Then the whole of
  `documents.prepare` runs, with a pending table for each bound visual. So a
  spec error spends no count of the limiter and reads no row.
- **One run, at write time.** Then `make_document` runs each query with
  `query.run_query`, and it puts the rows into the pending table. Two checks
  need the read, so they spend the count. One refuses a column that the set
  or the query does not have. The other refuses a list over the cap with no
  `limit`. The caller is the run's Binding (`data_tools.run_caller`), reached as `spreadsheets._dataset_caller`
  reaches it for a file of §7. A run with no Binding gets "not found", or the
  off text when the flag is off. The rows go into the PDF once. No stored
  query runs again, so a grant that an admin revokes later reads nothing
  more. The file stays as it is, as an XLSX file of §7 does.
- **The row cap.** `query.build` and `run_query` take a keyword `list_cap`.
  Its default stays `bounds.MAX_LIST_ROWS` (20). Only the table caller
  passes `bounds.MAX_TABLE_ROWS` (200). The chat tool `data_query` never
  passes it, so its schema and its answer still say 20. An aggregate keeps
  `MAX_GROUPS` (50), and the groups past it fold into one row. That row says
  "All other groups", and a group with no value says "(none)". So a real
  group named `other` stays distinct.
- **Complete or refused.** A list query with no `limit` that matches more
  rows than the table shows is refused. The refusal offers the format
  `spreadsheet` or `csv`. A list query with a `limit` of 200 or fewer shows
  the top rows, and a line under the table says "N of M rows". A partial set
  adds a "Partial" line that names its bound.
- **One count each.** Each bound table spends one count of the `data_query`
  limiter, through `run_query` (§12).
- **The draw.** The paged text writer of `pdf_render` draws the rows:
  `_RecordCanvas` and `_record_table`. `_record_text` checks each header and
  cell as `_record_clean` does: it removes the hidden characters and the
  control characters. The writer repeats the header on each page. This slice
  adds no second table renderer, and it does not raise the SVG cap. A cell is
  cut at 2,000 characters (`bounds.MAX_TABLE_CELL_CHARS`), and a line under
  the table says so. It was 200 until task 7357, and that cut real text.
- **The same writer draws a typed table (task 7357).** A report or a deck
  draws each table as text that wraps, over as many pages as it needs. So the
  PDF no longer draws one picture of the first 6 columns and 20 rows. The
  caps of a typed table stay 15 columns by 500 rows. A table that would pass
  the page cap stops early, and a line says how many rows it shows. Fence:
  `tests/unit/test_pdf_text_not_cut.py`.
- **No cell to the model.** The tool answer holds the counts only: the rows
  shown, the rows matched and `partial`. A bound table never goes through
  `whatsapp_ui._table`, because its rendition holds each cell. A query error
  gives the grammar text, which names a key and never a value. A log line
  holds the handle and the counts only (§12).
- **Injection.** The text writer writes literal text and reads no markup. So
  `<script>`, `**x**` and `=1+1` print as text, and a PDF runs no formula.
  The headers come from the set, so they take the same path.
- **Out of scope, with a fixed refusal each.** A deck: a slide is one page.
  `make_report`: its card and its `report.json` carry the rows to the browser.
  The WhatsApp document path: it holds no Binding. The cards of
  `emit_generative_ui`. A visual with both `rows` and `dataset` is refused.
- **No migration.** The slice adds no table and no column.

---

## 8. Code, skills and tools on the fly

### 8.1 Code for the long tail (DATA-4a)

`compute_run` takes `dset_` handles in `inputs`, beside `tr_` refs. The host
reads the dataset as the member, through the read check of §5.3, and writes it
as `inputs/dset_<32 hex>.csv`. The code reads a CSV file, and the model never
retypes a row. `agent_sandbox.md` §0c "Rung 6a′ inputs" holds the caps. The
code still has no network, no secret and no door.

The long tail is what the grammar cannot say. Examples: allocate payments to
invoices by date, fit a trend, match names by a fuzzy rule, or pivot into a
custom layout.

### 8.2 A saved skill (DATA-4b)

A repeated analysis becomes one call. The AR aging report is a chain of three
existing actions. `data_fetch` reads the unpaid invoices. `data_query` groups
them by customer and by `age`. `make_document` writes the report.

The chat saves the chain as a Studio skill (`studio_skills`), on the save path of
rung 1 of D224 (`agent_sandbox.md` §0b). It needs no sandbox (D224 item 2).
The skill points to a verified query of the meaning model, and never copies it
(`building_blocks.md` §10.1).

### 8.3 A code tool

A code tool is for a long-tail analysis that repeats. The chat builds it in
the sandbox and keeps it as a Studio package (SBX-5, D187). It reads a dataset
handle as its input, and it never fetches (rule 4 and rule 5 of
`agent_sandbox.md` §5). Two kept tools for one need set the core-tool mark
(`building_blocks.md` §10.2 rule 2).

### 8.4 Where code does not help

| Need | Why code is the wrong tool |
|---|---|
| Fetch every page | The sandbox has no network and no secret. The fetch stays on the gateway's egress seam |
| Keep the rows | The sandbox keeps no data at rest (`docs/gcp_aroh.md` §4a), and a run lasts one call |
| A sum, a count, a filter or a group | The grammar is typed, and it fails loudly. Free code fails with a plausible wrong answer (`semantic_model.md` §5.1) |
| Speed and cost | A query is one SQL statement. A compute run is a container start and a metered step, capped at 50 runs an org a day |

---

## 9. Sub-agents (DATA-3b)

A sub-agent of `spawn_subagents` gets the API read tools and `data_query`,
under the grant of its parent:

- **Built by API-10c-S (task 5435).** The registry (`tool_annotations`) marks
  `api_find_operations`, `api_describe_operation` and `api_read` read-only.
  `_inject_api_connections` gives the names that attached, and the executor
  adds them to `run_tools`. So the job check (`subagent_contract._refusal`)
  counts them as tools of the parent. The spawn worker attaches them through
  `_tool_injection._inject_job_api_tools`, with the one gate `_api_run_gate`.
  `api_connections.md` §4.0 holds the row.
- **Built by DATA-3b-1 (task 5416), dark.** The registry marks `data_query`
  read-only, with `open_world` False. When `SUBAGENT_DATA_TOOLS_ORGS` holds
  the org, `_inject_api_connections` adds `data_query` to the returned names,
  if it attached. A job that names it gets it from `data_tools.attach` with
  `fetch=False`, with the org, the member and the folded check of the same
  gate. A worker that holds a mail pack gets no data tool. The reader of the
  flag is `gateway.datasets.store.subagent_data_tools_allowed`.
- **Not built: `data_fetch` in a child (DATA-3b-2, task 5562).** It has no
  registry entry, and its name never joins `run_tools`. So a job that names
  it gets "this chat has no tool". The parent fetches once, and the children
  query the same dataset by slices.

DATA-3b-2 has three open questions. The spec must answer each one before an
agent builds it:

1. **The mail mark.** The spawn runs the worker with no thread, so the
   worker's session is its own run id. `store._holds_mail` reads the mark of
   that session, and a new batch session reads as clear. Which mark does a
   child fetch read? The test: "a child of a mail-holding parent gets the
   mail refusal".
2. **The API gate.** `data_fetch` joins the gate of `api_read` as one more
   `ApiTool`. A job that names only `data_fetch` attaches no API tool today.
   How does such a job get the gate?
3. **The risk note.** If the registry marks `data_fetch` read-only, each
   reader of `read_only` changes, the card gate first. `data_fetch` writes
   the member's own dataset. Which readers must still see it as a write?

---

## 10. Mirrors for hot sources, and joins

### 10.1 When a source earns a kept copy

A dataset expires. A hot source earns a copy that stays and syncs. This is the
"copy where it measures better" of D247.2(a). A source earns it when all of
these hold:

1. **Use.** The org fetched the same op on 3 or more days of 7. Or one fetch
   took more than 60 seconds. `data_sets` holds the counts.
2. **A cursor.** The op has a modified-since key or a sort by the time of
   change. It also has a deleted list, or a cheap walk of ids.
3. **Not mail, and not a personal store.**
4. **A measure.** The kept copy shows a gain in answer time or in API calls a
   day (D247.3). The admin turns it on for each op, as a setup item.

A CRM record kind goes to the CRM mirror (WS-MIR, `crm_connectors.md`, the
`CrmSource` seam). Any other hot source gets a **kept dataset**: the same two
tables, with `expires_at` empty and a sync cursor. The background org read
(`api_org_read.py`, API-10b) fills it with no member. A member reads it only
while the member holds the grant of the connection (D247.4(b)). DATA-6a builds
it.

### 10.2 Joins across sources (DATA-6b)

A join names a confirmed join of the meaning model (SEM-19, `semantic_model.md`
§10.12). It joins two datasets of one member, or a dataset and a CRM module.
The CRM side goes through the visibility read of the CRM, so a join never shows
more than a live read. The model writes no join condition, because it names a
confirmed join only.

---

## 11. Caps

### 11.1 The rule

A cap that protects the model's context stays on the model side. A cap that
bounds work moves to the platform side. There it bounds rows, bytes and time,
and never what the member gets in the file.

### 11.2 The inventory of the chat path (2026-12-06)

The dispatcher lane (metorite-78) audited the caps of the chat path read-only
on 2026-12-06, at `db0feb88a9`. Its 28 rows are folded in here, with its row
numbers. Rows 1 to 20 block an answer, and rows 21 to 28 slow it. Paths are
short: `gw` is `apps/services/gateway/gateway`, `orch` is
`apps/services/orchestrator/orchestrator`, `sk` is
`packages/acb_skills/acb_skills`, `em` is `apps/agents/agent-email-assistant`,
`ing` is `apps/services/email_ingestion/email_ingestion` and `cm` is
`packages/acb_common/acb_common`.

**Rows 1 to 7 belong to task 5396** (API-10c-P), and this spec gives them no
slice. The table names each one. The rest of the rows either stay, with a
reason, or name the slice of §17 that removes them.

| Row | Cap | file:line | Side | What removes it, or why it stays |
|---|---|---|---|---|
| 1 | API answer 64 KiB, refused and not cut | `gw/connections/api/template.py:180`, `gw/routes/api_connections.py:415` | Model | 5396. The fetch path of §4.1 has its own wire cap |
| 2 | Gateway total, 10 pages | `template.py:184`, `api_connections.py:385` | Platform | 5396. The fetch has its own bounds (§4.1) |
| 3 | The total sums `total` | `gw/connections/api/zoho_books.py:118` | Platform | 5396. `data_query` sums any money column |
| 4 | Mixed currency is a 422 | `api_connections.py:409` | Platform | 5396. `data_query` groups by currency |
| 5 | 10 calls a member and 60 an org each minute | `gw/connections/mcp_tools.py:1094` | Platform | 5396. The fetch spends its own namespace (§4.1) |
| 6 | 3 refused answers stop a tool for the turn | `orch/watchdog.py:99` | Model | 5396. Stays |
| 7 | `api_read` is not read-only for a sub-agent | `sk/subagent_contract.py:268`, `orch/api_tools.py:303` | Model | Fixed by 5435. DATA-3b-1 adds `data_query`. DATA-3b-2 plans `data_fetch` |
| 8 | 5 jobs, 2 spawns, 4 rounds, 120 s | `sk/subagent_contract.py:107` to `:119` | Model | Stays. Children query one dataset (§9) |
| 9 | `compute_run`: 50 an org, 20 a member, 8 refs, 2 MiB, 8 KiB out | `sk/compute_run.py:49` to `:67` | Platform | DATA-4a: a `dset_` input with its own cap. The daily count stays for code |
| 10 | `query_insights` 1 to 50 rows, no offset | `em/agents.py:2864`, `gw/routes/email/automation/insights.py:63` | Model | DATA-7a: an offset and totals in SQL |
| 11 | The older-mail load reads 300 mails, no page token | `em/agents.py:1266` | Platform | DATA-7a: a page token |
| 12 | Mail sync window 180 days | `ing/import_window.py:73`, `cm/settings.py:1894` | Platform | Stays. The member's window choice is on in production |
| 13 | Priority list 100, reply-zero 200, no offset | `em/agents.py:2955`, `:2300` | Model | DATA-7a: an offset and totals in SQL |
| 14 | CRM tools: 50 rows, 8 totals, 20 reads | `sk/crm_tools.py:125`, `:445` | Model | CAPS-4 (task 5431): 500 rows, 50 totals, 200 reads. One answer stays at 56,000 characters, with a CUT line (owner 2026-12-10, task 5890). The CRM totals and its file are server-side |
| 15 | Spreadsheet: 5,000 inline rows, 10,000 rows of a `crm` or `tasks` source, 200,000 rows of a `stored` source (cut at the bound) | `sk/spreadsheets.py:37`, `gw/xlsx_export.py:53` | Platform | DATA-2e built the source `dataset` (§7). DATA-7b adds the source `mail` |
| 16 | Report and document tables, 6 columns by 20 rows | `sk/write_artifact.py:1450`, `sk/documents.py`, `sk/whatsapp_render.py:65`, `gw/pdf_render.py:1175` | Model | CAPS-4 (task 5431): a typed table holds 15 columns by 500 rows. The PDF draws every row, over as many pages as it needs (task 7357). A long table also goes to an Excel file of the same name. DATA-2g: a table that binds a dataset query, drawn by the server (§7a) |
| 17 | One answer, 32,000 output tokens | `orch/executor.py:12916` | Model | Stays |
| 18 | Sub-agent result, 56,000 characters | `orch/executor.py:3907` | Model | Raised from 24,000 on owner 2026-12-10, task 5890 (1M windows) |
| 19 | Attachments: PDF 100 pages, XLSX 5,000 rows a sheet, OCR 15 pages | `sk/attachment_text.py:146`, `sk/attachment_ocr.py:137` | Model | CAPS-4 (task 5431): PDF 1,000 pages, XLSX 200,000 rows a sheet and 250,000 cells. OCR stays at 15 pages: its 20 s stop ends a read first. DATA-5b for CSV and XLSX |
| 20 | Narrowing: 200 candidates, 25 reads | `sk/narrowing.py:121`, `:143` | Model | Stays |
| 21 | 40 tool rounds (library default) | `agent_framework` | Model | Stays |
| 22 | Spill: 60,000 characters, pages of 48,000 through the model | `sk/tool_result_spill.py:88` to `:100` | Model | Raised from 24,000 and 16,000 on owner 2026-12-10, task 5890. One tool result stays at 56,000 characters or less. DATA-5c turns a spilled list into a dataset |
| 23 | `query_inbox` 100 with offset, `search_emails` 10 with no offset | `em/agents.py:2655`, `:1663` | Model | DATA-7a: an offset on `search_emails` |
| 24 | Daily budget, `per_day // 2` | `gw/connections/api/call.py:428` | Platform | Stays. The fetch spends it (§13) |
| 25 | 3 packs, 110 request tools | `sk/tool_packs.py:3242` | Model | Stays. This spec adds two tools |
| 26 | MCP: 128 tools, 8 servers, no size cap on a result | `orch/_maf_mcp.py:252` to `:261` | Model | DATA-5a (a paging walk), DATA-5c (a list result to a dataset) |
| 27 | History, 500,000 tokens on `tier-balanced`, `tier-powerful` and `tier-code`, 96,000 on each other tier, and 1,000 messages (task 5883, 2026-12-10) | `orch/executor.py` `_history_max_tokens` | Model | Stays |
| 28 | Salesforce mirror: 32 KiB, 50 rows, counts and groups but no sum | `orch/mirror_tools.py:75` (`MAX_ANSWER_BYTES`), `:81` (`SPILLED_ANSWER_BYTES`) and `mirror_count_records` | Model | CAPS-4 (task 5431): 1,000 rows, 1 MiB when the spill covers the run, and a sum (`sum_field`). DATA-3c: an average (`average_field`) on the same mirror tool. The mirror tool keeps its own filter grammar |

**Caps that the audit did not list,** read for this spec:

| Cap | Value | file:line | Side | After this spec |
|---|---|---|---|---|
| Guard read cap | 64 KiB, ceiling 8 MiB | `gw/outbound_guard.py:90`, `:93` | Platform | The fetch asks its own wire cap (bounds table below) |
| Spill preview | 16,000 characters | `cm/settings.py:366` | Model | Raised from 4,000 on owner 2026-12-10, task 5890 |
| Spill entries | 512 a process | `sk/tool_result_spill.py:81` | Platform | Stays. `one_assistant_context.md` §7.1 says 128. A finding |
| Stream cut of a tool result | 2,000 characters | `orch/event_translator.py:56` | UI | Stays |
| MCP live read | 5 pages, 1 MiB, 50 rows | `gw/connections/mcp_tools.py:187`, `:193`, `:1060` | Platform | Stays for the live read |
| Grammar | 50 groups, 4 measures, 8 filters | `cm/studio_query.py:513`, `:515`, `:74` | Model | Stays |
| Compute container | 1 CPU, 1 GB, tmpfs 192 MB, 128 MiB in at the broker (64 MiB in the tool), 3 MiB out | `orch/sandbox_broker.py:191` to `:202` | Platform | Stays. DATA-4a measures a dataset input inside it |
| Data engine answer | 900,000 bytes, 100 to 500 rows | `apps/services/orchestrator/sandbox/data_engine.py:97` | Platform | Stays |

**The measured cap of a dataset file (DATA-2e, 2026-12-07).** The measure is
the peak RSS of one process. The process runs `read_set` and `read_rows`
against a real Postgres, then the build, over 12 columns. The XLSX file sorts
on one column. The budget of one build is 512 MB, and the writer runs two large builds at once.

| File | Rows | Bytes of row JSON | Peak RSS |
|---|---|---|---|
| XLSX | 100,000 | 381 a row | 377 to 383 MB |
| XLSX | 100,000 | 1,001 a row (100 MB, the bound of a set) | 441 MB |
| One CSV file built whole, through the sheet shape | 200,000 | 381 a row | 708 MB |
| CSV, streamed page by page | 200,000 | 381 a row | 183 MB |
| CSV, streamed page by page | 200,000 | 501 a row (100 MB) | 231 MB |

A dataset row is a dict decoded from jsonb, so it costs more than a `stored`
row. The stored bounds (200,000 rows and 2,000,000 cells) do not hold for a
dataset. So an XLSX file takes 100,000 rows and 1,200,000 cells, and a CSV
file streams.

The peak RSS grows with the bytes of the rows, and not only with the rows.
The two XLSX lines differ by 62 MB of row JSON and by 58 MB of RSS. So one
XLSX file also reads at most 100 MB of row JSON over all its dataset sheets
(`xlsx_export.MAX_DATASET_BYTES`). That is one full set, the measured worst
case of 441 MB. Without it, ten sheets of one set of 10,000 rows of 10 KB
pass the row and cell bounds and read about 1 GB.

**The root, from the audit.** Data passes through the model for API
connections, spreadsheet files, report tables, MCP results, mail lists and
attachments. `compute_run` was the only general server-side step. This spec
gives each of them a server-side step: the fetch, the query and the file.

**The bounds of this spec.** This list is their one home. The other specs
point here.

| Bound | Value |
|---|---|
| A fetch | 200,000 rows, 100 MB of row JSON, 120 seconds |
| The wire cap of one fetched page | 4 MiB |
| The daily budget that fetches may spend | Half of the budget of the connection |
| Live sets | 20 for a member, 1 GB of row JSON for an org |
| The life of a set | 24 hours |
| A query | 5 seconds, 60 a minute for a member, 50 groups, 20 rows |
| A bound table | 6 columns, 200 rows (`bounds.MAX_TABLE_ROWS`), 2,000 characters a cell (`bounds.MAX_TABLE_CELL_CHARS`) |
| The answer of `data_fetch` | At most 2 KiB of data in one frame, with at most 5 preview rows |
| One dataset input of `compute_run` | 16 MiB proposed. DATA-4a measures it first |
| An XLSX file from a dataset | 100,000 rows, 1,200,000 cells and 100 MB of row JSON over all its sheets (`xlsx_export.MAX_DATASET_ROWS`, `MAX_DATASET_CELLS`, `MAX_DATASET_BYTES`), measured on 2026-12-07. A CSV file streams the set to 200,000 rows |

---

## 12. Security and tenancy

- **R5, the tenant.** The org and the member come from the run binding. No
  tool argument names an org, a member or a host. The two tables carry
  `organization_id` and FORCE RLS. Each statement runs in
  `tenant_session(org)` at the `get_db()` seam. The fences are
  `test_tenancy_boundary.py` and `test_tenant_coverage.py`.
- **R5, Redis.** The limiter keys go through `acb_common.tenant_redis`, in the
  namespaces `data_fetch` and `data_query`. A Redis fault refuses the call.
- **The grant.** Each read checks the connection grant again (§5.3). A
  dataset never shows a member more than a live read shows (D247.4(b)).
- **Egress.** The fetch uses the one egress seam (`api_egress.py`). No new
  host check, guard or scrub exists. The secret fields go before a row is
  written.
- **Untrusted text.** A value from a source is data. The answer of a query
  goes into one `TOOL DATA` frame for each template, as §6.3 says. A value
  never becomes an instruction (`building_blocks.md` §6.4).
- **Logs.** A line holds the handle, counts, the state and the time. It holds
  no value, no argument value and no token (D247.4(f)).
- **Mail.** No dataset from a mail run or a mail source (§4.4).
- **Models.** The rows go to no model. Only the small answer does, through the
  one Router (D247.4(e)).

---

## 13. Cost and metering

- **The API calls.** A fetch spends its share of the daily budget of the
  connection (§11.2). A 1,000-invoice fetch at 200 a page is 5 calls.
- **The store.** The org quota of §11.2 at most. A typical set is under 1 MB. The cost
  is the write and the sweep, not the bytes.
- **The query.** One SQL statement, no model call and no container.
- **The meter.** Each fetch and each query writes one `usage_event` at price
  0 through the one meter, as SBX-19 did at first. The price is an owner
  question (§15).
- **Compute** stays a metered step (SBX-7b).
- **Tokens.** The Total Tools turn used about 5 to 15 rows a call in the
  context. With a dataset, the context holds about 2 KB for the fetch and
  2 KB for each query, for any row count.

---

## 14. Failure modes

| Failure | What the member sees | What the system does |
|---|---|---|
| A bound stops the walk | "912 of about 1,400 rows. The fetch stopped at its time bound." The totals say `partial` | The set keeps its rows and `stopped_by`. The chat may ask to narrow the filter |
| The API rate limit or the daily budget | The same `partial` answer, with the reason | The walk stops at the first refusal of the limiter |
| A page fails upstream | "The fetch failed at page 4." No totals | The set goes to `failed`, and the sweeper deletes it |
| The grant is revoked while the set lives | "Not found" | Each read checks the grant |
| A query is too slow | "This query took too long. Narrow the filter." | The 5-second timeout ends the statement |
| A column type is wrong after inference | The answer names the column as `inferred` | The filter refuses a bad value with the grammar's own code |
| A quota is full | "You have 20 datasets. The oldest is ..." | The fetch does not start |
| The template changed after the fetch | The set still answers until it expires | The next fetch uses the new ops |
| Two fetches of one op at once | Both run | Each makes its own set. No lock is needed |

---

## 15. Owner questions

Each question has a default. The agent builds the default unless the owner
answers otherwise, with two exceptions. D-DATA-5 and D-DATA-9 wait for the
owner, because each one keeps a lasting copy of customer data or of mail. The
slices DATA-6a and DATA-7b do not start before the answer.

| Id | Question | Recommended default | Why |
|---|---|---|---|
| D-DATA-1 | How long does a dataset live? | 24 hours, and a member can drop one at once | Long enough for a follow-up the next morning. Short enough to keep few copies |
| D-DATA-2 | Can a member share a dataset with a room or the org? | No. The member shares the file | D12 stays simple. A file already has sharing rules (D162) |
| D-DATA-3 | Are fetches and queries free in the beta? | Yes, inside the caps of §11.2, with a `usage_event` at price 0 | No model and no container runs. The meter can price it later |
| D-DATA-4 | Does a fetch that passes 120 seconds go on in the background? | No in rung 2. The chat says `partial`. A background fetch is a later slice | A background job needs a progress card and a resume. Rung 2 does not need it |
| D-DATA-5 | Does an admin approve each kept dataset (§10.1)? **Waits for the owner** | Yes, one setup item for each op | A kept copy is a lasting copy of customer data (D247.3) |
| D-DATA-6 | Does an admin certify the paging mark of an MCP tool (§4.2)? | Yes. The profiler proposes it | `building_blocks.md` §10.2 rule 4 |
| D-DATA-7 | The rows of an XLSX file from a dataset? | The measured cap of DATA-2e, then CSV to 200,000 rows | A file that is complete or refused, as DOC-6 is |
| D-DATA-8 | Can a sub-agent fetch, or only query? | Both, inside the parent's limits | The owner named sub-agents as a cause of the failure |
| D-DATA-9 | May a member export a mail list as a file (DATA-7b)? **Waits for the owner** | Yes, metadata only: the sender, the subject, the date and the labels, never a body. The file is private to the member | A sender and a subject in a file are a lasting copy of mail. The member asks for it and can delete it, but the owner decides |
| D-DATA-10 | Is a dataset query outside the one read seam `gateway/retrieval/` (D105.1, D247.2(a))? | Yes. Retrieval finds things. A dataset query is a typed aggregate, as the CRM aggregate is | §5.1 gives the reading. The owner confirms it |

---

## 16. Out of scope

- Writes to a source. A dataset reads only. API-9 owns writes.
- Model-written SQL anywhere (D247.5(c)).
- A copy of mail at rest.
- A vector index of a dataset. Search stays `search_company` (D105).
- A dashboard over a dataset. A Studio view may read a kept dataset later,
  through a door op.
- The data engine's SQL tools of `maf_coding_engine.md` §7.10 (§2 finding).
- The work of task 5396 and task 5399.

---

## 17. The ladder (D211) and the slices

Each rung ends in a demo that the owner uses on production. The order is rung
1, then 2, 3, 4, 5 and 6. Each slice is one pull request and ships dark. The
board holds one demo task for each rung, with the tag `Demo` (R10). Epic task
5398 holds each slice as a subtask.

**Gate.** AGENT-SAFE means that an agent builds and merges the slice dark. A
flag flip stays an owner act in every slice (D218). OWNER-GATE means that the
slice needs an owner act or an owner answer before it can finish.

### 17.1 The demos

| Rung | Demo id | Demo task | The demo on production | Slices |
|---|---|---|---|---|
| 1 | DATA-D1 | 5401 | In the Total Tools chat, "all unpaid invoices over 90 days" gives the complete balance by customer and by age, and an Excel file of every invoice | 5396, DATA-1a |
| 2 | DATA-D2 | 5402 | A follow-up, "only one branch, top 10 by balance", answers from the same fetch with no new API call, and gives a new Excel file. The projection of 5396 keeps `branch_name` (task 5396, build item 1) | DATA-2a to DATA-2g |
| 3 | DATA-D3 | 5403 | Zoho Books datasets and the Salesforce mirror (its sum and average) answer the same kind of question, and three sub-agents split one analysis over one dataset. ~~A second template~~ Dropped by the owner on 2026-12-15 (task 5561, option a) | DATA-3a, DATA-3a-ref (task 5560), DATA-3b-1, DATA-3c |
| 4 | DATA-D4 | 5404 | "AR aging" is one saved call. A payment allocation runs as code over the dataset | DATA-4a, DATA-4b |
| 5 | DATA-D5 | 5405 | An MCP server that pages, an uploaded 50,000-row CSV and a mail list of 2,000 threads answer through the same tools, each with a full file | DATA-5a, DATA-5b, DATA-5c, DATA-7a, DATA-7b |
| 6 | DATA-D6 | 5406 | Invoices stay fresh with no fetch, and a question joins invoices to CRM deals | DATA-6a, DATA-6b |

### 17.2 The slices

| Id | Rung | Scope | Tier | Gate | Flag | Fence (R7) | Done when | Depends on | Task |
|---|---|---|---|---|---|---|---|---|---|
| DATA-0 | — | This spec, the INDEX row, the board row and the pointers in the owning specs | LOW | AGENT-SAFE | none | `test_index_completeness.py`, `test_doc_names_resolve.py`, `test_cohesion_map.py` | The three fences pass, and the spec-auditor says GO | — | 5398 |
| DATA-1a | 1 | The production check of the Total Tools question, against the customer's own Zoho aging export, with captures on the task | LOW | OWNER-GATE: a live Total Tools chat, the customer's aging export, and the owner's flip of `API_CHAT_ORGS` | `API_CHAT_ORGS` (existing) | `test_books_aging_fixture.py` (new in this slice, over the recorded pages of 5396). The live half is the owner's check on the task | The fixture test proves the count and the balance in each age bucket. On production, the answer equals the export to the rupee, and the file holds every invoice | 5396 | 5407 |
| DATA-2a | 2 | The store: the migration of `data_sets` and `data_set_rows`, FORCE RLS, the one writer, the sweep, the quotas, the member purge, the disconnect delete and the mail refusal. No caller | HIGH (migration, tenancy) | AGENT-SAFE | `DATASETS_ORGS` | `test_datasets_r8.py` (new), `test_tenancy_boundary.py`, `test_tenant_coverage.py`, `test_admin_member_purge.py`, `test_org_purge_tenant.py`, `test_db_engine_seam.py`, `test_mail_copies_in_chat_stores.py` | A second org reads 0 rows. A member purge leaves 0 rows of the member. A run that holds mail gets the refusal. Set 21 of one member is refused. The sweep of org A deletes no row of org B. A disconnect leaves 0 rows of its sets. A reconnect under the same name reads none of the old sets | DATA-0 | 5408 |
| DATA-2b | 2 | The fetch: the walk of 5396 writes to a dataset, with its own limiter, wire cap and bounds, and the chat tool `data_fetch`. It also builds the API half of the mail class (§4.4 point 2): the `mail` mark on a template op and the refusal of a mail-provider connection | HIGH (egress) | AGENT-SAFE | `DATASETS_ORGS` | `test_data_fetch.py` (new), `test_data_fetch_r8.py` (new, R8), `test_api_call_egress.py`, `test_api_call_limits.py`, `test_tool_schema_diet.py` | A fixture of 1,000 invoices over 5 pages lands 1,000 rows. A bound gives `partial` with its name. A revoked grant gives "not found". The answer to the model is at most the size of §11.2. A template op marked `mail` and a mail-provider connection are refused | DATA-2a, 5396 | 5409 |
| DATA-2c | 2 | The query: the dataset compiler of the one grammar, the shared jsonb casts, read-only, the time cap, groups and totals, and the chat tool `data_query` | HIGH (SQL) | AGENT-SAFE | `DATASETS_ORGS` | `test_data_query_compile.py` (new), `test_data_query_r8.py` (new), `test_studio_query_r8.py` | The sum of `balance` by customer equals the fixture sum. A hostile field name and a hostile value change no SQL text. A query of over 5 s ends with the fixed text. The Studio results do not change. In a room run, a room member without the grant sees "not found" | DATA-2a | 5410 |
| DATA-2d | 2 | The `age` bucket for the dataset store only, a bucket list for each store, and the edges of §6.2 | STANDARD (shared seam) | AGENT-SAFE | none. It reaches the chat through `data_query`, which is dark behind `DATASETS_ORGS` | `test_studio_query.py` (extended), `test_crm_query_grammar.py` (extended) | The dataset list takes `age`. The Studio store and the CRM refuse it. An age of 90 is in `61-90`. A future date is `not due`. A null date is `no date` | — | 5411 |
| DATA-2e | 2 | `make_document` reads a dataset source: XLSX through the DOC-6 writer with a measured cap, and CSV | HIGH (a server read of tenant rows) | AGENT-SAFE | `DATASETS_ORGS` | `test_xlsx_export.py` (extended), `test_make_spreadsheet.py` (extended), `test_make_spreadsheet_r8.py` (extended, R8) | A file of 1,000 rows holds every row, and no row reaches the model. Another member's handle gives "not found". The measured cap is in §11.2 | DATA-2a, DATA-2c | 5412 |
| DATA-2f | 2 | **Built for the texts (task 5413), dark.** The words of the tools: the "too large" refusal of `api_read` and the spill line of a list name `data_fetch`. The D247.3 measurement moved to task 5532 | LOW | AGENT-SAFE | `DATASETS_ORGS` | `test_api_chat_tools.py` (extended) | The two texts name `data_fetch`. ~~The 20 scripted questions of §5.1 have a baseline and a result on the task. The measurement costs at most USD 0.50, or the owner approves it first~~ Moved to task 5532 | DATA-2b | 5413 |
| DATA-2g | 2 | **Built (task 5414), dark.** A `make_document` report table binds a `data_query` result, and the server draws its rows (audit row 16, §7a) | HIGH (a server read of tenant rows) | AGENT-SAFE | `DATASETS_ORGS` | `test_document_dataset_tables.py` (new), `test_document_dataset_tables_r8.py` (new, R8), `test_wac_documents.py`, `test_genui_report_refusal.py`, `test_data_query_compile.py`, `test_data_query_limit.py`, `test_tool_schema_diet.py` | `make_document` format `report` only (§7a). A table of 200 rows from a query shows each row. The model sends the query, never a row. R8: a handle of org B, of another member, of a revoked grant, of a room member without the grant and of an expired set gives "not found". The flag off gives the off text. One table spends one `data_query` count | DATA-2c | 5414 |
| DATA-3a | 3 | Column types from the projection of any template (`Projection.types`). ~~The meaning ref from the meaning model~~ Moved to task 5560 | STANDARD | AGENT-SAFE | `DATASETS_ORGS` | `test_data_fetch.py` (extended), `test_api_projection.py` (extended) | `list_bills` of the Zoho Books template gets a typed column for each projected field. `ops_hash` does not change. ~~A column with a model field carries its ref, and no meaning text~~ Moved to task 5560 | DATA-2b | 5415 |
| DATA-3a-ref | 3 | **BUILT dark (task 5560).** The meaning ref of a column: `ref: {entity, key, version}` from the approved meaning model. The entity is `projection.items`, and the key is the projected field name. No match gives no ref | STANDARD | AGENT-SAFE | `DATASETS_ORGS` and `CONNECTION_MODEL_ORGS` | `test_data_fetch.py` (extended), `test_data_fetch_r8.py` (extended, R8) | A column with a model field carries its ref, and no meaning text. A draft model gives no ref. With `CONNECTION_MODEL_ORGS` off, no ref and no model SQL. A model of org B gives no ref to a set of org A. The `data_fetch` answer does not change | DATA-3a | 5560 |
| DATA-3d | 3 | **Dropped (task 5561, owner choice a, 2026-12-15).** ~~Paging and a typed projection on a Salesforce list op~~. The Opus audit found that no Salesforce op can fill a set without a fixed SOQL op (a non-goal of `api_connections.md` §2.13), a new paging kind and a new `ops_hash`. The Salesforce mirror already copies these records, so the mirror carries the Salesforce half of the demo | HIGH (egress) | AGENT-SAFE | `DATASETS_ORGS` | none, dropped | none, dropped | DATA-3a | 5561 |
| DATA-3b-1 | 3 | **Built (task 5416), dark.** A spawn job may name `data_query`. The worker attaches it with the parent's org, member and folded check, through `_api_run_gate`. The flag gates the parse and the worker attach. No child holds `data_fetch`. The API tools of a child are API-10c-S (task 5435), with no flag of their own | HIGH (permission) | AGENT-SAFE. The flip is OWNER-ONLY (`work_plan.md` §6 D4) | `SUBAGENT_DATA_TOOLS_ORGS` | `test_subagent_contract.py` (extended), `test_spawn_api_tools.py` (extended), `test_data_query_r8.py` (R8), `test_flag_reload.py` | A job that names `data_query` returns the totals of a set of the parent's member. The flag off, or a parent without the tool, gives "this chat has no tool". A job that names `data_fetch` is refused. A worker of org A with a handle of org B, or without the grant, gets "not found" | DATA-2c, 5435 | 5416 |
| DATA-3b-2 | 3 | A child holds `data_fetch`. First the spec answers the three open questions of §9: the mail mark, the API gate and the risk note | HIGH (permission, egress) | AGENT-SAFE, after the spec answers §9 | `SUBAGENT_DATA_TOOLS_ORGS` | `test_spawn_api_tools.py` (extended), `test_data_fetch_r8.py` (extended, R8) | A job that names `data_fetch` makes a set of the parent's member. A child of a mail-holding parent gets the mail refusal. A child fetch spends the parent's limiter and daily budget | DATA-3b-1, DATA-2b | 5562 |
| DATA-3c | 3 | The average only. CAPS-4 (task 5431) built the sum (`sum_field`, MR11 of `crm_connectors.md`). `mirror_count_records` takes `average_field` beside `sum_field`, and the filter grammar does not change. The types `double`, `int`, `long`, `percent` and `currency` take an average. Postgres computes the count and the sum of the plain numbers (`jsonb_casts.number_of` since DATA-3e), over all matching records and in each group. The tool gives the mean of each, and `averaged`, the count of the values that it used. A value that is not a plain number stays out. The DATA-3e row (task 6340) made the number rule and the mean of the mirror the ones of the dataset store. Currency follows the rule of the sum: on an object with `CurrencyIsoCode`, the reader refuses an average of a `currency` field unless `group_by` is `CurrencyIsoCode`. A call takes one measure, so `sum_field` and `average_field` together give the bad-argument text. Visibility is the grant (MIR-Q6), and no per-row rule exists. The average uses the same `_open`, WHERE and statement timeout as the count (audit row 28) | HIGH (SQL) | AGENT-SAFE | `SALESFORCE_MIRROR_ORGS` (existing) | `test_mirror_chat_tools.py`, `test_caps4_files_mirror.py`, `test_salesforce_mirror_fence.py`, `test_tool_schema_diet.py`, and `test_mirror_chat_r8.py` (R8) | 1. On the MR18 seed, the average of `Amount` over all `Opportunity` records equals the fixture mean. The average of each `StageName` group equals the fixture mean of that stage. 2. The average leaves out a value that is not a plain number, and `averaged` gives the count of the values that it used. 3. A text field or a hostile key gives `BAD_ARGUMENT_TEXT`, and the SQL text does not change. 4. On an object with `CurrencyIsoCode`, the reader refuses an average of a `currency` field unless `group_by` is `CurrencyIsoCode`. 5. A member without `integrations:manage`, and a caller of org B, get `NOT_FOUND_TEXT` and no figure | MIR-4, CAPS-4 (task 5431) | 5417 |
| DATA-3e | 3 | **Built (task 6340).** One number rule and one mean for the Salesforce mirror and the dataset store. The mirror sum and average read a value by `jsonb_casts.number_of` with `source=True`, and the CAPS-4 regex `SUM_SHAPE` is gone. `acb_common/exact_mean.mean_text` is the one division and rounding (6 places, half to even), and `datasets/query._average` and the mirror `_mean` call it. The rule of the dataset store won, because it is the safer one: a code such as `007` or a 31-digit identifier stays out of a total. The changed answers of CAPS-4 and DATA-3c: a text with a leading zero (`007`, `-01.5`) or with 31 to 38 digits before the point is no number now. A text with 21 to 30 places is a number now. A JSON number with more than 38 digits before the point or more than 20 places is a number now | STANDARD (shared seam) | AGENT-SAFE | `SALESFORCE_MIRROR_ORGS` (existing) | `test_data3e_one_number_rule.py` (new), `test_caps4_files_mirror.py`, `test_data_query_compile.py`, and `test_mirror_chat_r8.py` (R8, `test_data3e_the_mirror_reads_a_number_by_the_rule_of_the_dataset_store`) | 1. The mirror measure is the text of `jsonb_casts.number_of`, and the reader holds no other number pattern. 2. The two means give the same text on a table of edge values. 3. On Postgres, the mirror sum and count equal the sum and count of the dataset cast over the five changed values | DATA-3c (task 5417) | 6340 |
| DATA-4a | 4 | `compute_run` takes a `dset_` input as a CSV file, with its own measured input cap | HIGH (sandbox, tenant data) | AGENT-SAFE | `COMPUTE_RUN_ORGS` and `DATASETS_ORGS` | `test_compute_run.py` (extended) | A run reads a 1,000-row set as CSV. A handle of another member gives "not found". An input over the cap is refused before a container starts | DATA-2a, 5399 | 5418 |
| DATA-4b | 4 | AR aging as a saved skill: a chain of `data_fetch`, `data_query` and `make_document` | STANDARD | AGENT-SAFE | `DATASETS_ORGS` | advisory until the save path of D224 rung 1 names its test | A new chat runs "AR aging" as one saved call and gets the same totals and file as rung 2 | DATA-2b to DATA-2e | 5419 |
| DATA-5a | 5 | The paging mark of an MCP tool, certified by an admin with the mail question, and the MCP walk | HIGH (egress) | AGENT-SAFE | `MCP_PAGING_ORGS` | `test_data_fetch_mcp.py` (new) | A fake server of 3 pages lands every item. A tool with no certified mark is refused. A tool marked as mail is refused | DATA-2b | 5420 |
| DATA-5b | 5 | A member file or attachment into a dataset through the `load` verb of the data engine (audit row 19) | HIGH (hostile file, sandbox) | AGENT-SAFE | `DATASETS_ORGS` | `test_data_engine.py` (extended), `test_data_fetch.py` (extended) | A 50,000-row CSV lands 50,000 rows. A hostile file gives an error and no row | DATA-2a, 5399 | 5421 |
| DATA-5c | 5 | A spilled `tr_` result that holds a JSON list becomes a dataset, for an MCP tool with a certified mark (audit rows 22 and 26) | HIGH (tenant data at rest) | AGENT-SAFE | `DATASETS_ORGS` | `test_data_fetch.py` (extended), `test_mail_copies_in_chat_stores.py` | A spilled list of 5,000 items lands 5,000 rows. A run that holds mail gets the refusal. A ref of another thread gives "not found" | DATA-2a, DATA-5a | 5422 |
| DATA-7a | 5 | The mail lists get an offset and totals in SQL: `query_insights`, the priority and reply-zero lists, `search_emails`, and a page token on the older-mail load (audit rows 10, 11, 13, 23) | HIGH (live mail SQL) | AGENT-SAFE | `MAIL_LIST_PAGING_ORGS` | `test_email_insights_route.py` (extended), an R8 case (new) | With the flag off, each list answers as before. With it on, a second page follows the first with no gap and no repeat. A member reads no mail of another member | — | 5423 |
| DATA-7b | 5 | The DOC-6 writer takes the source `mail`: a list of mail metadata of the member's own mailbox, read in place (audit row 15) | HIGH (mail) | OWNER-GATE: D-DATA-9 | `MAIL_EXPORT_ORGS` | `test_xlsx_export.py` (extended), `test_mail_copies_in_chat_stores.py` | A file of 2,000 threads holds no body. Another member's mailbox gives "not found" | DATA-7a, D-DATA-9 | 5424 |
| DATA-6a | 6 | A kept dataset: no TTL, an incremental cursor, the background org read, the earn counts and the setup item | HIGH (a lasting copy) | OWNER-GATE: D-DATA-5 and the measurement of D247.3 | `KEPT_DATASETS_ORGS` | `test_kept_datasets_r8.py` (new) | A change at the source shows after one sync. A delete at the source removes the row. A member with no grant reads 0 rows | DATA-2b, API-10b | 5425 |
| DATA-6b | 6 | Joins by a confirmed join of the meaning model, with the CRM side through its visibility read | HIGH (SQL, visibility) | AGENT-SAFE | `DATASET_JOINS_ORGS` | `test_data_query_join_r8.py` (new) | A join of invoices to deals gives the fixture totals. A deal that the member cannot open joins no row | DATA-2c, SEM-19 | 5426 |

**Built.** DATA-2a (task 5408, migration 646): `gateway/datasets/store.py`,
`bounds.py` and `sweep.py`, dark behind `DATASETS_ORGS`. The bounds are the
ones of §11.2, and a set holds 200,000 rows. An `mcp` set gives "not found"
until DATA-5a adds its grant check.

**Built.** DATA-2b (task 5409), dark behind `DATASETS_ORGS`:

- `routes/api_connections.fetch_for` walks the op with the one `_walk` of
  task 5396, through `api_egress.fetch`. It asks the guard for the wire cap
  of 4 MiB a page. It spends the limiter namespace `data_fetch` at the
  template's own rate, and half of the daily budget (§11.2).
- `gateway/datasets/fetch.py` makes the set, appends one page at a time and
  ends the set `ready`, `partial` with its bound, or `failed`.
- The mail class (§4.4 point 2): `template.mail_source` refuses an op with
  the mark `mail` and a template of a mail provider, before any request.
- `orchestrator/data_tools.py` is the chat tool `data_fetch`. It joins the
  gate of `api_read` as one more `ApiTool`, and attaches only when
  `api_read` attached in the same run.
- The DATA-2a review (P2-2): `store.bound_run` is the one maker of a
  `RunRef`, from the bound artifact context. The store asks
  `egress.run_holds_mail(agent, None)`, so egress reads the context itself.
- The wide-column edge of the DATA-2c review (P3): the answer of a wide set
  drops preview rows, then columns, and names what it shows.
- Fences: `test_data_fetch.py` and `test_data_fetch_r8.py` (R8).

**Built.** DATA-3a, the types half (task 5415), dark behind `DATASETS_ORGS`.
`template.Projection.types` and its validator are built. The Zoho Books
ops type their dates, flags and money fields. `fetch.columns_of` reads a declared type first.
`ops_hash(ZOHO_BOOKS)` does not change.

A money column keeps a currency field in its row, so a query can group by
currency, and the file total refuses a mix. A base-currency (`bcy_*`) field
is money only where the row has no currency field. Otherwise it is a number. The fences of DATA-3a are `test_data_fetch.py` and
`test_api_projection.py`.

**Built.** DATA-3a-ref (task 5560), dark behind `DATASETS_ORGS` and
`CONNECTION_MODEL_ORGS`. `fetch._approved_model` reads the approved model once
for each fetch, and `fetch.with_refs` writes the ref of §6.1. The answer of
`data_fetch` does not change. The fences are `test_data_fetch.py` and
`test_data_fetch_r8.py` (R8).

Two parts are not built in DATA-2b:

- The `usage_event` of each fetch at price 0 (§13). A later slice writes it,
  with the one of each query.
- A sub-agent holds no `data_fetch`. DATA-3b-2 (task 5562) plans it.

**Built.** DATA-2c (task 5410), dark behind `DATASETS_ORGS`:

- `acb_common/jsonb_casts.py` holds the casts, and `_q_data` of the Studio
  store imports them (§5.1).
- `gateway/datasets/query.py` is the compiler, and `store.query_set` runs
  its one statement (§6.2).
- `orchestrator/data_tools.py` is the chat tool `data_query`. It attaches in
  `_inject_api_connections` after the API gate, so its org, member and
  folded check come from the run. A room run reads with the intersection of
  its members (§5.3).

**Built.** DATA-2d (task 5411): the `age` bucket of §6.2. The parser is
`studio_query.py`, with a bucket list for each store. The compiler is
`datasets/query.py`, and `store.query_set` reads the zone of the org. The
`data_query` schema offers `age` and its edges. Fences: `test_studio_query.py`,
`test_crm_query_grammar.py`, `test_data_query_compile.py` and test 9 of
`test_data_query_r8.py` (R8).

The three numbers of a query (5 seconds, 50 groups, 20 rows) live in
`gateway/datasets/bounds.py`, with the other numbers of §11.2.

Task 5508 adds the limit of 60 queries a minute for a member (§11.2).
`run_query` spends one count of the one limiter (`mcp_tools._spend`) after
the cheap checks and before any session. The counters use the `data_query`
namespace of `tenant_redis`, with a cap of 600 for the org. Over the limit,
the tool gives a fixed text with the wait. A Redis fault refuses the query.

The numbers live in `bounds.py`. The fences are `test_data_query_limit.py`
and test 8 of `test_data_query_r8.py`.

DATA-2c does not build the `usage_event` of each query at price 0 (§13). A
later slice writes it.

**Rung 1 needs no DATA code.** Task 5396 builds it. DATA-1a proves it on
production. The DATA store starts at rung 2, and DATA-2b moves the walk of
5396 into the fetch, so one walk stays.

---

## 18. Verification commands (one for each slice)

The R8 suites need a database: `bash scripts/dev_db.sh && eval "$(bash
scripts/dev_db.sh --export)"`. A skip is not a pass.

```bash
# DATA-0
timeout 300 uv run pytest -q tests/unit/test_doc_names_resolve.py tests/unit/test_index_completeness.py tests/unit/test_cohesion_map.py
# DATA-1a
timeout 300 uv run pytest -q tests/unit/test_books_aging_fixture.py
# DATA-2a
timeout 900 uv run pytest -q tests/unit/test_datasets_r8.py tests/unit/test_tenancy_boundary.py tests/unit/test_tenant_coverage.py tests/unit/test_admin_member_purge.py tests/unit/test_org_purge_tenant.py tests/unit/test_db_engine_seam.py tests/unit/test_mail_copies_in_chat_stores.py
# DATA-2b
timeout 600 uv run pytest -q tests/unit/test_data_fetch.py tests/unit/test_data_fetch_r8.py tests/unit/test_api_call_egress.py tests/unit/test_api_call_limits.py tests/unit/test_tool_schema_diet.py
# DATA-2c
timeout 900 uv run pytest -q tests/unit/test_data_query_compile.py tests/unit/test_data_query_r8.py tests/unit/test_studio_query_r8.py
# DATA-2d
timeout 300 uv run pytest -q tests/unit/test_studio_query.py tests/unit/test_crm_query_grammar.py tests/unit/test_data_query_compile.py
timeout 900 uv run pytest -q -rs tests/unit/test_data_query_r8.py
# DATA-2e
timeout 900 uv run pytest -q tests/unit/test_xlsx_export.py tests/unit/test_make_spreadsheet.py tests/unit/test_make_spreadsheet_r8.py
# DATA-2f
timeout 300 uv run pytest -q tests/unit/test_api_chat_tools.py
# DATA-2g
timeout 900 uv run pytest -q -rs tests/unit/test_document_dataset_tables.py tests/unit/test_wac_documents.py tests/unit/test_genui_report_refusal.py tests/unit/test_data_query_compile.py tests/unit/test_data_query_limit.py tests/unit/test_tool_schema_diet.py tests/unit/test_chat_documents.py
timeout 900 uv run pytest -q -rs tests/unit/test_document_dataset_tables_r8.py
timeout 900 uv run pytest -q -rs tests/unit/test_data_query_r8.py
# DATA-3a
timeout 600 uv run pytest -q tests/unit/test_data_fetch.py tests/unit/test_api_projection.py
# DATA-3a-ref (the R8 file in its own process)
timeout 600 uv run pytest -q tests/unit/test_data_fetch.py
timeout 900 uv run pytest -q -rs tests/unit/test_data_fetch_r8.py
# DATA-3b-1
timeout 900 uv run pytest -q tests/unit/test_subagent_contract.py tests/unit/test_spawn_api_tools.py tests/unit/test_spawn_subagents.py tests/unit/test_flag_registry.py tests/unit/test_flag_doc_sorted.py tests/unit/test_integrations_env_hardening.py
timeout 900 uv run pytest -q -rs tests/unit/test_data_query_r8.py
# DATA-3c
timeout 600 uv run pytest -q tests/unit/test_mirror_chat_tools.py tests/unit/test_caps4_files_mirror.py tests/unit/test_salesforce_mirror_fence.py tests/unit/test_tool_schema_diet.py
timeout 900 uv run pytest -q -rs tests/unit/test_mirror_chat_r8.py
# DATA-3e (each R8 file in its own process)
timeout 600 uv run pytest -q tests/unit/test_data3e_one_number_rule.py tests/unit/test_caps4_files_mirror.py tests/unit/test_mirror_chat_tools.py tests/unit/test_salesforce_mirror_fence.py tests/unit/test_data_query_compile.py
timeout 900 uv run pytest -q -rs tests/unit/test_mirror_chat_r8.py
timeout 900 uv run pytest -q -rs tests/unit/test_data_query_r8.py
# DATA-4a
timeout 600 uv run pytest -q tests/unit/test_compute_run.py
# DATA-4b: advisory until the save path names its test. Run the rung 2 suites
timeout 900 uv run pytest -q tests/unit/test_data_fetch.py tests/unit/test_data_query_r8.py
# DATA-5a
timeout 600 uv run pytest -q tests/unit/test_data_fetch_mcp.py
# DATA-5b
timeout 900 uv run pytest -q tests/unit/test_data_engine.py tests/unit/test_data_fetch.py
# DATA-5c
timeout 600 uv run pytest -q tests/unit/test_data_fetch.py tests/unit/test_mail_copies_in_chat_stores.py
# DATA-7a (the R8 case is named by the slice)
timeout 600 uv run pytest -q tests/unit/test_email_insights_route.py
# DATA-7b
timeout 600 uv run pytest -q tests/unit/test_xlsx_export.py tests/unit/test_mail_copies_in_chat_stores.py
# DATA-6a
timeout 900 uv run pytest -q tests/unit/test_kept_datasets_r8.py
# DATA-6b
timeout 900 uv run pytest -q tests/unit/test_data_query_join_r8.py
```

---

## 19. Seams that other specs own

| Topic | Owner | What this spec takes |
|---|---|---|
| The egress seam, the grant and the template | `api_connections.md` | The walk and its limits (§2.15 there) |
| The spill and the model-facing caps | `one_assistant_context.md` §7 | The tool words and the caps (§7.2 there) |
| The sandbox and `compute_run` | `agent_sandbox.md` | A dataset input (§0c there) |
| The one grammar | `semantic_model.md` §5.1 | The shape and the `age` bucket |
| The meaning of a field | `semantic_model.md`, `company_model.md` | A ref only |
| The CRM mirror | `crm_platform.md` §5.4, `crm_connectors.md` | The earn rule sends CRM records there |
| The file and the library | `chat_parity.md` DOC-6, `artifact_management.md` | A new source type |
| Saved skills and code tools | `agent_sandbox.md` §0b and §0d | The save path |
| Sub-agents | `one_assistant_context.md` §6 | The tool list of a child |
