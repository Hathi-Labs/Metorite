# CRM connectors and mirrors (WS-MIR), Salesforce first

**Board row:** WS-MIR. **Epic:** task 2790 (CRM). **This spec:** MIR-0, task
4700. It replaces the old MIR-0 task 2791, which the audit of task 3030
folded.

**Created:** 2026-12-01. **Owner ask:** 2026-12-01, "we need to be able to
ingest the Salesforce data and read over all the Salesforce data to begin
with."

**Status:** ACTIVE for rung 1 (MIR-1a, MIR-1b, MIR-2, MIR-12, MIR-4), the
read-only Salesforce mirror. MIR-1a is BUILT (task 4705): the adapter and the
guard cap. MIR-1b is BUILT (task 4706): the runner, the stores, the three routes
and the flag `SALESFORCE_MIRROR_ORGS`, dark.

MIR-1c (rung 2) is BUILT (task 4707), dark: the schedule
(`crm_sync/salesforce_scheduler.py`), the delete feed and the id walk (§7.3).
MIR-3 comes after rung 1. The other
connectors and the mapping (MIR-3) are PLANNED. Each slice needs its own audit
(`work_plan.md` §1).

**Verified against** `origin/main` at `713db39ac`. Check each anchor at
dispatch.

**Research:**
`project-docs/research/2026-11-epic-research/crm_connectors_research.md`.
**Base:** `crm_platform.md` §5 (the CRM source seam). `api_connections.md`
§2.13 (the Salesforce sign-in). `building_blocks.md` (the seams).

## 0. The answer in one screen

**A company keeps its old CRM. Metorite keeps a read-only copy of it for AI,
search and analytics.** The company changes nothing in its old CRM.

**Salesforce comes first.** An admin connects Salesforce with the connection of
API-11 (task 4596). The mirror then reads every object that the connection can
read, into the Metorite mirror tables. Nothing writes to Salesforce.

**The demo of rung 1.** The owner connects a Developer Edition org and presses
**Sync** on the mirror screen (MIR-2). The status shows each object with its record count. Then a member with
the grant asks the chat a question over that data, and the answer names
Salesforce.

**Decisions that bind every connector** (D206.5, task 2816):

- MIR-Q1: an own thin connector SDK first. Self-hosted Nango only for OAuth,
  after a licence review.
- MIR-Q2: the mirror is the default, and it reads only.
- MIR-Q3: two-way sync is opt-in, with a source of truth for each field.
- MIR-Q5: who applies for marketplace listings stays an owner act.

The older order of MIR-Q4 (HubSpot, Pipedrive, Salesforce) changes by owner ask
on 2026-12-01: **Salesforce first**.

## 1. What exists

| # | Fact | Evidence |
|---|---|---|
| 1 | The CRM source seam is one protocol, `CrmSource`, with neutral shapes and errors. Zoho is the first adapter | `gateway/crm_sources/base.py`, `registry.py`, `zoho/` |
| 2 | An adapter takes its credential through the constructor. It reads no setting, environment variable or file | `tests/unit/test_crm_sources_no_global_creds.py` |
| 3 | The sync engine is read-only. It names Zoho in its constants and calls the Zoho token reader. Its run lock is one running row of `crm_sync_runs` for each org | `gateway/crm_sync/engine.py`, `runs.py`, migration 246 |
| 4 | The Zoho cutover reads "the newest run" of `crm_sync_runs` | `routes/crm/cutover.py` |
| 5 | The generic record store of the mirror is `crm_module_records`. One row is one provider record, keyed by org, source, module and external id. Its fields stay in JSONB. It has FORCE row level security | migration 251, `routes/crm/core.py` `upsert_module_records_from_source` |
| 6 | The field definitions of a module are rows of `crm_field_defs` with `entity = 'module:<name>'` | migration 244, `crm_platform.md` §18.7 |
| 7 | A module name matches `^[A-Za-z][A-Za-z0-9_]{0,99}$` | `routes/crm/core.py` `_MODULE_NAME` |
| 8 | The cursors of a read are rows of `crm_sync_cursors`, keyed by org and a text key. The Zoho engine reads the keys that start with `zoho:` | `crm_sync/runs.py` |
| 9 | The Salesforce API connection signs in with client credentials at the customer's My Domain host. The secret and the host are in the sealed blob. The gateway refreshes the token | `connections/api/salesforce.py`, `connections/api_egress.py` `refresher`, `connections/shared_token.py` |
| 10 | The chat template of Salesforce holds five read ops. It holds no SOQL op and no describe op, by D-API-2 | `api_connections.md` §2.13 |
| 11 | The egress guard reads at most 64 KiB of an answer, in 10 seconds, and refuses a redirect | `gateway/outbound_guard.py` |

