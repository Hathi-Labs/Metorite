# Datasets: the platform fetches, keeps and computes large data, and the model only asks

**Status: ACTIVE (2026-12-06, task 5398, DATA-0).** The owner agreed the
principle in chat on 2026-12-06: rows never pass through the model. The owner
questions of §15 stay open, and each one has a default. Nothing in this spec is
built. The spec holds the state of each slice in §17.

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
   handle, the row count, the columns and five preview rows.
2. **Keep the rows in Postgres.** A dataset is two tenant tables with FORCE
   RLS. It belongs to one member and one connection grant. It expires after
   24 hours, and the member purge reaches it. Mail never becomes a dataset.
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
| 3 | A sub-agent cannot call an API tool. The job check asks the risk registry, and `api_tools` sets `__tool_risk__` but never calls `annotate()`. So `api_read` reads as "not read-only". The child build also attaches no API tool | `acb_skills/subagent_contract.py:251` `annotated_read_only`, `orchestrator/api_tools.py:300`. `orchestrator/executor.py:4077` `_run_sub_agent_streaming` calls no `_inject_api_connections` (its only calls are at lines 6715 and 8672) |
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
| The data engine | One fixed script in the sandbox image. It loads CSV and XLSX into `ds_<32 hex>` Parquet datasets in the container | `orchestrator/sandbox/data_engine.py` | The engine is built. Its six tools (`maf_coding_engine.md` §7.10) are not |
| The DOC-6 writer | The one XLSX writer. It reads rows on the server as the member. At most 10,000 rows, complete or refused | `gateway/xlsx_export.py:45`, `routes/crm/spreadsheet.py` | Built |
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
   model gets: ds_<32 hex>, 912 rows, complete, 12 columns, 5 preview rows
                   │
     ┌─────────────┼───────────────────────────────┐
     ▼             ▼                               ▼
 data_query     make_document(source=dataset)   compute_run(inputs=[ds_...])
 groups and     XLSX or CSV, rows never          long tail: Python in the
 totals         reach the model                  sealed container
