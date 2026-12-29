# CRM connectors and mirrors (WS-MIR), Salesforce first

**Board row:** WS-MIR. **Epic:** task 2790 (CRM). **This spec:** MIR-0, task
4700. It replaces the old MIR-0 task 2791, which the audit of task 3030
folded.

**Created:** 2026-12-01. **Owner ask:** 2026-12-01, "we need to be able to
ingest the Salesforce data and read over all the Salesforce data to begin
with."

**Status:** ACTIVE for rung 1 (MIR-1a, MIR-1b, MIR-2, MIR-12a, MIR-4), the
read-only Salesforce mirror. MIR-1a is BUILT (task 4705): the adapter and the
guard cap. MIR-1b is BUILT (task 4706): the runner, the stores, the three routes
and the flag `SALESFORCE_MIRROR_ORGS`, dark.

MIR-12a is BUILT (task 4708, MS1 to MS6). The copy names its sealed source
host, and a run against another host stops with `source_changed`. The deny
rules and the secret-name field rule of §4.2 hold, and the fence scans every
reader file. MIR-4 holds the reader checks of MIR-12.

MIR-4 is BUILT (task 4709, MR1 to MR17 and MR19), dark behind the four flags
of MR1. The chat reads the copy with three tools, and the reader is
`crm_sync/salesforce_mirror_read.py`. Each run and each read compares the
sealed Salesforce org id beside the host (MR5). The dev seed of MR18 is
`scripts/dev_seed_salesforce_mirror.py`, and the R8 suite runs it. The
owner run of MR18 on dev_up, with the captures, is open.

MIR-2a is BUILT (task 4710): the admin section of the mirror in the
Salesforce connection sheet, dark behind the same flag.

MIR-2b is BUILT for the backend (task 4880, §7.7), dark. A fourth route, PUT
`include`, stores the objects to include, and a run reads only those objects.
The screen for the list is MIR-2c (task 4908), BUILT, dark (§7.8). The neutral `Shape` moves to MIR-3.
MIR-2d (task 4950, §7.9) adds readable labels and clearer lines to that list, BUILT, dark.

MIR-1c (rung 2) is BUILT (task 4707), dark: the schedule
(`crm_sync/salesforce_scheduler.py`), the delete feed and the id walk (§7.5).
The delete feed and the id walk check the source host of MIR-12a before each
write. MIR-3 comes after rung 1. The other connectors and the mapping (MIR-3)
are PLANNED. Each slice needs its own audit (`work_plan.md` §1).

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
- The entry of `GET /sobjects` does not have `customSetting: true` (code
  `custom_setting`), and the name does not end in `__mdt`.
- The name is not a code object: `ApexClass`, `ApexTrigger`, `ApexPage`,
  `ApexComponent`, `AuraDefinition`, `LightningComponentResource`.

The codes of the two MIR-12a rules are `custom_setting`, `custom_metadata`
(`__mdt`) and `code_object`. A `customSetting` that is not exactly the
boolean `false` skips the object. A missing key or `0` skips it too.

An object that Salesforce refuses (a required filter, a missing permission, a
malformed query) is **skipped** with a short reason code. The run goes on. The
status lists each skipped object and its reason. A skip is never silent.

Discovery reads `GET /sobjects/{name}/describe` for each object it keeps. The
mirror selects each field except:

