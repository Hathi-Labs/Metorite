# API connections: any outside API that a company connects, usable in the chat

**Status: ACTIVE (owner in chat, 2026-11-19, D228). The owner accepted
D-API-1 to D-API-9 as recommended, on task 3562 (answer `97b5d6ce`).**

- **API-1 is built (task 3787).** The template grammar, the validator, the
  one builder and the Zoho Books template. It declares the flag
  `API_CONNECTIONS_ORGS`. Production holds `*` (owner, 2026-12-01).
- **API-2 is built dark (task 3788).** The connect flow of Zoho Books (§2.11).
- **API-3 is built dark (task 3789).** The four gateway routes of §2.3 in
  `routes/api_connections.py`, behind `API_CONNECTIONS_ORGS`. The write route
  refuses every call. §2.3a holds its decisions. No live call ran with a real
  credential.
- **API-5 is built dark (task 3791).** The connector row of Zoho Books, "Connect an API", the pick sheet, the result card and the used-by line (§2.12). It also closes gaps 1, 3 and 4 of §2.11.
- **API-10a is built dark (task 4274).** The Zoho Books template has the
  class A read `list_contacts`, with the page keys only. The status says
  `operations_changed`.
- **API-10a-ui is built dark (task 4278).** The console says "Connect again"
  in three places when a template gained ops. §4.0 holds the detail.
- **API-10b is built dark (task 4275).** Steps 5 to 9 of the read route
  moved into one seam, `connections/api_egress.py`. The new entry
  `connections/api_org_read.py` `org_read` reads with no member, through the
  same seam. It spends at most a quarter of the daily budget. KG-20 (task
  4175) is its one caller, the nightly Books customer pass of the graph.
- **API-4 is built dark (task 3790).** The shared chat tools
  `api_find_operations`, `api_describe_operation` and `api_read`, the attach
  step, the gate by identity, the brief lines and `kind=api` on `mcp.call`
  (§2.4, §4.2). They attach only while `API_CHAT_ORGS` AND
  `API_CONNECTIONS_ORGS` hold the org. `API_CHAT_ORGS` is empty, and its flip
  is OWNER-GATE. No live call ran with a real credential.
- **API-11 is built dark (task 4596).** The Salesforce template, the host
  suffix rule, the client credentials sign-in, the two routes and the console
  form (§2.13), behind `API_CONNECTIONS_ORGS`. No live sign-in to Salesforce
  ran. The owner question on task 4596 decides the flip.
- **API-8a has a design (task 4737, 2026-12-01).** §2.14 keeps AI Discovery as
  the way to connect a new API (D-API-6, amended 2026-12-01). It plans a
  per-org template on the seam, in slices S3a to S6.
- **API-8a S3a is built (task 4738).** The sign-in `none`, the presets, the
  org rules (`template.validate_org`) with `ORG_KEY_HEADERS`, the branch of
  `ready` for `none` and `key_header`, and `api_egress.test_read`. No route,
  table or flag reaches it yet.
- **API-8a S3b is built dark (task 4833).** The table `api_org_templates`
  (migration 591), the loader `connections/api_org_templates.py`, the call
  sites, `closed_list`, `POST /integrations/api/org/connect`, the org
  disconnect and the flag `API_DISCOVERY_ORGS`. The flag is empty, and its
  flip is owner-only. No live call ran with a real key.
- **API-8a S4a is built dark (task 4739).** `POST /integrations/api/org/draft`
  with `document_url`, and `connections/api_discovery.py`: the one fetch, the
  safe parse and the converter. It also holds the limits, the cap fence and
  the `_source_url` rule of S3c (task 4876). The route answers 404 while
  `API_DISCOVERY_ORGS` does not hold the org. No live fetch ran.
- **API-8a S4b is built dark (task 4891).** The same route takes `{name}`.
  `connections/api_discovery_ai.py` makes the one metered model call, and
  `api_document.draft_from_model` checks the answer. `discover_api` names its
  app and feature on the meter, answers 402 `no_credits`, and adds `host` and
  `openapi_url` while the flag holds the org. No live model call ran.
- **API-8a S4a-f is built dark (task 4900).** On Linux the draft child
  confines itself with Landlock and the seccomp filter. Off Linux, and after
  each fault before the document, it fails closed with 503
  `draft_unavailable`. The parent checks each field of the child's draft
  again and logs the fault class. `_snake` is now linear. This must merge
  before `API_DISCOVERY_ORGS` flips.
- **API-8a S3c is built (task 4876).** Items 2 and 3 are new. The `source_url`
  rule (item 1) was in S4a already, and S3c adds its missing cases. The R8 test
  now holds the stored-size edge at 65536 (saved) and 65537 (400
  `bad_template` `over_cap`). `chat_connections` reads in a constant number of
  queries: `org_ids`, `store.get_many` and `api_org_templates.load_many`. The
  fences are `test_api_org_templates.py`
  (`test_s3c_the_chat_list_reads_in_a_constant_number_of_queries`,
  `test_s3c_load_many_gives_the_none_of_load`) and `test_api_org_templates_r8.py`
  (`test_s3c_the_stored_size_edge_65536_is_saved_and_65537_is_refused`,
  `test_s3c_the_batched_read_gives_the_rows_and_the_nones_of_the_one_by_one_read`).
- **API-10c rule slice is built dark (task 5219, 2026-12-05).** It holds the
  re-approval rule of D-API-10 (§2.2) and the missing-scope rule. The new
  Books read ops are not built in this slice. **No op has had a live read.**
- **API-10c-2 is built dark (task 5219, 2026-12-06).** The Zoho Books
  template has the sales reads of §2.10a: 17 new class A ops, the closed
  filters and six totals. Each path, key and field comes from Zoho's OpenAPI
  files. Each sales list has a projection on the seam of §2.16 and a page of
  200 (the sales receipts 145). The credit notes and the retainer invoices
  have a summary of `balance` by customer. A find lists up to 60 ops. No op
  needs a reconnect for a row of the 15-scope consent. **No op has had a
  live read.**
- **API-10c-3 is built dark (task 5391, 2026-12-06).** The Zoho Books
  template has the vendor reads of §2.10b: 14 new class A ops, for 37 in
  all. Each path, key and field comes from Zoho's OpenAPI files. Each
  vendor list has a projection, and four have a total. The bills have a
  summary of `balance` by vendor with age buckets. Each module maps to a
  scope of the 15, so no org connects again. **No op has had a live read.**
- **API-10c-4 is built dark (task 5392, 2026-12-06).** The Zoho Books
  template has the ledger and settings reads of §2.10c: 20 new class A ops,
  for 57 in all. Each list has a projection and no total. The gateway
  removes each bank number from each answer. `MAX_FIND` is 80. No op reads
  a delivery challan, and the owner decides that scope (§2.10c). **No op
  has had a live read.**
- **API-10c-P is built (task 5396, 2026-12-06).** The projection, the summary
  walk, the due-date and `filter_by` filters of `list_invoices`, and the file
  of the walk (§2.16). The owner limits of task 5428 apply. An answer is at
  most 1 MiB, and a page is 200. A walk stops at 100,000 rows or 5 minutes.
  A member makes 60 API calls a minute, and an org 300. A sub-agent may use the API reads since API-10c-S (§4.0). It has no flag of its own. `API_CHAT_ORGS` keeps the
  tools of the chat dark. No call ran with a real credential.
- **A failure says what to do next (task 6024) is built, 2026-12-10, with no
  flag.** A busy API gets one wait and one more try of a read. Then the chat
  says what happened, what was tried and the next step (§2.4a).
- **API-10c-S is built dark (task 5435, 2026-12-06).** A `spawn_subagents`
  job may name `api_read`. The worker acts as the parent's verified member,
  and the class gate stays at the call. §4.0 holds the row.

- **The connection lifecycle is specified** (FLOW-0, task 5239,
  epic 5236, D256). §2.2 and §2.11 name the target changes, and
  `integrations_console.md` §3.11 owns the states.
- **FLOW-1 is built (task 5240, 2026-12-05).** §2.2a holds the rules of the
  granted scopes. The status responses and the connection list carry the
  three keys of `integrations_console.md` §3.11.3.

Zoho Books is an owner priority and the first template. Verified
against the code on 2026-11-18 (`origin/main` at `7ec269e82`). §8 records each
answer.

Review round 1 (metorite-f8 and metorite-7d, 2026-11-18) changed four
things. One shared tool set, reads and writes split, the session mark
decided, and §2.8 on IN-3.

Review round 2 (the Opus reviewer of metorite-7d, 2026-11-18) said GO WITH
CHANGES. The gateway now enforces the read and write split itself (§2.3). The
query keys of a GET are a closed list (§2.1). §2.7 adds the https rule, the
token hosts, the echo strip and the call limits. §8 names the two plans that
this spec reverses.

**Owner ask, 2026-11-16, and the customer ask of 2026-11-17.** The words are
the owner's, so they sit in a block that the linter does not read.

```text
"Any MCP, API, etc. that I add should be accessible via the chat."
```

A member of Shaurrya Tele asked the chat for monthly revenue and capex "from
the books" on 2026-11-17 (task 3730). Shaurrya then connected Zoho Books
through Integrations → API keys → "Add API". The tile said connected. The chat
could read nothing.

## 0. The answer in one screen

**Today, an API that a company adds does not reach the chat.** "Add API"
stores a field list and the keys. No chat code reads them (§1). Plugins and
seven key connectors are in the same state (gap G6 of the reach matrix, task
3440, PR 2590).

**The proposal.** An **API connection** is one row of `integration_connections`.
A reviewed **template** makes the row. The template names the hosts, the
sign-in, and a closed list of **operations**. The gateway makes each call with
the org's sealed credential, through `outbound_guard`.

**The chat side.** The chat gets one shared set of tools for all
connections: find an operation, describe it, `api_read` and `api_write`. The
connection is an argument. The two call tools act as an attached MCP server
acts. They have the same early exits, grant, gate facts and brief.

**The gateway is the guard.** It checks the grant, the class of the op and
the write switch at each call. A caller with the internal token cannot run a
write through the read route.

**What it reuses.** The connection store, the egress guard and the shared
token refresh. Also the Zoho OAuth client of the CRM, the row grammar of the
app door, the MCP permission gate, `server_brief` and the Studio call limiter.

**What it adds.** A template file for each API, one gateway route family, one
attach step, and the connect flow in the console.

**It does not wait for IN-3 (task 3176).** The gateway reads the credential in
the tenant session, as the MCP attach does. The resolvers of
`acb_skills.integrations` are not on the path. §2.8 says what IN-3 protects,
and why this path keeps it. Two plans put their work after IN-3, so the owner
decides both reversals (D-API-2, D-API-5).

**The first demo (rung 1).** A Shaurrya member asks "What was our revenue last
month?" The chat answers from Zoho Books and names the source.

## 1. What exists

| # | Fact | Evidence |
|---|---|---|
| 1 | "Add API" asks a model for a list of credential fields. It stores the list and the keys. No chat path reads either | `routes/integrations.py` `discover_api`, `list_custom_apis`, `_custom_status_row`. `integrations_console.md` IN-D13 |
| 2 | The tile says `configured: true` when each field holds a value. Bug task 3766 | `routes/integrations.py` `_custom_status_row` |
| 3 | Plugins store an OpenAPI document and generated tools. No code outside the route reads them | `routes/integrations.py` `install_plugin`, `_openapi_to_tool_defs` (line 2886) |
| 4 | No chat or agent code reads the keys of Apollo, Google Maps, Instantly, Apify, Anymailfinder, Google Sheets or SMTP | `tests/unit/test_connector_chat_reach.py` names each as `gap` |
| 5 | An org MCP server attaches as tools of a native run. The gate decides a card from the tool hints, "always confirm", the read-only key and the member fact (MCP-NC1). PERM-1 (task 5527, dark behind `PERM_READ_GRANT_ORGS`) adds the fact of a granted read (§2.5) | `orchestrator/_maf_mcp.py` `attach_mcp_tools` and `_McpPermissionGate`. `acb_skills/permission_policy.py` `decide` |
| 6 | The MCP client refuses a non-public address and an address local to the host. So a run cannot reach an MCP endpoint that the gateway serves on the same box | `gateway/outbound_guard.py` `check_mcp_url`, `check_url` |
| 7 | `outbound_guard.request` pins the DNS answer, refuses a redirect, and caps an answer at 64 KiB and 10 s. It allows http on any port. `request_https` adds two rules: https only, on port 443 only. MIR-1a adds `max_bytes` and `total_s` for one call, up to 8 MiB and 150 seconds. `test_outbound_guard_cap.py` names each file that may pass them. | `outbound_guard.py` `MAX_ANSWER_BYTES`, `request`, `request_https` |
| 8 | `integration_connections` seals a token or a header map with Fernet. One module names the sealed column | `connections/store.py`. `infra/postgres/245_integration_connections.sql` |
| 9 | A gateway reader loads a credential in the tenant session, with no environment read | `connections/github.py` `token_for_org`. `connections/shared_token.py` `fresh_credential` |
| 10 | The CRM holds one Zoho OAuth client for eight data centres: consent, code exchange and refresh. The caller passes the scopes | `crm_sources/zoho/auth.py` `ZOHO_DATA_CENTRES`, `consent_url` |
| 11 | The app door has a row grammar for an operation: method, path, path shapes, class A, B or C, and paging. `build_call` makes a request from a row of an `App` | `acb_common/app_manifests/base.py` `Route`, `build_call` |
| 12 | For a GET, `build_call` sends each argument that is not a path key as a query key. `Route` refuses `query` on a GET row, so the door cannot close the query keys of a GET. A path value goes into the path with no encoding. API-1 changed both: `query_shapes` closes the query keys of an API op, and the one builder encodes each path value | `app_manifests/base.py` `build_call` (line 414 before API-1, line 550 after it), `Route._check_door` (line 154 before API-1, line 199 after it) |
| 13 | Packs are a static registry. A pack cannot hold tools for one org | `acb_skills/tool_packs.py` `PACKS`, `Pack` |
| 14 | The Studio grammar already has `integration:<name>.<name>` and `mcp:<server>.<tool>`. `action_tool` answers None for both today | `acb_common/studio_manifest.py`. `acb_skills/skill_packs.py` `action_tool` |
| 15 | The grant of a service is `integrations:use:<service>`. The admin, manager and member roles each hold `integrations:use:*`, so that grant alone keeps no member out. Only the admin role holds `integrations:manage`. The member role does not hold `feature:integrations` | `acb_auth/permissions.py`. Migrations 131, 179 and 200 |
| 16 | The Studio live read limits calls: 10 for each member and 60 for each org, each minute. Over the limit is a 429 with `Retry-After` | `connections/mcp_tools.py` `MEMBER_CALLS_PER_WINDOW`, `ORG_CALLS_PER_WINDOW`, `_spend` |

## 2. The shape

### 2.1 The template: a closed list of operations

A template is a reviewed file in the repository, one for each API. A template
holds these parts:

- **Identity.** An id such as `zoho_books`, a label, and one line that says
  what the API holds.
- **Hosts.** The https hosts, for each region where the API has one. A call
  reaches only a host on this list. A template that uses a client Metorite
  holds points to that client's host list, and does not copy it. The Zoho
  templates point to `ZOHO_DATA_CENTRES`, the one list of Zoho hosts. When
  each customer has its own host, a template names a **host suffix** of a
  closed list in the code instead (§2.13).
- **Sign-in.** One of: OAuth with a code grant, an API key in a header, an API
  key in the query, or basic. Also OAuth client credentials with the
  customer's own app (§2.13), or `none`: no sign-in, for a public API (§2.14). The template names the header scheme, such as
  `Zoho-oauthtoken`. It can name a client that Metorite already holds, such as
  the CRM's Zoho client.
- **Context.** The values that each call needs and the connect step finds,
  such as the Zoho `organization_id`. The template names the key of each
  value, and the key of the sign-in when it goes in the query.
- **Operations.** Each operation is one row (below). It has an op name, a
  method, a path, the path shapes and the **query keys, each with a shape**.
  It also has a class (A reads, B and C write), a page size and an answer cap.
  A row can mark itself a **shape read**: a class A read with no required
  argument. `semantic_model.md` uses these reads to profile the connection,
  with no member (SEM rule 8). A T1 row gets the mark in review. A T2 or T3
  row gets it only when the admin approves it as one, because a GET can still
  act.
- **Limits.** The rate limit of the API, and its daily cap where it has one.

**The chat never sends a path, a host or a method.** It sends an op name and
arguments. The gateway checks the arguments against the row. Without this
rule, the egress check and the read or write class mean nothing.

**The arguments are a closed list.** An argument is a path key or a query key
of the row, and it matches its shape. The gateway refuses any other key. It
also refuses an argument that names a context key or a sign-in key. The gateway
sets those keys itself, after the arguments. So a model cannot send another
`organization_id` and read the books of another company that the connecting
Zoho user can see.

**A path value cannot leave its place in the path.** The validator refuses a
path shape that allows `/`, `?`, `#`, `%` or `..`. The gateway also
percent-encodes each path value.

**How the template fits the door's grammar.** The door's `build_call` needs an
`App`, and §3 rejects an `App` for an API. API-1 splits `build_call` into a
builder over one `Route` with its query shapes. `build_call(app, …)` then calls
that builder. The template calls it too, so one builder stays.

The template validator does not run `Route._check_chat`, because an API op
has no door tool. It runs the template rules of §5.

**Where a template comes from (D-API-1).**

| Tier | Source | Who sets it up | Sign-in |
|---|---|---|---|
| T1 | A first-party template, merged by a reviewed pull request | Metorite | One click (owner rule: a customer does no technical setup) |
| T2 | The OpenAPI document of the API. The admin gives its address. The gateway fetches it through the guard and converts it with the plugin converter. The admin picks the operations | The admin | `none` or an API key in a header (S3). Basic and a key in the query wait for a later slice. No OAuth and no Metorite client |
| T3 | No OpenAPI document. The AI drafts operations from the API's docs page. The admin approves each one | The admin | `none` or an API key in a header (S3). Basic and a key in the query wait for a later slice. No OAuth and no Metorite client |

Each T2 and T3 operation starts as class A for GET and class C for any other
method. A connection shows "connected" only after one test read succeeds. This
also closes bug 3766.

**A token of a Metorite client goes only to that client's hosts.** A T2 host
comes from an admin. So a token of the CRM's Zoho client never goes to a T2
host, even when the admin names a Zoho path. The gateway checks this at each
call.

### 2.2 The connection row

- `provider` is `api:<template id>`. `owning_app` is `integrations`.
  `scope_kind` is `org`. A member connection is a later slice.
- `provider_meta` holds only public facts: the region, the API host, the
  context values, the template version, the hash of the approved operations
  and the `grant`. For Zoho it also holds the accounts server, which the
  refresh and the revoke need. `connect.PUBLIC_META_KEYS` is the list (API-2).
- `credentials_encrypted` holds the token blob or the header map, as
  `connections/store.py` seals them today.
- A template change that adds or changes an operation asks the admin again.
  STU-B1b-3 does this for a changed MCP tool. This spec reuses that rule.
- **Amended by D-API-10 (API-10c, task 5219, 2026-12-05).** One function,
  `connect.ops_approved`, holds the rule. The read route, the chat list, the
  org read and the two status routes call it. A template is *scoped* when
  each operation maps to a scope that the consent asks for. Today only Zoho
  Books is scoped. For a scoped template, a new or changed class A operation
  asks nothing. The connect stores `write_ops_hash`, the hash of the class B
  and C operations, and only a change of that set answers 409
  `operations_changed`. A row with no `write_ops_hash` stays approved while the
  template has no class B or C operation. Salesforce and each org template
  keep the strict `ops_hash`. A soft change logs one line,
  `api.ops_soft_change`, with the template id only. Fence:
  `tests/unit/test_api_ops_approval.py`.
- **The scopes of a row (API-10c).** The connect stores the scopes of the
  consent (`credential.scopes`). A refresh never writes the column. When the
  stored scopes lack the scope of an operation, the status route and the
  connection list read `needs_reconnect`, so the console shows "Connect
  again". Only the operations of the missing scopes refuse, with 409
  `needs_reconnect` and no request (`api_egress.ready`). The other operations
  keep working.
- **A new class A operation of a granted scope needs no reconnect (API-10c-2,
  task 5219).** The sales reads of §2.10a add 17 operations. Each maps to a
  scope of the 15-scope consent. So a row of that consent answers
  `ops_approved` true and `missing_scopes` empty, and it runs each new
  operation. A row of the first consent (settings and invoices only) runs
  the new invoice-scope reads. Each other new read answers 409
  `needs_reconnect`. Fence: `test_api_ops_approval.py`
  (`test_the_sales_reads_need_no_reconnect_for_a_row_of_the_full_consent`).

#### 2.2a The granted scopes (FLOW-1, task 5240, built 2026-12-05)

**Before FLOW-1, the row held the ASKED scopes, not the granted ones.**
`exchange_code` wrote its `scopes` argument to the credential and read no
`scope` key of the token answer. So each row of before FLOW-1 holds the asked
list.

**Built.** `auth.granted_scopes` holds the rule below. The Books callback
passes `read_granted_scopes=True` through `ZohoSource.finish_consent`. The
callback logs `api.connect_scopes` with two counts only. Fence:
`tests/unit/test_api_ops_approval.py`.

⚠️ **Still unverified: whether the Zoho token answer carries `scope`.** FLOW-1
had no real consent and no page of Zoho that says so (2026-12-05). The code
takes both answers. Until one real consent shows a `scope`, expect each new
row to carry the mark `scopes_unconfirmed`.

**The rules of FLOW-1.**

- `exchange_code` changes by opt-in. A new argument, off by default, turns on
  the read of `scope`, and only the API connect passes it (through
  `finish_consent`). So the CRM row stays as it is today.
- An answer with a `scope` text: split it at each comma or space, and drop the
  empty parts. Each name must match `^[A-Za-z][A-Za-z0-9_.]{0,80}$`. The list
  holds at most 64 names. Store those names as the scopes of the row.
- An answer with no `scope`, an empty one, a name that fails the pattern or more
  than 64 names: store the asked list, as today, and mark the row.
- The mark is the `provider_meta` key `scopes_unconfirmed`, with the value `1`.
  A confirmed list has no such key. Add the key to `connect.PUBLIC_META_KEYS`.
  `connect.provider_meta` copies only the keys that it names, so it must copy
  this one explicitly.
- A row of before FLOW-1 holds the asked list and no mark. So the lack of the
  mark proves nothing, and no text reads it as proof.
- A row with no confirmed list is never called "granted" in a text or an
  answer. Metorite claims no access that it cannot know.
- The mark alone never changes `attention`. So no existing row gets
  `reconnect` or `more_access` because of FLOW-1. No backfill and no migration.
- `missing` comes from the stored list only, with `connect.missing_scopes`.
- The pending pick keeps the list and the mark (`connect.credential_text`).
- The CRM and the other callers of `exchange_code` keep their behaviour.

#### 2.2b Soft re-approval: built and target (FLOW-2, task 5241)

| Case | Built (PR 3798, task 5219, D-API-10) | Target (FLOW-2, not built) |
|---|---|---|
| Zoho Books, new or changed class A op | Asks nothing (owner answer `67b1a13d`) | The same |
| Zoho Books, an op whose scope the row lacks | Only that op answers 409 `needs_reconnect`. The list reads `needs_reconnect` | Only that op refuses. `attention` is `more_access` |
| Zoho Books, new class B or C op | The whole connection answers 409 `operations_changed` | Only that op refuses, with `more_access`. The reads go on |
| Zoho Books, changed class B or C op | The whole connection answers 409 `operations_changed` | Not changed by this text (open question FLOW-Q1) |
| Org template (T2, T3) | Strict `ops_hash`: the whole connection asks again | The same rule as Zoho Books. **This changes D-API-10** |
| Salesforce | Strict `ops_hash` | Strict. Not changed (open question FLOW-Q2) |

**The ops_hash rule of the target.** A new class A operation that the granted
scopes cover needs no re-approval.

**The change to D-API-10.** D-API-10 says that the org templates keep the
strict hash. FLOW-2 replaces that part for the org templates (D256). The build
keeps these limits.

- An operation that no admin approved never runs. D-API-6 stays: Metorite runs
  no org operation that the admin did not approve.
- A change of the host, the base URL or the sign-in of an org template stays
  strict.
- An org template has no scope list. So "the scopes cover it" never approves a
  new org operation by itself.
- Today the row holds one hash for all writes (`write_ops_hash`). To refuse one
  write, the row needs the approval of each write. A row with no such record
  refuses each new write.

`connect.ops_approved` stays the one rule (`connections/api/connect.py` line
581). The writes themselves stay with API-9 (D-API-4), so a test template is the
fence of the write cases.

### 2.3 The gateway routes

Four routes, under the tenant session of the run's org:

- `GET /connections/api/{name}/ops?q=` finds operations by words.
- `GET /connections/api/{name}/ops/{op}` describes one operation.
- `POST /connections/api/{name}/read` takes `{op, args}`. It runs class A only.
- `POST /connections/api/{name}/write` takes `{op, args}`. It runs class B or
  C only. It refuses every call while D-API-4 is off for the org.

**The caller.** The chat tool sends the run's org and member, as the MCP
attach takes the run's org stamp. The gateway refuses the call when the member
is not of that org.

A call to `read` or `write` does these steps in order:

1. Check the grant `integrations:use:api-<name>` of the member. A refused name
   answers "not found".
2. Load the row and the template. Refuse an op that the admin did not approve.
3. Take the class of the op from the template now, not from the request.
   Refuse a class B or C op on `read`. Refuse a class A op on `write`.
4. Spend one call from the limiter and one from the daily budget. Over a
   limit, answer 429 with `Retry-After`.
5. Check each argument against the row (§2.1). Percent-encode each path value.
   Then set the context keys and the sign-in keys.
6. Get a fresh credential with `shared_token.fresh_credential` and the
   template's refresh.
7. Check that the host in `provider_meta` is a host of the template. Send the
   request through `outbound_guard.request_https`, with
   `Accept-Encoding: identity`.
8. Refuse an answer that the 64 KiB guard cap cut. Remove hidden characters
   and each field that the template marks secret. Cap the answer at the row's
   cap.
9. Remove each literal credential value from the answer and from any error
   text. This includes its URL-encoded form and a transport fault of `send`.
10. Write one log line, `api.call`: the connection id, the op, the status, the
    time and the size. Never an argument value, a header or a token.

An answer over its cap says so, and names the page argument. The chat then
asks for a smaller page or a narrower filter. A cut answer from the guard gets
the same reply, because a cut body cannot be parsed or stripped safely.

**A second reader of the token.** The Salesforce mirror (`crm_connectors.md`
§4.1, MIR-1) reads the token of this connection with
`shared_token.fresh_credential`, outside `api_egress.fetch`, because D-API-2
allows no SOQL op in the template.

**Limits.** The limiter is the one of the Studio live read (§1, row 16): 10
calls for each member and 60 for each org, each minute. API-3 gives the API
calls their own counters in it. The daily budget of a connection is half of
the API's daily cap by default. So a model loop cannot stop the customer's
other tools on that API.

**The gateway total.** A template row can name a number field to **total**.
`api_read` with `total` set makes the gateway read each page of that list op,
up to 10 pages (§2.3a, decision d). It answers the sum, the row count, and whether it stopped at
the page limit. Each page spends one call from the limiter. The model never
adds numbers itself (`semantic_model.md`).

### 2.3a API-3: the decisions where §2.3 is silent

The audit of API-3 (task 3789) found ten places where §2.3 says nothing. The
build follows these decisions.

- **(a) The grant.** The gateway asks for `integrations:use:api-<name>`. When
  `provider_meta.grant` of the row is `admin`, it also asks for
  `integrations:manage`. A grant value that it does not know counts as
  `admin`. A refused name, a missing grant and an unknown name give the same
  404 "Not Found". They take one code path, and each one reads the row, so
  the time does not differ.
- **(b) The name.** `{name}` is the template id, such as `zoho_books`. An org
  has one row for each provider today.
- **(c) The daily budget.** It is half of `Limits.per_day`. When the template
  names no daily cap, the budget is `DEFAULT_DAILY_BUDGET`, 500 calls a day
  for each connection. That is half of a careful guess of 1000. The Zoho
  Books template names `per_day=1000`, so its budget is 500. ⚠️ Nobody has
  confirmed the real daily cap of Zoho Books against Zoho's own page. It
  depends on the plan. This is an owner check before the flag flip. The counter is a `tenant_redis` key of the connection
  and the UTC day. One MULTI block does the INCR and an EXPIREAT at the end of
  that day, so no key lives without a time limit. When Redis does not answer,
  the call fails closed with 503.
  A Studio app has a share of its own, `api_egress.app_budget`: half of the
  share of one member (`ai_studio_rows/CONN-3b.md`).
- **(d) The total.** The gateway reads the pages of the list op, up to
  `MAX_TOTAL_PAGES` (10), the limiter and the daily budget. It adds only plain
  numbers: a JSON number, or a text of ASCII digits with an optional minus
  and an optional decimal part. No `NaN`, no `Infinity`, no exponent and no
  comma. `acb_common` holds no reusable rule of CRM-Q34-11, so the gateway
  uses `Decimal`. The answer names `total`, `pages_read`, `records`,
  `numbers`, `not_numbers` and `incomplete`. When a limit stops the loop,
  `incomplete` is true, and `total` is null. The sum so far is in
  `partial_total`. When the total mark names a currency field and the pages
  hold more than one currency, the gateway refused with the list. API-10c-P
  changed this (§2.16): each currency now has its own sum in `currencies`,
  and no list is refused.
  - A number with an exponent past `MAX_EXPONENT` (40), either way, counts
    as `not_numbers`. It never raises.
  - The gateway adds in its own `decimal` context of 80 digits. The context
    traps a rounding, an overflow and an invalid operation. A sum that
    cannot stay exact is refused with 422 `not_exact`. A sum never rounds in
    silence.
  - A figure longer than `MAX_FIGURE` (100) characters is refused as
    `not_exact`. The answer of a total also keeps the answer cap of the op.
- **(e) The caller.** The org and the member come from the session that
  `resolve_identity` resolves. The gateway reads no org from the body, the
  query or a header. A caller with no member or no org gets 404. A member of
  another org reads in the tenant session of that org, so it never sees the
  row of this org.
- **(f) A cut answer.** The guard marks an answer that its 64 KiB cap cut
  (`Answer.cut`). The guard never reads past its cap, so an answer of exactly 64 KiB counts as cut. The gateway refuses it with the name of the page argument.
- **(g) The host.** `provider_meta.api_domain` must be a host of the template.
  For a template with a client, it must also be a host of `CLIENT_HOSTS`. Each
  call goes through `request_https`: https on 443 only. `send` refuses a 3xx.
- **(h) Find and describe.** Each one checks the flag, the grant and the row,
  and spends one call of the limiter. The answer is short: the op, the class
  and one line. Describe adds the arguments and their shapes. While writes
  are off, find and describe show class A ops only. `read` and `write` give
  a hidden op the same 404 `operation_not_found` as an unknown op. So a
  member cannot list the write ops. `write` spends one call of the limiter
  before it answers.
- **(i) The refresh.** The Zoho client of the CRM refreshes the token. API-2
  reads that client through `routes/crm/connection.py::zoho_oauth_config`,
  and API-3 reads it in the same place. The gateway makes no second reader of
  its settings.
- **(j) Error text.** Each error text passes the credential remover, and that
  includes the reason of `OutboundRefused`. A transport fault gives only the
  name of its class.

**The credential remover.** It removes the access token, the refresh token
and the client secret from each text of an answer and of an error.

- Each character of a value matches as itself or percent-encoded, in upper
  or lower case hex. So a value with each byte encoded, or only some, goes.
- The `+` form, the JSON-escaped form and the form after the sign-in scheme
  go too.
- The match runs on a copy with no format character (category Cf, the
  variation selectors). So a zero-width joiner inside a token does not hide
  it. The span goes from the original text.
- The first 16 and the last 16 characters of each value go too, so a
  partial echo goes.
- `MIN_SECRET` is 8. The gateway refuses with 503 `credential_unusable` a
  row whose access token, refresh token or client secret is shorter, or is
  not plain ASCII. An empty refresh token or client secret is absent. So a
  value of one letter never removes each such letter of an answer.
- A secret field of the template goes also when a hidden character hides
  its key.

**The flag off is 404 for any input.** `read` and `write` read the body
after the flag dependency. So a dark route answers 404 for a body that is
not JSON, an empty body or another content type. With the flag on, a bad
body is 422 `bad_body`, and the error names no input.

**The query shapes are open words on purpose.** The closed shape grammar of
API-1 has no alternation. So `status` and `sort_column` take a short word of
lower case letters and `_`, and Zoho refuses a word that it does not know.
`per_page` takes 0 to 49 by its shape, and `template.build` refuses 0.

**More decisions of the build.**

- **The routes do not ask for `feature:integrations`.** The member role does
  not hold it (§1, row 15), and a member reads through the chat.
- **The approved ops.** `provider_meta.ops_hash` must equal the hash of the
  template now. A changed template answers 409 `operations_changed`, until an
  admin connects again (§2.2).
- **The write route.** It runs steps 1 to 3, and then it refuses each call
  with 403 `writes_off`. No setting, flag or column opens it in API-3.
- **Find and describe spend no daily budget.** They make no outbound call.
- **The answer of a read.** It is the JSON of the API, after the strips of
  step 8 and step 9. The gateway refuses an answer that is not JSON.

### 2.4 The chat side

**One shared set of tools for all connections.** The connection is an
argument. So the schema cost stays the same for one connection or for
twenty. Two `mcp:` and `api:` rows with one name cannot make two tools with
one name. (Review: metorite-7d and metorite-f8, 2026-11-18.)

| Tool | What it does | Outbound call | Gate |
|---|---|---|---|
| `api_find_operations(connection, words)` | Finds operations in the approved list | None. It reads our template | A plain native read. No MCP marker, no card, no mark |
| `api_describe_operation(connection, op)` | Gives the arguments of one operation | None | The same as find |
| `api_read(connection, op, args, total?)` | Runs one class A operation on the `read` route | Yes | The MCP marker and the read hint |
| `api_write(connection, op, args)` | Runs one class B or C operation on the `write` route | Yes | The MCP marker, the write hint and "always confirm". It attaches only where D-API-4 turned writes on |

**Why reads and writes are two tools.** `_McpPermissionGate` decides from the
hints of a tool, not of an argument. One call tool that holds reads and writes
must carry the write hint. Then a run with no member, WhatsApp and a closed
channel refuse even a read. Shaurrya's generic `call_operation` hit this fault
(`chat_connected_systems.md` §9). With two tools, the gate needs no logic for
each operation.

The gateway refuses a wrong class on each route too. So the split does not
rest on the orchestrator alone.

**Third-party text in find and describe is framed.** For T2 and T3, the op
names, the titles and the argument text come from a third party. The find and
describe answers put that text in the untrusted frame, as `server_brief`
does. T1 text is our reviewed text.

**One finder (D222, D225).** D225 makes `find_tools` the one finder of tools.
`api_find_operations` searches the ops of one connection, as describe reads
one op. TS-9 indexes MCP tools in `find_tools`. If the TS-9 audit counts an op
as a tool, the API ops join `find_tools` in that slice, and
`api_find_operations` retires there.

**The attach step runs beside `_inject_mcp_servers`, with its rules:**

- **Two flags.** The attach needs `API_CONNECTIONS_ORGS` AND `API_CHAT_ORGS`
  for the org. Production holds `API_CONNECTIONS_ORGS=*` (owner, 2026-12-01),
  so that flag alone cannot keep the chat tools dark. `API_CHAT_ORGS` is empty
  by default. `acb_common.api_connections_flag.api_chat_allowed` is its one
  reader, and its flip is OWNER-GATE (`enforcement-flip`). Each tool call
  reads both flags again.
- **The brief flag.** The org also needs `CONNECTED_SYSTEMS_ORGS`. The
  "Connected systems" block is the only text that names a connection to the
  model, and `executor._connected_systems_block` shows it only for an org of
  that flag. Without it the attach adds no tool and logs `api.no_brief_block`.
- No attach for a run with no member, a batch run, or a run with no egress.
  "No member" also covers a run with no grant check, a run with no verified
  member, and a run inside `no_person_scope`.
- No attach when the run holds the email pack (OA-7b), or when the agent is
  in `UNTRUSTED_INPUT_AGENTS`. A precedence change for both kinds holds only
  if the owner says yes to D-CSY-2. PERM-1 below opens the email pack case
  while `PERM_READ_GRANT_ORGS` names the org.
- **The grant is `routes/api_connections.granted`**, the one grant of the
  call routes (§2.3a, decision a). The member needs
  `integrations:use:api-<name>`, and also `integrations:manage` while
  `provider_meta.grant` is `admin`. Every role holds `integrations:use:*`, so
  the use grant alone keeps no member out (§1, row 15). The check reads the
  access that `_integration_authorizer` folded for the run, so a shared chat
  uses the intersection of its members. The tools attach only when the grant
  allows at least one connection. The gateway checks the same grant again at
  each call (§2.3).
- A name that the grant refuses answers "not found". So do an unknown name
  and a name of another org, with the same text. A member never learns of a
  connection that the member cannot use (CSY rule).
- A connection that reads `operations_changed` or `needs_reconnect` gets no
  tool. The brief gives it the fixed `reconnect` line of CSY-5.
- A tool name that the run already holds, such as `api_read` from an MCP
  server `api` with a tool `read`, stops the attach of all three tools. The
  log line is `api.name_collision`. In the other order, the MCP clash check
  leaves that server out.

**The call path.** Each tool calls the route logic in process, through one
shared function of `routes/api_connections.py` for each route. There is no
loopback HTTP and no internal token. The org and the member come from the run
binding (`_current_run_org`, `_verified_run_member`), never from an argument.
The chat sends a connection name, an op name and arguments, and never a
host, a path or a method. A refusal gives a fixed text for its code, never the
text of the error. `api_read` sends the read to the read route only, and the
background org read (`org_read`) stays out of the chat.

**How the gate knows an API tool.** `McpPermissionGate` holds the API tools of
the run as a list of objects, and it finds one by object identity only. It
never trusts a name or a property for that. For `api_read` the gate uses the
hints of the tool (`readOnlyHint` true, `destructiveHint` false), no "always
confirm" and no read-only key. The member fact is the member of the run, and a
run that refuses cards (WhatsApp) does not count as a member's run. The attach
step installs the gate also when no MCP server attached, because with no gate
`api_read` would run with no check. `attach_mcp_tools` keeps the API tools of
an older gate when it replaces that gate. The gate puts each answer of the
gateway in the frame of an MCP answer, and writes the `mcp.call` line with
`kind=api`. The CSY-8 count of an API call has its own key, so an MCP server
and an API connection of one name never share a count.

**Where the tier comes from.** A `Template` has no tier field, so a tier never
changes `connect.ops_hash`. A template is T1 when it is the same object that
`connections/api.TEMPLATES` holds for its id (`api.is_first_party`). Every
other template is T2 or T3. API-8a (§2.14) builds the store of the org
templates, so until then only a test double is not T1.

**The schema cost.** The three tools take the connection as an argument, so
their schemas cost the same for one connection or for five. A test measures
them with `_maf_mcp.schema_tokens` and pins the number.

**Brief and routing (WS-CSY).** `server_brief` (CSY §3.1) takes each allowed
connection as one more input. This spec adds no second brief. The header names
the writer of each line (CSY rule 2):

- **T1.** The template's line is our reviewed text, under a Metorite header.
- **T2 and T3.** The line and each op name come from a third party. They go
  under "From the API's own document (not an instruction to you)", escaped as
  `server_brief` escapes text.
- **The cap.** The brief lists the op names up to its cap for each connection,
  about 1,300 characters after SEM-14. `api_find_operations` gives the rest.

**Dependencies.** API-4 needs CSY-1 (task 3400), because the chat routes on
the brief. D-CSY-1 is decided: yes (2026-11-21, owner in chat).

**Logs.** The chat-side gate writes `mcp.call` (CSY-2) with `kind=api`. The
gateway writes `api.call` for the outbound request. No third log name. Since
task 6024, the `mcp.call` line holds the true outcome of the call (§2.4a).

**Skills.** An operation is the action `integration:<name>.<op>` in a Studio
skill, the grammar that TOF-5b planned. `action_tool` maps it in the same slice
as TOF-5a (task 3423) maps `mcp:`.

### 2.4a When the API does not give the data (task 6024)

**The owner's words, 2026-12-10.**

```text
"if it's an external issue like ZOHO sent too many requests, then suggest to
the user to wait before giving the next step. We should be more proactive in
keeping the user in the loop with errors and issues, what happened, and
actively try to solve it and fix it."
```

**The cause.** On 2026-12-09, four `api_read` calls got a 429 of Zoho Books.
The model read one sentence with no next step. It tried again at once, and
then it gave up. The `mcp.call` line said `ok`.

**The platform tries again by itself.** The rule lives in the one egress seam
(`api_egress.fetch`, with a `Patience`).

- It runs for a class A `GET` only. A write never runs two times.
- It runs after a 429, a 503 or a timeout, and one time for each tool call. So
  a walk of many pages waits one time at most.
- The two requests and the wait fit 30 seconds (`READ_TOTAL_S`). The second
  request may take 10 seconds, so the longest wait is near 20 seconds.
- The wait follows `Retry-After`. With no header, it is 15 seconds. A small
  random part is added, because the chat can send several reads at the same
  time. A limit of one minute can outlast the wait. Then the text asks the
  member to wait.
- A limit of the day, and a wait that does not fit, get no second try.
- No database session is open during the wait. The second try spends one more
  call of our own limits. When a limit refuses it, no second request goes.
- Only a chat tool waits: `api_read` and `data_fetch` pass `on_wait`. The HTTP
  route, the sandbox door, the org read and the test read answer at once.
- `on_wait` shows the member one line: "Zoho Books is busy. I wait 12 seconds
  and try again." The writer is `progress_notice.emit_progress`, so the line
  needs `CHAT_PROGRESS_NOTICE_ORGS`.

**Which limit it is.** The gateway reads the `code` of a 429 from a closed
list (`call.DAILY_LIMIT_CODES`). Zoho Books names 45 for the limit of the day,
44 for each minute and 1070 for calls at the same time. Its public page does
not name 43, so 43 counts as a short limit. The gateway reads no other word of
the answer. The list is not a field of the template, so the approved ops do
not change.

**The text.** `acb_common.outside_failures` is the ONE seam of the text of a
failure of an outside system. The kinds are a closed set: `busy`,
`daily_limit`, `timed_out`, `refused`, `needs_sign_in`, `not_allowed`,
`too_large` and `our_fault`. Each text has three parts: what happened, what
was tried and the next step. It starts with `Refused:`, so the chat draws a
failed step. A text holds our own words, numbers and a checked name only.

- The model still answers with each part that it has, and it names the part
  that is missing.
- `busy` asks the member to write again after the wait that the API asked for.
- `daily_limit` says "today" and "tomorrow". It never asks for a short wait.
  Our own daily budget gives this kind too, with the hours until 00:00 UTC.
  Before, it said "Wait 40000 seconds". Salesforce names its limit of the day
  with a 403 and `REQUEST_LIMIT_EXCEEDED`.
- No text leads the model to promise that it tries again later. Nothing of the
  chat runs later by itself, so each text says "You cannot start by yourself."

**The MCP servers use the same seam.** A server that says "too many requests"
gets the `busy` text. A write with no answer may have been done, so its text
never offers it again (`chat_connected_systems.md` §3.5).

**The log.** A call that sent no request logs `outcome=refused`. A failure of
the API logs `error`, or `timeout`. The line adds `failure`, the kind, and
`status`, a number. `api.call` adds `second_try`.

### 2.5 The session mark (D-API-9)

**Today an MCP answer does not mark the session.** Only an agent of
`egress.UNTRUSTED_INPUT_AGENTS` (`email-assistant`) writes the mark, through
`egress.mark_untrusted_session`. Step 3a of `decide` reads the mark, and does
not write it. WS-17 EM-G11 owns that seam (`email_app_master_plan.md`
§12.3.13.8). `integrations_console.md` §3.8.7 rule d records the same gap for
MCP.

**The owner decided: no mark (D-API-9, answered 2026-11-19, §8).** An API
answer gets what an MCP answer gets today: an untrusted frame, and its hidden
characters go. API-4 calls no `mark_untrusted_session`.

**Why.**

1. A mark makes each later MCP or API call in that chat ask a card. The owner
   decided on 2026-11-18 that a read-only tool still asks the card in a marked
   chat. So a marked chat asks a card for each read. Task 3714 shows the cost:
   a chat of seven minutes.
2. Rung 1 has no `api_write`. The mark guards a later write, and rung 1 has
   none of its own.
3. A new writer of the mark belongs to EM-G11, not to this spec.

**What the rung 1 demo shows.** The member asks for revenue, then for the
largest unpaid invoices. Each `api_read` runs with no card (MCP-NC1: a verified
member's run). The answers come as data. In a chat that read outside mail
before, each read asks a card, as an MCP read does today.

**PERM-1 amends the card of a marked chat (task 5527, owner directive
2026-12-07).** It is dark behind `PERM_READ_GRANT_ORGS`. D-number: requested in
the PR. The owner said: "I think we need to ease off on the number of
permission grants that are needed and possibly do only a one-time permission
grant at the beginning of the connection. For read-only access, I don't think
we need to ask for that many permissions, and we can directly do the reads."
With the flag on, an `api_read` of a connection and an op that the run's grant
holds runs with no card in a member's chat, also after the mark. A run that
holds the email pack gets the three API tools. Task 6023 adds the mirror tools
and `data_query`, and lets the email pack load after the API tools. The
answer still gets the untrusted frame, and nothing marks the session.
`agent_architecture.md` §12.2 WS-8c item 34 holds the rule and the accepted
risk.

**The open risk.** Text in an API answer, such as a note on an invoice, can try
to steer another tool of the chat. That risk is the same as for an MCP answer
today. The owner decides it for both kinds at once (D-API-9). The batch card of
WS-8c would lower the cost of a mark.

### 2.6 Writes

Read-only first. A template can hold class B and C operations, but
`api_write` attaches only after the owner turns writes on for an org (D-API-4).
The gateway's `write` route refuses every call until then, whoever calls it.
After the switch, each write asks a card, also in a member's own run ("always
confirm"). A write is refused in WhatsApp, in a run with no member, and on a
closed channel, as an MCP write is today.

### 2.7 Secrets, egress and data

- The chat never sees a key, a token, a host or a header.
- A call reaches only a template host. Each call goes through
  `outbound_guard.request_https`: https only, on port 443 only. The guard pins
  the DNS answer, refuses a redirect and caps the answer. So a key never goes
  over plain http.
- A T2 host comes from the admin. It passes the rules of
  `outbound_guard.check_mcp_url` when the admin saves it and at each call. So
  it is https on 443, and never a private or host-local address.
- A token of a Metorite OAuth client goes only to that client's hosts (§2.1).
- The gateway removes each literal credential value from an answer and from
  error text, before the chat sees it (§2.3, step 9). Many APIs echo a key or
  a `?api_key=` address in an error body.
- An answer is third-party text. It is framed as untrusted (§2.5).
- A model loop cannot use up the API's daily cap. The limiter and the daily
  budget stop it first (§2.3).
- The data of an API goes to the model vendor of the chat, as MCP data does
  today (D-API-7).

### 2.8 IN-3 and the credential rule

**What IN-3 protects.** IN-3 (task 3176) builds the end of process-global
credential injection (`integrations_console.md` §3.3, D58.2, H-43). Today
`acb_skills.integrations.credential()` reads the process environment first.
So a key in the environment reaches the run of every org on that process. It
also wins over a key of one org (IN-D7).

The done-when of IN-3 is in its task text:

```text
"A run in org A gets org A's key and a run in org B gets org B's, on one process at one time."
```

**Why this path keeps that rule without IN-3.**

1. **No credential enters the orchestrator.** The chat tool sends a connection
   name, an op and arguments to the gateway. It sends no key and gets no key.
2. **The org comes from the run, not from the model.** The tool sends the
   run's org and member, from the run context. The gateway refuses a member
   who is not of that org. No argument of the model can name another org.
3. **One reader of the sealed column.** The gateway reads the row in
   `tenant_session(org)` under FORCE RLS, through `connections/store.py`. It
   passes the credential to `outbound_guard.request_https` as an argument. It
   never writes `os.environ`. This is rule 2 of §3.3: a credential reaches a
   call as an argument.
4. **The defect of IN-3 is not on the path.** No API module calls
   `acb_skills.integrations` or reads `os.environ`. No operator key in the
   environment is a fallback for an API connection, at any rung. Otherwise
   IN-D7 comes back by a new path.
5. **The model chooses within limits.** It picks a connection that its org
   holds and the member's grant allows. It picks an op from the approved list.
   It sends only the keys that the row names, in their shapes. It cannot send
   a context key, such as `organization_id`.

**The precedent is model-driven too.** `_inject_mcp_servers` reads the sealed
headers of each org server with `servers_for_org(org)`
(`connections/mcp.py:824`). It passes them to the MCP client as an argument
for the model's calls. IN-4 shipped that with no IN-3. This path is stricter,
because the credential stays in the gateway. GitHub's `token_for_org` and the
calendar sync read in the same way, but no model drives them.

**Two plans put this work after IN-3. The owner decides both reversals.**

- **TOF-5c (task 3425)** is blocked by task 3176 in `agent_sandbox.md` §0b. It
  planned a gateway-side request with the org's own credential. D-API-2 asks
  the owner to replace it with this spec, with no wait for IN-3.
- **`semantic_model.md` rung 4 and D-SEM-8** say "Zoho Books after IN-3".
  D-API-5 asks the owner to drop that wait for the gateway path. This pull
  request adds a note at both places in `semantic_model.md`.

**What still needs IN-3.** The resolvers of `acb_skills.integrations` for
scripts, and TOF-5b's integration actions that read the environment. A T1
template for one of those APIs uses the gateway path and no resolver.

**The fences.** An AST fence: no API module imports `acb_skills.integrations`
or reads `os.environ`. An R8 case: a run of an org A member names a connection
of org B and gets "not found". A run of org A and a run of org B, on one
process at one time, each reach only their own provider account. A sentinel
case: no answer, no error and no log line holds the credential. Review round
2 checked this section.

### 2.9 What happens to "Add API", plugins and the key connectors

- **"Add API".** It becomes "Connect an API": the T1 list first, then AI
  Discovery. **Amended 2026-12-01 (D-API-6):** the discovery call stays. It
  finds the OpenAPI document or drafts read operations, and the admin approves
  each one (§2.14). S4 meters the call (IN-D15). An old custom row reads "the
  chat cannot use this yet" (task 3766). The old key-only rows retire.
- **Plugins.** T2 takes the OpenAPI converter. The `plugins` table retires
  (D-API-6).
- **The seven key connectors.** Each becomes a T1 template with the org's own
  API key. An operator key in the environment is never a fallback (§2.8, point
  4). SMTP is not an HTTP API, so it stays a gap with that reason.

### 2.10 Zoho Books, the first template

Task 3749 owns the books connectors (D-SEM-8). This section only names what
the mechanism must carry for Zoho Books.

- **Sign-in.** The CRM's Zoho client, with the Books read scopes. One click,
  and every Zoho data centre. The client can ask for the Books scopes: each
  consent request names its scopes, and the console holds none
  (`docs/ZOHO_OAUTH_SETUP.md`, line 31). So the client needs no new
  registration (API-2, §2.11).
- **Hosts.** `ZOHO_DATA_CENTRES` gives them. The template lists no Zoho host
  of its own.
- **Context.** The connect step reads `GET /organizations` and keeps the
  `organization_id`. The admin picks one when the account has more than one.
  The gateway sets `organization_id` on each call. An argument that names it
  is refused.
- **Who may read (D-API-3).** The token carries the Zoho rights of the admin
  who connected it. So each member that the grant allows reads what that admin
  can see in Zoho, such as salaries and bank data. The Zoho CRM is
  member-scoped for this reason (`integrations_console.md` §3.4). The default
  grant of a books connection is the admin role only. An admin can grant a
  group later.
- **Header and limits.** The scheme is `Zoho-oauthtoken`. Third-party guides
  give 100 calls a minute for each organization, and a daily cap by plan.
  Check both against Zoho's own page before API-3. The daily budget (§2.3)
  takes half of the plan's cap.
- **Totals.** The adder is the gateway total (§2.3). The template marks the
  amount field of the invoice list op for it. API-1 also checks whether Zoho
  Books has a report operation, such as profit and loss. A report op is one
  more class A read, and its answer already holds the totals.

#### 2.10a The sales reads (API-10c-2, task 5219, built dark)

**The source.** Each path, query key, list key, amount field and scope comes
from Zoho's own OpenAPI files (`openapi-all.zip` of the Books v3 API, read on
2026-12-06). A comment on each op names its file. The trimmed copy
`tests/unit/fixtures/zoho_books_oas_sales.json` holds each fact, and
`tests/unit/test_api_zoho_books_oas.py` holds the template to it.