## 2. Three modes

| Mode | What it does | Use it when |
|---|---|---|
| **Federated** | Ask the source live and copy nothing. This is the chat path of `api_connections.md` | A trial, a sample, or a strict no-copy rule |
| **Mirror** (default) | Read on a poll and keep a read-only copy in Metorite | The company keeps its CRM, and AI needs search and joins over all of it |
| **Migrate** | An admin types a switch, and Metorite becomes the system of record (as CRM-Z10b) | The company leaves the old CRM |

This spec builds the **mirror** for Salesforce. Federated reads of Salesforce
exist already through the API connection. Migrate is out of scope here.

## 3. The connector seam

**`CrmSource` stays the one protocol.** A second provider adds one package under
`crm_sources/` and one line in `registry.py`. No second protocol exists.

The six methods of a connector map onto the operations of the protocol:

| Connector method | Operations of `CrmSource` | Salesforce in MIR-1 |
|---|---|---|
| `connect` | `consent_url`, `finish_consent`, `refresh`, `revoke` | The API-11 route is the consent. `consent_url` and `finish_consent` raise. `refresh` calls the injected function. `revoke` returns False and sends nothing. The token belongs to the API-11 connection, and only its disconnect revokes it |
| `discover` | `discover`, `list_field_defs`, `list_pipelines` | Objects and fields from the describe calls. Stages from `OpportunityStage` |
| `read` | `list_changed`, `list_by_ids`, `count_records`, `list_users`, `list_deal_contact_roles` | SOQL reads, one page for each call |
| `deleted` | `list_deleted` | `queryAll` with `IsDeleted = true` |
| `write` | none | Not built. A write needs MIR-Q3 and its own slice |
| `subscribe` | none | Not built. The mirror polls |

Each helper stays: `deep_link`, `credits_used` and `credits_remaining`.

**Two exceptions to `crm_platform.md`.** §5.1 asks an adapter to run the
consent, and the Salesforce consent runs in API-11 instead. §5.4 writes one
`crm_sync_runs` row for each Zoho cycle, and the Salesforce runner writes none
(§4.6 gives the reason).

**Zoho must not regress.** The Zoho cutover (tasks 806 and 803) comes first. A
slice here changes no Zoho behaviour. The existing CRM tests prove it.

## 4. Salesforce (MIR-1)

### 4.1 The adapter, `crm_sources/salesforce/`

- **Credential.** The adapter takes a `SourceCredential` and a refresh function
  through its constructor. The `refresh` callable is
  `shared_token.fresh_credential(org, provider="api:salesforce",
  owning_app="integrations", refresh=api_egress.refresher(SALESFORCE),
  needs_refresh=auth.needs_refresh, now=auth.utcnow)`, so the new token is
  stored. `None` stops the run with the code `disconnected`. The adapter never
  calls `api_egress.refresher` directly. Before the run starts, the runner
  refuses a row whose plain `api_domain` differs from the sealed one, as
  `api_egress.ready` does. It then checks the host with `call.check_host`. So
  one token and one refresh rule serve the chat and the mirror.
- **Host.** The host comes from the sealed credential only. Each request passes
  the host rule of API-11 (`template.suffix_host`) before a socket opens.
- **Egress.** Each request goes through `outbound_guard`, https on port 443 only,
  with no redirect. This server-side read gains its own answer cap in the
  guard. `MAX_ANSWER_CEILING = 8 MiB` and `TOTAL_CEILING_S = 150`.
  `request_https` and `send` take keyword-only `max_bytes` and `total_s`. A
  value past a ceiling raises ValueError before a socket opens.
  `request_https` passes them to `send` only when the caller sets them. Every
  request sends `Accept-Encoding: identity`. Only files under
  `crm_sources/salesforce/` pass `max_bytes` or `total_s`. A scan in
  `test_outbound_guard_cap.py` proves it. The default cap of every other
  caller stays 64 KiB.