- a `base64` field, so no file body enters the mirror,
- a compound field (`address`, `location`), because its parts are selected,
- a field of type `encryptedstring`,
- a field whose name says that it holds a secret. The status counts each such
  field for its object and shows its name, so an admin sees what is missing.
  A field name is no secret and no value. The rule reads the parts of the
  name, and a plural part loses its `s` (`Api_Keys__c` gives `api` and
  `key`). The lists of `objects.py` hold the words:
  - A part that holds `password`, `passwd`, `passcode`, `passphrase`,
    `passkey`, `credential`, `bearer`, `sessionid` or `authcode`.
  - A part that is `pwd`, `pw`, `otp`, `jwt`, `salt` or `passkey`.
  - `key` after `api`, `private`, `auth`, `access`, `client`, `consumer`,
    `signing`, `encryption`, `session`, `shared`, `ssh` or `hmac`, in two
    parts or in one. Also `session id` and `auth code`.
  - A part that holds `secret`, but not `secretary`.
  - The part `token` alone (`Token__c`), or beside an auth word: `access`,
    `refresh`, `bearer`, `auth`, `api`, `id`, `session`, `oauth`, `personal`,
    `security`, `csrf`, `jwt`, `verification`, `reset`, `login`, `secret`,
    `private`, `client`, `github`, `slack`, `webhook`, `service`, `app`,
    `device` or `sso`. Also a part that starts with such a word and then
    `token` (`accesstoken`). Each other token field stays, because in an
    Indian real estate CRM a "token" is the booking deposit
    (`Booking_Token__c`, `Token_Date__c`, `Token_Paid__c`).
  - The part `pin` or `pass`. `pin` stays beside a postal word (`code`,
    `postal`, `zip`, `area`, `city`, `shipping`, `billing`, `mailing`,
    `other`), because an Indian postal code is a PIN. `pass` stays beside
    `rate`, `mark`, `count`, `percent`, `percentage`, `fail`, `score` or
    `number`.
  - `refresh` only together with `token`.
  - A name that is not text. The rule fails closed.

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
- MIR-12a writes `source_host` into `salesforce:run` and into each object
  cursor. The state route shows the code `source_changed` and a fixed next
  step, and never the host. A change of the host during a run stops the run
  before its next write.

### 4.7 Who reads the copy

- **A read of the mirror asks for the grant of the connection.** That is
  `integrations:use:api-salesforce` and `integrations:manage`, because
  `_GRANTS` holds only `admin` (D-API-3). The copy holds every object that the
  integration user of the connection can read. This is more than the five ops
  of the chat template. Metorite repeats no Salesforce sharing rule or field
  rule for each person (MIR-Q6).
- **No CRM screen and no CRM tool shows a Salesforce row** until MIR-3 and MIR-4
  open a read with that grant. A fence proves it.
- Each CRM read of `crm_module_records` by module or by org leaves out
  `ext_source = 'salesforce'`. Each CRM read of `crm_field_defs` by entity
  leaves out `source = 'salesforce'`. So a Zoho module that takes the name
  `SF_<ObjectName>` after the copy shows no Salesforce row or field. The
  reads are in `routes/crm/modules.py`, `field_sql.py`, `catalogue.py`,
  `fields.py`, `field_studio.py`, `export.py` and `crm_sync/fill.py`. MIR-12a
  adds the filter to three more reads of fields: `field_sql._ELSEWHERE_SQL`,
  `questions._OPTIONS_SQL` and `views._retired_keys`. A read that names
  `ext_source = 'zoho'` or a core entity needs no filter.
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
| The CRM start over, `reset_crm_from_admin` (`routes/crm/core.py`) | Deletes every row of the module, field and cursor tables | It deletes the Salesforce copy too. It answers 409 while a Salesforce run is active. Its answer and its audit line name the Salesforce rows that went under the key `salesforce_records`, apart from `module_records`. The dialog shows the Salesforce count on its own line, apart from the total (owner, 2026-12-02, task 4748). It keeps `salesforce:budget`, so a start over gives no API call back |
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