**The operations.** Each op is a class A GET. The template has 23 ops. The
three inventory reads of API-10c-a (`list_items`, `get_item`,
`list_locations`) do not change.

| Op | Path under `/books/v3` | Scope | Page | Projection | Total | Summary |
|---|---|---|---|---|---|---|
| `list_invoices` | `/invoices` | invoices | 200 | 13 fields (§2.16) | `total`, `currency_code` | `balance` or `total`, by customer, branch, location or salesperson, with age buckets |
| `get_invoice` | `/invoices/{invoice_id}` | invoices | | full record | | |
| `list_contacts` | `/contacts` | contacts | 19 | none: KG-20 reads each field | none | none |
| `get_contact` | `/contacts/{contact_id}` | contacts | | full record | | |
| `list_contact_persons` | `/contacts/{contact_id}/contactpersons` | contacts | 200 | 9 fields | none | none |
| `get_contact_person` | `/contacts/{contact_id}/contactpersons/{contact_person_id}` | contacts | | full record | | |
| `list_estimates` | `/estimates` | estimates | 200 | 15 fields | `total`, `currency_code` | none |
| `get_estimate` | `/estimates/{estimate_id}` | estimates | | full record | | |
| `list_sales_orders` | `/salesorders` | salesorders | 200 | 15 fields | `total`, `currency_code` | none |
| `get_sales_order` | `/salesorders/{salesorder_id}` | salesorders | | full record | | |
| `list_sales_receipts` | `/salesreceipts` | invoices | 145 | 14 fields | `total`, `currency_code` | none |
| `get_sales_receipt` | `/salesreceipts/{sales_receipt_id}` | invoices | | full record | | |
| `list_recurring_invoices` | `/recurringinvoices` | invoices | 200 | 13 fields | none: the list item has no amount | none |
| `get_recurring_invoice` | `/recurringinvoices/{recurring_invoice_id}` | invoices | | full record | | |
| `list_credit_notes` | `/creditnotes` | creditnotes | 200 | 13 fields | `total`, `currency_code` | `balance` or `total`, by customer, branch or location, no age buckets |
| `get_credit_note` | `/creditnotes/{creditnote_id}` | creditnotes | | full record | | |
| `list_customer_payments` | `/customerpayments` | customerpayments | 200 | 11 fields | none: the list item has no currency | none |
| `get_customer_payment` | `/customerpayments/{payment_id}` | customerpayments | | full record | | |
| `list_retainer_invoices` | `/retainerinvoices` | invoices | 200 | 15 fields | `total`, `currency_code` | `balance` or `total`, by customer, no age buckets |
| `get_retainer_invoice` | `/retainerinvoices/{retainerinvoice_id}` | invoices | | full record | | |

Each scope is `ZohoBooks.<name>.READ`, and each one is in
`connect.ZOHO_BOOKS_SCOPES`. `connect.ZOHO_BOOKS_SCOPE_OF_MODULE` maps each
new module to the scope that its OpenAPI file names. So `connect.scoped`
stays true, and a row of the 15-scope consent runs each new op with no
reconnect (§2.2). The connect still asks the same 15 read scopes.

**The projection (on the seam of §2.16).** Each sales list op has a
`Projection`. It keeps the ids, the number, the customer, the dates and the
status of each row. It also keeps the money fields, `currency_code`, the
branch or location and the salesperson. It drops the addresses, the custom
fields, the line items, the notes, the terms and the tags.

Each kept field is a field of the list row of the OpenAPI file, or the fence
names it with a reason. A field that a row does not hold reads null. Each
get op keeps the full record.

Three list ops keep each field, and the fence names each one:

- `list_contacts`. The KG-20 graph read takes the email, the website, the
  phones and `gst_no` of each contact as an object. A projection of the
  contacts needs a slice with KG-20 in view. Its page stays 19.
- `list_items`. It is inventory, not sales (API-10c-a). Its page stays 19.
- `list_locations`. It has no paging. It is the short list of the
  warehouses.

**The page sizes.** A page is Zoho's largest page, 200. `invoices.yml` names
200, and no other file names a smaller one. The fence builds a large row of
each list. The row has 8 custom fields, two addresses, notes and terms of
500 characters, and a long text in each kept field. The fence holds two
caps:

- **The answer.** A large projected row is near 0.4 to 0.7 KiB, so 200 rows
  are near 86 to 134 KiB. That is under a quarter of the 1 MiB answer cap.
  A chat with no spill takes 64 KiB (§2.16), so a page of such large rows
  needs the spill. A row of a usual org is near half that size.
- **The raw page.** The raw cap is 4 MiB (`MAX_RAW_CAP`). A large row with
  no lines is near 5 to 6 KiB, so 200 rows are near 1.2 MiB.

The sales receipts are the one page below 200. Each receipt holds its
`line_items`. A large receipt has 30 lines, and it is near 21 KiB raw. 200
of them pass the raw cap. 145 are near 3 MiB, the largest page that keeps a
quarter of the raw cap free. The size shape of each page bounds the digits,
and the one builder refuses each value above the page.

**The summaries.** A summary needs a money field that is still open. An
age bucket needs a due date in the list row.

- `list_credit_notes` adds `balance`, the credit that is not used yet. A
  credit note has no due date, so it has no age buckets. It groups by
  customer, branch or location, because an older org sends `branch_name`
  and no `location_name`, as on the invoices.
- `list_retainer_invoices` adds `balance`, the part that is not paid yet.
  The list row has no due date, so it has no age buckets.
- `list_estimates` and `list_sales_orders` have no summary. An estimate or
  an order is not money that a customer owes. The expiry date and the
  shipment date are not due dates. The total gives the sum.
- `list_sales_receipts` has no summary. A receipt is paid at the sale, so
  it has no balance.
- `list_customer_payments` has no summary. Its row has no currency field,
  so a sum could add two currencies.

**The totals.** The total gives one sum for each currency (§2.16). A list of
two currencies has no one `total`, and `currencies` holds each sum.

**The list keys, before the first live read.** A projection refuses an
answer with no list under its key (`not_a_list`). Two keys need the first
live read:

- `credit-notes.yml` and Zoho's API page type `creditnotes` as one object.
  The total and the projection both take a list. If the live answer is an
  object, `list_credit_notes` refuses each read until the projection goes.
- `customer-payments.yml` and Zoho's API page name the list
  `customer_payments`. If the live answer uses another key, such as
  `customerpayments`, `list_customer_payments` refuses each read until the
  key changes.

**The filters.** A list op takes the documented query keys that the chat
needs, each with a closed shape. They are the status, the customer id,
`search_text`, `sort_column`, the dates and the name and number keys. A date
key also comes with its `_start`, `_end`, `_before` and `_after` variants
where Zoho documents them. A name or number key also comes with its
`_startswith` and `_contains` variants. `organization_id` stays a context
key, and `build` refuses it as an argument.

- **A name takes one word.** The closed grammar has no space and no dot, and
  `QUERY_PROBES` refuse both. So the chat sends one word of a company name
  to a `_contains` key. A name with a space, `&` or `'` cannot pass.
  On the invoices, the estimates, the credit notes and the recurring
  invoices, `customer_name` has no `_contains` variant, because Zoho's
  OpenAPI files name none.
- **A `filter_by` with a dot is a choice.** `list_invoices` takes the
  closed list of `filter_by` words of §2.16, such as `status_overdue`. The
  builder puts in the value, such as `Status.OverDue`. No other op takes a
  `filter_by` with a dot. The period `filter_by` of the sales receipts, such
  as `ThisMonth`, has no dot, so it needs no choice.
- **No email or phone filter.** An email holds `@` and a dot.

**The debit notes.** Zoho keeps a customer debit note on the invoice paths
(`customer-debit-notes.yml`). The list is `list_invoices` with the choice
`filter_by=debit_notes`, which sends `Type.DebitNote`. The read of one is
`get_invoice` by its id. The debit note row has no currency field, so its
total and its summary put each row in the currency `unknown`.

**No delivery challans.** `delivery-challans.yml` names the scope
`ZohoBooks.deliverychallans.READ`. Zoho's OAuth page does not list it, and
Zoho refuses a whole consent for one unknown scope. So this slice adds no
delivery challan op, and the consent does not ask for the scope. §2.10c
records the decision of task 5392 and the owner act.

**The op search.** A find with no words lists each op of the template, so
`MAX_FIND` in `routes/api_connections.py` is 60. That is above the op count
of each template and above `MAX_ORG_OPS` (50). The vendor reads of
§2.10b (task 5391) add 14 ops to the 23, for 37. A find of the 37 ops is
near 6 KiB. §2.10c (task 5392) adds 20 ops, for 57, and raises `MAX_FIND`
to 80.

**The slices.**

| Slice | What | State |
|---|---|---|
| API-10c-2 (task 5219) | The sales reads above, the filters, the totals, the projections, the pages, the two summaries and `MAX_FIND` | Built dark behind `API_CONNECTIONS_ORGS`. No op has had a live read |
| API-10c-3 (task 5391) | The vendor reads of §2.10b: expenses, recurring expenses, purchase orders, bills, recurring bills, vendor credits and vendor payments | Built dark behind `API_CONNECTIONS_ORGS`. No op has had a live read |
| API-10c-4 (task 5392) | The ledger and settings reads of §2.10c, the two contact reports, `MAX_FIND` 80, and the decision on the delivery challan scope | Built dark behind `API_CONNECTIONS_ORGS`. No op has had a live read. The delivery challan scope waits for the owner (§2.10c) |

A name with a space needs a change of the closed grammar. No slice holds
that change yet. The choices of §2.16 give the debit note list and a
`filter_by` with a dot.

#### 2.10b The vendor reads (API-10c-3, task 5391, built dark)

**The source.** Each path, query key, list key, amount field and scope comes
from the same OpenAPI files as §2.10a (`openapi-all.zip`, read on
2026-12-06). The same script made the 14 new rows of
`tests/unit/fixtures/zoho_books_oas_sales.json`. It also gave each of the 22
older rows back with no change. The two fences of §2.10a hold the new ops
too.

**The operations.** Each op is a class A GET. The template has 37 ops.

| Op | Path under `/books/v3` | Scope | Page | Projection | Total | Summary |
|---|---|---|---|---|---|---|
| `list_expenses` | `/expenses` | expenses | 200 | 16 fields | `total`, `currency_code` | none |
| `get_expense` | `/expenses/{expense_id}` | expenses | | full record | | |
| `list_recurring_expenses` | `/recurringexpenses` | expenses | 200 | 16 fields | none: the amount of one cycle | none |
| `get_recurring_expense` | `/recurringexpenses/{recurring_expense_id}` | expenses | | full record | | |
| `list_purchase_orders` | `/purchaseorders` | purchaseorders | 200 | 12 fields | `total`, `currency_code` | none |
| `get_purchase_order` | `/purchaseorders/{purchaseorder_id}` | purchaseorders | | full record | | |
| `list_bills` | `/bills` | bills | 200 | 13 fields | `total`, `currency_code` | `balance` or `total`, by vendor, branch or location, with age buckets |
| `get_bill` | `/bills/{bill_id}` | bills | | full record | | |
| `list_recurring_bills` | `/recurringbills` | bills | 130 | 11 fields | none: the list item has no amount | none |
| `get_recurring_bill` | `/recurring_bills/{recurring_bill_id}` | bills | | full record | | |
| `list_vendor_credits` | `/vendorcredits` | debitnotes | 200 | 12 fields | `total`, `currency_code` | `balance` or `total`, by vendor, branch or location, no age buckets |
| `get_vendor_credit` | `/vendorcredits/{vendor_credit_id}` | debitnotes | | full record | | |
| `list_vendor_payments` | `/vendorpayments` | vendorpayments | 200 | 15 fields | none: the list item has no currency | none |
| `get_vendor_payment` | `/vendorpayments/{payment_id}` | vendorpayments | | full record | | |

**The scopes.** Each scope is one of the 15 of `connect.ZOHO_BOOKS_SCOPES`.
`connect.ZOHO_BOOKS_SCOPE_OF_MODULE` maps each new module to the scope that
its OpenAPI file names. Zoho names the scope of a vendor credit
`ZohoBooks.debitnotes.READ`. The recurring expenses take the expenses scope,
and the recurring bills take the bills scope. No file names a scope outside
the 15.

So `connect.scoped` stays true, and a row of the 15-scope consent runs each
new op with no reconnect.

**The projection.** Each vendor list keeps the ids, the number, the vendor,
the dates and the status of each row. It also keeps the money fields,
`currency_code` and the branch or location. It drops the addresses, the
custom fields, the line items, the notes, the terms and the tags. A field
that a row does not hold reads null.

The expense row of the file names the customer that an expense bills, and
no vendor. The expense list takes `vendor_id` and `vendor_name` as filters,
so its projection keeps both.

**The pages.** Each vendor list reads 200 rows a page, with one exception.
The row of a recurring bill holds its `line_items` and near 50 more fields.
A large one is near 23 KiB raw, so 200 of them pass the raw cap of 4 MiB.
130 are near 3 MiB, the largest round page that keeps a quarter of the raw
cap free. The fence of §2.10a holds both rules.

**The totals.** Four lists have a total: the expenses, the purchase orders,
the bills and the vendor credits. Each row has `total` and `currency_code`.
Three lists have none:

- `list_vendor_payments`. Its row has `amount` and no currency field, as on
  the customer payments.
- `list_recurring_bills`. Its row has no amount.
- `list_recurring_expenses`. Its row has `total`, but that is the amount of
  one cycle, and `recurrence_frequency` changes from row to row. A sum would
  add a weekly amount to a yearly amount.

**The summaries.**

- `list_bills` adds `balance`, the part that is not paid yet, by vendor,
  branch or location. The age buckets come from `due_date`, as of the UTC
  date of the walk (§2.16 rule 14). So the chat can answer "the unpaid bills
  over 30 days, by vendor": `status=unpaid` and a summary of `balance` by
  vendor. The answer gives the buckets `31_60`, `61_90` and `over_90`.
- `list_vendor_credits` adds `balance`, the credit that is not used yet. A
  vendor credit has no due date, so it has no age buckets.
- The expenses, the purchase orders and the recurring lists have no
  summary. An expense and an order hold no open balance. The vendor
  payments have no currency field.

**The filters.** The rules of §2.10a apply. Each list takes the status, the
vendor id, the dates and the name and number keys that its file documents.
A name takes one word. `organization_id` stays a context key.

- `status` takes the words with no dot, such as `overdue` and `unpaid` on
  the bills. So no vendor list needs a `filter_by`. Each `filter_by` value
  of these files holds a dot, such as `Status.Open` or `PaymentMode.Cash`,
  and the builder refuses the key.
- The expense status `non-billable` holds a dash. Its shape takes a dash,
  and the closed grammar still refuses a dot and a space.
- `vendor-credits.yml` names no vendor filter. The chat finds a vendor with
  `search_text`.
- `recurring-bills.yml` documents many body fields as query keys. The op
  takes only the status, the vendor, the profile name and the dates.

**Before the first live read.** Each list key of the seven files is an
array, so no vendor list has the risk of `list_credit_notes`. One path
needs the first live read:

- `recurring-bills.yml` reads one profile on
  `/recurring_bills/{recurring_bill_id}`, with an underscore. The list and
  the update use `/recurringbills`. `get_recurring_bill` takes the path of
  the file. If Zoho answers 404 there, a later slice moves the op to
  `/recurringbills/{recurring_bill_id}`.

#### 2.10c The ledger and settings reads (API-10c-4, task 5392, built dark)

**The source.** Each path, query key, list key and scope comes from the same
OpenAPI files as §2.10a (`openapi-all.zip`, read on 2026-12-06). The same
method made the 20 new rows of `tests/unit/fixtures/zoho_books_oas_sales.json`.
It also gave each of the 36 older rows back with no change. Each new list
row with a `filter_by` also holds `filter_by_values`, the values that the
text of that key names.

**The operations.** Each op is a class A GET. The zip has a list op and a
get op for each of the nine modules. The template has 57 ops.

| Op | Path under `/books/v3` | Scope | Page | Projection | Total | Summary |
|---|---|---|---|---|---|---|
| `list_bank_accounts` | `/bankaccounts` | banking | 200 | 12 fields | none | none |
| `get_bank_account` | `/bankaccounts/{account_id}` | banking | | full record, no bank number | | |
| `list_bank_transactions` | `/banktransactions` | banking | 200 | 16 fields | none | none |
| `get_bank_transaction` | `/banktransactions/{bank_transaction_id}` | banking | | full record, no bank number | | |
| `list_chart_of_accounts` | `/chartofaccounts` | accountants | 200 | 10 fields | none | none |
| `get_chart_of_account` | `/chartofaccounts/{account_id}` | accountants | | full record, no bank number | | |
| `list_journals` | `/journals` | accountants | 200 | 10 fields | none | none |
| `get_journal` | `/journals/{journal_id}` | accountants | | full record | | |
| `list_projects` | `/projects` | projects | 200 | 9 fields | none | none |
| `get_project` | `/projects/{project_id}` | projects | | full record | | |
| `list_time_entries` | `/projects/timeentries` | projects | 200 | 16 fields | none | none |
| `get_time_entry` | `/projects/timeentries/{time_entry_id}` | projects | | full record | | |
| `list_users` | `/users` | settings | 200 | 7 fields | none | none |
| `get_user` | `/users/{user_id}` | settings | | full record | | |
| `list_taxes` | `/settings/taxes` | settings | 200 | 8 fields | none | none |
| `get_tax` | `/settings/taxes/{tax_id}` | settings | | full record | | |
| `list_currencies` | `/settings/currencies` | settings | 200 | 7 fields | none | none |
| `get_currency` | `/settings/currencies/{currency_id}` | settings | | full record | | |
| `get_contact_income_and_expense` | `/contacts/{contact_id}/incomeandexpense` | contacts | | full record, cap 64 KiB | | |
| `get_contact_profit_and_loss` | `/contacts/{contact_id}/profitandloss` | contacts | | full record, cap 64 KiB | | |

**The scopes.** Each scope is one of the 15 of `connect.ZOHO_BOOKS_SCOPES`.
`connect.ZOHO_BOOKS_SCOPE_OF_MODULE` maps each new module to the scope
that its OpenAPI file names. The accounts and the transactions of a bank
take banking. The chart of accounts and the journals take accountants. The time entries are under
`/projects`, so they take projects with the projects. The users, the taxes
and the currencies take settings. The taxes and the currencies are under
`/settings`, so the module is `settings`.

No file names a scope outside the 15. So `connect.scoped` stays true, and
a row of the 15-scope consent runs each new op with no reconnect. Each of
the 15 scopes now has an op. A row of the first consent (settings and
invoices) runs the users, the taxes and the currencies. Each other new op
answers 409 `needs_reconnect` for that row.

**The bank numbers.** `bank-accounts.yml` names `account_number` and
`routing_number` on the list row and on the read of one account.
`chart-of-accounts.yml` names `bank_account_number`. The chat needs no
number to answer a question about a balance or a transaction. So no
projection keeps one, and the six bank and account ops list them in
`secret_fields`. The gateway removes each such key at any depth of the
answer (§2.3 step 8), also from the full record of a get op.

`zoho_books._BANK_NUMBERS` holds `account_number`, `routing_number`,
`bank_account_number`, `iban`, `swift_code`, `bic`, `ifsc_code` and
`sort_code`. The last five are the forms of other regions and other files.
The list of time entries also leaves out `cost_rate` and `cost_amount`,
because they are the pay of a person. The read of one time entry and the
read of one user keep `cost_rate`.

**The projection.** Each list keeps the id first, the name, the dates, the
status and the money fields of each row. It drops the custom fields, the
notes, the tags, the documents and the bank rules. A large page of each list
is 67 to 167 KiB after the projection, under a quarter of the answer cap.
It is near 1 MiB raw, under the raw cap of 4 MiB. So each page is 200.

The journal row of the file names no `status`, and the status filter takes
it. So the projection keeps it, and it reads null where a row lacks it.

**No total and no summary.** The one-currency rule needs an amount and
`currency_code` in the row. Two lists have both, and a sum of either is
wrong:

- `list_bank_accounts`. The list holds the bank accounts and the credit
  card accounts. The balance of a card is a debt, so a sum adds that debt
  to the cash. One page holds each account of an org, and each row has its
  own balance.
- `list_bank_transactions`. `amount` has no sign, and `debit_or_credit`
  gives the way. A sum adds the money out to the money in.

The other rows name no `currency_code`. A journal names `currency_id`, and
the debits of a journal equal its credits. The chart of accounts names no
currency, and a sum of an asset and a liability means nothing. A project
and a time entry have hours and a rate. So no new list has a total or a
summary.

**The filters.** The rules of §2.10a apply. Each list takes the query keys
of its file that the chat needs, each with a closed shape.
`organization_id` stays a context key.

- Each `filter_by` value of the nine files holds a dot, such as
  `Status.Active` or `AccountType.Income`. So each `filter_by` is a choice
  (§2.16 rule 7). The chat sends a word, such as `status_active`, `income`
  or `previous_month`. The builder puts in the value. The choices of each
  list are the values of its file, no more and no less.
- `showbalance` of the chart of accounts is a bool. A choice pins the words
  `true` and `false`. With `true`, each row holds `current_balance`.
- An amount filter holds a dot, and a list of ids holds a comma. So no op
  takes `amount`, `total_greater_than`, `journal_ids` or `location_ids`.
- `last_modified_time` holds a time with `:` and `+`, so no op takes it.
- The account name and code take the variants of the file:
  `_contains`, `_starts_with` and `_ends_with`.