- **API version.** The version of the template, `v62.0`.
- **Methods.** GET only. The adapter sends no POST, PATCH or DELETE, except the
  token request and the revoke of API-11.

### 4.2 Which objects

Discovery reads `GET /services/data/v62.0/sobjects`. The mirror reads an object
when all of these are true:

- `queryable` and `retrieveable` are true, and `deprecatedAndHidden` is not
  true.
- The name does not end in `Share`, `History`, `Feed`, `ChangeEvent`, `Tag`,
  `__x` or `__b`.
- The name is not on the closed deny list of the code. The deny list holds the
  sign-in, session, audit, log and secret objects, such as `AuthSession`,
  `OauthToken`, `LoginHistory`, `SetupAuditTrail`, `ApexLog` and
  `NamedCredential`.

An object that Salesforce refuses (a required filter, a missing permission, a
malformed query) is **skipped** with a short reason code. The run goes on. The
status lists each skipped object and its reason. A skip is never silent.

Discovery reads `GET /sobjects/{name}/describe` for each object it keeps. The
mirror selects each field except:

- a `base64` field, so no file body enters the mirror,
- a compound field (`address`, `location`), because its parts are selected,
- a field of type `encryptedstring`.

A describe answer that is cut skips the object with the code
`describe_too_large`.

### 4.3 How a read pages

- **Keyset, not offset.** The query orders by `SystemModstamp, Id`. The next page
  asks for rows after the last pair. An object with no `SystemModstamp` uses
  `LastModifiedDate`, then `CreatedDate`, then `Id` alone.
- The cursor of a keyset read survives a restart. The adapter stores no query
  locator, because a locator expires.
- A page holds at most 2000 rows. When the answer reaches the size cap, the
  adapter asks for a smaller page.
- When a query URL would pass 12,000 bytes, the adapter splits the fields into
  groups and joins the groups by `Id`.
- The adapter builds each SOQL text from the describe names only. Each object and
  field name must match `^[A-Za-z][A-Za-z0-9_]{0,79}$`. A literal is only a
  timestamp or an id that passed its own shape. No text of a record, a member or
  a model ever enters a query.
- A time literal is the UTC time as `YYYY-MM-DDThh:mm:ssZ`. The adapter never
  copies the `+0000` form of an answer into a query.
- The keyset field is the first of SystemModstamp, LastModifiedDate and
  CreatedDate whose describe says `filterable` and `sortable`. With none, it is
  `Id` alone. With no sortable Id, the object is skipped with the code
  `no_keyset`.
- The query uses `LIMIT n`, and the last row of each answer is the next
  cursor. The adapter ignores `nextRecordsUrl` and follows no URL from an
  answer. An answer with `done: true` and fewer than n rows ends the object.
- The 12,000-byte test counts the URL-encoded URL. Group 1 holds Id, the keyset
  field and the first fields. Each further group reads `WHERE Id IN (...)` over
  the ids of that page, split so that each URL passes the test. A row that a
  further group does not return is written without those fields, and the status
  counts it.
- Task and Event read through `queryAll` with `IsDeleted = false`, so the
  archived activities come too.

### 4.4 Deletes

`list_deleted` reads `queryAll` with `IsDeleted = true` and the same keyset.
`list_deleted` runs only for an object whose describe has `IsDeleted`. Else it
reports `no_delete_feed`.
Salesforce keeps a deleted record for a limited time. So MIR-1c adds an id walk.
It removes a row that two full walks missed, with the guards of
`crm_platform.md` §18.7.

### 4.5 The API budget

- Each answer carries `Sforce-Limit-Info` (used and the daily limit). The adapter
  reports it.
- A mirror spends at most 20 percent of the daily limit in 24 hours, with a floor
  of 500 calls. It stops when less than 20 percent of the limit is left. A
  stopped run resumes later from its cursors.
- The adapter sends one request at a time for one org.
- The 24-hour spend is kept in `cursor_state` of `salesforce:budget`. The
  runner passes the calls left into the adapter.
- The chat keeps its own budget of the connection (`api_connections.md` §2.3).