```

The dataset is the hinge. Every connection kind fills it in one way, and every
reader reads it in one way. So a new connection kind adds one fetch, and no new
query, file or compute path.

---

## 4. Fetch at the server

### 4.1 An API template op

`api_connections.md` §2.15 owns the detail. In short:

- The walk is the walk of 5396, moved to write rows to a dataset. It is not a
  second walk. The gateway total of §2.3a keeps its place for a small list.
- The projection of 5396 runs on each page before the size check. The fetch
  path asks the guard for a larger wire cap, at most 4 MiB a page. The guard
  already takes `max_bytes` up to `MAX_ANSWER_CEILING`, 8 MiB
  (`outbound_guard.py`). The model-facing cap of 64 KiB does not change.
- The walk spends its own limiter namespace, `data_fetch`, at the template's
  own rate, and at most half of the daily budget of the connection.
- The bounds are 200,000 rows, 100 MB of row JSON and 120 seconds. A bound
  stops the walk. The dataset then says `partial` and names the bound.

### 4.2 An MCP server that pages

An MCP tool has no paging mark today. DATA-5a adds one to the connection for
each tool that pages. The mark names three things: the cursor key of the input,
the path of the next cursor, and the path of the items.

The profiler proposes the mark, and an admin certifies it
(`building_blocks.md` §10.2 rule 4). The walk calls the
tool through the chat's own MCP session and its gate, one call a page. It reads
only a tool with `readOnlyHint`. The same bounds hold.

### 4.3 The CRM

The CRM is in Postgres already, native or mirror. It needs no fetch. Its own
tools keep the grammar (SEM-1b) and the DOC-6 export. A dataset joins a CRM
module only in rung 6 (§10.2).

### 4.4 Mail

Mail never becomes a dataset. The store refuses a write in a run where
`egress.run_holds_mail` is true, and it refuses a mail source kind. Mail stays
in the spill (in-process, 30 minutes) and in `narrow_and_read`. This keeps the
rule of `test_mail_copies_in_chat_stores.py`.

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
| Parquet in the object store | Each query needs an engine. DuckDB runs only in the sandbox, one container start a query | The key check of `object_store.py`, no RLS | The object store purge | Cheap bytes. The sandbox box has 2 vCPU and keeps no tenant data at rest (`docs/gcp_aroh.md` §4a) | Rejected for the store. Kept for a compute input (§8.1) |
| The spill (in-process) | Text pages only | The run binding | It expires | Lost at a restart. One process | Rejected. It stays the store of a single result |
| Redis | No query | The prefix wrapper | A TTL | Memory is costly at 100 MB | Rejected |

Postgres also lets a later join run in one statement with the CRM mirror,
which is in Postgres too (§10.2).

### 5.2 The tables (DATA-2a)

- `data_sets`: one row for each dataset. Its columns:
  - `id`, the handle, `organization_id` and `member_email`
  - `source_kind` (`api`, `mcp` or `file`), `connection_name`, `op` and `args` (jsonb)
  - `columns` (jsonb): the name, type, label and meaning ref of each column (§6.1)
  - `row_count`, `bytes`, `state` (`fetching`, `ready`, `partial` or `failed`) and `stopped_by`
  - `thread_id`, `run_id`, `created_at` and `expires_at`
- `data_set_rows`: `organization_id`, `data_set_id` (a cascade on delete),
  `ord` and `row` (jsonb). The key is `(data_set_id, ord)`.
- Both tables are tenant-scoped with FORCE RLS. `organization_id` defaults to
  `app.tenant_id`, as `artifacts` does. One module, `gateway/datasets/store.py`,
  is the one writer. Every statement runs in a short `tenant_session(org)`,
  and no session stays open across a provider call (as `crm_sync/engine.py`
  does).
- The migration is expand-only (R6). Both tables are new, and no old code
  reads them.

### 5.3 The handle, and who can read it

- **The handle** is `ds_<32 hex>`, random. It has the shape of the data
  engine's own dataset id (`data_engine.py` `_DATASET_RE`), so a compute input
  keeps its name in the sandbox.
- **The handle is not a key to the rows.** Each read checks four things on the
  server. The org comes from the run binding (RLS does the rest). The member
  is the maker. The member still holds the grant of the connection
  (`routes/api_connections.py` `granted`, the grant of the routes). The
  dataset has not expired. Any failure gives one "not found" text.
- **A dataset is private to its member** (D12). A shared chat fetches with the
  folded access of the run, and the dataset belongs to the member who asked.
  The file goes to the room as an artifact, under the rules of the artifact
  library (D162).
- **A sub-agent of the same run** reads the dataset of its parent's member
  (§9).

### 5.4 Life and purge

- **TTL.** 24 hours by default (`DATASET_TTL_HOURS`). A sweeper job deletes
  expired sets in batches of 50,000 rows, so a delete never holds a long lock.
- **Member purge.** `purge_member_rows` deletes the sets of the member. Its
  fence `test_admin_member_purge.py` gains the case.
- **Org purge.** The cascade on `organization_id` and
  `test_org_purge_tenant.py`.
- **A disconnect** of a connection deletes its sets. A revoked grant gives
  "not found" at once, and the sweeper deletes the rows at the TTL.
- **Quotas.** At most 20 live sets for a member and 1 GB of row JSON for an
  org. A fetch over a quota is refused, and the answer names the oldest set to
  drop.

---

## 6. Query with the one grammar

### 6.1 How a dataset gets a schema

The grammar needs typed fields. A dataset gets them in this order:

1. **The projection of the op** (5396). Each projected field gets a type from
   the template: text, number, money, date, datetime or select.
2. **The meaning model** of the connection, when it exists
   (`connection_semantic_models`, behind `CONNECTION_MODEL_ORGS`). A column
   keeps a ref to its field there. The model gives the label, the synonyms
   and the measure rules, such as "the amount owed is `balance`". The dataset
   copies no meaning (`building_blocks.md` §10.1).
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
  (D247.5(c)).
- The statement runs in a read-only transaction with a 5-second statement
  timeout. A dataset is small and short-lived, so the compiler does not ask
  for an index, unlike the hot-field rule of Studio.
- DATA-2d adds one bucket to the grammar: `age`, with edges in days, such as
  `[30, 60, 90]`. It groups a date by its age on the day of the query, in the
  zone of the org. `semantic_model.md` §5.1 owns the grammar, and holds the
  bucket.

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
- The matched row count, the query as it ran, the dataset handle and the
  state of the set (`complete`, or `partial` with its bound).
- A list query gives at most 20 rows. For more rows, the chat makes a file.
- The answer is the evidence of the answer check (`acb_skills/answer_check.py`)
  and of the number check (`acb_common/number_check.py`).
- The text of a template that is not T1 is framed as untrusted, as
  `api_tools._answer` frames it. The source decides the frame, and the
  dataset keeps the source's rule.

---

## 7. Files out (DATA-2e)

- `make_document` (format `spreadsheet` or `csv`) takes the source
  `{"type": "dataset", "dataset": "ds_..."}`. The sheet shape stays the DOC-6
  shape: columns, filter, sort, groups and a totals row (`xlsx_export.py`).
- A new route reads the rows on the server as the member, through the read
  check of §5.3. It is complete or refused, as DOC-6 is.
- The cap of an XLSX file from a dataset moves to the platform side. DATA-2e
  measures the memory of the writer at 100,000 rows and sets the cap from the
  measure. Above the cap, the chat offers a CSV file, which streams to 200,000
  rows.
- The file lands in the thread's outputs and in the artifact library (D162).
  The model sees the name, the size and the row count.

---

## 8. Code, skills and tools on the fly

### 8.1 Code for the long tail (DATA-4a)

`compute_run` takes `ds_` handles in `inputs`, beside `tr_` refs. The host
reads the dataset as the member, through the read check of §5.3, and writes it
as `inputs/ds_<32 hex>.csv`. The code reads a CSV file, and the model never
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

A sub-agent of `spawn_subagents` gets the API read tools and the data tools,
under the grant of its parent:

- The tools `api_find_operations`, `api_describe_operation`, `api_read`,
  `data_fetch` and `data_query` get a risk note of `read_only` in the registry
  (`tool_annotations`). A fetch writes only the member's own dataset, and it
  changes nothing at the source.
- The child build (`executor._run_sub_agent_streaming`) attaches the API tools
  with the folded access of the parent run, through `_inject_api_connections`.
  The gate (`_maf_mcp.McpPermissionGate`) runs in the child too.
- The job check (`subagent_contract._refusal`) counts the API tools of the
  parent as tools of the parent.
- The parent fetches once. The children query the same dataset by slices. A
  child that fetches spends the same limiter and the same daily budget as the
  parent.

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
| 7 | `api_read` is not read-only for a sub-agent | `sk/subagent_contract.py:251`, `orch/api_tools.py:300` | Model | 5396. DATA-3b adds the data tools |
| 8 | 5 jobs, 2 spawns, 4 rounds, 120 s | `sk/subagent_contract.py:107` to `:119` | Model | Stays. Children query one dataset (§9) |
| 9 | `compute_run`: 50 an org, 20 a member, 8 refs, 2 MiB, 8 KiB out | `sk/compute_run.py:49` to `:67` | Platform | DATA-4a: a `ds_` input with its own cap. The daily count stays for code |
| 10 | `query_insights` 1 to 50 rows, no offset | `em/agents.py:2864`, `gw/routes/email/automation/insights.py:63` | Model | DATA-7a: an offset and totals in SQL |
| 11 | The older-mail load reads 300 mails, no page token | `em/agents.py:1266` | Platform | DATA-7a: a page token |
| 12 | Mail sync window 180 days | `ing/import_window.py:73`, `cm/settings.py:1894` | Platform | Stays. The member's window choice is on in production |
| 13 | Priority list 100, reply-zero 200, no offset | `em/agents.py:2955`, `:2300` | Model | DATA-7a: an offset and totals in SQL |
| 14 | CRM tools: 50 rows, 8 totals, 20 reads | `sk/crm_tools.py:125`, `:445` | Model | Stays. The CRM is in Postgres, and its totals and its file are server-side |
| 15 | Spreadsheet: 500 inline rows, query sources `crm` and `tasks` only, 10,000 rows | `sk/spreadsheets.py:27`, `gw/xlsx_export.py:45` | Platform | DATA-2e (source `dataset`), DATA-7b (source `mail`) |
| 16 | Report and document tables, 6 columns by 20 rows | `sk/write_artifact.py:1450`, `sk/documents.py:294` | Model | DATA-2g: a table that binds a dataset query, drawn by the server |
| 17 | One answer, 32,000 output tokens | `orch/executor.py:12916` | Model | Stays |
| 18 | Sub-agent result, 24,000 characters | `orch/executor.py:3907` | Model | Stays |
| 19 | Attachments: PDF 100 pages, XLSX 5,000 rows a sheet, OCR 15 pages | `sk/attachment_text.py:146`, `sk/attachment_ocr.py:137` | Model | DATA-5b for CSV and XLSX. The PDF and OCR caps stay |
| 20 | Narrowing: 200 candidates, 25 reads | `sk/narrowing.py:121`, `:143` | Model | Stays |
| 21 | 40 tool rounds (library default) | `agent_framework` | Model | Stays |
| 22 | Spill: 24,000 characters, pages of 16,000 through the model | `sk/tool_result_spill.py:88` to `:100` | Model | Stays. DATA-5c turns a spilled list into a dataset |
| 23 | `query_inbox` 100 with offset, `search_emails` 10 with no offset | `em/agents.py:2655`, `:1663` | Model | DATA-7a: an offset on `search_emails` |
| 24 | Daily budget, `per_day // 2` | `gw/connections/api/call.py:428` | Platform | Stays. The fetch spends it (§13) |
| 25 | 3 packs, 110 request tools | `sk/tool_packs.py:3242` | Model | Stays. This spec adds two tools |
| 26 | MCP: 128 tools, 8 servers, no size cap on a result | `orch/_maf_mcp.py:252` to `:261` | Model | DATA-5a (a paging walk), DATA-5c (a list result to a dataset) |
| 27 | History, 96,000 tokens and 400 messages | `orch/executor.py:12893` | Model | Stays |
| 28 | Salesforce mirror: 32 KiB, 50 rows, counts and groups but no sum | `orch/mirror_tools.py:70`, `:559` | Model | DATA-3c: a sum and an average through the one grammar |