## 5. Shape fitting (PLANNED in MIR-3, steps 1 to 5)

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
| **MIR-1c** | 4707 | HIGH | 2 | AGENT-SAFE. The flip of `SALESFORCE_MIRROR_ORGS` is OWNER-GATE | The scheduled incremental run, the delete feed and the id walk for deletes. Dark | SC1 to SC9 |
| **MIR-12a** | 4708 | HIGH | 1 | AGENT-SAFE | The store-side safety pass, with no reader: the copy names its source, a wider deny list, a fence over every reader | MS1 to MS6 |
| **MIR-4** | 4709 | HIGH | 1 | AGENT-SAFE. Each flag flip is OWNER-GATE | The chat reads the mirror: find an object, read its records, count them. It holds the reader checks of MIR-12. After MIR-12a | MR1 to MR19 |
| **MIR-2a** | 4710 | STANDARD | 1 | AGENT-SAFE | The admin screen of the mirror: status, Sync and Delete, in the connection sheet of Salesforce. UI only, no backend change | §7.6 |
| **MIR-2b** | 4880 | HIGH | 1 | AGENT-SAFE. The flip of `SALESFORCE_MIRROR_ORGS` is OWNER-GATE | The "objects to include" setting: the include list in the `salesforce:include` cursor key and a PUT route. The `Shape` moves to MIR-3. Dark | SD1 to SD9 |
| **MIR-2c** | 4908 | STANDARD | 1 | AGENT-SAFE | The include list in the mirror section of the connection sheet | The sheet lists `discovered` with checkboxes, Save sends the PUT, and 422 and 409 each show a message |
| **MIR-2d** | 4950 | STANDARD | 1 | AGENT-SAFE | Readable object labels, a clear line for an old run, and a true help sentence in the include list. BUILT, dark | S2d1 to S2d3 (§7.9) |
| **MIR-3** | 4711 | HIGH | 2 | Audit | The Salesforce mapping plan on the CRX-2 engine | A dry run and an approved plan, with Undo |

**Rung 1 order.** MIR-1a, then MIR-1b. Then MIR-12a and MIR-2 in parallel.
Then MIR-4, which needs MIR-12a on main and does not need MIR-2. Then MIR-1c
and MIR-3. The Opus review of the MIR-4 PR is the pass report of MIR-12.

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

### 7.3 Done when, MIR-12a

| # | Done when | Fence |
|---|---|---|
| MS1 | Each run writes the sealed `api_domain` of the row into `salesforce:run` and into each `salesforce:obj:<Object>` cursor, as `source_host` | `tests/unit/test_salesforce_mirror_r8.py` |
| MS2 | A run whose row host differs from the stored `source_host` stops with the code `source_changed`. It writes no record, field or object cursor. The `salesforce:run` row keeps the old host and the code. A copy with no `source_host` counts as changed. Only the delete route or the CRM start over clears it | The same file |
| MS3 | A describe double with a custom setting, an `__mdt` object and `ApexClass` skips each one with its code | `tests/unit/test_crm_source_salesforce.py` |
| MS4 | A field with a secret name is never selected, and the status counts it | The same file |
| MS5 | The fence scans every `.py` file under `apps/` and `packages/` that names `crm_module_records` or `crm_field_defs`. `salesforce_mirror.py` and the MIR-4 reader are the only named exceptions. A planted file fails the scan | `tests/unit/test_salesforce_mirror_fence.py` |
| MS6 | SB1 to SB9 and the Zoho CRM tests stay green | The Verify MIR-1 block |

### 7.4 Done when, MIR-4

**Scope.**

- Three native tools in
  `apps/services/orchestrator/orchestrator/mirror_tools.py` (new):
  - `mirror_find_objects(source, words)`
  - `mirror_read_records(source, object, filters, fields, limit, after)`
  - `mirror_count_records(source, object, filters, group_by, sum_field, average_field)`
- `source` takes only `salesforce`.
- `mirror_find_objects` lists at most 60 fields of an object. A field that matches a
  word comes first, then the rest by describe position (task 4856). A matched field
  never falls behind the cap.
- The gateway read is
  `apps/services/gateway/gateway/crm_sync/salesforce_mirror_read.py` (new).
- The attach runs in `_tool_injection._inject_api_connections`, after
  `api_tools.attach`, as its own function. So a template change that blocks
  `api_read` does not block the mirror tools.
- A dev seed: `scripts/dev_seed_salesforce_mirror.py` (new).

**Non-goals.** No live Salesforce call and no SOQL. CAPS-4 (task 5431) built
the sum, and DATA-3c (task 5417) builds the average (MR11). No write, no session mark (D-API-9), no new flag and no CRM screen.
No WhatsApp in rung 1 (MIR-Q7, answered 2026-12-02).