**The contact reports.** `get_contact_income_and_expense` and
`get_contact_profit_and_loss` read a report of one contact, under the
contacts scope. A report holds objects in objects, not a list. So each one is a get
op with no paging, no projection and no total. The file names no body of
either answer, only `code` and `message`.

The answer cap of each report is 64 KiB (`zoho_books._REPORT_ANSWER_CAP`),
the answer of a chat with no spill. The guard reads at most that. The
gateway refuses a larger answer with 422 `answer_too_large`, and no part
of it goes on. The fence is `test_api_zoho_books_projection.py`.

**The op search.** 57 ops leave room for 3 under the `MAX_FIND` of 60. So
this slice raises `MAX_FIND` to 80. `MAX_ORG_OPS` stays 50, and the order
`MAX_ORG_OPS <= MAX_FIND` holds. A find with no words of the 57 ops is
8,693 bytes, near 2,200 tokens. The fence holds it under 16 KiB.

**Before the first live read.** Each list key of the nine files is an array,
so no new list has the risk of `list_credit_notes`. Three facts need the
first live read:

- `projects.yml` and `time-entries.yml` type `page_context` as an array.
  The projection keeps it as Zoho sends it. These lists have no walk, so
  the end rule of §2.16 does not read it.
- `taxes.yml` types the key `tax` of the read of one tax as an array. A get
  op keeps the full record, so the type changes nothing.
- The file names no body of the two contact reports. The first live read
  shows the shape and the size.