**Caps that the audit did not list,** read for this spec:

| Cap | Value | file:line | Side | After this spec |
|---|---|---|---|---|
| Guard read cap | 64 KiB, ceiling 8 MiB | `gw/outbound_guard.py:90`, `:93` | Platform | The fetch asks at most 4 MiB a page |
| Spill preview | 4,000 characters | `cm/settings.py:366` | Model | Stays |
| Spill entries | 512 a process | `sk/tool_result_spill.py:81` | Platform | Stays. `one_assistant_context.md` §7.1 says 128. A finding |
| Stream cut of a tool result | 2,000 characters | `orch/event_translator.py:56` | UI | Stays |
| MCP live read | 5 pages, 1 MiB, 50 rows | `gw/connections/mcp_tools.py:187`, `:193`, `:1060` | Platform | Stays for the live read |
| Grammar | 50 groups, 4 measures, 8 filters | `cm/studio_query.py:513`, `:515`, `:74` | Model | Stays |
| Compute container | 1 CPU, 1 GB, tmpfs 64 MB, 8 MiB in, 3 MiB out | `orch/sandbox_broker.py:191` to `:202` | Platform | Stays. DATA-4a measures a dataset input inside it |
| Data engine answer | 900,000 bytes, 100 to 500 rows | `orch/sandbox/data_engine.py:97` | Platform | Stays |