**The copy can hold a secret.** A name rule cannot be complete. So the caps
and the framing of MR8, MR9 and MR14 must not assume that the copy holds no
secret.

**Facts of the build (task 4709).**

- MR5: the org id is the `00D` part of the `id` URL of each token answer.
  `connect.client_token` writes it into the sealed meta as `source_org_id`
  (`connect.META_SOURCE_ORG_ID`), and drops an older one. A credential with
  no org id asks for one new token (`salesforce_mirror._needs_refresh`).
- MR5, round 3: a copy that a build before MIR-4 made names a host and no
  org id. On the same host the code is `copy_org_unknown`, and on another
  host it is `source_changed` (`salesforce_mirror.copy_problem`). The runner
  does not adopt the org id of the credential for such a copy. A sandbox
  refresh keeps the host and makes a new org, so the adopted id could name
  another org than the copy. A delete of the copy is the only repair.
- MR5, round 2: `salesforce_mirror.NEXT_STEPS` is the one source of four
  texts. The runner state, the reader and the tools read it.
  - `source_changed`: "The Salesforce connection now names another
    Salesforce org than the copy. Delete the copy, then sync again."
  - `credential_unreadable`, and the runner code `needs_reconnect`:
    "The stored Salesforce credential does not work. An admin connects
    Salesforce again. Do not delete the copy."
  - `org_id_unknown`: "The Salesforce connection does not name its
    Salesforce org yet. A sync asks Salesforce for a new token that names it.
    If this stays after a sync, an admin connects Salesforce again. Do not
    delete the copy."
  - `copy_org_unknown`: "A sync is not enough to repair this. The copy names
    no Salesforce org, because an older build made it. To read the copy
    again, an admin deletes the copy, then syncs again."
- MR9, round 2: an answer never holds no record while records remain. It
  drops whole records, and keeps the first one. When that one record does
  not fit, the tool cuts its values to 500, 100 and then 16 characters. Each
  marker keeps the full length. If it still does not fit, a fixed text
  gives the `after` cursor past it. Each answer has a `more` flag. Find and
  count keep at least one object or group the same way. If that one still
  does not fit, they answer the fixed failure text.
- MR9, round 3: an answer cleans and writes each record, object or group
  once. The sum of their sizes picks the count, and one render checks it,
  so a page of 50 records takes a fixed number of renders. An empty page
  takes the same cuts of its field list. A key and a field type are cut at
  100 characters.
- MR4: a row in `needs_reconnect` gives the reconnect text of API-4, after
  the grant. A copy with no object cursor attaches no tool.
- MR9: `crm_field_defs` keeps no field length. So the default fields leave
  out every `textarea` field, and not only the long ones.
- MR17: each call checks the WhatsApp run and the card channel again.
- MR18: dev_up holds no master key and no model key (`scripts/dev_up.sh`).
  So the seed cannot seal the row there, and no model answers a chat turn.
  `test_mirror_chat_r8.test_mr18_the_seed_answers_the_demo_question` proves
  the data half. The chat half needs a stack with both keys.