### 4.6 Where the copy lives

- **Records:** `crm_module_records`, `ext_source = 'salesforce'`, module
  `SF_<ObjectName>`, through the two doors of the mirror. The prefix keeps a
  Salesforce object apart from a Zoho module with the same name.
- **Fields:** `crm_field_defs`, entity `module:SF_<ObjectName>`,
  `source = 'salesforce'`.
- **Cursors and the run lock:** `crm_sync_cursors` keys that start with
  `salesforce:`. The run lock is one such row, taken `FOR UPDATE`, with a
  heartbeat. A heartbeat older than 15 minutes is stale. The Salesforce runner
  writes **no** row of `crm_sync_runs`, because the Zoho cutover reads the newest
  row there.
- The runner, the delete of the copy and the claim live in
  `gateway/crm_sync/salesforce_mirror.py`. The route calls them and names no
  door.
- Each page writes its rows and its cursor in one transaction.
- The claim is one short transaction. It runs `SELECT ... FOR UPDATE` on
  `salesforce:lock` and writes `{run_id, heartbeat}`. No transaction stays open
  across a request.
- Each page write checks `run_id` in its transaction, so a run that was taken
  over writes nothing.
- **No new table and no migration** in MIR-1. The MIR-1b audit confirms that
  each store holds what it must. A new column then follows R6.
- Record values keep their Salesforce names. The `name` column takes the name
  field of the describe answer. `owner_email` takes the email of the `OwnerId`
  user when the `User` read has it. The user must be an active member of the
  org, as in the Zoho mirror.
- A Zoho setup of the org can hold the name `SF_<ObjectName>` already, as a
  module of the Zoho profile or of a Zoho row. Then the object is skipped with
  the code `name_taken`. Else a CRM tool that reads that Zoho module shows the
  Salesforce rows too.
- MIR-1b keeps the state in four kinds of key: `salesforce:lock`,
  `salesforce:run` (the last run), `salesforce:budget` and
  `salesforce:obj:<ObjectName>` (the keyset cursor of one object).

### 4.7 Who reads the copy

- **A read of the mirror asks for the grant of the connection.** That is
  `integrations:use:api-salesforce`, plus `integrations:manage` while the grant
  of the row is `admin`. The copy never gives a member more than the connection
  gives (D12).
- **No CRM screen and no CRM tool shows a Salesforce row** until MIR-3 and MIR-4
  open a read with that grant. A fence proves it.
- Each CRM read of `crm_module_records` by module or by org leaves out
  `ext_source = 'salesforce'`. Each CRM read of `crm_field_defs` by entity
  leaves out `source = 'salesforce'`. So a Zoho module that takes the name
  `SF_<ObjectName>` after the copy shows no Salesforce row or field. The
  reads are in `routes/crm/modules.py`, `field_sql.py`, `catalogue.py`,
  `fields.py`, `field_studio.py`, `export.py` and `crm_sync/fill.py`. A read
  that names `ext_source = 'zoho'` or a core entity needs no filter.
- MIR-4 calls `routes/api_connections.granted(has, "salesforce", row)` and does
  not derive the grant again.
- Each text of a record is untrusted data. A reader frames it, and it never
  becomes an instruction (`building_blocks.md` §6).
- A log line holds an object name, a count and a code. It holds no record value,
  no token and no secret.

### 4.8 The routes and the flag

All routes need `integrations:manage`. Each one answers 404 unless
`SALESFORCE_MIRROR_ORGS` and `API_CONNECTIONS_ORGS` both hold the org. The new
flag is empty by default.

| Route | What it does |
|---|---|
| `POST /integrations/api/salesforce/mirror/sync` | Starts a run in the background. 409 when a run is active, or when no Salesforce connection exists |
| `GET /integrations/api/salesforce/mirror` | The state: the run, each object with its count and its cursor state, each skipped object with its code, and the budget |
| `DELETE /integrations/api/salesforce/mirror` | Deletes every mirrored Salesforce row, field definition and cursor of the org. 409 while a run is active. It keeps `salesforce:budget`, so a delete gives no API call back |

At most 2 Salesforce runs at once in one gateway process. A third start
answers 429.

A disconnect of Salesforce stops the next run. It keeps the copy until an admin
deletes it, the CRM starts over, or the org is purged.