**The root, from the audit.** Data passes through the model for API
connections, spreadsheet files, report tables, MCP results, mail lists and
attachments. `compute_run` was the only general server-side step. This spec
gives each of them a server-side step: the fetch, the query and the file.

New caps of this spec, each on the platform side: 200,000 rows, 100 MB and
120 seconds a fetch. 20 live sets a member, 1 GB an org, 24 hours a set. 5
seconds a query, and 60 queries a minute for a member.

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
  keeps the frame of its source. A value never becomes an instruction
  (`building_blocks.md` §6.4).
- **Logs.** A line holds the handle, counts, the state and the time. It holds
  no value, no argument value and no token (D247.4(f)).
- **Mail.** No dataset from a mail run or a mail source (§4.4).
- **Models.** The rows go to no model. Only the small answer does, through the
  one Router (D247.4(e)).

---

## 13. Cost and metering

- **The API calls.** A fetch spends the daily budget of the connection, at
  most half of it. A 1,000-invoice fetch at 200 a page is 5 calls.
- **The store.** 1 GB an org at the cap. A typical set is under 1 MB. The cost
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
| A bound stops the walk | "912 of about 1,400 rows. The fetch stopped at 120 seconds." The totals say `partial` | The set keeps its rows and `stopped_by`. The chat may ask to narrow the filter |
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
answers otherwise.