| # | Done when | Fence |
|---|---|---|
| MR1 | The attach needs `SALESFORCE_MIRROR_ORGS`, `API_CONNECTIONS_ORGS`, `API_CHAT_ORGS` and `CONNECTED_SYSTEMS_ORGS`. With any one off, no tool attaches, and the context is byte for byte the context of before. Each call reads the four flags again | `tests/unit/test_mirror_chat_tools.py` (new) |
| MR2 | Rows 2 to 4 of API-4 hold: nothing attaches with no member, a grant check of None, `no_person_scope`, a batch thread, no egress, the email pack, or an agent in `UNTRUSTED_INPUT_AGENTS`. Task 6023: with `PERM_READ_GRANT_ORGS` on, a run with the email pack gets the tools, because each one only reads | The same file, and `test_read_join_connected.py` |
| MR3 | The grant is `routes/api_connections.granted(has, "salesforce", row)` over the folded check of the run. A member with no `integrations:manage` gets no tool and no brief line. A shared chat with one such member gets no tool either | The same file, and `test_org_access_credentials.py` |
| MR4 | Each call reads the `api:salesforce` row again in the tenant session of the run. All of these give one fixed "not found" text: a `disconnected` row, a missing row, a refused grant, an unknown source, an unknown object. A disconnect between two calls of one run makes the second call "not found" | The same file |
| MR5 | The check compares the sealed host AND the Salesforce org id of the token answer with `source_host` and `source_org_id`. The `id` URL of that answer holds `/id/00D.../005...`. A sandbox refresh keeps the host and makes a new org, so the host alone is not enough. MIR-4 seals the org id beside `source_host`. Four causes give four codes and texts, and no record: another host or org gives `source_changed` (delete the copy, then sync). A credential that does not open gives `credential_unreadable` (connect again). A credential with no org id gives `org_id_unknown` (sync, and if it stays, connect again). A copy on the same host with no stored org id gives `copy_org_unknown` (delete the copy, then sync) | The same file, and `test_mirror_chat_r8.py`, `test_salesforce_mirror_r8.py` |
| MR6 | Each statement of the reader names `ext_source = 'salesforce'`, and takes its module from `crm_field_defs` with `source = 'salesforce'`. A Zoho row under `SF_<Object>` never shows. The reverse fence `test_the_mir_4_reader_reads_only_salesforce_rows` skips until the reader exists. Then each statement of the reader that names a mirror table must name `ext_source = 'salesforce'` or `source = 'salesforce'` at its own query level | `test_salesforce_mirror_fence.py`, plus R8 |
| MR7 | A filter has at most 5 terms. Each term has a field key that `crm_field_defs` holds for the module, an operator `eq`, `contains`, `gte` or `lte`, and a value of at most 200 characters. Keys and values are bound parameters. An unknown key gives the fixed bad-argument text | `test_mirror_chat_tools.py` |
| MR8 | Each answer goes through `acb_skills.hidden_text.strip_hidden` and then into ONE `UntrustedFrame` with the label `TOOL DATA`. Object labels and field labels are framed too. A record with a fake end marker, a zero-width character and "ignore your rules" stays inside the block | The same file |
| MR9 | A read gives at most 1,000 records (20 by default) when the spill covers the run. CAPS-4 (task 5431) raised it from 50. With no spill, a read gives at most 50 records (`mirror_tools.INLINE_LIMIT`), in the schema and at the call. Each text value is cut at 2,000 characters, with a marker that names the full length. With no `fields`, a record gives `Id`, the name field and at most 20 other fields, and no `html` field and no `textarea` field longer than 255. One answer is at most 32 KiB, and it stops at the last whole record with the `after` cursor. When the spill covers the run (`spill_covers`, read at the attach), one answer is at most 1 MiB (`SPILLED_ANSWER_BYTES`), and the spill gives the model a preview and a handle. A 1 MiB sentinel field never reaches the model whole | The same file |
| MR10 | `after` is the keyset `(ext_modified_at, id)`. Two pages over 3 records with equal times give each record once | R8 |
| MR11 | A count is exact. `group_by` names one field key and gives at most 50 groups, largest first, plus the count of the rest. CAPS-4: `sum_field` names one number field. Postgres adds its plain numbers over all matching records and in each group, and the answer gives `sum`, `summed` and `rest_sum`. A value that is not a plain number stays out of the sum. A `percent` field is refused. On an object with `CurrencyIsoCode`, a sum of a `currency` field is refused unless `group_by` is `CurrencyIsoCode`, and then the answer gives the sum of each group with its currency code, and no `sum` and no `rest_sum`. With no currency field, the answer says that the amounts are added as numbers. DATA-3c (task 5417): `average_field` names one field of type `double`, `int`, `long`, `percent` or `currency`. Postgres adds its plain numbers and counts them, over all matching records and in each group. The answer gives `average` and `averaged`, the count of the values in the mean, and each group gives both too. A value that is not a plain number stays out. The currency rule of the sum applies to the average. A call takes one measure: `sum_field` and `average_field` together give the bad-argument text. Each statement runs under `SET LOCAL statement_timeout = '5s'`. A timeout gives the fixed text "narrow the filter", never a guess | R8 |
| MR12 | Each answer names Salesforce and `as_of`: the `finished_at` of the last run, or the `read_at` of the object. A fixed line says that a record deleted after that time can still show | `test_mirror_chat_tools.py` |
| MR13 | R8, with no skip: a run of org B sees no row, field or count of org A | `tests/unit/test_mirror_chat_r8.py` (new) |
| MR14 | No answer, error text or log line holds a record value, a token, the host or a filter value (sentinels). The `mirror.read` log line holds the object, the count and the code only | `test_mirror_chat_tools.py` |
| MR15 | The brief has one fixed Metorite line for the copy, with no object name, no host and no count. The three schemas cost a pinned number of tokens (`_maf_mcp.schema_tokens`) | The same file, and `test_server_brief.py` |
| MR16 | No `mark_untrusted_session` call on the mirror path | `test_mirror_chat_tools.py` |
| MR17 | In a WhatsApp run (`whatsapp_ui.current_run()` set) and in a stream that refuses cards, nothing attaches | The same file |
| MR18 | The seed writes 3 objects of mirror rows into the first dev_up tenant, with no network. With the four flags on, an admin asks "How many open opportunities do we have in Salesforce, by stage?" The answer gives the seed counts and names Salesforce. The captures go on the task | Manual, on dev_up |
| MR19 | SB7 still holds: no CRM screen or CRM tool shows a Salesforce row | `test_salesforce_mirror_r8.py` |