**Seven CRM paths read or delete these stores by org only, with no source
filter.** MIR-1b changes each one:

| Path | Today | After MIR-1b |
|---|---|---|
| The CRM start over, `reset_crm_from_admin` (`routes/crm/core.py`) | Deletes every row of the module, field and cursor tables | It deletes the Salesforce copy too. It answers 409 while a Salesforce run is active. Its answer and its audit line name the Salesforce rows that went under the key `salesforce_records`, apart from `module_records`. The dialog shows no new line. It keeps `salesforce:budget`, so a start over gives no API call back |
| The `crm_has_records` check (`routes/crm/settings.py`) | Any module record counts | A Salesforce row does not count |
| The setup change to no mode, `_reset_setup` (`routes/crm/settings.py`, `_RESET_DELETES`) | Deletes module records and cursors by org, with no typed confirm | It keeps each Salesforce row and each `salesforce:` cursor key |
| The cutover module list (`routes/crm/cutover.py` `_RECORD_MODULES_SQL`) | Reads the modules of every source | Reads Zoho modules only |
| The CRM ZIP export (`routes/crm/export.py` `ZIP_ENTITIES`) | Streams every `crm_module_records` row of the org to an admin with no Salesforce grant | It leaves out `ext_source = 'salesforce'` |
| The cutover module count (`routes/crm/cutover.py` `_MODULE_SQL`) | Counts each row that is not Zoho as native | It counts Zoho and native only, with no Salesforce row |
| The cutover field count (`routes/crm/cutover.py` `_FIELDS_SQL`) | Counts each field definition that is not Zoho as native | It counts Zoho and native only, with no Salesforce row |

The review of MIR-1b found three more paths, and MIR-1b changes them too:

| Path | Today | After MIR-1b |
|---|---|---|
| The CRM counts, `core.count_records` (the setup hub, the start-over dialog, the switch) | Counts every row of `crm_module_records` as "Other Zoho records" | It counts no Salesforce row |
| The field step of the switch, `cutover.own_cutover_fields` | Makes each field that is not `metorite` a Metorite field | It keeps the source of each Salesforce field |
| The module reads of §4.7 | Read a module by its name only | They leave out each Salesforce row and field |

## 5. Shape fitting (MIR-2 builds step 1, steps 2 to 5 are PLANNED in MIR-3)

1. **Shape.** Discovery produces one neutral `Shape`. It holds the objects, the
   fields, the relations, the pipelines, the users, the edition and the limits.
   A field keeps its provider type and options. The Shape holds metadata only.
2. **Plan.** The AI proposes a versioned mapping plan from the Shape. The plan
   maps onto the Metorite CRM objects and the ONE association table (CRX-1, task
   2734). CRX-2 (task 2735) starts the one mapping engine, and MIR-3 extends it.
3. **Dry run.** The plan shows sample rows and counts of unmapped values.
4. **Approve.** A person approves. An import run id gives Undo.
5. **Drift.** A changed Shape makes a new draft plan. It never coerces in silence.

Unmapped fields stay as typed extra data. External ids stay. Owners match by
email, and no member is ever made from a source user.

## 6. Out of scope

- Writes to Salesforce, webhooks and Change Data Capture.
- Files and attachments.
- Bulk API 2.0. A later slice adds it if the keyset read is too slow.
- HubSpot, Pipedrive, a file source and the marketplace listings.
- A SOQL tool for the model. D-API-2 refuses it.

## 7. The ladder and the slices