| Id | Question | Recommended default | Why |
|---|---|---|---|
| D-DATA-1 | How long does a dataset live? | 24 hours, and a member can drop one at once | Long enough for a follow-up the next morning. Short enough to keep few copies |
| D-DATA-2 | Can a member share a dataset with a room or the org? | No. The member shares the file | D12 stays simple. A file already has sharing rules (D162) |
| D-DATA-3 | Are fetches and queries free in the beta? | Yes, inside the caps of §11.2, with a `usage_event` at price 0 | No model and no container runs. The meter can price it later |
| D-DATA-4 | Does a fetch that passes 120 seconds go on in the background? | No in rung 2. The chat says `partial`. A background fetch is a later slice | A background job needs a progress card and a resume. Rung 2 does not need it |
| D-DATA-5 | Does an admin approve each kept dataset (§10.1)? | Yes, one setup item for each op | A kept copy is a lasting copy of customer data (D247.3) |
| D-DATA-6 | Does an admin certify the paging mark of an MCP tool (§4.2)? | Yes. The profiler proposes it | `building_blocks.md` §10.2 rule 4 |
| D-DATA-7 | The rows of an XLSX file from a dataset? | The measured cap of DATA-2e, then CSV to 200,000 rows | A file that is complete or refused, as DOC-6 is |
| D-DATA-8 | Can a sub-agent fetch, or only query? | Both, inside the parent's limits | The owner named sub-agents as a cause of the failure |
| D-DATA-9 | May a member export a mail list as a file (DATA-7b)? | Yes, metadata only: the sender, the subject, the date and the labels, never a body. The file is private to the member | A file that the member asks for is visible and deletable. A body is the copy that the mail rule guards |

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
1, then 2, 3, 4, 5 and 6. Each slice is one pull request and ships dark.

| Rung | The demo on production |
|---|---|
| 1 | In the Total Tools chat, "all unpaid invoices over 90 days" gives the complete balance by customer and by age, and an Excel file of every invoice |
| 2 | A follow-up, "only the Bangalore branch, top 10 by balance", answers from the same fetch with no new API call, and gives a new Excel file |
| 3 | The same works for a second template and the Salesforce mirror, and three sub-agents split one analysis over one dataset |
| 4 | "AR aging" is one saved call. A payment allocation runs as code over the dataset |
| 5 | An MCP server that pages, an uploaded 50,000-row CSV and a mail list of 2,000 threads answer through the same tools, each with a full file |
| 6 | Invoices stay fresh with no fetch, and a question joins invoices to CRM deals |