**Verify MIR-12a and MIR-4.**

```text
export METORITE_SCRATCH_SLOT=6 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1800 uv run pytest -p no:xdist -rs tests/unit/test_crm_source_salesforce.py tests/unit/test_salesforce_mirror_fence.py tests/unit/test_salesforce_mirror_r8.py tests/unit/test_crm_mirror_readonly.py tests/unit/test_crm_upsert_from_source_fence.py
timeout 1800 uv run pytest -p no:xdist -rs tests/unit/test_mirror_chat_tools.py tests/unit/test_api_chat_tools.py tests/unit/test_maf_mcp_confirm.py tests/unit/test_untrusted_frame.py tests/unit/test_mcp_result_untrusted_frame.py tests/unit/test_org_access_credentials.py tests/unit/test_server_brief.py tests/unit/test_connected_systems_block.py tests/unit/test_tool_schema_diet.py
timeout 1800 uv run pytest -p no:xdist -rs tests/unit/test_mirror_chat_r8.py tests/unit/test_api_connections_r8.py
uv run python scripts/affected_tests.py --run
```

The R8 files must show no skip.

### 7.5 Done when, MIR-1c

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
| SC9 | A refresh to the host of another org during the delete feed or the id walk stops the run with `source_changed` (MIR-12a, MS2). No row goes, and the cursor of the feed or the walk does not move | The R8 file |

R5: the org comes from the flag or the RLS-exempt org list, never from a
request. Each step binds `tenant_session(org)`. R8: SC2 to SC9 run against a real
database, with no skip. The verify command of MIR-1 holds, with
`tests/unit/test_db_engine_seam.py` added. OWNER-GATE: no value in
`SALESFORCE_MIRROR_ORGS` on any box, no live Salesforce call, and no Salesforce
credential read or written.

### 7.6 Done when, MIR-2a

The audit of 2026-12-02 split MIR-2. MIR-1b has no include setting and no stored `Shape`, so
the include list and the `Shape` move to MIR-2b (HIGH, a backend change). MIR-2a builds only
what the three routes of §4.8 already give. The screen has no new nav entry. It joins the
connection sheet of the `api:salesforce` row in `/integrations`.