| Slice | Task | Tier | Rung | Gate | Builds | Done when |
|---|---|---|---|---|---|---|
| **MIR-1a** | 4705 | HIGH | 1 | AGENT-SAFE | The Salesforce adapter (§4.1 to §4.5) and the egress cap. No route, no store write, no caller | SA1 to SA10 |
| **MIR-1b** | 4706 | HIGH | 1 | AGENT-SAFE. The flip of `SALESFORCE_MIRROR_ORGS` is OWNER-GATE | The runner, the stores, the three routes and the flag (§4.6 to §4.8). Dark | SB1 to SB9 |
| **MIR-1c** | 4707 | HIGH | 2 | AGENT-SAFE. The flip of `SALESFORCE_MIRROR_ORGS` is OWNER-GATE | The scheduled incremental run, the delete feed and the id walk for deletes. Dark | SC1 to SC8 |
| **MIR-4** | 4709 | HIGH | 1 | Audit | The chat reads the mirror: find an object, read and count its records, with the grant of §4.7. After MIR-12 | The demo question of §0 on dev_up, over the double |
| **MIR-12** | 4708 | HIGH | 1 | Audit | The safety pass on mirrored data before a chat reads it: isolation, grants, framing, size caps, deny list | The pass report, and each gap fixed |
| **MIR-2** | 4710 | STANDARD | 1 | Audit | The neutral Shape, and an admin screen: status, objects to include, Sync, Delete | The screen on dev_up |
| **MIR-3** | 4711 | HIGH | 2 | Audit | The Salesforce mapping plan on the CRX-2 engine | A dry run and an approved plan, with Undo |

**Rung 1 order.** MIR-1a, MIR-1b, MIR-2, MIR-12, MIR-4. Then MIR-1c and
MIR-3.

### 7.1 Done when, MIR-1a

| # | Done when | Fence |
|---|---|---|
| SA1 | A host off the API-11 rule sends no request. A redirect, http and a port other than 443 are refused | `tests/unit/test_crm_source_salesforce.py` (new) |
| SA2 | A describe double with a denied, a suffix-excluded, a refused and a normal object gives the right list, and each skip has a code | The same file |
| SA3 | A keyset read of 3 pages, with equal timestamps on a page edge, returns each record once. It resumes from a stored cursor | The same file |
| SA4 | A field or object name off the shape never reaches a query text | The same file |
| SA5 | No error, log line or repr holds a token, a secret or a record value | The same file (sentinels) |
| SA6 | The guard keeps 64 KiB for every other caller, and refuses a cap past the ceiling | `tests/unit/test_outbound_guard_cap.py` (new) |
| SA7 | The adapter raises BudgetExhausted before the call that passes its budget, and when `Sforce-Limit-Info` shows less than 20 percent left | `tests/unit/test_crm_source_salesforce.py` |
| SA8 | Every guard call in `crm_sources/salesforce/` is a GET (a scan). The adapter follows no URL of an answer | The same file |
| SA9 | A 401 calls `refresh` once and retries once. A second 401 stops with `session_invalid`. `REQUEST_LIMIT_EXCEEDED` and `API_DISABLED_FOR_ORG` stop the run and are never a skip of an object | The same file |
| SA10 | A filter on the `httpx` logger replaces each `q=` value with `[redacted]`. A sentinel field name and a sentinel Id never reach a log line | The same file |

A Salesforce error keeps only `errorCode`, matched to `[A-Z_]{1,60}`. It never
keeps `message`.

### 7.2 Done when, MIR-1b

| # | Done when | Fence |
|---|---|---|
| SB1 | A full run over the double writes each object's records and field definitions, with counts in the status | `tests/unit/test_salesforce_mirror_r8.py` (new, R8) |
| SB2 | A second run writes nothing new. A stopped run resumes with no gap and no repeat | The same file |
| SB3 | Org B reads, starts and deletes nothing of org A (RLS) | The same file |
| SB4 | A second start answers 409. A stale heartbeat is taken over | The same file |
| SB5 | The budget stops the run before the call that passes it | The same file |
| SB6 | With either flag off, each route answers 404. A member with no `integrations:manage` is refused | The same file |
| SB7 | With Salesforce rows in the store, each item of this closed list answers as it did without them: the seven paths of §4.8, `routes/crm/modules.py` `mirrored_modules`, and the CRM chat tools. A test runs once for each item. The Zoho CRM tests stay green | The same file, and the existing CRM tests |
| SB8 | The delete route removes only the Salesforce rows of the org | The same file |
| SB9 | The start over, the has-records check, the setup change and the cutover list act as the table of §4.8 says. A setup change to no mode, during a Salesforce run too, deletes no Salesforce row or cursor | The same file |

**Verify MIR-1.**