| Id | Rung | Scope | Tier | Flag | Fence (R7) | Depends on | Task |
|---|---|---|---|---|---|---|---|
| DATA-0 | — | This spec, the INDEX row and the pointers in the owning specs | LOW | none | `test_index_completeness.py`, `test_doc_names_resolve.py`, `test_cohesion_map.py` | — | 5398 |
| DATA-1a | 1 | The production check of the Total Tools question: count and balance by age against a Zoho aging export, with captures on the task | LOW | `API_CHAT_ORGS` (existing, owner flip) | `test_books_aging_fixture.py` (new, the recorded pages of 5396) | 5396 | — |
| DATA-2a | 2 | The store: migration of `data_sets` and `data_set_rows`, FORCE RLS, the one writer, TTL sweeper, quotas, the member purge, the disconnect delete, the mail refusal. No caller | HIGH (migration, tenancy) | `DATASETS_ORGS` | `test_datasets_r8.py` (new), `test_tenancy_boundary.py`, `test_tenant_coverage.py`, `test_admin_member_purge.py`, `test_org_purge_tenant.py`, `test_mail_copies_in_chat_stores.py` | DATA-0 | — |
| DATA-2b | 2 | The fetch: the walk of 5396 writes to a dataset, its limiter, the wire cap of the fetch path, the bounds, and the chat tool `data_fetch` | HIGH (egress) | `DATASETS_ORGS` | `test_data_fetch.py` (new), `test_api_call_egress.py`, `test_api_call_limits.py`, `test_tool_schema_diet.py` | DATA-2a, 5396 | — |
| DATA-2c | 2 | The query: the dataset compiler of the one grammar, read-only, the time cap, groups and totals, and the chat tool `data_query` | HIGH (SQL) | `DATASETS_ORGS` | `test_data_query_compile.py` (new), `test_data_query_r8.py` (new) | DATA-2a | — |
| DATA-2d | 2 | The `age` bucket of the one grammar, in the zone of the org | STANDARD (shared seam) | none (a parser change, no caller until DATA-2c) | `test_studio_query.py` (extended) | — | — |
| DATA-2e | 2 | `make_document` reads a dataset source: XLSX through the DOC-6 writer with a measured cap, and CSV | STANDARD | `DATASETS_ORGS` | `test_xlsx_export.py` (extended), `test_make_spreadsheet_r8.py` (extended) | DATA-2a, DATA-2c | — |
| DATA-2g | 2 | A report or document table binds a `data_query` result, and the server draws its rows (audit row 16) | STANDARD | `DATASETS_ORGS` | `test_write_artifact_tables.py` (new) | DATA-2c | — |
| DATA-2f | 2 | The words of the tools: a "too large" refusal of `api_read` and a spill footer of a list point to `data_fetch` | LOW | `DATASETS_ORGS` | `test_api_chat_tools.py` (extended) | DATA-2b | — |
| DATA-3a | 3 | Column types from the projection of any template, and the meaning ref from the meaning model | STANDARD | `DATASETS_ORGS` | `test_data_fetch.py` (extended) | DATA-2b, SEM-12 | — |
| DATA-3b | 3 | Sub-agents hold `data_fetch` and `data_query`, and the child build attaches the API tools with the parent's folded access. The risk note of `api_read` (audit row 7) is the work of 5396 | HIGH (permission) | `SUBAGENT_DATA_TOOLS_ORGS` | `test_subagent_contract.py` (extended), `test_api_connections_r8.py` (extended) | DATA-2b, DATA-2c | — |
| DATA-3c | 3 | The Salesforce mirror tool takes the `sum` and `avg` measures of the one grammar (audit row 28) | HIGH (SQL) | `SALESFORCE_MIRROR_ORGS` (existing) | `test_mirror_chat_tools.py` (extended) | MIR-4 | — |
| DATA-4a | 4 | `compute_run` takes a `ds_` input as a CSV file, with its own input cap | HIGH (sandbox, tenant data) | `COMPUTE_RUN_ORGS` and `DATASETS_ORGS` | `test_compute_run.py` (extended) | DATA-2a, 5399 | — |
| DATA-4b | 4 | AR aging as a saved skill: a chain of `data_fetch`, `data_query` and `make_document` | STANDARD | `DATASETS_ORGS` | advisory until the save path of D224 rung 1 names its test | DATA-2b to DATA-2e | — |
| DATA-5a | 5 | The paging mark of an MCP tool, certified by an admin, and the MCP walk | HIGH (egress) | `MCP_PAGING_ORGS` | `test_data_fetch_mcp.py` (new) | DATA-2b | — |
| DATA-5b | 5 | A member file into a dataset through the `load` verb of the data engine | HIGH (hostile file, sandbox) | `DATASETS_ORGS` | `test_data_engine.py` (extended), `test_data_fetch.py` (extended) | DATA-2a, 5399 | — |
| DATA-5c | 5 | A spilled `tr_` result that holds a JSON list becomes a dataset, for an MCP tool with no paging mark (audit rows 22 and 26). A mail run is refused | HIGH (tenant data at rest) | `DATASETS_ORGS` | `test_data_fetch.py` (extended), `test_mail_copies_in_chat_stores.py` | DATA-2a | — |
| DATA-7a | 5 | The mail lists get an offset and totals in SQL: `query_insights`, the priority and reply-zero lists, `search_emails`, and a page token on the older-mail load (audit rows 10, 11, 13, 23) | STANDARD | none (a read change, no new store) | `test_email_insights_route.py` (extended) | — | — |
| DATA-7b | 5 | The DOC-6 writer takes the source `mail`: a list of mail metadata of the member's own mailbox, read in place (audit row 15). D-DATA-9 decides | HIGH (mail) | `MAIL_EXPORT_ORGS` | `test_xlsx_export.py` (extended), `test_mail_copies_in_chat_stores.py` | DATA-7a, D-DATA-9 | — |
| DATA-6a | 6 | A kept dataset: no TTL, an incremental cursor, the background org read, the earn counts and the setup item | HIGH (a lasting copy) | `KEPT_DATASETS_ORGS` | `test_kept_datasets_r8.py` (new) | DATA-2b, API-10b | — |
| DATA-6b | 6 | Joins by a confirmed join of the meaning model, with the CRM side through its visibility read | HIGH (SQL, visibility) | `DATASET_JOINS_ORGS` | `test_data_query_join_r8.py` (new) | DATA-2c, SEM-19 | — |

**Rung 1 needs no DATA code.** Task 5396 builds it. DATA-1a proves it on
production. The DATA store starts at rung 2, and DATA-2b moves the walk of
5396 into the fetch, so one walk stays.

---

## 18. Verification commands (for the slices)

```bash
# This spec (DATA-0)
timeout 300 uv run pytest -q tests/unit/test_doc_names_resolve.py tests/unit/test_index_completeness.py tests/unit/test_cohesion_map.py

# Each code slice: R8 needs a database. A skip is not a pass
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_datasets_r8.py tests/unit/test_tenancy_boundary.py tests/unit/test_tenant_coverage.py
uv run python scripts/affected_tests.py --run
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