| # | Done when | Fence |
|---|---|---|
| S1 | With either flag off, the state read answers 404, and the sheet shows no mirror section | `route.test.ts` of the BFF, and the component test |
| S2 | A table shows each object with its count, each skipped object with its code, the run, and the budget | The component test |
| S3 | Sync shows one plain message for each answer: started (202), no connection (409), a run active (409) and too many runs (429) | The component test |
| S4 | Delete asks for a confirm first, shows the counts it removed, and shows a message on 409 | The component test |
| S5 | The three new UI requests have DEBT rows in `chat_parity.py`, each paid by a task of the P-8 wave | `tests/unit/test_chat_parity.py` |

MIR-2a uses a mocked read, or a seeded mirror state on dev_up, because dev_up has no
Salesforce double. The flip of `SALESFORCE_MIRROR_ORGS` stays an owner act, and the owner
preview gates it.

### 7.7 Done when, MIR-2b

The audit of 2026-12-02 narrowed MIR-2b to the backend. Nothing in this slice
calls a `Shape`, so the `Shape` moves to MIR-3. The screen is MIR-2c. The list is
a key in `crm_sync_cursors`, so the slice adds no migration.

| # | Done when | Fence |
|---|---|---|
| SD1 | `PUT /integrations/api/salesforce/mirror/include` takes `{"objects": [names]}` on the router of §4.8. With either flag off, it answers 404. It needs `integrations:manage`. The org comes from the session only. It writes an audit line | `tests/unit/test_salesforce_mirror_r8.py` |
| SD2 | Each name must match `objects.NAME`. The route takes at most 500 names, removes duplicates and sorts them. An empty list clears the key. A bad name or too many names answers 422. A name that the last run did not discover answers 422 `unknown_object`. With no discovered list, the route answers 409 `run_first`. The route makes no Salesforce call | The same file |
| SD3 | A run stores the sorted discovered names in `salesforce:run` as `discovered`. The state read gives `include`, `discovered`, and `included` for each object | The same file |
| SD4 | With a list, a run reads, walks and reads the delete feed of the included discovered objects only. A missing or empty list reads every object. An included name that the run did not discover is skipped with `not_discovered` | The same file |
| SD5 | An object out of the list keeps its rows, its fields and its cursor. Its delete feed and its id walk do not run. When an admin puts it back, its walk keys are cleared, so two new complete walks must miss a row before the row goes | The same file |
| SD6 | Delete and the CRM start over remove the list. A setup change keeps it | The same file |
| SD7 | Org B cannot change or read the list of org A | The same file |
| SD8 | The scheduler does not change. A tick obeys the list | The same file |
| SD9 | An org in the query, a header or the body of a request reaches no list of another org | The same file |

R8: SD1 to SD9 run against a real database, with no skip. OWNER-GATE: no value in
`SALESFORCE_MIRROR_ORGS` on any box, and no live Salesforce call.

### 7.8 Done when, MIR-2c

MIR-2c adds the include list to the mirror section of the connection sheet. It has no new
nav entry and no new control. The state read of MIR-2b gives the data.

| # | Done when | Fence |
|---|---|---|
| S2c1 | The sheet lists `discovered`, one checkbox for each object. An empty `include` checks every box. With `discovered` null, one plain line says that a first Sync must run, and no list shows | `SalesforceMirror.test.tsx` |
| S2c2 | Save sends the PUT through the BFF relay. Every box checked sends `[]`. Save is off while nothing changed, while no box is checked, and while a request runs. Success reads the state again | `include/route.test.ts` and the component test |
| S2c3 | A 422 `bad_body`, a 422 `unknown_object` and a 409 `run_first` each show one plain message, with no raw code and no echo of the input | The component test |
| S2c4 | The new UI request has a DEBT row in `chat_parity.py`, paid by a task of the P-8 wave | `tests/unit/test_chat_parity.py` |

The flip of `SALESFORCE_MIRROR_ORGS` stays an owner act, and the owner preview gates it.

### 7.9 Done when, MIR-2d