```text
export METORITE_SCRATCH_SLOT=6 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1800 uv run pytest -p no:xdist -rs tests/unit/test_crm_source_salesforce.py tests/unit/test_salesforce_mirror_r8.py tests/unit/test_outbound_guard_cap.py tests/unit/test_mcp_oauth_guard.py tests/unit/test_email_webhook_guard.py tests/unit/test_crm_sources_no_global_creds.py tests/unit/test_crm_upsert_from_source_fence.py tests/unit/test_crm_mirror_readonly.py
```

The R8 files must show no skip.

### 7.3 Done when, MIR-1c

The incremental read already works through the keyset cursor of MIR-1b. MIR-1c
adds the schedule, the delete feed and the id walk. It adds no table and no
migration: migration 525 gives `ext_seen_at`.

| # | Done when | Fence |
|---|---|---|
| SC1 | A lifespan loop in the idiom of `crm_sync/scheduler.py` and `kb_sync/scheduler.py` starts and stops in `main.py`, beside `start_crm_mirror_sync`. It ticks every 60 s. It does not join the Zoho loop. The loop always starts, so a SIGHUP reload applies. With the flag empty, a tick makes no DB call and no HTTP call | `tests/unit/test_salesforce_mirror_r8.py` |
| SC2 | A tick takes the org ids from the flag. Only for `*` it calls `scheduler._organization_ids()`. An org is due only when `mirror_allowed` and `API_CONNECTIONS_ORGS` hold it, it has a connected row, its budget is not spent, and its last `finished_at` is at least the interval old. The interval is `max(15 min, ceil(last_calls*86400/allowance))`, capped at 6 h | The same file |
| SC3 | A tick goes through `start()`, so `claim()` on `salesforce:lock` and `MAX_RUNS` apply. Two ticks at the same moment make one run | The same file |
| SC4 | A row with a new `SystemModstamp` in the double reaches the mirror at the next tick. No other row is written again | The same file |
| SC5 | After `list_changed`, each object runs `list_deleted` from the `del_since` and `del_after` of its `salesforce:obj:` state, and deletes through `delete_module_records_from_source(..., org=)`. `no_delete_feed` does not skip the object | The same file |
| SC6 | The adapter gets `list_ids(entity, cursor)`: `SELECT Id ... ORDER BY Id`, 2000 rows a page, with `IsDeleted = false` on queryAll objects. The walk runs once in 24 h for each object and resumes from its own state keys. It reads `count_records` at its start. Each page stamps `ext_seen_at` through `mark_module_records_seen_from_source`. After a complete walk, a row goes only when two walks missed it, by the rule of `engine._drop_stale`. It refuses with `count_unknown`, `empty_walk`, `short_walk` and `large_delete` (more than 20% of more than 10 rows), with the constants imported, and `engine.py` is not edited. Walk calls count in `salesforce:budget`, and a spent budget pauses the walk | `tests/unit/test_crm_source_salesforce.py` and the R8 file |
| SC7 | The double gets `Org.delete(id)` (IsDeleted true) and `Org.purge(id)` (the row goes). With a tick, a soft delete leaves the mirror. A purge leaves after two complete walks. Each guard refuses its case | The same files |
| SC8 | With only org A in the flag, org B gets no call and no write | The R8 file |

R5: the org comes from the flag or the RLS-exempt org list, never from a
request. Each step binds `tenant_session(org)`. R8: SC2 to SC8 run against a real
database, with no skip. The verify command of MIR-1 holds, with
`tests/unit/test_db_engine_seam.py` added. OWNER-GATE: no value in
`SALESFORCE_MIRROR_ORGS` on any box, no live Salesforce call, and no Salesforce
credential read or written.

## 8. Owner acts and open points

- **The flip** of `SALESFORCE_MIRROR_ORGS` is an owner act. MIR-1b adds the flag
  in three files: the field `salesforce_mirror_orgs` and `OWNER_ONLY_FLAGS` of
  `packages/acb_common/acb_common/flag_registry.py`, the name beside
  `API_CONNECTIONS_ORGS` in `packages/acb_common/acb_common/env_guard.py`, and
  `work_plan.md` §6 D4.
- **MIR-Q6, who reads the copy.** §4.7 gives the grant of the connection. A wider
  read (a sharing setting for the CRM team) is an owner decision after the demo.
- **The Salesforce edition.** The API needs Enterprise, Unlimited, Performance or
  Developer Edition, or Professional with the API add-on (research, claimed).