**No delivery challans: the decision of task 5392.** `delivery-challans.yml`
names the scope `ZohoBooks.deliverychallans.READ` for each read. Zoho's
OAuth page (https://www.zoho.com/books/api/v3/oauth/) does not list that
scope. Zoho refuses a whole consent when it does not know one scope. So a
consent that asks for it can stop the connect of each org.

So the template has no delivery challan op, and the consent asks the same 15
scopes. The test `test_no_op_reads_the_delivery_challans` holds it.

**The owner act.** On a test org of Zoho Books, run one consent that asks
the 15 scopes and `ZohoBooks.deliverychallans.READ`. If Zoho accepts it,
and the token answer names the scope, a later slice adds the scope to the
consent and adds the ops. Each connected org then connects again for those
ops only (§2.2). If Zoho refuses the consent, the delivery challans stay
out.

### 2.11 The connect flow (API-2)

An admin connects Zoho Books in four steps. They are the start, the consent
at Zoho, the callback, and a pick when Zoho names several organizations.
API-2 builds the gateway half, dark behind `API_CONNECTIONS_ORGS`. API-5 builds
the console rows and the pick sheet.

**The routes.** `routes/integrations_api_connect.py` holds four routes under
`/integrations`. The pure helpers are in `connections/api/connect.py`.

| Route | What it does |
|---|---|
| `POST /integrations/api/zoho_books/start` | Gives the consent URL, with the Books scopes and a marked, signed state |
| `GET /integrations/api/zoho/callback` | Finishes the consent. The CRM BFF callback sends it each marked state |
| `POST /integrations/api/zoho_books/pick` | Finishes a consent that found several organizations, with one of them |
| `GET /integrations/api/zoho_books` | Gives the status, and the choices of the admin's own pending pick. It gives no token |

Each route needs `integrations:manage`. For an org that the flag does not
hold, each route answers 404 before the feature gate and the permission.

**The order of the callback.** It follows `routes/crm/connection.py::zoho_callback`.

1. Check the state: the MAC of `api.zoho_books.connect`, then the org and the
   member of the session. Then take the one-use mark of the state from Redis
   with GETDEL. Each refusal is the same 400, and Zoho gets no call.
2. A provider `error`, or no code, ends in a redirect with that code.
3. Check the accounts server and the location against `ZOHO_DATA_CENTRES`. A
   bad value is 400, and Zoho gets no call.
4. Exchange the code for tokens with the CRM's Zoho client. An API domain that
   is not a host of the template is 400, and the gateway revokes the new token.
5. Read `GET /books/v3/organizations` through `outbound_guard.request_https`.
   With no organization, revoke and fail. With one, go on. A reconnect has
   its own rule (FLOW-4, below). With several, seal
   the credential with `store.seal_value`. Keep it in `TenantRedis` for 600
   seconds under the state nonce, and send the admin to the pick.
6. Run the test read: `list_invoices` with `per_page=1` and the picked
   `organization_id`. A failure writes no row, keeps an older row as it is,
   and revokes the new token. `store.save_credential` always writes
   `connected`, so the test read runs before the save. FLOW-4 keeps the new
   token in one case (below).
7. Save under the advisory lock `api.connect:<org>:api:zoho_books`. Revoke the
   old refresh token after the commit.

**Three choices, made at API-2.** The owner may change each one.

1. **One redirect URI (option A).** Zoho holds one redirect URI for the
   client, the CRM's `/api/crm/oauth/zoho/callback`. A Books state starts with
   the public mark `zb.`. The CRM BFF callback sends a marked state to the
   Books route, and every other state to the CRM. The mark proves nothing. The
   purpose is only in the MAC, so a forged mark changes only where the state
   goes. Option B is a second URI in the Zoho console. That is an owner act
   (OWNER-GATE), and nothing here depends on it.
2. **The admin-only grant.** The admin, manager and member roles each hold
   `integrations:use:*` (§1, row 15). So the grant `integrations:use:api-zoho_books`
   alone keeps no member out. The connect writes `grant = admin` in
   `provider_meta`. While the grant is `admin`, API-3 and API-4 ask for
   `integrations:use:api-zoho_books` AND `integrations:manage`. Only the admin
   role holds `integrations:manage`, and the owner holds `*`. API-2 writes no
   role permission and no member override. Those writes are owner acts.
3. **The scopes.** `connect.ZOHO_BOOKS_SCOPES` holds the READ scope of each of
   the 15 Books modules that Zoho lists (API-10b, task 5217, 2026-12-05).
   `ZohoBooks.settings.READ` reads the organizations. `test_each_op_has_its_scope`
   maps each op of the template to a granted scope. Zoho
   refuses a whole consent for one unknown scope, so each name is copied from
   Zoho's OAuth page (https://www.zoho.com/books/api/v3/oauth/).

**Reconnect (FLOW-4, task 5243. Built dark behind
`API_RECONNECT_ORGS`).** A reconnect is a new
consent on an org that has a row, connected or disconnected.

| Rule | Flag off | Flag on |
|---|---|---|
| The row | The save updates the one row (AC8, `store.save_credential`) | The same |
| The grant and the settings | The save replaces `provider_meta`, and `connect.provider_meta` writes `grant = admin` (`connect.py`, `META_GRANT`). No route writes another grant today | Keep the stored grant for the same organization. The grant is the one setting of the row. Another organization gets `admin`. Take each other key from the new consent, the pick or the template |
| The Zoho organization | Several organizations always open the pick sheet. One organization connects with no check against the old one | See the table below |
| The test read and the old token | Run before the save, and the old refresh token is revoked after it | The same |

With the flag on, the callback decides with `connect.reconnect_pick`:

| The row | The consent | Result |
|---|---|---|
| None, or no valid stored id | One organization | Connects |
| None, or no valid stored id | Several | The sheet |
| Its `attention` is not `none` | Holds the stored one | Connects the stored one, with no sheet |
| It works (`none`) | Several, with the stored one | The sheet. An admin has no other way to change the organization |
| Any | Does not hold the stored one | The sheet, also with one organization |

- **The check under the lock.** Another admin can save another organization
  after the callback read the row. The save reads the row again under the
  lock. When the stored id differs and no person picked, it saves nothing and
  opens the sheet. A pick by a person needs no such check, and the last one
  wins, as before.
- **A failed test read.** With several organizations, the sheet opens and the
  new token stays, because the admin can have lost the stored one. With one,
  the connect fails as before.
- **A disconnect during a consent.** The save connects the row again, as
  before.
- **The mark.** With `?pick=`, the status names the stored organization in
  `previous_organization_id`. The row holds the id only, and no name. The
  sheet (`pickCopy` in `lib/apiConnect.ts`) marks that organization "In use
  now" on a row that runs (`none` or `more_access`), else "Used before". When
  this Zoho account does not have it, the sheet names its id and says how to
  keep it. When the row needs attention and the sheet still lists it, the test
  read failed. A short fault at Zoho can cause that, so the sheet offers the
  same one again first. The gateway sends no reason, so the sheet reads it from
  the row. A colleague who disconnects in that second makes the reason wrong.
- **Salesforce and the OAuth MCP servers.** They have no pick, so only the
  grant rule can apply. No route writes another grant, so nothing changes.

- **Another pending pick of the same admin.** An automatic connect ends it and
  revokes its token, as a new start does.
- **⚠️ The order of the flip.** Do not flip the flag before a release holds the
  marked sheet. Without it, the sheet cannot say that the old organization is
  not in this account.

**The owner decided (2026-12-27, task 5243).** D256 point 5 says that a
reconnect picks the same organization. A row that works and a consent with
several is the one exception: the sheet asks, with the present organization
marked.

A disconnect keeps `provider_meta` of the row (`store.disconnect`), so the
stored organization is there for the next consent. Each connect also writes a
new `consent_id` (`connections/store.py`, module note), so an account approval of
Studio asks again (open question FLOW-Q4).

**The console disconnect.** The row id of an API connection is
`api:zoho_books:<uuid>`. The console splits an `api:` id at its last colon
(`routes/integrations_connections.py::_split_id`). The disconnect revokes the
refresh token at Zoho, then drops the blob (`disconnect_books`).

**Done when.** Each line names its kind and its fence.

| # | Done when | Kind | Fence |
|---|---|---|---|
| AC1 | With the flag off for the org, each route answers 404, before the feature gate and the permission | AGENT-SAFE | `test_api_connect_zoho_books.py::test_ac1_flag_off_every_route_is_404_before_the_permission` |
| AC2 | A member with no `integrations:manage` gets 403 on each route | AGENT-SAFE | `test_ac2_no_manage_permission_is_403` |
| AC3 | A forged, expired, unmarked or other-purpose state, a state of another org or member, or a used state gets 400. Zoho gets no call | AGENT-SAFE | The `test_ac3_*` cases |
| AC4 | An accounts server, a location or an API domain off the list gets 400. An API domain off the template also revokes the new token | AGENT-SAFE | The `test_ac4_*` cases |
| AC5 | One organization gives one `connected` row: provider `api:zoho_books`, owning app `integrations`, scope `org`, public facts only, `grant = admin`. No code, token or secret reaches a response, a redirect, `provider_meta` or a log line | AGENT-SAFE | `test_ac5_one_organization_saves_a_connected_admin_row`, the sentinel case |
| AC6 | Several organizations write no row and one pending entry. A pick of an id outside the list gets 400. The state and the pick each work once | AGENT-SAFE | The `test_ac6_*` cases |
| AC7 | A failed test read writes no row, keeps an older row as it is, and revokes the new token | AGENT-SAFE | The `test_ac7_*` cases, `test_api_connect_r8.py` |
| AC8 | On a real database under FORCE RLS, org B cannot see or pick org A's row or pending entry. A reconnect updates the one row | AGENT-SAFE (R8) | `test_api_connect_r8.py` |
| AC9 | With `API_RECONNECT_ORGS` empty, each consent works as before. With it, each row of the reconnect table holds | AGENT-SAFE | `test_api_connect_reconnect.py` |
| AC10 | No automatic pick replaces an organization that another admin saved | AGENT-SAFE (R8) | `test_api_connect_reconnect.py`, `test_api_connect_r8.py::test_flow4_*` |
| AC11 | A disconnect and a reconnect keep the row id, the organization and the grant, in the column and in the sealed blob | AGENT-SAFE (R8) | `test_api_connect_r8.py::test_flow4_*` |

**The owner acts.** These are not part of the done-when list. The first real
consent against Zoho confirms the scopes and the paths. A value in
`API_CONNECTIONS_ORGS` or `API_RECONNECT_ORGS` on a box is an `enforcement-flip`. Option B is a change
in the Zoho console.

**Verification.**

```text
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -p no:xdist -rs tests/unit/test_api_connect_zoho_books.py tests/unit/test_api_connect_reconnect.py tests/unit/test_api_connect_r8.py tests/unit/test_api_no_env_credentials.py tests/unit/test_api_templates.py
cd workbench/control_plane && npx vitest run src/app/api/crm/oauth
```

The R8 file must show no skip.

**Known gaps, found by the review of API-2 (2026-11-19). API-5 owns them.**

- **A stranded pending token.** When the account has several Books
  organizations, the sealed credential waits in Redis for 600 seconds. If the
  admin leaves, Redis drops it, and nothing revokes the refresh token at Zoho.
  Zoho keeps 20 tokens for each user and client, so a stranded token can push
  out the CRM mirror's token. **Closed by API-5: start again, and cancel on
  close.** Three events end a pending entry: a new start, a newer consent of
  the same admin, and a close of the pick sheet. Each one revokes the pending
  token at Zoho and deletes the entry (`_drop_pending`). The close calls
  `POST /integrations/api/zoho_books/cancel`. A tab that
  closes sends the cancel as a beacon. A failed revoke stops nothing, and the
  log line holds counts only. **Accepted, named:** a tab that dies with no
  cancel still strands the token until Redis drops the entry. The gateway
  cannot revoke an entry that expired, because Redis dropped the sealed
  credential with it.
- **A dark org and `/pick`.** A malformed JSON body to `/pick` answers 422, not
  404, because FastAPI reads the body before the dependencies. The route shows
  that it exists. **Decided at API-5: accepted, low.** The BFF relay checks the
  two keys first, so a browser never sends a malformed body.
- **`pick` takes the nonce first.** `pick_zoho_books` read and deleted the
  pending entry before it checked the member. **Closed by API-5.** The pick
  reads the member of the entry first. Another admin who holds the nonce gets
  400, and the entry stays for its own admin.
- **The Studio fence.** `test_studio_connect_in_place.py` had an exemption,
  `_NOT_LISTED_YET`, for `api:zoho_books`. **Closed by API-5.** The connector
  list holds the row `api:zoho_books`, and the exemption is gone. The Studio
  grammar of a connection name takes `api:<template>`.
- **A large `/organizations` answer.** An account with about 40 or more Books
  organizations can pass the 64 KiB guard cap. The flow then fails closed with
  `context_unreadable`. **Decided at API-5: accepted.** The console tells the
  admin that Metorite cannot read the organizations, and the gateway saves
  nothing.

### 2.12 The console (API-5)

API-5 builds the console half of §2.11, dark behind `API_CONNECTIONS_ORGS`.

- **The switch.** The console reads `GET /integrations/api/zoho_books`. That
  route answers 404 for a dark org and 403 without `integrations:manage`.
  Both read as "not open", and the console then shows the old "Add API". No
  public flag reaches the browser.
- **"Connect an API".** In the API keys view, the tile "Add API" becomes
  "Connect an API". It opens a dialog with the T1 list first: the `api:` rows
  of the connector list (IN-11). The old custom path stays below the list.
- **Connect.** The button asks the BFF relay for the consent URL, and the
  browser goes to Zoho. The CRM callback sends the marked state back to the
  gateway (§2.11, choice 1).
- **The return.** The Connections view reads the address. `api_pick` opens the
  pick sheet with the choices that the gateway holds. `api_connected` reads the
  status, and shows the result card only when the status says `connected`.
  `api_connect_error` shows one sentence that says what to do. Each return does
  nothing while the status route is 404.
- **The result card (IN-9).** The gateway status carries the card of
  `acb_common.connector_result_card`. The card is never a modal.
- **Used by (IN-10).** The sheet of an API connection says that no app,
  workflow or chat tool uses it yet. The chat tools come with API-4. The
  disconnect asks once, and says that nothing stops.

The BFF relays are under `src/app/api/integrations/api/zoho_books/`. The words
and the rules are in `src/app/integrations/lib/apiConnect.ts`.

### 2.13 Salesforce, a host for each customer (API-11, task 4596)

> **Asked:** the owner, 2026-11-30 (task 4592), to connect Salesforce by MCP
> and by API. MCP is `integrations_console.md` §3.6.12 (IN-8e). The flag is
> `API_CONNECTIONS_ORGS`. The slice ships dark. The owner question on task 4596
> (open, 2026-11-30) decides the sign-in for a flip. Verified against the code
> at `origin/main` `6077e312b`.

**Why a new shape.** A Salesforce org answers on its own host, the **My
Domain**, such as `acme.my.salesforce.com`. No fixed host list can name it.
An admin of the customer makes an **External Client App** in that org. So
Metorite holds no Salesforce client and no Salesforce secret.

D-API-1 says one click for a first-party template. Salesforce gives no such path without an app
that Metorite publishes, so the owner decides this exception on task 4596.

**Rung** (`orchestration_playbook.md` §6d). The demo: the owner connects a
Developer Edition org on production, sees "connected", and the gateway read
route returns the recent records. API-4 (the chat tools) is not part of it.

**Non-goals.** The WS-MIR Salesforce mirror (`crm_connectors.md`, epic 2790).
The chat tools (API-4). Writes and a SOQL op.

Also out of scope: the JWT bearer flow, the web server flow, government and
China clouds, and any host outside the suffix.

**The host rule.** A template names `host_suffix` and no `hosts`.

| Rule | Value |
|---|---|
| The suffixes the code allows | `.my.salesforce.com` only, in `connections/api/template.py`. A template cannot add one |
| The input of the admin | The bare host, such as `acme-dev-ed.develop.my.salesforce.com`. The gateway trims spaces and one leading `https://` and one trailing `/`. It never parses the rest as a URL |
| The match | One `fullmatch` over ASCII on that host: a My Domain label, then at most one partition label of the closed list, then the suffix |
| The label | `[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?`, lower case, and it does not start with `xn--` |
| The partitions | `develop`, `sandbox`, `scratch`, `trailblaze`, `demo`, `patch` |
| The URL | The gateway builds `https://` plus the matched host |
| Where it is checked | At the connect, before any socket opens. At each call (`call.check_host`). At each token request, before the secret is sent. `connect.template_host` uses the same rule |
| The egress | `outbound_guard.request_https`: https on 443, a public address, no redirect |

Each host of the suffix is a DNS name of Salesforce, so the secret of a
customer reaches only Salesforce servers. A host of another customer refuses
the token and the secret.

**The sign-in: client credentials.** `SIGN_INS` gains `client_credentials`.
The template names the header `Authorization`, the scheme `Bearer`, no client,
and the token path `/services/oauth2/token`. The admin turns on the client
credentials flow in the app and picks a **Run As** user.

- Metorite posts `grant_type=client_credentials`, the client id and the secret
  in the body to the token path of the checked host.
- The answer holds an access token and `instance_url`, with no refresh token
  and no `expires_in`. `instance_url` must equal `https://` plus the checked
  host. Else the connect or the refresh fails.
- `expires_at` is now plus 600 seconds. `auth.needs_refresh` refreshes within
  5 minutes of it.
- `api_egress.refresher` gains the branch of this sign-in. It reads the host
  from the sealed credential only (`provider_meta[api_domain]` in the blob),
  checks it by the rule, and only then sends the secret. A plain column or a
  token answer never names the host of a refresh.
- `invalid_client_id`, `invalid_client` and `invalid_grant` raise
  `NeedsReconnect`, so the row reads `needs_reconnect` and nothing retries.

The connection reads what the Run As user can read.

**The ops.** All are class A, at the API version `v62.0`. None has `Paging`,
because the list ops page by an offset. Each limit shape takes 1 to 49.

| Op | Path | Arguments and shapes |
|---|---|---|
| `list_recent` | `/services/data/v62.0/recent` | `limit` |
| `search_records` | `/services/data/v62.0/parameterizedSearch` | `q`, one word `[A-Za-z0-9_-]{2,64}`. `sobject`. `overallLimit` |
| `get_record` | `/services/data/v62.0/sobjects/{object}/{record_id}` | The two path values |
| `list_views` | `/services/data/v62.0/sobjects/{object}/listviews` | `limit`, `offset` |
| `view_results` | `/services/data/v62.0/sobjects/{object}/listviews/{view_id}/results` | `limit`, `offset` |

| Shape | Pattern |
|---|---|
| `object`, `sobject` | `[A-Za-z0-9_]{1,80}` |
| `record_id`, `view_id` | `[A-Za-z0-9]{15,18}` |
| `limit`, `overallLimit` | A number from 1 to 49. The builder refuses 0, as it refuses a page size of 0 |
| `offset` | `[0-9]{1,4}` |

- There is no free SOQL op. A free query would open every field to the model,
  and the closed shape grammar refuses it (D-API-2).
- The path grammar (`_SEGMENT`) gains one segment form, the version
  `v[0-9]{1,3}\.[0-9]`. A dot stays refused everywhere else.
- `_check_hosts` accepts a template with a `host_suffix` and no `hosts`.
- The limits are 100 calls a minute and 15000 calls a day, the Developer
  Edition cap. The daily budget is half (§2.3).

**The routes.** In `routes/integrations_api_connect.py`, after the same flag
dependency. Each needs `integrations:manage`.

| Route | What it does |
|---|---|
| `POST /integrations/api/salesforce/connect` | Reads the body by hand: `domain`, `client_id`, `client_secret`. No 422 echoes a value. Checks the host, gets a token, runs the test read `list_recent` with `limit=1`, and saves the row under the lock `api.connect:<org>:api:salesforce`. A failure writes no row, keeps an older row, and revokes the new token |
| `GET /integrations/api/salesforce` | Gives the status and the domain. No token and no secret |

- The `client_id` and `client_secret` are 8 to 512 printable ASCII characters
  with no space.
- The row is provider `api:salesforce`, scope `org`, `grant = admin`. The
  secret and the host are in the sealed blob. `provider_meta` holds the API
  host, the client id, the template version, the op hash and the grant.
  `connect.PUBLIC_META_KEYS` gains `client_id`, and the Salesforce meta needs
  no `organization_id`.
- A new connect revokes the older token after the commit, when it differs.
- `integrations_connections._disconnect_registry` gains the `api:salesforce`
  branch. It revokes at `/services/oauth2/revoke` of the sealed host, then
  drops the blob.
- `acb_common/connector_list.json` gains the row `api:salesforce`, sign-in
  `key`, scope `org`, `chat_reads` false.

**The console.** The BFF relays are
`src/app/api/integrations/api/salesforce/`. "Connect an API" lists Salesforce
when the status route answers. The form asks for the My Domain, the consumer
key and the consumer secret, and shows the setup steps. The owner's page is
`docs/salesforce_connect.md` (IN-8e adds it, and this slice completes its API
part).

**Done when.**

| # | Done when | Fence |
|---|---|---|
| SF1 | A template with a suffix off the allowed list, or with both `hosts` and `host_suffix`, fails the validator. A segment with a dot other than the version form fails | `test_api_templates.py` |
| SF2 | A host off the rule is refused at connect, at call and at refresh, with no request sent: another domain, `my.salesforce.com.evil.com`, upper case, a trailing dot, `@` and userinfo, a backslash, `%2e`, a fullwidth or U+3002 dot, inner space, an IP, a port, a path, `xn--`, an unknown partition. A tampered plain-column host gets no POST | `test_api_connect_salesforce.py` (new) |
| SF3 | A Salesforce test double: connect, test read, one row, a call through the read route, then a refresh after expiry. `invalid_client_id` at a refresh marks `needs_reconnect` | The same file, `test_api_connect_r8.py` (extended, R8) |
| SF4 | A bad key, a failed test read, a bad body and an `instance_url` that differs from the checked host write no row | The same file |
| SF5 | No response, redirect, log line or `provider_meta` holds the secret or a token | The same file (sentinels) |
| SF6 | With the flag off, both routes answer 404 before the permission, and a bad body gets 404 | The same file |
| SF7 | Org B cannot see, call or disconnect org A's row (R8) | `test_api_connect_r8.py` |
| SF8 | The console shows the form only when the status route answers | A vitest under `src/app/integrations` |
| SF9 | A disconnect revokes at the sealed host and drops the blob. A reconnect revokes the older token | `test_api_connect_salesforce.py` |

**Verify API-11.**

```text
export METORITE_SCRATCH_SLOT=6 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -p no:xdist -rs tests/unit/test_api_templates.py tests/unit/test_api_connect_salesforce.py tests/unit/test_api_connect_r8.py tests/unit/test_api_connections_r8.py tests/unit/test_api_call_egress.py tests/unit/test_api_org_read.py tests/unit/test_api_no_env_credentials.py tests/unit/test_api_connect_zoho_books.py tests/unit/test_connector_list.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations
```

The R8 files must show no skip.

### 2.14 API-8a: a per-org template on the seam (task 4737)

> **Asked:** the owner, on task 3766 (answered 2026-12-01 13:06 UTC, "Yes,
> keep and build it"). AI Discovery of "Add API" stays the way to connect a
> new API. §8 records the amendment of D-API-6 and D-API-1. Verified against
> the code of main `e05f21cfe` (PR 3284 merged as `143942858`). The S3 audit
> (2026-12-01) said GO-NARROWED, and it split S3 into S3a and S3b.

> **The S4 audit (2026-12-02)** said GO-NARROWED. It split S4 into S4a and S4b, and it answered the open points of the S3 audit in "Discovery (S4)".

**The interaction.** An admin types the name of an API in "Connect an API".
Discovery shows a draft: the bare host, the sign-in and a list of read
operations. The admin confirms the host, ticks each operation to keep, and
types the key when the API needs one. Metorite runs one test read, and the row
then reads "connected". The chat reads it with `api_read`, as it reads Zoho
Books.

**Why a new seam.** Today each template is a file in the repository
(`connections/api/__init__.py` `TEMPLATES`). Each reader calls the static
`api_templates.template(name)`. A template of one org needs a store, and each
reader must load it from that store. The rest of the path stays: the routes,
the egress seam, the grant, the limiter and the chat tools.

**Non-goals.** Writes (D-API-4, API-9). OAuth for an org template. A member
connection. The `org_read` path and the graph read (KG-20). The end of the old
key-only rows and of the plugin store: a later slice does it after S5, with a
contract migration (R6).

**The earlier slices.** S0 and S1 of task 3766 repair the old "Add API" path
(the audit of 2026-12-01). This section starts at S3.

#### The store

| Option | Verdict | Why |
|---|---|---|
| A new table, `api_org_templates`, tenant-scoped, with FORCE ROW LEVEL SECURITY | **Recommended** | One row for each approved template of an org. It stays apart from the credential, and the seam reads it in the tenant session |
| `provider_meta` of `integration_connections` | Not taken | `connect.PUBLIC_META_KEYS` (`connect.py` line 101) is a closed list of public facts. A template is a body of third-party text, and each status read and console row loads `provider_meta` |
| New columns of `custom_api_definitions` | Not taken | That table is the old key-only store, and it retires (D-API-6, amended). Its keys are the `custom:<svc>:*` rows, which the old resolvers read beside `os.getenv` (IN-D7) |

**The table.** The columns are these:

- The tenant column, as `245_integration_connections.sql` has it. The policy
  is FORCE ROW LEVEL SECURITY, and the table passes the source gate of
  `tests/unit/test_tenant_coverage.py` with no exemption.
- `template_id`, which fits `TEMPLATE_ID_PATTERN`. The primary key is the
  tenant column and `template_id`.
- `version`, `body` (JSON of the approved template only) and `ops_hash`.
- `body_hash`: the hash of the template id, the host and the body. It covers
  the sign-in, the label and the host, and `ops_hash` does not. So a body
  that another writer changed does not load. The connect route is the only
  writer of `body`.
- `source` (`openapi` or `ai`), `source_url`, `host` (the confirmed bare host),
  `approved_by`, `approved_at`, `created_at` and `updated_at`.

The builder takes the migration number at build time (R1). The migration only
adds a table, so it is expand-only (R6).

#### The loader

One loader replaces the static `api_templates.template(name)` at each call
site that must see an org template. It lives in a new module,
`connections/api_org_templates.py`, because the package `connections/api`
does no I/O (the purity fence of `test_api_templates.py`).

1. A T1 id answers the object of `TEMPLATES`. The loader does not read the
   store, so an org row never takes the place of a T1 template.
2. **The kill switch.** The loader and `closed_list` read org rows only while
   `API_DISCOVERY_ORGS` holds the org. With the flag off, an org id answers
   None.
3. Else it reads the row in the caller's tenant session, and builds a
   `Template` from `body`. It runs `validate` with `CLIENT_HOSTS`, and then
   the org rules below. A row that fails answers None, and the log line
   `api.template_invalid` names the id only.
4. The loader answers None when `ops_hash` of the body differs from the
   `ops_hash` column. It also answers None when the hash of the id, the host
   and the body differs from `body_hash`. `ops_hash` stays as it is for a T1
   template. Never use it to find a change of the host or the sign-in.
5. A loaded org template is never `is_first_party`. So the chat frames its
   text (§2.4), and API-4 needs no change for it.

**The call limits and the stored body.** The stored body holds no limits, no
version, no id and no hosts. The loader builds them:

- `id` and `version` come from the columns. A connect sets `version` to the
  old value plus 1, and to 1 for a new row.
- `hosts` is `(("main", "https://" + host),)`, from the `host` column.
- `context` is empty.
- `limits` is `ORG_TEMPLATE_LIMITS = Limits(per_minute=60, per_day=None)`, a
  constant of `api_org_templates.py`. So the daily budget is
  `call.DEFAULT_DAILY_BUDGET` (500, `call.py` line 57).
- `label` and `summary` come from the draft.

A body that holds `limits`, `version`, `id` or `hosts` fails the load. So
does a body with any other key outside the draft shape, such as a pattern,
`answer_cap`, `paging` or `secret_fields`. The loader builds each op only
through `template.preset_operation`, from the preset names.

| Call site | Today | S3 |
|---|---|---|
| `routes/api_connections.py` `_resolve` (line 273) | `api_templates.template(name)` | The loader, in the same tenant session that reads the row |
| `routes/api_connections.py` `chat_connections` (about line 590) | The names are `sorted(TEMPLATES)` | The T1 ids and the approved ids of the org, in one tenant session and a constant number of queries: `org_ids`, then one batched read of the connection rows and one of the template rows (S3c) |
| `connections/api_egress.py` `ready` (line 298) | `refresher` (line 273) raises `sign_in_unsupported` for each kind but client credentials and the Zoho client | A branch for `none` and for `key_header` (below) |
| `routes/admin/integration_access.py` (line 164) | Lists `api-<id>` for the T1 ids only | Also lists the ids of the org, so an admin can grant a group (D-API-3) |
| `connections/api_org_read.py` (line 162) | The static call | No change. `org_read` stays T1 only |
| `kb_entities/graph_connections.py` (lines 240 and 442) | The static call | No change. KG-20 reads Zoho Books only |
| `routes/integrations_api_connect.py` (lines 98, 117 and 727) | The objects `ZOHO_BOOKS` and `SALESFORCE` | No change. S3 adds one more route for an org template |
| `orchestrator/api_tools.py` `_first_party` (line 207) | The static call | No change. The static call gives None for an org id, so the chat frames the text (OT13) |
| `routes/admin/my_integrations.py` `_api_rows` (line 163) | Reads the row of each `api` service of the list that it gets | It follows `closed_list` |
| `routes/integrations_connections.py` `_registry_label` (line 227) | The label of the connector-list row | No change. An org row reads "Api:<Id>" until S5 |

**The disconnect.** `_disconnect_registry` sends an `api:<id>` row whose id
is not a T1 id to `integrations_api_connect.disconnect_org_template`. Under
the connect lock `api.connect:<org>:api:<id>`, in one tenant transaction, it
deletes the template row and runs `store.disconnect`, which drops the sealed
key. A T1 row keeps its own path.

#### The org rules

The loader and the connect route both apply these rules. `validate` applies
the rules of a T1 template too.

- **The sign-in.** `SIGN_INS` (`template.py` line 99) gains `none`, for a
  public API. An org template takes `none` or `key_header` only. `basic` and
  `key_query` wait for a later slice. A template of kind `none` names no
  header, no scheme, no client and no query key.
- **The closed header list.** A `key_header` org template names a header of
  `ORG_KEY_HEADERS = ("Authorization", "X-API-Key", "Api-Key")`, and a scheme
  of `("", "Bearer", "Token")`. Else it fails the org rules as `sign_in`. The
  grammar `_HEADER` (`template.py` line 140) alone lets in `Host`,
  `Transfer-Encoding` and `Content-Length`.
- **No client.** An org template names no client. So a token of a Metorite
  client never goes to a host that an admin gave (§2.1).
- **GET only.** Each op is a GET of class A. A shape read needs the mark of
  the admin (§2.1).
- **The shapes.** Each path key and query key names a preset of a closed list
  in `template.py`, never a pattern (below).
- **One host.** The template holds one region and one origin: `https://`
  plus the confirmed bare host.

**The branch in `ready`.** For `none`, `ready` reads the sealed blob for the
host only. It skips `token_is_plain`, and `auth_headers` adds no sign-in
header. Today `auth_headers` gives `{"": ""}` for an empty header
(`connect.py` line 269). For `key_header`, the key is the access token of the
blob. It never needs a refresh, and the rule `MIN_SECRET` still binds.

- For both kinds, `ready` passes `needs_refresh=lambda *_: False`.
  `auth.needs_refresh` is True for an empty token (`zoho/auth.py` line 362).
- `refresher` does not raise for these kinds, because `ready` calls it at
  once (`api_egress.py` line 304). The refresh that it gives raises
  `SourceError` if a caller ever runs it, and nothing marks the row.

**The host in `ready`.** For both kinds, the host of the blob must equal
`provider_meta.api_domain`, as for client credentials (`api_egress.py` lines
323 to 328). A plain column that names another host gets 502
`untrusted_host`, and no request goes.

#### The shape presets

The T2 and T3 arguments take a shape from a closed list of presets in
`template.py`. The draft and the stored body name a preset. The loader takes
the pattern from the code, so a stored row never holds a pattern. The grammar
of `base` does not change, and `query_shape_is_closed` (`template.py` line 373)
stays as it is.

| Preset | Pattern | Where |
|---|---|---|
| `id` | `[A-Za-z0-9_\-]{1,64}` | Path or query |
| `number` | `[0-9]{1,9}` | Path or query |
| `page_size` | `[1-4]{0,1}[0-9]{1}` (the `_COUNT` of `salesforce.py`), with the bound `(key, 49)` of `Operation.bounds`. So the builder refuses 0, and the shape refuses 50 | Query |
| `word` | `[a-z_]{1,32}` | Query |
| `search_word` | `[A-Za-z0-9_\-]{2,64}` | Query |
| `date` | `[0-9]{4}-[0-9]{2}-[0-9]{2}` | Query |

`id` and `search_word` write the hyphen as `\-`. The form with a bare hyphen
fails `_SHAPE_GRAMMAR` (`base.py` line 101). Each preset must pass
`path_shape_is_closed` or `query_shape_is_closed` for its place. A parameter that fits no preset removes its op from the draft, and
the review screen says why. A new preset is a reviewed change to the code.

#### The ids

- The discovery gives a `service_id`. The template id is that value in lower
  case, with each character outside `[a-z0-9_]` changed to `_`. It must start
  with a letter, and it is cut to 32 characters. It must fit
  `TEMPLATE_ID_PATTERN`.
- The connect route refuses each id of `TEMPLATES` with 409 `id_reserved`.
- **Accepted risk.** A later T1 template can take an id that an org already
  holds. The loader then answers the T1 template, and the row reads
  `operations_changed`. The admin connects again under another id. A PR that
  adds a T1 template first checks that no org row holds its id.
  `_disconnect_registry` (`integrations_connections.py` lines 619 to 628)
  sends a T1 provider that it names to the revoke path of that T1.

#### The host rule

The model picks the base URL from third-party text. So the admin must see the
bare host and confirm it.

- The review screen shows the bare host in full, with no default tick. The
  body of the connect carries `confirmed_host`. It must equal the host of the
  draft, or the route refuses with 400 `host_not_confirmed`.
- At the save, the route checks the origin with `_check_origin`
  (`template.py` line 341). Then it checks it with
  `outbound_guard.check_mcp_url`: https on 443, and never a private or
  host-local address.
- At each call, `request_https` runs `check_mcp_url` again, and `check_host`
  checks the origin against the template.
- The sealed blob and `provider_meta.api_domain` hold the same host. `ready`
  refuses a mismatch (above).

#### The credential, the grant and the approval

- **The credential.** The key goes into `integration_connections` only,
  through `store.save_credential`, sealed. No new path reads a `custom:` key
  row or `os.getenv`. `test_api_no_env_credentials.py` covers the new
  modules.
- **No reuse of a sealed key.** Each `key_header` connect carries `key`, also
  a reconnect. A connect of kind `none` refuses a `key`. The key passes
  `connect.client_text_ok`: 8 to 512 printable ASCII characters. So a new host
  never gets the old sealed key.
- **The grant.** The connect writes `grant = admin` (D-API-3). An admin can
  grant a group later.
- **The approval.** The admin ticks each op. The route keeps the ticked ops
  only, and it saves nothing that the admin did not approve. The route
  computes `connect.ops_hash` over the kept ops, and the table row and
  `provider_meta` hold it. A new approval changes the hash, so the row reads
  `operations_changed` until an admin connects again (§2.2).
- **The test read.** The admin picks one approved op with no path key. The
  route runs it through the egress seam before the save. A failure writes no
  row and keeps an older row as it is.
  - The seam is `api_egress.test_read(template, origin, key, op) -> bool`. It
    builds a `Ready` in memory and calls `fetch`. An optional `record` gets
    the upstream status.
  - The admin gets `test_read_failed` and the upstream status, never the
    body.
  - `api_org_templates` joins
    `test_the_route_and_org_read_share_one_egress_seam`
    (`test_api_call_egress.py` line 419) as a module that calls no egress
    step.
- **The framing.** The label, the summary and each op name are third-party
  text. The chat frames them (§2.4). The console shows them as plain text.
  `validate` already refuses a field that holds a URL, a host or a secret.

#### The connect route (S3)

`POST /integrations/api/org/connect`, in `routes/integrations_api_connect.py`.
It needs `integrations:manage`. With either flag off for the org, it answers
404 before the permission. The flags are `API_CONNECTIONS_ORGS` and a new
flag, `API_DISCOVERY_ORGS`. Production holds `API_CONNECTIONS_ORGS=*`, so the
new flag keeps the slices dark. It is empty by default, and its flip is
OWNER-GATE (`enforcement-flip`).

1. Read the body by hand: `draft`, `approved`, `test_op`, `confirmed_host` and
   `key`. No 422 echoes a value.
2. Check the id rule and the reserved list.
3. Check the host rule.
4. Keep the approved ops. Expand the presets. Run `validate` and the org
   rules.
5. Run the test read with the template in memory and the key.
6. Take the org lock `api.org_templates:<org>` first, and then the advisory
   lock `api.connect:<org>:api:<id>`. The disconnect takes the two locks in
   the same order. Count the org templates under the org lock. Then, in one
   tenant transaction, write the template row and the connection row. The
   connection row is provider `api:<id>`, scope `org`, `grant = admin`.
   `store.save_credential` seals `provider_meta.api_domain`, and it is equal
   to the plain column.

The route spends one call of the limiter before the test read. A failed test
read answers `test_read_failed` and the upstream status only, and the log
line names no reason of the refusal.

The draft comes in the body, so S3 works with no discovery. S4 makes the
draft, and S6 sends a pinned draft.

**The draft: the wire shape of S3, S4 and S5.** This is the contract of the
three slices:

```text
{service_id, label, summary, host,
 sign_in: {kind: "none" | "key_header", header?, scheme?},
 source: "openapi" | "ai", source_url?,
 operations: [{name, path, title, path_keys: {key: preset}, query_keys: {key: preset}}]}
```

- The code sets `method = GET` and `cls = A` on each op.
- S3 has no paging, no total, no shape read, no secret fields and no
  `always_confirm`.
- `approved` is a list of op names. `test_op` is one approved op with no path
  key.
- `source_url` is optional, https only, and at most 500 characters. S3 never
  fetches it.

**The caps.** Each cap refuses with a code that holds no input value.

- The body is at most 64 KiB, as raw request bytes and as the stored `body::text` (65536 saves, 65537 is `over_cap`). A draft holds at most 50 ops, and an op at most
  10 query keys.
- An org holds at most 25 org templates. One more gets 409
  `too_many_templates`. The count runs under the org lock, so two connects
  of two ids cannot both pass it. `org_ids` lists each row, also a row past
  the cap.
- Each text is at most `MAX_TEXT` long, equals `strip_hidden(text)`, and holds
  no control character.
- `source_url` starts with exactly `https://`, and it holds no space. It
  holds no user name, no port, no query and no fragment (S3c, task 4876).
  The route stores the value that it checked. The body size is measured as
  Postgres writes `body::text`. So no draft that the plan accepts can break
  a CHECK of the table.
- The connect spends one call of `mcp_tools._spend`, in the API namespace,
  before the test read.

#### Discovery (S4)

S4 makes a draft and saves nothing. It has two halves, and each half is one pull request.

- **S4a, the document draft.** The admin gives the https address of an OpenAPI document. The gateway fetches it once and converts it. No model call runs.
- **S4b, the AI draft.** The admin types the name of an API. The model drafts GET operations from its own knowledge. The call spends the credits of the org.

**The route.** `POST /integrations/api/org/draft`, in `routes/integrations_api_connect.py`, beside the connect route. With `API_DISCOVERY_ORGS` off for the org, it answers 404 before the permission. It needs `integrations:manage`. The body is `{document_url}` for S4a or `{name}` for S4b, never both.

`discover_api` stays the route that lists candidates. It does not fetch, and it does not draft. `discover_api` is live for each org with no flag, and it answers up to six candidates. A draft is for one API, and each fetch goes to an address that the admin sent.

**The fetch (S4a).** The fetch, the parse and the converter live in a new module, `connections/api_discovery.py`.

1. `document_url` starts with exactly `https://`. It holds no user name, no port, no query and no fragment. An `@` in the path, as in `/npm/x@1.2/openapi.yaml`, is allowed. It is at most 500 characters and passes `text_ok`. Else the route answers 400 `bad_document_url`, and no lookup runs.
2. The gateway sends one GET through `outbound_guard.request_https`, with `max_bytes=DOCUMENT_MAX_BYTES` (4 MiB) and `total_s=DOCUMENT_TOTAL_S` (20 seconds). The request holds `Accept` only. It holds no sign-in header, no cookie and no key.
3. A refusal of the guard answers 400 `untrusted_document_host`. A host name that does not resolve answers 502 `document_unreachable` with no status. A 3xx answers 400 `document_redirects`. Another status that is not 2xx answers 502 `document_unreachable` with the status only. A cut answer gets 413 `document_too_large`.
4. A `Content-Encoding` other than `identity` answers 415 `bad_document_type`, and so does `text/html`. The guard reads raw bytes, so it decompresses no answer.
5. JSON goes through `json.loads`. YAML goes first through the C event parser of PyYAML, and an anchor or an alias answers 422 `document_unsafe`. Then `CSafeLoader` loads it.
   - The scan also refuses a scalar of more than 64 characters that the loader would build as a number or a time, with `document_unsafe`. The constructor of PyYAML is quadratic for a base-60 number such as `1:1:1`. The scan reads a tag as the composer does: no tag, or the tag `!`, resolves the value in any style, so `! "1:1"` counts too.
   - The JSON text gets its node count before `json.loads` builds a tree. So a document of 200,001 nodes costs no tree in memory. The string pattern of the count has no backtracking, and an unterminated string takes the rest of the text.
   - **The process bound.** The scan, the parse and the converter run in a child process, `connections/api_document_child.py`, never in the gateway process. The child imports the pure module `api_document`, PyYAML and the standard library. `api_document` loads `api/template.py` and `api_org_rules`, and `api_org_rules` loads `acb_skills.hidden_text` and `reply_card`. The child gets the allowlisted env of `child_env`, a new temp dir and a new session. It caps its CPU time at 5 seconds, its memory at 768 MiB and its descriptors at 16. It lowers its priority with `os.nice(10)`. It writes no core file, starts no process and grows no file.
   - **The confinement on Linux (task 4900).** The child calls `confine(1)` of `acb_skills/child_confine.py` after its imports. It does this before it reads a byte of the document. Landlock lets it read only the Python and library dirs, and it can write no file. The seccomp filter refuses a socket and a signal to another process.
   - **Fail closed (task 4900).** Off Linux, the draft route answers 503 `draft_unavailable`. So does a Linux box with no Landlock, or with a filter that does not install. Each other fault before the first byte of stdin gives the same answer: a missing `child_confine.py`, an import, the warm-up or a limit. In each case the child reads nothing and answers the fault `unavailable`, and no draft comes back. No flag and no test hook turns this off.
   - The parent kills the child after 10 seconds, or when its answer passes 256 KiB. A child that ends any other way than with one valid answer gives 422 `document_too_costly`. At most 2 children live in one gateway process. A caller that finds no slot in 3 seconds gets 503 `busy`. A child that does not start gives 503 `draft_unavailable`. A YAML document near the node cap costs about 2 seconds and a little over 100 MB in the child, inside these caps.
6. The parsed tree has a depth of at most 64 and at most 200,000 nodes. Else the route answers 422 `document_unsafe`.
7. The document is OpenAPI 3.0, OpenAPI 3.1 or Swagger 2.0. Else the route answers 422 `not_openapi`.

**The conversion (S4a).** A new pure converter, `draft_from_document`, makes the draft. `_openapi_to_tool_defs` takes each method, copies third-party text and has no cap. So S4 does not use it, and it stays for the plugin store until that store retires.

- The converter reads `get` operations only. It stops after 2,000 path items or 5,000 operations, and the answer then says `truncated`.
- A `$ref` resolves only as a local pointer that starts with `#/`, in at most 8 steps. An external `$ref` or a loop removes the op. No `$ref` causes a request.
- A `$ref` longer than 256 characters, or with more than 64 parts, is `bad_ref` before the split. One document spends at most 20,000 `$ref` steps. Past that, the walk stops and the answer says `truncated`.
- The path of an op is the base path of the server plus the path in the document. A placeholder name goes to snake case. A segment that fails the segment rule of `template.py` removes the op. A path that ends in `/` removes the op.
- Each parameter maps to a preset by the table below. A required parameter that fits no preset removes the op. An optional query parameter that fits no preset leaves the draft, and the op stays. A required header or cookie parameter removes the op. An op keeps at most 10 query keys, the required keys first.
- The op name is `operationId` in snake case, or `get_` plus the path segments. A second op with the same name takes `_2`, `_3` and so on.
- The title is `summary` when it passes `text_ok` and the plain-field rule of `validate`. Else the converter makes the title from the op name. The converter never reads a `description`.
- Each op passes `template.preset_operation` and `validate_org` alone, or it leaves the draft. The answer gives the code of each removal.
- A test candidate is an op with no path key and no required query key, because the test read sends no argument. The draft does not hold the required mark, so `OP_KEYS` stays closed.
- The draft keeps at most 50 ops, in the order of the document. When none of them is a test candidate and a later op is one, the first such op takes the place of the 50th.
- A draft with no test candidate answers 422 `no_test_op`, because `plan_connect` could never accept it.

| Parameter | Preset |
|---|---|
| Path, integer | `number` |
| Path, string | `id` |
| Query, integer, named `limit`, `per_page`, `page_size`, `pageSize` or `count` | `page_size` |
| Query, other integer | `number` |
| Query, string of format `date` | `date` |
| Query, enum whose values each fit `[a-z_]{1,32}` | `word` |
| Query, boolean | `word` |
| Query, other string | `search_word` |

**The host (S4a).** The admin confirms the host at the connect. S4 never puts the host of the document in place of the host of the server without a word.

- The draft host is the host of the first usable entry of `servers`. For Swagger 2 it is `host`, when `schemes` holds `https`. A usable entry is https, with no port, no user name, no template variable, no IP and no label that starts `xn--`. Its origin passes `_check_origin`.
- A relative server URL, or no `servers` entry, gives the host of the document.
- With no usable entry, the route answers 422 `no_usable_server`.
- The answer holds `document_host` and `host_differs`. S5 shows the two hosts when they differ.

**The sign-in (S4a).** An `apiKey` in a header of `ORG_KEY_HEADERS` gives `key_header` with no scheme. An http `bearer` scheme gives `Authorization` with `Bearer`. No scheme gives `none`. Each other scheme answers 422 `sign_in_unsupported`, with a `kind` of `key_query`, `basic`, `oauth2`, `openid`, `header` or `undefined`. A requirement name with no scheme definition is `undefined`.

- An op with its own `security` uses it. Each other op uses the top-level `security`, or each defined scheme when the document has none. The converter reads at most 50 requirements and 20 scheme names of one list.
- After the walk, the first kept op that signs in sets the sign-in of the draft. Each kept op with another sign-in then leaves the draft as `sign_in_differs`. A swap of the 50th op cannot leave a stale sign-in.
- An op whose requirement fits no draft sign-in leaves the draft as `sign_in_unsupported`. When no op stays and one left for this reason, the route answers 422 `sign_in_unsupported` with the `kind` of the first such op.

**The id (S4a).** `service_id` comes from `info.title`. When `template_id_of` gives no id, the id is `api_` plus the first label of the host. A T1 id answers 409 `id_reserved`, so S5 can point to the built-in connector. `replaces_existing` is True when the org holds a template of that id.

**The AI draft (S4b).**

1. It runs only while `routed.routing_is_on()`. Else it answers 503 `ai_unavailable`, and no call runs.
2. The one meter path is `acb_llm.context.acompletion_with_fallback`, as `routes/project_rules_propose.py` calls it. The call passes `source="integrations"`, `feature="integrations.discover"`, a `client_ref`, JSON mode, no thinking and no tools. The Console Router bills the org and writes the usage row. A 402 of the Router answers 402 `no_credits`. After 40 seconds the route answers 504. No call is tried again.
3. The prompt holds the name that the admin typed, in the untrusted frame of `acb_skills.untrusted`. It holds no document text and no web search result.
4. The answer fits a closed JSON shape: the draft keys and `openapi_url`. Each op goes through the checks of S4a. The draft has `source` `ai` and no `source_url`.
5. A valid `openapi_url` goes back as `suggested_document_url`. The gateway never fetches it. The admin can send it as `document_url`.
6. `guessed` is True. S5 tells the admin that each op is a guess of the model, and that the test read checks one op only.

**The warning of S5.** S5 shows `ADDED_API_WARNING` of `approvalsModel.ts` before the admin approves an operation (`ai_studio_rows/CONN-3b.md`).

**The limits (S4a and S4b).** Each draft spends one call of `mcp_tools._spend` in the namespace `api-discover`. It also spends one call of `api_egress.spend_day` in that namespace, with the counter `org` and the cap `DISCOVER_DAILY_CAP` (30). Both run before the fetch or the model call. Over a limit, the route answers 429 with `Retry-After`. When the cache does not answer, the route answers 503, and nothing goes out.

**The answer, the contract of S5.**

```text
{draft: {DRAFT_KEYS}, test_op_candidates: [op name],
 document_host: str | null, host_differs: bool, guessed: bool,
 dropped: [{op: str | null, reason: code}], truncated: bool,
 counts: {seen, kept, dropped}, replaces_existing: bool,
 suggested_document_url: str | null}
```

- `draft` holds the keys of `DRAFT_KEYS` only, and S5 sends it back unchanged. A draft of S4a holds the checked `document_url` as `source_url`.
- `test_op_candidates` holds at least one name: each op with no path key and no required query key.
- With each op approved, the first candidate as `test_op` and the host confirmed, `plan_connect` accepts the draft.
- The refusals: 400 `bad_document_url`, `untrusted_document_host`, `document_redirects`. 413 `document_too_large`. 415 `bad_document_type`. 409 `id_reserved`. 422 `bad_body`, `document_unsafe`, `document_too_costly`, `not_openapi`, `no_usable_server`, `sign_in_unsupported` (with `kind`), and `no_operations` and `no_test_op` (each with `dropped`). 429 `rate_limit` or `discover_daily_cap`, with `Retry-After`. 502 `document_unreachable` (with `status` when the host answered). 503 `limiter_unavailable`, `budget_unavailable`, `busy` or `draft_unavailable`.
- `dropped` holds at most 50 entries. `op` is a name that fits the op pattern, or null. No field outside the draft holds text of the document or of the model.

**The log.** One line, `api.discover_draft`: the mode, the draft host and the counts. It never holds the path or the query of `document_url`, the document or the answer of the model.

**`discover_api` (S4b).** With `API_DISCOVERY_ORGS` off, its answer does not change. With the flag on, each result also has `host` (a bare host, else empty) and `openapi_url` (an address that passes rule 1 of the fetch, else empty). It fetches nothing. For each org, it names the app `integrations` and the feature `integrations.discover` on the meter. It answers 402 `no_credits` for a 402 of the Router.

**Built (S4a, 2026-12-02).** The code adds these rules where the text above is silent:

- A timeout of the fetch, a host name that does not resolve, or a fault of the transport answers 502 `document_unreachable` with no status.
- A body other than `{document_url}` answers 422 `bad_body`. S4b adds `name`.
- A draft with no op answers 422 `no_operations`, because `plan_connect` needs one op.
- A path longer than `MAX_TEXT` (200 characters) removes its op, because `plan_connect` holds each text to that length.
- The draft is at most 48 KiB (`DRAFT_MAX_BYTES`), so the connect body fits 64 KiB. An op past that size leaves the draft as `too_large`.
- A server host with a private last label (`PRIVATE_SUFFIXES`) is not usable.
- **The parent trusts no field of the child (task 4900).** It computes `document_host` from the checked address. The draft must name that address as `source_url`, its own id as `service_id` and its own host as `host`. Then the parent runs the existing rules again. They are the id rule, the T1 ids, `public_host`, the closed shape of `DRAFT_KEYS` and `OP_KEYS`, and `text_ok`. The last is `template_from_body` with `validate_org`. The test candidates must be distinct op names with no path key. `kept` must equal the op count and be at most `seen`, and `dropped` must agree with `dropped_count`. A draft that fails one is the fault `bad_answer`, so 422 `document_too_costly`. The parent first walks the draft with `check_tree`, with no recursion. So a draft nested past 64 levels is `bad_answer` with the check `depth`, never a 500. An answer that `json.loads` cannot read for its depth is `bad_answer` too.
- **The fault log (task 4900).** Each fault of a child writes one line, `api.draft_child_fault`. It holds the fault class only (`no_start`, `timeout`, `flooded`, `crash`, `bad_answer`, `memory`, `failed` or `unavailable`) and, for `bad_answer`, the name of the check. For `unavailable` it also holds `step`, the closed name of the step that failed before stdin, from `api_document_child.STEPS`. Examples are `not_linux`, `no_landlock`, `no_libyaml`, `load_confine` and `imports`. The parent logs a step only when it is in that list, and it uses the step for nothing else. The line never holds the address, the document or the answer. `unavailable` and `no_start` come from the box, never from a document, because each comes before the first byte of stdin. So an operator can tell a broken deploy from a costly document.
- A box whose PyYAML has no libyaml fails the warm-up of the child, before stdin. So it fails closed for each document: 503 `draft_unavailable`, with the step `no_libyaml` in the log. The child never answers 415 `bad_document_type`, and the parent takes such an answer as `bad_answer`.
- **Accepted risk (task 4900): `settle()` is order-dependent.** The first kept op that signs in sets the sign-in of the draft. A document can put one op with another sign-in first and so drop the rest as `sign_in_differs`. The admin sees each drop and approves the draft, so the risk is a worse draft, never a wrong key. A rule that takes the sign-in of most ops would hold better. It stays an open point.

The first scheme of a requirement list that maps wins, and an empty requirement allows `none`. The codes of `dropped` are `bad_path`, `no_preset`, `header_param`, `too_many_query_keys`, `external_ref`, `ref_loop`, `bad_ref`, `sign_in_unsupported`, `sign_in_differs`, `too_many_ops`, `too_large`, and `rule_` plus a rule of `validate_org`.

**Built (S4b, 2026-12-02).** The code adds these rules where the text above is silent:

- The AI draft lives in `connections/api_discovery_ai.py`, so `api_discovery.py` still calls no model. The checks of the answer are `api_document.draft_from_model`. Each model op passes the same `_Ops.keep` as a document op.
- A name is 1 to 100 characters after a strip and passes `text_ok`. Else the route answers 400 `bad_name`.
- The Router check runs before the limits, so a 503 `ai_unavailable` spends no limit.
- The call uses the tier `tier-balanced` and asks for at most 25 ops. A timeout answers 504 `ai_timeout`. Another refusal or fault answers 503 `ai_refused`.
- The model text is at most 64 KiB and 20,000 JSON nodes, checked before the parse. Text that fails, or is not one JSON object, answers 502 `bad_ai_answer`. The parse runs in the gateway process, because the cap bounds it.
- Task 4900: the model answer is parsed and converted in the gateway process, not in the confined child. A review found one superlinear step there: `_snake` backtracked, and a path segment of 32,000 capitals took about 9 seconds. `_snake` is now linear, and the name of an op reads at most `MAX_TEXT` characters of the path. A test holds that the time of each hostile shape grows linearly up to 60,000 characters (task 4955).
- Task 4900, verify round 2: a second fixed cost was found. `template._size_shape_exceeds` runs about 10,000 probes for each `page_size` bound, and `validate_org` asks it for each kept op. A model answer of 12 KB with 50 ops of 10 `page_size` keys took 1.2 seconds. `_check_draft` of a 20 KB document took up to 0.57 seconds. The answer depends only on the pattern and the bound, so it is now cached (at most 256 pairs). Both now take about 0.015 seconds. `test_s4af_7_the_cached_probe_gives_the_old_answer` holds the old answer for each shape and bound. `test_s4af_7_page_size_keys_cost_one_probe` holds that each case costs one probe (task 4955).
- After that fix, each step of the model path and of `_check_draft` was timed again with hostile shapes. None took more than 0.02 seconds. The shapes were 50 ops of 10 keys of each preset, 50 ops of 25 keys and 100 ops of 32 mixed keys. They also were ops with path keys, and a document of 50 ops of 25 mixed parameters.
- Open point (task 4900): a new step on the model path runs in the event loop. Give it the same timing test, or move the parse to the draft child.
- A host that is not a bare public host answers 422 `no_usable_server`. A sign-in other than `none` or a `key_header` of `ORG_KEY_HEADERS` and `ORG_KEY_SCHEMES` answers 422 `sign_in_unsupported`. No `sign_in` gives `none`.
- The summary of an AI draft is a fixed text, never the text of the model. A model op has no required mark, so each op with no path key is a test candidate. An op that is not an object leaves as `bad_op`.
- An AI draft answers `document_host` null and `host_differs` false.
- `discover_api` takes `host` only when it is a bare public host. The meter names come from the run context, and the member stays as the session bound it. Another refusal of the Router stays 502.
- Open: the limits of `discover_api` for each org (Q3 of the audit). The text above does not decide it, so S4b leaves the old route with no limiter.

**IN-D15.** The Console already meters the discovery call. Task 2449 A6 sent it through `acb_llm.client.complete` to the Console Router, which bills the org and answers 402 at the hard cap (D19.3). S4b adds the names, the 402 answer and the limits. The usage row is a row of the Console, so S4 needs no migration.

#### Acceptance

**Task 4955:** no test holds a figure in seconds from OT34, OT37, OT53, OT56 or OT61, because a clock measures the runner. The tests hold the answer code, the fault of the child, a count of work or a linear ratio. A 30-second guard catches a hang. The figures stay as design limits (ADVISORY, R7).

| # | Done when | Slice | Fence |
|---|---|---|---|
| OT1 | The table is tenant-scoped with FORCE ROW LEVEL SECURITY, and the source gate passes with no exemption | S3b | `test_tenant_coverage.py` |
| OT2 | The loader answers the T1 object for a T1 id, also when the org holds a row of that id | S3b | `test_api_org_templates.py` (new) |
| OT3 | A row that fails `validate` or the org rules loads as None, and the log line holds the id only | S3b | `test_api_org_templates.py` |
| OT4 | `_resolve`, `chat_connections` and `integration_access` read the loader. `org_read` and the graph read stay T1 only | S3b | `test_api_org_templates.py`, `test_api_org_read.py` (extended) |
| OT5 | Sign-in `none` calls with no sign-in header. `key_header` sends the sealed key. Neither asks for a refresh | S3a | `test_api_call_egress.py` (extended) |
| OT6 | A template with a pattern in place of a preset, a client, a method other than GET, or two hosts fails the org rules. Each preset passes the closed grammar | S3a | `test_api_templates.py` (extended) |
| OT7 | A T1 id gets 409 `id_reserved`. An id off the pattern gets 400 | S3b | `test_api_org_templates.py` |
| OT8 | A host that the admin did not confirm, a private address, an IP, a port or http writes no row (S3b). A plain host that differs from the sealed host gets no request (S3a, the check in `ready`) | S3a, S3b | `test_api_call_egress.py` (extended), `test_api_org_templates.py` |
| OT9 | Only the approved ops reach the store. The row and `provider_meta` hold the same `ops_hash` | S3b | `test_api_org_templates.py` |
| OT10 | A failed test read writes no row and keeps an older row | S3b | `test_api_org_templates_r8.py` (new, R8) |
| OT11 | Org B cannot load, call or see the template of org A (R8, no skip) | S3b | `test_api_org_templates_r8.py` |
| OT12 | No new path reads a `custom:` key row or `os.getenv`. No answer, log line or `provider_meta` holds the key | S3b | `test_api_no_env_credentials.py` (extended), sentinel cases |
| OT13 | Find, describe and the brief frame the text of an org template | S3b | `test_api_chat_tools.py` (extended) |
| OT14 | With either flag off, the connect route answers 404 before the permission | S3b | `test_api_org_templates.py` |
| OT15 | The draft route gives a draft of GET ops only. An op with a required argument that fits no preset leaves the draft. The route writes no row | S4a | `test_api_discovery_draft.py` (new), `test_api_discovery_r8.py` (new, R8) |
| OT16 | Only `connections/api_discovery.py` and `crm_sources/salesforce/` pass a cap to the guard. `MAX_ANSWER_BYTES` stays 64 KiB | S4a | `test_outbound_guard_cap.py` (extended) |
| OT17 | The review screen shows the bare host with no default tick, and sends `confirmed_host` | S5 | A vitest under `src/app/integrations` |
| OT18 | On `dev_up`, a pinned draft of JSONPlaceholder connects with sign-in `none` and no model call. The read route of the connection gives the posts. With `API_CHAT_ORGS` and `CONNECTED_SYSTEMS_ORGS` set for the seeded org, the chat reads them too | S6 | The walk record and its captures on the task |
| OT19 | The presets use the patterns of the table above. A `page_size` key refuses 0 and 50 | S3a | `test_api_templates.py` (extended) |
| OT20 | A header outside `ORG_KEY_HEADERS`, or a scheme off its list, fails the org rules as `sign_in` | S3a | `test_api_templates.py` (extended) |
| OT21 | A reconnect with no `key` gets 400 and sends nothing. A new host never gets the old sealed key | S3b | `test_api_org_templates.py` |
| OT22 | Each cap of "The caps" refuses with a code that holds no input value. Two connects of two ids at 24 rows end with 25 rows and one 409. No accepted draft breaks a CHECK of the table | S3b | `test_api_org_templates.py`, `test_api_org_templates_r8.py` |
| OT23 | The loader sets the limits from `ORG_TEMPLATE_LIMITS`. A body with `limits`, `version`, `id` or `hosts` fails the load | S3b | `test_api_org_templates.py` |
| OT24 | With `API_DISCOVERY_ORGS` off, the loader and `closed_list` ignore the org rows. An `ops_hash` that differs from the column loads as None | S3b | `test_api_org_templates.py` |
| OT25 | After a disconnect, `fresh_credential` gives None, the route answers 404, and nothing goes out | S3b | `test_api_org_templates_r8.py` |
| OT26 | Sign-in `none` sends no sign-in header and never refreshes. A sealed `key_header` key shorter than 8 characters gets 503 `credential_unusable` | S3a | `test_api_call_egress.py` (extended) |
| OT27 | The flag fences pass: the registry order, the reload, the sorted doc, and `env_guard` operator-only | S3b | `test_flag_registry.py`, `test_flag_reload.py`, `test_flag_doc_sorted.py` |
| OT28 | `api_egress.test_read` sends one request through `fetch`, answers a bool, and gives the upstream status but never the body. It sends nothing for a host off the template, a short key, or a key for `none` | S3a | `test_api_call_egress.py` (extended) |
| OT29 | A connect of kind `none` with a `key` gets 400 and sends nothing. A stored body with a changed `sign_in.header` does not load until an admin connects again | S3b | `test_api_org_templates.py`, `test_api_org_templates_r8.py` |
| OT30 | With `API_DISCOVERY_ORGS` off, the draft route answers 404 before the permission. Without `integrations:manage`, it answers 403. Neither case sends a request | S4a | `test_api_discovery_draft.py`, `test_api_discovery_r8.py` (R8) |
| OT31 | Each of these values of `document_url` answers 400 `bad_document_url`, and no DNS lookup runs: http, a user name, port 8443, a query, a fragment, a control character, 501 characters | S4a | `test_api_discovery_draft.py` |
| OT32 | The route makes exactly one call of `outbound_guard.request_https`, with `max_bytes=DOCUMENT_MAX_BYTES` (4 MiB) and `total_s=DOCUMENT_TOTAL_S` (20). The headers hold `Accept` only, with no sign-in header, no cookie and no key | S4a | `test_api_discovery_draft.py` |
| OT33 | A 3xx gives 400 `document_redirects`. A refusal of the guard gives 400 `untrusted_document_host`. A cut answer gives 413 `document_too_large`. A status that is not 2xx gives 502 `document_unreachable` with the status only. A `Content-Encoding` that is not identity, or `text/html`, gives 415 `bad_document_type`. No case gives a draft | S4a | `test_api_discovery_draft.py` |
| OT34 | A YAML anchor or alias (a billion-laughs document), a depth of 65 (a list or a map), more than 200,000 nodes, and JSON nested past the recursion limit each answer 422 `document_unsafe` in under 2 seconds. The YAML scan refuses 200,001 nodes before the loader runs | S4a | `test_api_discovery_draft.py` |
| OT35 | A document that is not OpenAPI 3.0, OpenAPI 3.1 or Swagger 2.0 answers 422 `not_openapi` | S4a | `test_api_discovery_draft.py` |
| OT36 | A `$ref` resolves only as a local `#/` pointer, in at most 8 steps. An external `$ref` removes its op, and so does a loop, and so does a ref of more than 256 characters or 64 parts. The whole route makes one network call | S4a | `test_api_discovery_draft.py` |
| OT37 | The hostile document (instructions in descriptions, a server of `https://169.254.169.254` and of `http://localhost`, the paths `/a%2Fb` and `/x/../y`, 10,000 paths) gives no draft text from a description and no private host. The bad paths are in `dropped`, `truncated` is true, the answer is under 64 KiB, and the run takes under 5 seconds | S4a | `test_api_discovery_draft.py` |
| OT38 | Each row of the preset table maps as the table says. A required parameter that fits no preset removes its op. An optional query parameter that fits no preset leaves the draft, and the op stays. A required header or cookie parameter removes its op. An op keeps at most 10 query keys, the required keys first | S4a | `test_api_discovery_draft.py` |
| OT39 | Each op that the draft keeps passes `preset_operation` and `validate_org` alone, and an op that fails `validate_org` leaves with its `rule_` code. The op name and its `_2` suffix, the snake case of a placeholder, the trailing `/` and the rule of the 50th op hold | S4a | `test_api_discovery_draft.py` |
| OT40 | The host rule: a relative server or no `servers` entry gives the document host. An entry with http, a port, a template variable, an IP, a user name or an `xn--` label is skipped. With no usable entry, the route answers 422 `no_usable_server`. `host_differs` is true when the hosts differ | S4a | `test_api_discovery_draft.py` |
| OT41 | The sign-in rule: `key_header` for an `apiKey` in a header of `ORG_KEY_HEADERS`, `Authorization` with `Bearer` for http `bearer`, and `none` for no scheme. Each other scheme answers 422 `sign_in_unsupported` with a `kind` of the closed list. A name with no definition is `undefined` | S4a | `test_api_discovery_draft.py` |
| OT42 | A T1 id answers 409 `id_reserved`. `replaces_existing` is true for a template that this org holds, and false when only org B holds the id (R8, no skip) | S4a | `test_api_discovery_draft.py`, `test_api_discovery_r8.py` (R8) |
| OT43 | One call of `mcp_tools._spend` in `api-discover`, and one call of `api_egress.spend_day` with the counter `org` and `DISCOVER_DAILY_CAP` (30), run before the fetch. Over a limit, the route answers 429 with `Retry-After`. A cache that does not answer gives 503. Nothing goes out in either case | S4a | `test_api_discovery_draft.py` |
| OT44 | No answer or log line holds the path or query of the document address, any document text, or the body, outside `draft`. A sentinel case proves it | S4a | `test_api_discovery_draft.py` |
| OT45 | The fences: only `connections/api_discovery.py` and `crm_sources/salesforce/` pass a cap. `MAX_ANSWER_BYTES` stays 64 KiB. `api_org_templates` calls no egress step. `api_discovery.py` reads no `os.environ` and imports no `acb_skills.integrations` | S4a | `test_outbound_guard_cap.py`, `test_api_call_egress.py`, `test_api_no_env_credentials.py` |
| OT46 | S3c (task 4876): `_source_url` refuses a user name, a port, a query and a fragment with 400 `bad_source_url` | S4a | `test_api_org_templates.py` |
| OT47 | With `routing_is_on()` false, the AI draft answers 503 `ai_unavailable`, and no call runs | S4b | `test_api_discovery_ai.py` (new) |
| OT48 | The AI draft makes exactly one call of `acb_llm.context.acompletion_with_fallback`, with `source="integrations"`, `feature="integrations.discover"`, a `client_ref`, JSON mode, thinking off and no tools. A timeout of 40 seconds gives 504. A 402 of the Router gives 402 `no_credits`. Each other refusal gives 503. No call is tried again | S4b | `test_api_discovery_ai.py` (new) |
| OT49 | The prompt holds the name that the admin typed, in the frame of `acb_skills.untrusted`, and no document text or web result. In this mode, neither `httpx` nor `request_https` is called | S4b | `test_api_discovery_ai.py` (new) |
| OT50 | Each key outside the closed answer shape is dropped. Each op goes through the checks of OT39. The draft has `source` `ai` and no `source_url`. `guessed` is true. `suggested_document_url` passes rule 1 of the fetch and is never fetched | S4b | `test_api_discovery_ai.py` (new) |
| OT51 | `discover_api`: with the flag off, its answer does not change. With the flag on, each result also has `host` and `openapi_url`. It answers 402 `no_credits` for a 402 of the Router, and it names its app and its feature on the meter | S4b | `test_integrations_discover_routed.py`, `test_api_discovery_ai.py` (new) |
| OT52 | A test candidate has no path key and no required query key. A draft with no candidate (path keys only, a dropped required list argument, a required search key) answers 422 `no_test_op` with `dropped`. A fuzz of 400 documents gives no 200 draft that `plan_connect` refuses | S4a | `test_api_discovery_draft.py` |
| OT53 | The work is bounded, each case under 2 seconds through the route: a base-60 YAML number of 160k, 1M and 4 MiB parts, a tagged number, a long time, 30,000 scheme names behind one long ref, 2,000 path items behind it, and 60,000 requirements. 4 MiB of `[{},{},...]` peaks under 100 MB, and the count on the text equals the tree count | S4a | `test_api_discovery_draft.py` |
| OT54 | The sign-in of an op: its own `security` wins over the top-level one. An op with an unsupported scheme leaves as `sign_in_unsupported`, and an op with another scheme leaves as `sign_in_differs` | S4a | `test_api_discovery_draft.py` |
| OT55 | An `@` in the path of `document_url` or `source_url` is allowed, and an `@` in the authority is refused. A host name that does not resolve answers 502 `document_unreachable` | S4a | `test_api_discovery_draft.py`, `test_api_org_templates.py` |
| OT56 | A scalar with the tag `!` in each style (`! "..."`, `! '...'`, `! |`) that resolves as a long number answers `document_unsafe` in under 2 seconds, at 128 KiB, 256 KiB and 4 MiB. An unterminated JSON string of 4 MiB answers in under 2 seconds, and 80 KB costs at most three times 40 KB | S4a | `test_api_discovery_draft.py` |
| OT57 | The sign-in of the draft comes from the kept ops after the walk. A swap of the 50th op leaves no stale sign-in and refuses no later op | S4a | `test_api_discovery_draft.py` |
| OT58 | The child process: a CPU cap and the wall-clock kill end a slow child with 422 `document_too_costly`. A child past its memory cap fails. A third child waits, then gets 503 `busy`. Ten documents give the same answer through the child and in the process. The child gets no secret, runs with its caps in a temp dir and loads no store, model or settings module. An answer past 256 KiB or off its shape is `document_too_costly` | S4a | `test_api_discovery_draft.py` |
| OT59 | A fuzz of 400 documents of 1 to 70 ops, with a sign-in on the document and on each op, gives no 200 draft that `plan_connect` refuses. The test op has no path key and no required query key, and each kept op that signs in carries the sign-in of the draft. The caps of 50 requirements, 20 scheme names, 64 ref parts and 20,000 ref steps each have a test | S4a | `test_api_discovery_draft.py` |
| OT60 | Task 4900: on Linux, a hostile work in the real child order cannot read `/etc/passwd` or its own file, write in its cwd, open a socket or signal its parent. A box that reports no Landlock, a platform that is not Linux, and a missing `child_confine.py` each give 503 `draft_unavailable` and no draft, on every system. Each step before stdin that fails gives `unavailable`. The child confines itself after its imports and before `close_limits`, and it runs at a lower priority. Off Linux, each test that needs a real draft skips with a stated reason | S4a | `test_api_discovery_draft.py` (`test_s4af_1_*`, `test_s4af_5_*`) |
| OT61 | Task 4900: each forged field of a child's draft (the document host, `source_url`, `service_id`, the host, the source, the id, a private host, a key outside the shape, a control character, a key header off the list, a test op with a path key, the counts, a test op named twice, `dropped` off `dropped_count`) gives 422 `document_too_costly`. A deep answer is `bad_answer`. Each fault logs its class only. A forged 415 `bad_document_type` of the child is `bad_answer`, because a box with no libyaml gives 503 `draft_unavailable`. A draft nested 3,000 or 9,000 deep is `bad_answer`. The log of `unavailable` names the closed step. The `page_size` probe gives the old answer, and the 12 KB answer and the 20 KB document each take under 0.3 seconds. A YAML document through the confined child gives the draft of the process. A model answer or a document path with a segment of 32,000 or 60,000 capitals takes under 0.5 seconds | S4a | `test_api_discovery_draft.py` (`test_s4af_2_*` to `test_s4af_7_*`) |

#### Verify

```text
export METORITE_SCRATCH_SLOT=6 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run python scripts/gen_tenant_migration.py && git diff --stat infra/postgres/generated
timeout 900 uv run pytest -p no:xdist -rs tests/unit/test_api_org_templates.py tests/unit/test_api_org_templates_r8.py tests/unit/test_api_templates.py tests/unit/test_api_call_egress.py tests/unit/test_api_org_read.py tests/unit/test_api_no_env_credentials.py tests/unit/test_api_chat_tools.py tests/unit/test_api_connections_r8.py tests/unit/test_api_connect_r8.py tests/unit/test_api_call_limits.py tests/unit/test_api_connect_import_order.py
timeout 900 uv run pytest -p no:xdist -rs tests/unit/test_tenant_coverage.py tests/unit/test_tenancy_boundary.py tests/unit/test_org_purge_tenant.py tests/unit/test_integration_access_rules.py tests/unit/test_integration_access_r8.py tests/unit/test_auth_me_integrations.py tests/unit/test_auth_me_integrations_r8.py tests/unit/test_connector_list.py tests/unit/test_connector_chat_reach.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_flag_doc_sorted.py
timeout 900 uv run pytest -p no:xdist -rs tests/unit/test_api_discovery_draft.py tests/unit/test_api_discovery_r8.py tests/unit/test_integrations_discover_routed.py tests/unit/test_outbound_guard_cap.py tests/unit/test_mcp_oauth_guard.py tests/unit/test_email_webhook_guard.py tests/unit/test_mcp_outbound_pin.py
uv run ruff check apps/services/gateway/gateway/connections apps/services/gateway/gateway/routes
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations
```

The R8 files must show no skip. The `gen_tenant_migration.py` line is for
S3b only. S3a has no migration, so it runs the files of the first pytest line
that exist, and the flag files.

#### The ladder of API-8a

**Rung 3** (`orchestration_playbook.md` §6d). The demo: an admin on production
types the name of a public API in "Connect an API". The model of the
production stack drafts the operations, and the admin approves them. The row reads "connected", and the
chat reads from it.

| Slice | What | Tier | Lane | Task |
|---|---|---|---|---|
| S3a | Pure code, no migration and no route: the sign-in `none`, the presets and the org rules in `template.py` with `ORG_KEY_HEADERS`, the branch of `ready`, `refresher` and `auth_headers` for `none` and `key_header`, and `api_egress.test_read`. Nothing can reach it yet. Fences: OT5, OT6, OT8 (the check in `ready`), OT19, OT20, OT26 and OT28 | HIGH (egress, a credential) | gateway | 4738 |
| S3b | Built dark. The migration and the generated files, the loader, the call sites, `closed_list`, `POST /integrations/api/org/connect` and the flag `API_DISCOVERY_ORGS`. Fences: each other OT row of S3b | HIGH (a migration, tenancy, egress, a credential) | gateway | task 4833 |
| S4a | The document draft: `POST /integrations/api/org/draft` with `document_url`, `connections/api_discovery.py` (the one fetch, the safe parse and the converter), the limits and the cap fence. The first commit holds the `_source_url` rule of task 4876. No model call | HIGH (egress to a host that an admin gives, a third-party document) | gateway | 4739 |
| S4b | The AI draft: `name` mode of the same route, the meter path, `suggested_document_url` and the two new fields of `discover_api` | HIGH (a model call that spends credits) | gateway | 4891 |
| S5 | The review screen: the host to confirm, a tick for each op, the key and the result | STANDARD (UI, an owner preview) | gcp-intux | 4740 |
| S6 | The walk on `dev_up`: a pinned draft against `https://jsonplaceholder.typicode.com`, with no model call. The live model path runs on production | LOW | gateway | 4741 |

S3a comes first, then S3b. S4a needs S3b. S4b needs S4a. S5 needs S4a. S6 needs S3b and S5. The flip of
`API_DISCOVERY_ORGS` waits for the owner's preview of S6 (D218).

### 2.15 The fetch into a dataset (DATA-2b, task 5398)

**Status: BUILT (DATA-2b, task 5409, 2026-12-06), dark behind
`DATASETS_ORGS`.** No call ran with a real credential. `datasets.md` owns the
dataset, its handle, its query and the ladder. This section owns the API
side of the fetch. The code is `routes/api_connections.fetch_for`.

- **One walk.** The walk of task 5396 (API-10c-P) writes its projected rows to
  a dataset (`datasets.md` §5). It is not a second walk. The gateway total of
  §2.3a stays for a small list.
- **The chat tool.** `data_fetch(connection, op, args)` takes a class A list
  op with paging. The grant, the 404 and the approved ops are those of
  `_resolve`. The org and the member come from the run binding.
- **The egress.** Each page goes through `api_egress.fetch`, the one seam. The
  projection of 5396 and the secret fields go before a row is written.
- **The column types (DATA-3a, task 5415).** `datasets/fetch.columns_of`
  reads `Projection.types` first. An untyped field falls back to the summary
  rule, then to `text`. The Zoho Books ops type their dates, flags and money
  fields. A money column keeps a currency field in its row, so a query can
  group by currency, and the file total refuses a mix. A base-currency
  (`bcy_*`) field is money only where the row has no currency field.
  Otherwise it is a number. The answer of `data_fetch` keeps its form:
  `columns` is `{name: type}`.
- **The wire cap.** The fetch asks the guard for its own wire cap a page,
  through the `max_bytes` argument (`outbound_guard.py`). The answer cap of 64
  KiB stays for `api_read`, because the model reads that answer.
- **The limits.** The walk spends its own namespace, `data_fetch`, at the
  template's own rate, and a share of the daily budget of the connection. A
  refusal of a limit stops the walk, and the dataset says `partial` with the
  reason.
- **The numbers.** The wire cap, the share of the budget and the bounds of
  rows, bytes and time have one home: the bounds table of `datasets.md` §11.2.
- **The mail class.** The fetch refuses an op with the mark `mail`
  (`Operation.mail`) with 403 `mail_source`. It refuses a template of a mail
  provider in the same way (`template.mail_source`). Such a template has a
  provider host, or a mail word in a host label or in its id. The refusal
  comes before the set and before any request (`datasets.md` §4.4).
- **The log line.** One `api.call` line for each fetch, as the route writes
  for a walk. It holds the size of every page.
- **Fence.** `tests/unit/test_data_fetch.py` (new, DATA-2b) and
  `tests/unit/test_data_fetch_r8.py` (R8), with `test_api_call_egress.py`
  and `test_api_call_limits.py`.

### 2.16 API-10c-P: the projection, the summary walk and the file (task 5396)

**Status: BUILT (task 5396, 2026-12-06), with the owner limits of task 5428
and fix round 1.** No call ran with a real credential. Row 7 of the
addendum (a sub-agent holds the API reads) is delivered by API-10c-S
(task 5435). The last part of this section says how.

**The problem.** A member of Total Tools asked the chat for "unpaid invoices
over 90 days". A page of 49 invoices passed the 64 KiB answer cap, and the
gateway refused the cut answer. The gateway total added `total` and not
`balance`. `list_invoices` had no due-date filter.

**The rules.** Each rule is a part of the ONE seam of an API template, so a
later template op opts in with one line. Fence: `test_api_projection.py`.

1. **The answer cap.** An op's answer must fit 1 MiB raw
   (`template.MAX_ANSWER_CAP`, owner task 5428). The guard keeps its 64 KiB
   default for each other caller. `api_egress.fetch` passes the cap of the
   op to the guard as `max_bytes` (`api_egress.raw_read_cap`).
2. **How a 1 MiB answer reaches the model.** The spill covers an agent when
   two things are true. `TOOL_RESULT_SPILL` is on, and the agent holds
   `read_tool_result`. `_tool_injection.spill_covers` holds this rule, and
   `_apply_tool_result_spill` uses it too.
   Today only the orchestrator holds that tool. For a covered agent, the
   spill keeps an answer over 24,000 characters in one store entry
   (`MAX_STORED_CHARS`, 2,000,000). The model gets a preview and a handle,
   and it reads more with `read_tool_result`, 16,000 characters a page. The
   attach reads the rule for the agent of the run (`Binding.spill`). For
   every other agent, `api_read` refuses an answer over 64 KiB
   (`api_tools.NO_SPILL_ANSWER_CHARS`). Its text asks for a summary or a
   narrower filter. A whole answer never goes into each later model call.
3. **The projection.** A list op can name `Projection(items, fields,
   raw_cap, keep)`. The guard reads up to `raw_cap` bytes, at most
   `MAX_RAW_CAP` (4 MiB). The gateway keeps only the named fields of each
   row, and only the top-level keys of `keep`, such as `page_context`. It
   does this BEFORE the clean and the size check. A list or an object on a
   kept field reads null. So a key that a later version of the API adds
   never reaches the chat. The chat gets the rows as `columns` and `rows`,
   and the size check measures that form. A get op has no projection, so it
   keeps the full record.
   `Projection.types` (DATA-3a, task 5415) is optional. It gives a column
   type of `template.COLUMN_TYPES` to a kept field, for the columns of a
   dataset (§2.15). The validator refuses an unknown type, and a type on a
   field that the projection does not keep. A type changes no request, so
   `connect.ops_hash` does not read it.
4. **The projection never keeps a secret field.** The validator refuses it
   with the rule `projection`. An org template takes no projection.
5. **The invoice page is 200.** Zoho's reference gives 200 as the largest
   `per_page` of `GET /invoices`. The closed shape grammar has no
   alternation, so no shape takes 1 to 200 and refuses 201. The shape
   `[1-9]{1}[0-9]{0,2}` bounds the digits, with no leading zero. The one
   builder refuses each value above 200 at each call, before any request
   (`template._size_digits_held`). The contacts and the items keep 19.
   API-10c-2 gives each sales list a projection and a page (§2.10a). It
   names why the contacts and the items keep each field.
6. **The filters.** `list_invoices` takes `due_date_start`, `due_date_end`,
   `due_date_before` and `due_date_after` (Zoho's reference, `invoices.yml`).
   `status` already takes `overdue`, `unpaid` and the other status words.
7. **The choice keys.** A value of Zoho can hold a dot, such as
   `Status.OverDue`, and the closed grammar refuses a dot. A query key can take
   a closed list of words (`choices`). The chat sends a word that fits the
   shape of the key. The one builder then puts in the value of the reviewed
   template. The builder refuses a word that is not in the list (`choice`).
   `filter_by` takes the `Status.*` values, `Date.PaymentExpectedDate` and
   `Type.DebitNote` for the customer debit notes
   (`customer-debit-notes.yml`). A choice is part of `ops_hash`.
8. **The summary walk.** `api_read` with `summary: {field, by}` makes the
   gateway read the pages itself. The gateway total uses the same walk
   (`routes/api_connections._walk`). The model never pages for a total.
9. **The limits of an API call.** A member makes at most 60 API calls a
   minute, and an org 300 (`api_egress.API_MEMBER_CALLS_PER_MINUTE` and
   `API_ORG_CALLS_PER_MINUTE`, owner task 5428). One walk is ONE call. These
   values apply to the namespace `api-call` only. That namespace holds the
   read route, find, describe and the connect test read of an org template.
   It also holds the org window of the nightly org read. The Studio live read and the API discovery keep 10
   and 60.
10. **The daily budget.** For Zoho Books the budget is 500 calls a day
    (`per_day // 2`). Each page of a walk after the first spends one call of
    it, and never a call of the member's limit. Three shares hold it:
    - One member spends at most half of the day (`MEMBER_BUDGET_PART`,
      code `member_budget`).
    - The members never spend the last quarter (`ORG_READ_RESERVE`, code
      `daily_budget`). The nightly org read keeps that quarter.
    - One walk spends at most a quarter (`WALK_BUDGET_PART`, code
      `walk_budget`): 125 pages, or 25,000 invoices.

    The connection counter counts first, then the member's share. A refused
    call gives its count back (`api_egress.refund_day`). A refused member
    share also gives back the connection call. So a refused call never
    shrinks the reserve of the org read. The owner keeps these shares and
    the row bound of 100,000 (fix round 2).
11. **The bounds of a walk.** No bound counts pages. Before each later page
    the walk checks these bounds:
    - The rows: the next full page must fit 100,000 rows
      (`WALK_MAX_ROWS`, owner).
    - The raw bytes: the next page at its raw cap must fit 100,000 raw rows
      of 5 KiB (`WALK_MAX_BYTES`, about 488 MiB). The walk holds one raw page
      at a time, so this bounds the network and not the memory.
    - The time: the next page, at the 10 s deadline of the guard, must end
      by 300 s (`WALK_SECONDS`, owner). The chat tool takes the tool limit of
      the watchdog (300 s) less 40 s, so the watchdog never cuts a walk that
      is in time. Caddy sets no read timeout for the gateway, and uvicorn
      sets none, so no proxy cuts the HTTP route before 300 s. No screen
      calls that route. A client that leaves early does not stop the walk,
      and the walk shares bound what it can spend.
    - The budget shares of rule 10, and a 429 of the API on a later page.

    With the Zoho budget of 500, the walk share binds first: 25,000
    invoices. When a bound stops the walk, the answer says `partial: true`
    and names the bound in `stopped_by`: `row_limit`, `byte_limit`,
    `time_limit`, `walk_budget`, `member_budget`, `daily_budget`,
    `provider_rate_limit` or `empty_page`. A page or an answer over the cap
    is `walk_too_large`, and the text asks for a narrower filter.

    **The end of the list (API-10c-2).** Only `invoices.yml` names 200 as
    the largest page, and Zoho can give fewer rows than the walk asks. So
    `page_context.has_more_page` decides the end when a page holds it as a
    bool. `false` ends the list, also after a full page. `true` reads the
    next page, also after a short page. The API pages by page number, so
    the next page follows at the size of the API. The bounds above still
    stop the walk with `partial`. `true` on a page with no row stops the
    walk with `empty_page`, so it never loops. A page with no
    `has_more_page` ends the list when it holds fewer rows than the size.
    Fence: `test_api_zoho_books_projection.py`.
12. **The answer of a walk.** It holds the sum of the field and the count of
    the groups. It holds the sum and the count of each age bucket, and a top
    list of 10 groups. It never holds the rows.
13. **One sum for each currency.** The walk and the gateway total refuse no
    currency. `currencies` holds one sum for each currency, with its own
    buckets. A row with no good code is in the currency `unknown`. With one
    currency, `sum`, `currency` and `buckets` give it at the top too. With
    more than one, they are null, and each entry of the top list names its
    currency. The top-level `currency` is null for `unknown`, in the total
    and in the summary.
14. **The age buckets.** `not_due`, `0_30`, `31_60`, `61_90` and `over_90`
    come from `due_date`. A row with no date is in `no_date`, and a row whose
    date does not parse is in `bad_date`. The walk drops no row. "Today" is
    `as_of`: the UTC date of the gateway clock when the walk starts. Zoho gives
    a date with no time zone, so near midnight a row can be one day off. The
    answer says this rule in `age_rule`.
15. **The file.** `api_read` with `file: true` writes the projected rows of
    the walk to an Excel file. The file keeps at most 10,000 rows
    (`FILE_MAX_ROWS`, the row cap of the DOC-6 writer). When the walk read
    more, the file says that it holds the first rows only, and the sums
    still count every row. The file adds what the summary adds: an amount
    that is not a plain number, such as `1e5`, is text with
    "(not a number)". The rows group by currency, and each currency has its
    own total line. No line adds two currencies. When the file was not made,
    the answer says whether the sums are complete or partial.

**What leaves, and to whom.**

- Each request goes only to the Zoho host of the connection, with the
  `organization_id` of the connection. The chat sends no host, no org and no
  value with a dot.
- The answer of a walk goes to the model vendor of the chat, as each API
  answer does (D-API-7). It holds sums, counts and the names of at most 10
  groups for each currency. The rows do not go to the model.
- The file stays in Metorite. `routes.workbook`, the one XLSX writer of
  DOC-6, builds it, and `documents.save_outputs` saves it in the outputs of
  the chat, where each DOC-6 file goes. The run's artifact context gives the
  working dir, the thread and the member, never the model (R5). A run that
  does not hold `make_document` gets no file, and the answer says so.
- The HTTP read route never gives the rows of a walk. Only the chat tool asks
  for them.
- No new table, no SQL and no new connection site. No new flag:
  `API_CHAT_ORGS` keeps the tools of the chat dark.

**Delivered by API-10c-S (task 5435): a sub-agent may use the API reads.**
`tool_annotations` holds `api_find_operations`, `api_describe_operation` and
`api_read` as read-only, and `api_tools` reads its hints from there. The
executor adds the names that attached to `run_tools`, so the spawn accepts a
job that names one. The worker run attaches the tools through the same gate,
with the parent's verified member. §4.0 holds the row. A spawned read counts against the same member limiter and the same budget
keys as a chat read. A walk of a worker is limited as a walk of the chat. The
answer cap of a worker is the 64 KiB of its own agent, unless it holds
`read_tool_result`. A file of a walk needs `make_document` in the worker's
`run_tools`.

`api_read` runs class A only. A later slice can add a write op. The row
then asks the admin again, and the read route gives that op its one 404.

## 3. Options not taken

| Option | Why not |
|---|---|
| The gateway serves each connection as an MCP endpoint, and the run attaches it | The MCP client refuses a host-local address (§1, row 6). An exception widens the SSRF surface. The native tools keep the MCP behaviour without the hop |
| Three tools for each connection, with the name as a prefix | The schema grows with each connection, and the chat's tool budget is tight (task 3725). A `mcp:` row and an `api:` row with one name give two tools with one name. One shared set replaces it (§2.4) |
| One call tool for reads and writes | The gate must treat it as a write, so WhatsApp and a run with no member refuse even a read (§2.4) |
| One call route for reads and writes | The class check would rest on the orchestrator alone. A caller with the internal token could run a write with no card (§2.3) |
| A tool pack for each API | A pack is static code. It cannot hold tools for one org (§1, row 13) |
| An API as an app of the door (`App`) | An app needs a router, a pane and a feature. The manifests are static. This spec shares the door's row builder only (§2.1) |
| A free path on the provider host (TOF-5c as drafted) | The chat could then reach any endpoint, and the read or write class would mean nothing. An admin adds an operation instead (D-API-2) |
| The model adds the numbers of a list read | A model makes arithmetic errors, and `semantic_model.md` forbids it. The gateway total adds them (§2.3) |

## 4. The ladder

Each rung ends in a demo on production (D211).

| Rung | The demo | Slices |
|---|---|---|
| 0 | The chat reads Zoho Books through Zoho's own MCP server, with no code | Task 3767 |
| 1 | A Shaurrya admin asks for last month's revenue and the largest unpaid invoices. The chat answers from Zoho Books with the gateway total, and names the source | API-1 to API-6 |
| 2 | A member reads a Google Sheet in the chat | API-7: T1 templates for the key connectors, Google Sheets first, with the org's own keys only |
| 3 | An admin connects an API through AI Discovery. Discovery finds the OpenAPI document or drafts read operations, and the admin approves each one | API-8a (§2.14, S3 to S6): T2 and read-only T3 (D-API-6 and D-API-1, amended 2026-12-01). The discovery call stays. The 64 KiB guard cap stops most OpenAPI documents, so S4 gives that one fetch its own cap, with its own fence. The plugin store and the old key-only rows retire in a later slice |
| 4 | The chat writes through an API, on a card | API-9: writes, after D-API-4 |
| 5 | A saved skill runs an API operation | With TOF-5a and TOF-5b |

**Rung 1 slices.** API-1 to API-3 and API-5 shipped dark behind
`API_CONNECTIONS_ORGS`. Production now holds `API_CONNECTIONS_ORGS=*` (owner,
2026-12-01), so the routes, the connect flow and the console are on there.
API-4 ships dark behind its own flag, `API_CHAT_ORGS`, and the attach needs
both flags. The owner answered D-API-2, D-API-4 and D-API-9 on 2026-11-19
(§8).

| Id | What | Tier | Label |
|---|---|---|---|
| API-1 (task 3787) | The template grammar and its validator. The split of `build_call` into a builder over one `Route`, with query shapes and encoded path values. The Zoho Books template with read operations and the total mark | STANDARD | AGENT-SAFE. Built |
| API-2 (task 3788) | The connect flow: the Zoho client with Books scopes, the context step, the test read, the status, the admin-only default grant. §2.11 | HIGH (identity, a credential) | AGENT-SAFE to build dark. The first real consent is OWNER-GATE. Built dark |
| API-3 (task 3789) | The four gateway routes: the org check, the grant, the class at call time, the write switch, the limits, the refresh, the guard, the total, the strips and the log line | HIGH (egress, a credential) | AGENT-SAFE to build dark, with sentinel tokens and a fake `send`. A live call with a real credential is OWNER-GATE. Built dark |
| API-4 (task 3790) | The shared tools, the attach step, the gate facts and the brief inputs, behind the sub-flag `API_CHAT_ORGS`. Needs CSY-1 (task 3400, merged). D-CSY-1 is yes (2026-11-21). The acceptance list and the verify block are §4.2 | HIGH (permission) | AGENT-SAFE to build dark. Built dark. The flip of `API_CHAT_ORGS` is OWNER-GATE |
| API-5 (task 3791) | The console: the connector list rows, the result card (IN-9) and the "used by" sheet (IN-10). Built, dark (§2.12) | STANDARD | AGENT-SAFE |
| API-6 (task 3792) | Bug 3766: a custom row that the chat cannot use says so | LOW | AGENT-SAFE. Built (PR 2648). The residue (task 3766): each custom row says it with no flag, and the note names an MCP server. Fence: `test_custom_api_chat_note.py` |

**The OWNER-GATE acts of this spec.** An agent builds each slice dark and
stops before these acts. The owner does them, or grants them by date in
`.claude/OWNER_GRANTS.md`.

- A real write through an API (D-API-4 opens writes, at API-9).
- A call or a consent with a live credential of a real org.
- The flip of `API_CONNECTIONS_ORGS` to a value that is not empty
  (`enforcement-flip`). The owner set it to `*` on production (2026-12-01).
- The flip of `API_CHAT_ORGS` to a value that is not empty
  (`enforcement-flip`). §4.0 puts API-10a-ui (task 4278) before the chat calls
  a connection, so that slice lands first, or the owner waives it. The same
  org must be in `CONNECTED_SYSTEMS_ORGS`, or no tool attaches (§2.4).

**Rung 2a, Salesforce (task 4592).** API-11 (task 4596, §2.13): HIGH (egress, a
credential). AGENT-SAFE to build dark. The first live sign-in is OWNER-GATE.

### 4.0 The graph read (rows for KG-20, 2026-11-29)

`knowledge_graph.md` KG-20 makes each Zoho Books customer a node of the
company graph. It needs two rows here. This spec owns the template, the
call door and its egress steps. metorite-78 decided both on 2026-11-29
(lane log, 00:12 UTC). KG-20 depends on both.

| Id | What | Tier | Label |
|---|---|---|---|
| API-10a (task 4274) | The Zoho Books template gains the class A read op `list_contacts`, with a closed query shape and pages. The new op changes `connect.ops_hash`. So each connected org answers "operations changed" until an admin approves again (`routes/api_connections.py` `_resolve`). The console names that step. Fences: `test_api_templates.py` (extended), `test_api_connect_zoho_books.py` (the re-approval case) | HIGH (egress) | **BUILT dark (task 4274).** The query takes `page` and `per_page` only, and a page holds at most 19 contacts, so a page with custom fields fits the answer cap. The status route sends `operations_changed`. API-10a-ui (task 4278) shows it in the console. No live call ran with a real credential |
| API-10b (task 4275) | A background org read with no member, for the graph sweep. Steps 6 to 9 of the route (the guard, the host check, the secret forms and the scrub) move into one shared function. The route and the new `org_read` entry both call it, so no second egress seam exists. `org_read` takes a tenant session, a connection name and a class A op. It refuses each class B or C op. It spends from its own capped share of the daily budget, and it logs one line with no credential. The grant mark of the connection still decides who sees a result: the graph hides a node from a member without the grant (KG-20). Fences: `test_api_call_egress.py`, `test_api_no_env_credentials.py`, `test_api_connections_r8.py` (extended: no read across orgs, no write, no spend past the share) | HIGH (egress, identity) | **BUILT dark (task 4275).** `connections/api_egress.py` holds steps 5 to 9 and the daily counter. The route and `org_read` call it. The session tenant must equal the org argument. The share is a quarter of the daily budget, so the members keep three quarters. The share counts before the connection budget. KG-20 (task 4175) is the first and only caller: `kb_entities/graph_connections.py`. `test_nothing_calls_org_read_yet` names it and refuses each other caller. No live call ran with a real credential |
| API-10c (task 5219) | Every Zoho Books read. Slice 1 is the rule: `connect.ops_approved` is the one approval of the five sites (D-API-10, §2.2). A new class A op of a scoped template asks nothing, and a change of a write asks again. A row whose stored scopes lack the scope of an op reads `needs_reconnect`, and only that op refuses. Slice 2 adds a list op and a get op for each documented read module. **Done when (slice 1):** the five sites call `ops_approved`, and a row of the first consent runs `list_invoices` and refuses `list_contacts` with `needs_reconnect`. Fences: `test_api_ops_approval.py`, `test_api_connections_r8.py` | HIGH (egress, consent) | **Slice 1 BUILT dark (task 5219).** **Slice 2 (API-10c-2) BUILT dark (task 5219, 2026-12-06):** the sales reads, filters and totals of §2.10a. **Slice 3 (API-10c-3) BUILT dark (task 5391, 2026-12-06):** the vendor reads, filters, totals and the bill summary of §2.10b. **Slice 4 (API-10c-4) BUILT dark (task 5392, 2026-12-06):** the ledger and settings reads, the two contact reports and `MAX_FIND` 80 of §2.10c. The delivery challan scope waits for an owner consent test (§2.10c). No op has had a live read. The owner runs one 15-scope consent before slice 2 ships (D-API-10) |
| API-10c-S (task 5435) | A `spawn_subagents` job may name an API tool. The chat run adds the API tools that attached to `run_tools`, so `parse_jobs` lets a job name them. The worker run asks the one gate of the API tools again (`_tool_injection._api_run_gate`): the parent's org, the parent's verified member and the check folded on the parent's chat. The worker gets only the API tools that its job names. A class B or C op stays refused at the call, because the read route reads the class from the template then. The member limiter and the daily budget count a spawned read as the member's call. The tool registry marks the three tools read-only. **Done when:** in the Total Tools chat, a spawn job that names `api_read` runs and returns rows or a total. Fences: `test_spawn_api_tools.py`, `test_spawn_api_tools_r8.py` | HIGH (identity, egress) | **BUILT dark (task 5435).** No new flag: the flags of the API tools and `SPAWN_SUBAGENTS_ORGS` gate it. No spawn has made a live read |

The first live call with a real credential stays an owner act (§4).

**Rules for the first caller of `org_read` (KG-20, review of API-10b).**

- Stop the pass at the code `org_read_share`. The share counts after the per-minute window that members share, so a loop that goes on blocks the chat.
- Read the grant mark of the row again before a node shows. `org_read` returns no grant mark.
- Close the database session before the outside fetch, as the route does. `org_read` holds the caller's transaction open during the fetch.
- Keep the fence `test_nothing_calls_org_read_yet` true for each new path. It scans `apps/` only.

**API-10a-ui (task 4278), built dark.** `granted` does not check `ops_hash`. So `api_connections.ops_approved` is the one check, and the call route, the chat list and the two views read it. A template that does not load fails it.

- **Dialog "Connect an API".** The row reads "Needs reconnect" and "Connect again", with one muted line: "Zoho Books has new reads. Connect again to approve them." The Salesforce row follows the same rule.
- **Connections list.** `GET /integrations/connections` sends such a row as `needs_reconnect` with `last_error` `operations_changed`. The list and the sheet draw the same muted line. A row whose template does not load reads `error` with `template_unavailable`.
- **Member view (ACC-3).** A row that the grant allows reads `allowed` false, with the reason `operations-changed`. A template that does not load gives no row. No screen draws this answer yet, because the "My access" list of integrations is not built.

**INT-RECON (task 5232).** In Connections, a Zoho Books or Salesforce row that is `disconnected` or `needs_reconnect` has "Connect again", on the row and in the sheet. Zoho Books starts `/integrations/api/zoho_books/start`, the start of "Connect an API". Salesforce opens its form. After a disconnect, the toast has Undo, which does the same, because the token is revoked. A member with no `integrations:manage` reads "Ask an admin to connect it again." and gets no button.

A change that lets covered reads go on must change `ops_approved` and the words above together. Fences: `test_integrations_connections.py`, `test_auth_me_integrations.py`, `apiConnect.test.ts`, `ApiConnect.test.tsx`, `connections.test.ts` and `console.test.ts`.

### 4.1 Verify API-3

Run each command alone, with the private Postgres of the box up.

```bash
uv run python -m pytest tests/unit/test_api_call_egress.py tests/unit/test_api_call_limits.py tests/unit/test_api_no_env_credentials.py -q -p no:xdist
DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5451/acb_tenant TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5451/acb_tenant uv run python -m pytest tests/unit/test_api_connections_r8.py -q -p no:xdist
uv run python -m pytest tests/unit/test_api_templates.py tests/unit/test_api_connect_zoho_books.py tests/unit/test_studio_mcp_tools.py tests/unit/test_mcp_oauth_guard.py -q -p no:xdist
uv run ruff check apps/services/gateway/gateway/routes/api_connections.py apps/services/gateway/gateway/connections/api
```

The R8 suite skips with no `TENANT_LADDER_DATABASE_URL`. A skip is not a pass.

### 4.2 API-4: the acceptance and the verify block

The audit of API-4 (2026-12-01) narrowed the slice. `api_write` and its attach
stay with API-9 (D-API-4). No session mark (D-API-9). No SOQL and no bulk read
of Salesforce. No change to `org_read`. The gate test of a write uses a test
double with the write hints.

| # | Done when | Fence |
|---|---|---|
| 1 | With either flag off, no API tool attaches and the brief has no API line. The context is byte for byte the context of before. With `CONNECTED_SYSTEMS_ORGS` off for the org, no tool attaches either, because no block names a connection | `test_api_chat_tools.py` |
| 2 | With no member, nothing attaches: `member_present` false, no grant check, no verified member, `no_person_scope`. A grant check of None never means allow | `test_api_chat_tools.py` |
| 3 | No attach in a batch run (`_batch_thread`) or in a run with no egress | `test_api_chat_tools.py` |
| 4 | No attach when the run holds the email pack, or when the agent is in `UNTRUSTED_INPUT_AGENTS` | `test_api_chat_tools.py` |
| 5 | The grant equals `api_connections.granted`: the use grant, and `integrations:manage` while `grant=admin`. A plain member sees no tool and no brief line. A shared chat uses the intersection of its members | `test_api_chat_tools.py`, `test_org_access_credentials.py` |
| 6 | A refused name, an unknown name and a name of another org give one "not found" text, as the route does | `test_api_chat_tools.py` |
| 7 | Find and describe carry no `_mcp_is_tool`, log no `mcp.call` line and ask no card | `test_api_chat_tools.py` |
| 8 | `api_read` runs with no card in a verified member's run. In a marked chat it asks a card (step 3a) | `test_api_chat_tools.py` |
| 9 | A class B or C op through `api_read` gives `operation_not_found`, as an unknown op does | `test_api_chat_tools.py` |
| 10 | The chat side puts no frame on T1 text. It frames and escapes the text of a template that is not T1 (a test double) in find, in describe and in the brief | `test_api_chat_tools.py` |
| 11 | The brief lists each allowed connection under a Metorite header, with no host, no `client_id` and no `api_domain`. The op names stay under the cap. MCP and API briefs show in one turn | `test_api_chat_tools.py`, `test_server_brief.py` |
| 12 | Each `api_read` logs one `mcp.call` line with `kind=api`. An MCP call logs `kind=mcp`. The CSY-8 count keeps an MCP server and an API connection of one name apart | `test_api_chat_tools.py`, `test_mcp_call_log.py`, `test_mcp_use_counter.py` |
| 13 | The gate refuses a function with the write hints that is an API tool, with no member and in a WhatsApp run | `test_maf_mcp_confirm.py` (extended) |
| 14 | No `mark_untrusted_session` on the API path | `test_api_chat_tools.py` |
| 15 | No tool answer, error text or log line holds a token, the client secret, the host or an argument value (sentinels) | `test_api_chat_tools.py` |
| 16 | The three schemas cost a pinned number of tokens (`_maf_mcp.schema_tokens`), the same for one connection and for five | `test_api_chat_tools.py` |
| 17 | R8, with no skip: a member of org A who names the connection of org B gets "not found" | `test_api_connections_r8.py` (extended) |

**Verify API-4.** Use a private scratch slot of the database.

```bash
export METORITE_SCRATCH_SLOT=6 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -p no:xdist -rs -q tests/unit/test_api_chat_tools.py tests/unit/test_maf_mcp_confirm.py tests/unit/test_mcp_call_log.py tests/unit/test_mcp_use_counter.py tests/unit/test_server_brief.py tests/unit/test_connected_systems_block.py tests/unit/test_maf_mcp_injection.py tests/unit/test_mcp_result_untrusted_frame.py tests/unit/test_tool_schema_diet.py tests/unit/test_tool_search_off.py tests/unit/test_pack_choose_server_words.py tests/unit/test_studio_split_matrix.py tests/unit/test_delegated_integration_filter.py tests/unit/test_org_access_credentials.py tests/unit/test_api_call_egress.py tests/unit/test_api_call_limits.py tests/unit/test_api_no_env_credentials.py tests/unit/test_api_org_read.py tests/unit/test_flag_reload.py tests/unit/test_flag_doc_sorted.py
uv run pytest -p no:xdist -rs tests/unit/test_api_connections_r8.py tests/unit/test_maf_mcp_org_scope_r8.py
uv run python scripts/affected_tests.py --run
```

The R8 files must show no skip.

## 5. Fences (R7)

| Rule | Fence |
|---|---|
| Each template is valid: https hosts, a class on each op, no free path, a shape on each query key. A path shape refuses `/ ? # %` and `..` | `tests/unit/test_api_templates.py` (new) |
| An argument outside the row is refused. An argument that names a context or sign-in key is refused. The gateway sets those keys after the arguments | `tests/unit/test_api_call_egress.py` (new) |
| A call never reaches a host outside the template. Each call is https on 443. A Metorite client's token goes only to that client's hosts | `tests/unit/test_api_call_egress.py` |
| The `read` route refuses class B and C. The `write` route refuses every call while D-API-4 is off. The gateway checks the grant and takes the class from the template | `tests/unit/test_api_connections_r8.py` (new, R8) |
| A run in org A cannot call a connection of org B. A member of another org is refused. A name that the grant refuses answers "not found" | The R8 suite |
| No answer, no error text and no log line holds a credential, also when the API echoes it or the transport fails | Sentinel cases in the R8 suite |
| No API module imports `acb_skills.integrations` or reads `os.environ` | `tests/unit/test_api_no_env_credentials.py` (new, AST) |
| The connect flow: the flag, the permission, the state, the hosts, the test read before the save, the pick from the server list (§2.11, AC1 to AC7) | `tests/unit/test_api_connect_zoho_books.py` |
| Org B cannot see or pick the connection of org A. A reconnect updates the one row. A failed test read keeps the older row (AC8) | `tests/unit/test_api_connect_r8.py` (R8) |
| The BFF callback sends a marked state to the Books route, and passes only its three Location shapes | `workbench/control_plane/src/app/api/crm/oauth/zoho/callback/route.test.ts` |
| API-5: a new start revokes the admin's own older pending pick. The pick reads the member before it takes the entry | The `test_gap1_*` and `test_gap3_*` cases of `test_api_connect_zoho_books.py` |
| API-5: the connector list holds `api:zoho_books`, and the Studio fence has no exemption | `test_studio_connect_in_place.py::test_the_api_connection_of_zoho_books_is_a_listed_org_row`, `test_connector_list.py` |
| API-5: the console shows `connected` only from the gateway status. A dark org sees "Add API". The relays pass only their own shapes | `src/app/integrations/lib/apiConnect.test.ts`, `components/ApiConnect.test.tsx`, `src/app/api/integrations/api/zoho_books/route.test.ts` |
| The limiter and the daily budget stop a loop. A cut answer is refused | `tests/unit/test_api_call_limits.py` (new) |
| API-10b: the route and `org_read` share one egress seam. `org_read` refuses a class B or C op, a dark org, a changed template and an org that is not the session tenant. It stops at its share, and logs no credential | `tests/unit/test_api_call_egress.py`, `tests/unit/test_api_org_read.py` (new), `tests/unit/test_api_connections_r8.py` (R8) |
| The gate refuses a write op with no member and in WhatsApp | `tests/unit/test_maf_mcp_confirm.py` (extended) |
| Find and describe carry no MCP marker and ask no card. Their T2 and T3 text is framed | `tests/unit/test_api_chat_tools.py` (new) |
| API-4: the attach needs both flags, a verified member, the grant of the routes and no email pack. The gate finds an API tool by identity, also with no MCP server (§4.2) | `tests/unit/test_api_chat_tools.py` |
| API-4: a chat tool of org A never reaches a connection of org B | `tests/unit/test_api_connections_r8.py` (R8) |
| API-8a: the org template store, the loader, the org rules, the presets, the host rule and the connect route (§2.14, OT1 to OT14) | `tests/unit/test_api_org_templates.py` (new), `tests/unit/test_api_org_templates_r8.py` (new, R8) |
| API-8a S3a: the sign-in `none`, the presets, the org rules and the closed header list (§2.14, OT6, OT19, OT20) | `tests/unit/test_api_templates.py` (extended) |
| API-8a S3a: `none` sends no sign-in header and `key_header` sends the sealed key, with no refresh. The sealed host equals the plain host. `test_read` gives a bool and never the body (§2.14, OT5, OT8, OT26, OT28) | `tests/unit/test_api_call_egress.py` (extended) |
| API-8a S3b: the table, its cascade and its tenant bucket. The flag `API_DISCOVERY_ORGS`. The new module sends through the one egress seam (§2.14) | `test_tenant_coverage.py`, `test_tenancy_boundary.py`, `test_org_purge_tenant.py`, `test_flag_registry.py`, `test_flag_reload.py`, `test_flag_doc_sorted.py`, `test_api_call_egress.py::test_the_route_and_org_read_share_one_egress_seam` |
| API-8a S3b: `closed_list`, the member view and the chat list read the org rows only through the loader (§2.14) | `test_integration_access_rules.py`, `test_integration_access_r8.py` (R8), `test_auth_me_integrations.py`, `test_auth_me_integrations_r8.py` (R8), `test_api_chat_tools.py` |
| API-8a S4a: the draft route gives GET ops only, and only `connections/api_discovery.py` and `crm_sources/salesforce/` pass a cap (§2.14, OT15, OT16, OT30 to OT46, OT52 to OT59) | `tests/unit/test_api_discovery_draft.py`, `tests/unit/test_api_discovery_r8.py`, `tests/unit/test_outbound_guard_cap.py` |
| Each `gap` row of G6 becomes a path or a written reason | `tests/unit/test_connector_chat_reach.py`, `test_integration_kinds_chat_reach.py` |
| API-10c-2: each sales op of Zoho Books has the path, the scope and the documented query keys of its OpenAPI row. Each money list op marks the list key, the amount and the currency of its row. A filter takes one word, and the total gives one sum for each currency (§2.10a) | `tests/unit/test_api_zoho_books_oas.py` (new), `tests/unit/fixtures/zoho_books_oas_sales.json` |
| API-10c-2: each list op of Zoho Books has a projection or a named reason. Each kept field is in the OAS row or named. Each summary adds money fields of its OAS row. A walk follows `has_more_page`, and an empty page with more pages stops it. A page of large rows fits the raw cap and a quarter of the answer cap. A find with no words lists each op. Each op maps to one of the 15 read scopes, and an org of the old consent needs no reconnect (§2.10a) | `tests/unit/test_api_zoho_books_projection.py` (new) |
| API-10c-3: each vendor op has the path, the scope and the documented query keys of its OpenAPI row. Each vendor list has a projection that keeps the vendor. The recurring bill page is set by the raw cap. The unpaid bills fall in age buckets by vendor as of the UTC date. The vendor credits add `balance` by vendor. Each new module maps to a scope of the 15 (§2.10b) | `tests/unit/test_api_zoho_books_oas.py`, `tests/unit/test_api_zoho_books_projection.py`, `tests/unit/test_api_connect_zoho_books.py` |
| API-10c-4: each ledger and settings op has the path, the scope and the documented query keys of its OpenAPI row. Each `filter_by` choice is a value of its file. No ledger list has a total or a summary. No projection keeps a bank number, and the bank and account ops remove each one from the answer. Each contact report refuses an answer over 64 KiB. A find with no words of the 57 ops fits 16 KiB under a `MAX_FIND` of 80. Each of the 15 scopes has an op (§2.10c) | `tests/unit/test_api_zoho_books_oas.py`, `tests/unit/test_api_zoho_books_projection.py`, `tests/unit/test_api_connect_zoho_books.py` |
| API-10c-P: the projection fits 200 large rows in the cap and drops each key that it does not name. A get op keeps the full record. The walk adds `balance` by age bucket over 3 pages. It stops at its row, byte, time and budget bounds with `partial`. A row with no date or a bad date is in a visible bucket. The filter keys reach Zoho, and the builder refuses an unknown key or word. The page takes 200 and refuses 201. The file has one total line for each currency (§2.16) | `tests/unit/test_api_projection.py` (new), `test_api_call_limits.py` |
| Task 6024: a busy API gets one wait and one more try of a read, never of a write. The wait fits 30 seconds and holds no database session. A limit of the day gets no wait. The `mcp.call` line holds the true outcome (§2.4a) | `tests/unit/test_api_second_try.py` (new), `evals/trajectories/test_outside_failure_trajectory.py` (new) |
| Task 6024: the text of a failure of an outside system comes from one seam, holds three parts and holds no word of the system (§2.4a) | `tests/unit/test_outside_failures.py` (new) |
| API-10c-P: only `crm_sources/salesforce/`, `connections/api_discovery.py` and `connections/api_egress.py` pass a cap to the guard | `tests/unit/test_outbound_guard_cap.py` |

## 6. Seams that other specs own

| Topic | Owner | What this spec takes |
|---|---|---|
| The registry and the console | `integrations_console.md` | IN-6 and Q2 resolve here. AI Discovery stays, and the old key-only rows retire (D-API-6, amended 2026-12-01, §2.14) |
| The brief, the mail precedence, the `mcp.call` line | `chat_connected_systems.md` (WS-CSY) | The brief inputs. The ten CSY rules hold |
| The profile of a connection | `semantic_model.md` (WS-SEM) | Shape reads, marked in the template. D-API-5 amends rung 4 and D-SEM-8 |
| Skills over connected systems | `agent_sandbox.md` §0b (TOF-5a, TOF-5b, TOF-5c) | TOF-5c becomes D-API-2 here |
| The one tool finder | D222, D225 (`find_tools`) | The ops join it if the TS-9 audit says so (§2.4) |
| The reach matrix and its fence | The reach matrix spec (task 3440, PR 2590, not merged yet) | Gap G6 |
| The writer of the session mark | WS-17 EM-G11 (`email_app_master_plan.md` §12.3.13.8) | Nothing in rung 1. D-API-9 decides |
| The books connectors | Task 3749 (D-SEM-8) | The Zoho Books template |
| The Zoho hosts and client | `crm_sources/zoho/auth.py` (`ZOHO_DATA_CENTRES`) | The one list of Zoho hosts |
| The call limiter | `connections/mcp_tools.py` `_spend` (Studio live read) | The limits, with counters of its own |
| The mirror read tools | `crm_connectors.md` §7.4 | The attach rules of §2.4 and `granted` |

## 7. Prior art

- **Dynamic tools for large APIs.** Stainless serves an API of more than 50
  endpoints as three tools: list the endpoints, get one schema, call one.
  https://www.stainless.com/changelog/mcp-dynamic-tools/
- **A curated list beats a full conversion.** The FastMCP docs say models do
  better with curated servers than with a whole OpenAPI document converted.
  https://gofastmcp.com/integrations/openapi
- **A proxy over a connected account.** Pipedream Connect inserts the account's
  credentials and refreshes OAuth tokens. The caller never holds them.
  https://pipedream.com/docs/connect/api-proxy
- **Zoho Books.** Each call needs the `organization_id` and the domain of the
  data centre. https://www.zoho.com/books/api/v3/introduction/

## 8. Owner decisions

**Decided 2026-11-19, owner in chat (D228).** The owner accepted all nine
recommendations. The table keeps each question and its recommendation. The
list after it holds the answers.

| Id | Question | Recommendation |
|---|---|---|
| **D-API-1** | Which APIs: first-party templates only, or also an API by its OpenAPI address (T2), or also an API with no OpenAPI (T3)? | T1 and T2. T3 later, with admin approval of each operation |
| **D-API-2** | A closed operation list, or any path on the provider host (TOF-5c)? TOF-5c (task 3425) waits for IN-3 today. This spec replaces it, with no wait for IN-3 (§2.8) | Closed. An admin adds an operation. Replace TOF-5c with this spec, and do not wait for IN-3 |
| **D-API-3** | Who may use a connection? The token carries the Zoho rights of the admin who connected it, so a granted member reads what that admin can see | As an MCP server: the admin role, and each group the admin grants. For books, the default is the admin role only |
| **D-API-4** | Writes | Read-only first. Then each write asks a card, also in a member's own run. The gateway refuses writes until then |
| **D-API-5** | Zoho Books first, and with no wait for IN-3? D122.1 decided Zoho Books, then Tally, then QuickBooks. D-SEM-8 (open) puts Tally first and Zoho Books after IN-3 | Yes, as D122.1. A customer asked, the Zoho client exists, and the gateway path does not need IN-3 (§2.8). Drop "after IN-3" from `semantic_model.md` rung 4 and D-SEM-8 |
| **D-API-6** | Retire the discovery call of "Add API" and the plugin store (IN-6, Q2)? | Yes, when T2 lands. Until then the tile says that the chat cannot use it |
| **D-API-7** | The data notice: an API's data reaches the chat's model vendor | The same notice as MCP and LNK-Q2 |
| **D-API-8** | The flag | `API_CONNECTIONS_ORGS`, to all orgs after the rung 1 demo |
| **D-API-9** | Does an API answer mark the chat as untrusted? A security trade-off (§2.5) | No, the same as an MCP answer today. Decide both kinds together. **Cost of a mark:** each later MCP or API read in that chat asks a card (task 3714). **Open risk with no mark:** text in an answer, such as an invoice note, can try to steer another tool of the chat. Rung 1 builds dark either way, and the flag flip waits for this answer |

**The answers (2026-11-19, owner in chat, task 3562, answer `97b5d6ce`).**

1. **D-API-1.** Accepted. T1 and T2 first. T3 later, with admin approval of each operation.
   **Amended 2026-12-01 (owner, task 3766).** T3 comes forward, read-only. The model drafts GET operations only, and an admin approves each one (§2.14, S4).
2. **D-API-2.** Accepted. The operation list is closed. This spec replaces TOF-5c and does not wait for IN-3.
3. **D-API-3.** Accepted. The admin role and each group that the admin grants. For books, the admin role only.
4. **D-API-4.** Accepted. Read-only first. Then each write asks a card, also in a member's own run. The gateway refuses writes until then.
5. **D-API-5.** Accepted. Zoho Books is first, with no wait for IN-3. It is an owner priority.
6. **D-API-6.** Accepted. The discovery call of "Add API" and the plugin store retire when T2 lands.
   **Amended 2026-12-01 (owner, task 3766, answered 13:06 UTC, "Yes, keep and build it").** AI Discovery of "Add API" stays the way to connect a new API. It finds the OpenAPI document of the API, or it drafts read-only operations. An admin approves each operation, and Metorite saves no operation that the admin did not approve. The old key-only rows (`custom_api_definitions` and the `custom:` key rows) retire. The plugin store still retires. §2.14 holds the design.
7. **D-API-7.** Accepted. The data notice is the same as for MCP and LNK-Q2.
8. **D-API-8.** Accepted. The flag is `API_CONNECTIONS_ORGS`.
9. **D-API-9.** Accepted. An API answer does not mark the chat as untrusted, the same as an MCP answer today. The open risk of §2.5 stays: text in an answer can try to steer another tool of the chat.

**D-API-10 (task 5219, owner 2026-12-05, owner top priority).** A new read
operation of a scoped template asks no new approval. The owner asked for
every Zoho Books read, and each connected org would otherwise answer
`operations_changed` until an admin connects again. The rule is in §2.2:
only a change of the class B and C operations asks again. Salesforce and the
org templates keep the strict hash. A missing scope refuses only its own
operations, with `needs_reconnect`.

**To be changed by D256 (2026-12-05).** When FLOW-2 (task 5241) merges, the
org templates leave the strict hash (§2.2b). Until then this rule is the code.

**Owner answer (2026-12-05, task 5219, answer `67b1a13d`).** The soft rule
ships as written. A changed read operation also asks no new approval. No test
Books org exists, so the slice 2 read operations ship with no live proof.
**Owner act before slice 2 reaches production:** the owner runs one consent
with the 15 scopes. No operation of API-10c has had a live read.