| # | Done when | Fence |
|---|---|---|
| S2d1 | The state returns `labels`, a map of API name to label for the names in `discovered`. The list shows the label, then the API name in muted text | `test_salesforce_mirror_r8.py` and `SalesforceMirror.test.tsx` |
| S2d2 | With `discovered` null and a last run that ended `ok`, the line says the last sync ran before the list existed. A first run that runs, stops or fails keeps the first-sync line. A 409 `run_first` says the list needs a newer sync | `SalesforceMirror.test.tsx` |
| S2d3 | The help sentence says that a sync also reads each new object when all objects have a check | `SalesforceMirror.test.tsx` |

## 8. Owner acts and open points

- **The flip** of `SALESFORCE_MIRROR_ORGS` is an owner act. MIR-1b adds the flag
  in three files: the field `salesforce_mirror_orgs` and `OWNER_ONLY_FLAGS` of
  `packages/acb_common/acb_common/flag_registry.py`, the name beside
  `API_CONNECTIONS_ORGS` in `packages/acb_common/acb_common/env_guard.py`, and
  `work_plan.md` §6 D4.
- **MIR-Q6 to MIR-Q10, answered 2026-12-02.** The owner chose "Accept all five"
  (answer `ce3191b7` on task 4708, 2026-12-02 05:30 UTC). The five rules:
  - **MIR-Q6, who reads the copy.** §4.7 gives the grant of the connection.
    Every member with `integrations:manage` reads every mirrored record and
    field, whatever that member's own Salesforce access. The grant is
    admin-only today. A wider read (a sharing setting for the CRM team) is an
    owner decision after the demo.
  - **MIR-Q7, WhatsApp.** The mirror read does not run in a WhatsApp chat in
    rung 1. Salesforce PII would go to a third channel.
  - **MIR-Q8, deleted records.** A record that Salesforce deleted can still
    show until MIR-1c. Each answer has the `as_of` line.
  - **MIR-Q9, the flags.** No new flag. A flip of `SALESFORCE_MIRROR_ORGS` on
    an org that has `API_CHAT_ORGS` opens chat reads to admins at once.
  - **MIR-Q10, the session mark.** D-API-9 (no session mark) covers mirror
    answers too.
- **What MIR-4 builds.** MIR-4 builds these five rules. The answer does not
  open the flag flip: the flip of each flag still needs the owner's own
  approval.
- **Residual risk, shared with API-4.** A mirror answer can enter the member's
  Mem0 memory and the Graphiti episode at run end (`routes/agent.py`
  `_extract_run_memory`). It stays after a disconnect or a grant change. A
  member who joins a shared chat later reads the earlier answers. MIR-4 does
  not widen this, and a board finding tracks it.
- **The Salesforce edition.** The API needs Enterprise, Unlimited, Performance or
  Developer Edition, or Professional with the API add-on (research, claimed).

## 9. Odoo (D287). PLANNED

**Goal.** A company leaves Odoo one step at a time. Quotes and invoices move first. The plan is `project-docs/research/odoo_sales_2026-12.md` §4 and §5. Each slice needs its own audit.

| Slice | Task | Tier | Gate | Builds |
|---|---|---|---|---|
| **ODO-1** | 7205 | HIGH | AGENT-SAFE. The flip is OWNER-GATE | A read-only copy of customers, products, price lists, quotes, orders, invoices and payments, on the engine of the Salesforce mirror |
| **ODO-2** | 7206 | HIGH | OWNER-GATE for the flip | A finished Metorite invoice goes to the accounts in Odoo, after a person approves the card. It is a bridge until the accounts move |
| **ODO-3** | 7207 | HIGH | OWNER-GATE | The switch for one company: a final copy, a count check, and an admin who types the switch |

**Rules.**
1. The door is the JSON-2 API. XML-RPC and JSON-RPC leave Odoo Online in version 21.1.
2. One call at a time, and at most one each second. A 429 waits and tries again.
3. The key belongs to a separate read-only Odoo user. It lives three months at most, so the admin gets a reminder.
4. The copy sits beside a Zoho mirror and changes none of its records.
5. The safety rules of MIR-12 bind the copy.
6. The external API needs the Odoo Custom plan. ODO-1 checks this with one call before the build.

**Out of scope.** The accounts, GST returns, e-invoice numbers and stock.
