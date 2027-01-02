# Integrations — one registry, and an admin console over it

> **Board row:** WS-54 · **Created:** 2026-10-11 · **Owner question:** 2026-10-11
> **Status:** ✅ **IN-0, IN-1, IN-2 and IN-7 are MERGED** (2026-10-11: #859,
> #878, #880 and #891). Part (e) of IN-0 is held behind H-244.
> ✅ **IN-4 is MERGED** (2026-10-12, #905), for the org scope only.
> 📝 **The connection lifecycle is SPECIFIED** (FLOW-0, task 5239,
> epic 5236, D256). §3.11 holds the design and §7.6 the slices.
> 🔨 **LCJ-3+4 is PART BUILT** (2026-12-09, task 5680), behind `LINK_CONNECTOR_ORGS`. The chat gives
> the source line of a live Tally answer and the computer line of a `link_no_poll` row. The ask line, the
> Request access act and Try it in chat are NOT built (§7.4).
> 🔨 **LCJ-10 is BUILT** (2026-12-09, task 5684), behind `LINK_CONNECTOR_ORGS`. The pause of
> the pairing form takes only an org with a wrong code in the window (§3.8.12 row (a)).
> 🔨 **TLY-4b is BUILT** (2026-12-08, task 5571), program only. A ledger balance and a
> ledger statement come from the local copy when TallyPrime is closed (§3.8.13 point 3).
> 🔨 **CONN-7h is BUILT** (2026-12-09, task 5791), program only. The Windows service
> serves a local named pipe. The tray click asks it first and gets a setup key that
> lives 15 minutes, with no consent prompt. The pipe admits the installer, and an
> administrator whose token is elevated or has UAC off. Open gap: an administrator
> with a filtered token gets the consent prompt. When the pipe fails, the click shows
> the consent prompt as before. Slice row: §7.6, CONN-7h.
> 🔨 **FLOW-1 is BUILT** (2026-12-05, task 5240), gateway only. The list
> `Row` and the status of Zoho Books and of Salesforce carry `attention`,
> `reasons` and `missing` (§3.11.3). The Books connect stores the granted scopes of the
> token answer (`api_connections.md` §2.2a). FLOW-3 reads the keys on each screen.
> 🔨 **INT-WALK-1 is BUILT** (2026-12-04, task 5186). An add of an MCP server
> is create-only. A name that the org has answers 409 `name_taken`, and the
> console then shows the replace ask of task 4624.
> 🔨 **INT-WALK-2 is BUILT** (2026-12-05, task 5187, dark behind
> `MCP_TEST_STATE_ORGS`). The MCP Test stores its result on the row. With the
> flag on, a connected MCP row says "Not tested yet" or "Test failed" until a
> Test passes.
> 🔨 **INT-WALK-4 is BUILT** (2026-12-05, task 5189). A 403 of a permission
> check reads as plain words, and the console then reads the member's access
> again. The remove of an MCP server deletes its access rule in the same
> transaction, and the admin audit log records it. The remove confirm says so,
> or says that a rule may go when the member cannot read the rules (§3.9
> fact 2). No flag.
> 🔨 **INT-FIX-1 is BUILT** (2026-11-30, task 4623). The custom API store runs
> in the tenant session of the caller, with a per-org key (IN-D13).
> 🔨 **LNK-3a is BUILT** (2026-12-01, task 3660, repair round 1 on
> 2026-12-02), dark behind `LINK_CONNECTOR_ORGS`. The agent edge serves the
> link door of a local connector: poll, reply and revoke (§3.8.5).
> 🔨 **LNK-3b and LNK-3c are BUILT** (2026-12-02, tasks 4852 and 4853) and dark.
> 🔨 **LNK-5 is BUILT** (2026-12-04, task 3662) and dark behind `LINK_DOWNLOAD_ON`.
> The agent edge serves the download and the signed update file of the program.
> The owner still decides LNK-Q3 (the certificate) and LNK-Q4 (the serving place).
> 🔨 **CONN-10b is BUILT** (2026-12-14, task 6330) and dark behind `LINK_CONNECTOR_ORGS` and
> `LINK_DOWNLOAD_ON`. The app bar of Integrations shows "Download for Windows" (§3.8.17).
> 🔨 **CONN-10c is BUILT** (2026-12-14, task 6331) and dark behind `CONNECT_GUIDE_ORGS`, with two
> shapes: a Tally tile in Browse, and an On-prem rail entry. Ishaan kept both on 2026-12-14 (§3.8.17).
> 📋 **CONN-11 is SPECIFIED** (2026-12-17, task 6371). The download answers 404 on both products. §3.8.16.10 holds the six slices.
> 🔨 **CONN-11g is BUILT** (2026-12-29, task 6758), not released: the connector names the server of its
> pairing code, and the version 0.1.1 has one source.
> 🔨 **CONN-11d and CONN-11e are BUILT** (2026-12-17, tasks 6375 and 6376), in files only. The Aroh edge
> template turns agent access on and opens the door for every org. The deploy starts the edge after the
> gateway and stops on an edge failure. It places the installer, and it skips an unpublished pin. The
> release to `aroh.si` and the `curl -sI` check are still open.
> 🔨 **LCJ-1 is BUILT** (2026-12-09, task 5677) and dark behind `CONNECT_GUIDE_ORGS`.
> The Add menu shows "Connect Tally" and "Connect Business Central
> (on-premises)". Each dialog shows the steps and opens the approval of LNK-4.
> The picture of Tally step 3 waits for LCJ-8.
> 🔨 **LCJ-5 is BUILT** (2026-12-10, task 5879) and dark behind `CONNECT_GUIDE_ORGS`. The
> admin bell gives one item for each `link` row that needs a new code, or that has not polled for
> 2 working hours. The Connections row of that row gets "Connect again". Slice row: §7.4, LCJ-5.
> 🔨 **LCJ-1b is BUILT** (2026-12-09, task 5826), with no flag and no migration. A paired
> `link` row keeps its stored status in the console list. The row also carries the new field
> `link_first_poll_at` when the program polled with its source up and no agent run has
> saved the row yet. The connect guide reads it. `mcp.link_display_state` derives it with
> `_link_write_wanted` and `_link_target`, and it writes no row (§3.8.6).
> 🔨 **LCJ-7b is BUILT** (2026-12-10, task 5882), dark behind `LINK_CONNECTOR_ORGS`, with no new flag,
> no route and no migration. The side panel of a `link` row that is down or must pair again shows
> "Having trouble?" to an admin. It reads `troubleItems` of the connect guide, so the dialog and the
> panel share one list. The list now also names the computer that is off, the server setting of
> TallyPrime, a proxy and the clock. The panel asks the admin to paste the Copy diagnostics text.
> 🔨 **LCJ-1e is PART BUILT** (2026-12-10, task 5838) and dark behind `CONNECT_GUIDE_ORGS`.
> The guide `integrations.connect-tally` opens the Connect Tally dialog through the
> job `?do=connect-tally`. The page mounts the job on the gate of the Add-menu entry.
> The admin offer for a question about Tally books is LCJ-1f.
> 🔨 **LCJ-1f is BUILT** (2026-12-10, task 5998) and dark. When the org has no Tally row, the
> chat block of a member with `integrations:manage` holds one line. The line tells the model
> to offer the guide `integrations.connect-tally`. The flags are `CONNECTED_SYSTEMS_ORGS`,
> `GUIDE_ORGS`, `CONNECT_GUIDE_ORGS` and `LINK_CONNECTOR_ORGS`.
> 🔨 **INT-SEC-1a is BUILT** (2026-12-04, task 5154, repair round 5), with no
> flag and no migration. The MCP list and the test error show only the mask of
> an MCP server URL. So does each stdlib log record at a root handler. The mask
> hides a query value of 8 or more characters, or a value under a secret name.
> The name check reads the whole name, brackets included. Only a short list of
> plain names keeps a long value in clear. It keeps it only when the value is
> made of `A-Z a-z 0-9 . _ : -` only, holds one of `. _ : -`, and is not
> key-like. §3.4 names the gaps.
> 🔨 **INT-SEC-1 release 1 is BUILT** (2026-12-05, task 4722), dark behind
> `MCP_URL_SEALED_ORGS` (default empty). For a listed org, each writer of an
> MCP server URL also seals the full URL in the encrypted blob of the row.
> `provider_meta.url` still holds the full URL. Each reader that sends to the
> server prefers the sealed URL, with the flag on or off. No migration.
> Fence: `test_mcp_url_sealed_r8.py`.
> 🔨 **INT-SEC-1 release 2 is BUILT** (2026-12-06, task 5356), dark behind
> `MCP_URL_MASK_ONLY_ORGS` (default empty). It acts only with
> `MCP_URL_SEALED_ORGS`. For an org on both flags, each writer keeps only the
> mask in `provider_meta.url`. `scripts/mcp_seal_urls.py` first seals the URL
> of each row of one org in its blob. Then `--strip` writes the mask-only meta
> on each row whose blob seals the URL, and clears the old `mcp_servers.url`.
> After the strip, the full URL is in the blob only, except on a row that the
> strip skipped. The sealed flag also seals the OAuth `resource` and the
> pending flow in Redis. No migration. Release 3 is not built.
> Fences: `test_mcp_url_mask_only.py` and `test_mcp_url_mask_only_r8.py`.
> 🔨 **The repair of task 5434 is BUILT** (2026-12-06). The strip locks the
> old `mcp_servers` rows in the order of the move before it clears them. So a
> strip and a read at one time do not deadlock. §3.4 names the repair of each
> skipped row, and the old rows that keep their URL.
> 🔨 **IN-10a is BUILT** (2026-12-05, task 3173), dark behind
> `STUDIO_CONNECTION_GATE_ORGS`. The sheet of a connection lists the apps,
> workflows and skills that use it, and the disconnect dialog names them (§3.7 rule 2).
> 🔨 **IN-10b is BUILT** (2026-12-05, task 5215), dark behind the same flag. The
> chat disconnect card names what stops working, with the words of the dialog.
> 🔨 **The flag of the new integrations catalog is BUILT** (2026-12-01, task
> 4701), backend only and dark. `INTEGRATIONS_CATALOG_ORGS` (default empty) has
> one reader, and `GET /auth/me/shell` serves it as `integrations_catalog`. No
> screen reads it in this change. Fence: `tests/unit/test_auth_me_shell.py`.
> 📝 **BC-OP is a PLAN** (2026-12-08, task 5603). §3.8.15 plans Business
> Central on-premises as one more kind of the local connector.
>
> IN-3, IN-5 and IN-6 are a 📝 PLAN, verified against code and
> production on 2026-10-11 at `origin/main` `ba6bbb7b6`. The MAF MCP client
> and IN-D6 moved to WS-8c on 2026-10-11 (`agent_architecture.md` §12.2).

> **Built:** IN-1 on 2026-10-11, in `routes/integrations_connections.py`. It adds
> `GET /integrations/connections`, `POST /integrations/connections/{id}/disconnect`
> and `POST /integrations/mcp/{name}/test`. The tests are
> `test_integrations_connections.py` and `test_integrations_connections_r8.py`.

> **Decision:** D96 (§10). The orchestrator took it on 2026-10-11 when the owner
> asked, and the owner was told the same day. The owner may overrule it.

> **Sibling:** `crm_platform.md` (WS-53) builds the first row of the registry,
> the Zoho connection (CRM-Z2). This file owns the registry as a whole, the
> console, and the retirement of the old Integrations page.

> ✅ **LNK-4 MERGED (#3475, task 3661), and the owner preview is open.** The console of
> a local connector: "Pair a local connector" in the Add menu, the code form,
> the approval screen and the row state line. The Add menu entry shows only
> when `GET /integrations/connections` sends `link_connectors: true`. A link
> row sends `machine`, `version` and `notice_accepted_at` in its `detail`. The
> data notice is a DRAFT in `lib/connectorNotice.ts` until the owner answers
> LNK-Q2.
>
> LNK-3b (task 4852) built the health read model. The list route sent no
> health field until LNK-4c (task 5572). LNK-4c sends them for an org on
> `LINK_CONNECTOR_ORGS`: the poll time in `last_sync_at`, the `error` status
> with `link_source_down` or `link_no_poll`, and `detail.copy_at`. The open
> rows of §3.8.12 (i) and (j) are the slices LNK-4a (task 4954) and LNK-4b (task 5190).
> LNK-4b part (c) is built and dark (PR 3741). Part (b) is built and dark (PR 3749). Part (a) is built and dark (PR 4023). Part (d) is built and dark (PR 4043).

> **IN-13 (added 2026-12-01):** 🔨 BUILT, dark (2026-12-01, task 4698). The
> catalog console of §3.10, behind `INTEGRATIONS_CATALOG_ORGS`. No migration.

> 🔨 **LNK-2 BUILT (2026-12-01, task 3659), dark.** The pairing of a local
> connector (§3.8.4): migration 582, the core `acb_auth/connector_pairing.py`,
> the two edge routes and the console approve form. It is dark behind
> `LINK_CONNECTOR_ORGS`, and the flip is the owner's. The edge reads the flag
> too, so `scripts/flag_flip.py` (`EDGE_FLAGS`) writes the root `.env` and the
> edge `.env`, reloads the gateway and restarts `acb-agent-edge`. The edge also
> needs `agent_access_enabled` on. LNK-1 (task 3658, the
> `link` row and its writer) is MERGED. The fences are
> `test_connector_pairing.py` and `test_connector_pairing_r8.py`.

> 🔨 **LNK-OPEN-ab BUILT (2026-12-09, task 5803), behind the same flag.** It
> narrows row (a) and builds row (b) of §3.8.12. Each org counts at most 10
> wrong codes toward the pause, so a pause now needs 21 orgs, not 11. The
> operator gets an alert at 2000 starts an hour from all sources, and the
> start refuses at 20000. The owner chose both numbers on task 5797 (answer
> 5211849a, 2026-12-09). No migration.

> **IN-8 (added 2026-10-12):** 📝 PLAN. MCP OAuth for an org connection, under
> D98. The design is §3.6, and the slices are in §7.2. It ships dark behind
> `MCP_OAUTH_ENABLED`. Verified against code on 2026-10-12 at `origin/main`
> `713dc84ac`, and against the six providers on the same day.

> **IN-8a BUILT (2026-10-13, PR #931), dark.** The protocol half is
> `connections/mcp_oauth.py`, and the routes are in
> `routes/integrations_mcp_oauth.py`. The guard mode is
> `outbound_guard.request_https`. The BFF has the callback and the public
> CIMD document. Rows O1 to O6, O9 and O11 to O13 pass, and each was red
> first. No migration.

> **IN-8e BUILT (2026-11-30, task 4595), dark.** The admin's own client for a
> server that refuses registration, such as Salesforce (§3.6.12). It is dark
> behind `MCP_OAUTH_OWN_CLIENT_ORGS`, and the flip waits for the owner. The
> rules are `own_client` and `parse_client_ask` in `connections/mcp_oauth.py`.
> The form route is `GET /integrations/mcp/{name}/oauth/client`. Rows O15 to
> O27 pass, and each was red first. No migration.

> **The Zoho CRM tile (BUILT 2026-10-14).** The APIs view showed Zoho CRM as
> "Not set up" while the CRM held a live Zoho connection. The gateway read
> the operator's `ZOHO_*` keys, and the client counted key rows only. No
> migration.

> `APP_OWNED_SERVICES` in `routes/integrations.py` now maps the tile to the
> CRM's row (`zoho`, `crm`). The status reads that row in the tenant session
> and offers no key form. The test reads the CRM's own credential.
> `APP_OWNED_TILES` in `lib/connections.ts` is the client mirror, and the
> panel links to CRM settings. The fences are `test_integrations_zoho_tile.py`,
> `test_integrations_zoho_tile_r8.py` and `appOwnedTile.test.ts`.

> **Two gaps stay for IN-3.** The agent gate (`?agent=`) still reads the
> operator's `ZOHO_*` keys, because the agent runtime
> (`acb_skills.integrations._zoho_crm`) reads them. IN-3 moves that runtime
> onto the org's CRM connection. A tenant can also still `PUT` a
> `ZOHO_CLIENT_ID` key into `provider_keys`, because the layer C allowlist
> holds it. Only the startup copy reads that row, and only on a box with one
> organization. IN-5 retires that copy.

**Five facts of IN-8a that the design did not state:**

1. **The runtime of IN-8a.** With the flag on, a run sends the stored access
   token as a fixed `Authorization` header. It leaves out a token that ends
   within 60 s (`mcp.oauth_expired`). IN-8b adds the refresh.
2. **The server must list S256.** An auth server that does not list `S256`
   in `code_challenge_methods_supported` gets `pkce_unsupported` (MCP
   2025-11-25).
3. **Redis holds the DCR secret sealed.** The pending flow holds it as Fernet
   ciphertext for its ten minutes.
4. **The row must still be the server.** The callback saves only when the url
   of the row equals the url of the consent. Else it revokes the new token
   and answers `server_gone`.
5. **The document comes from the gateway.** The BFF route
   `/oauth/mcp-client.json` reads `/integrations/mcp/oauth/client-metadata`
   with the service bearer, because the document names nobody.

The review of #931 added four rules, in §3.6.3 and §3.6.4. CIMD needs `iss`.
A delete revokes. A register keeps the tokens. The Test sends the bearer.

`expires_in` is bounded too. No value means no expiry, and `0` means the
token has ended. A value above ten years becomes ten years, and a negative
value answers `exchange_failed`.

> **IN-8b BUILT (2026-10-14, PR #1011), dark.** The refresh hop is
> `mcp_oauth.refresh`. The run path is `_oauth_header` and
> `mark_unauthorized` in `connections/mcp.py`, and rule 9 of
> `orchestrator/_maf_mcp.py`. Rows O7, O8 and O14 pass, and each was red
> first. The fences are `test_mcp_oauth_refresh.py` and
> `test_mcp_oauth_refresh_r8.py`. No migration.

**Five facts of IN-8b that the design did not state:**

1. **The header stays `static_headers`.** §3.6.7 asked for a
   `header_provider` that returns a cached value. A fixed header does the
   same thing, and MAF does not serialize the tool calls of a fixed header
   (the `static_headers` docstring, `_mcp.py:3834-3840`, MAF 1.19).
2. **Two time caps.** One token fetch gets 8 s (`REFRESH_FETCH_S`). A run
   waits 20 s for the step of one server (`REFRESH_BUDGET_S`). A fetch past
   its cap is not final. The run keeps the stored token while it lives past
   60 s.
3. **The 401 mark compares the token.** `mark_unauthorized` changes the row
   only when the row still holds the token that the run sent. A new consent
   between the refresh and the 401 stays connected.
4. **A token with no refresh token** gets `needs_reconnect`
   (`no_refresh_token`) when it ends. Only a new consent repairs it.
5. **The console shows `needs_reconnect`** on an MCP row, with its safe
   code. Before IN-8b, such a row showed as `disconnected`.

**The review of #1011 added three rules.**

- **A run that refreshes nothing takes no lock.** An unlocked read finds the
  rows that are due. Only a due row opens a second session and takes the row
  lock. `REFRESH_SLOTS` lets one process run two refresh steps at one time,
  so a slow provider cannot take the pool of every org.
- **A run refreshes only what it can use.** `servers_for_org` takes
  `oauth_wanted`. The injection passes its scope, transport and grant
  filter, and a Copilot agent wants no OAuth row.
- **A Stop never loses a rotated token.** The step runs in its own task, and
  the run waits on it through `asyncio.shield`. A cap or a Stop ends the
  wait, and the step still commits. Only a process restart can lose it.

**Review 2 of #1011 added four rules.**

- **One org holds one slot.** `REFRESH_SLOTS_PER_ORG` is 1, inside the two
  slots of the process. An org takes its own slot first.
- **A failed refresh waits.** A refresh that fails for a reason that is not
  final is not tried again by that process for 60 s (`REFRESH_BACKOFF_S`).
  A run in the gap uses the stored token while it lives.
- **A 401 with no refresh ends the token** (§3.6.7). The next run refreshes.
- **A short token is due at half its life.** The blob holds the issue time
  (`SourceCredential.issued_at`). A blob with no issue time keeps the margin of
  900 seconds. `fresh_credential` takes an `accept` check, so a row that is
  registered again with headers is never marked `undecryptable`.

The refresh does not revoke the old refresh token. A provider that rotates
ends it itself, and none of the six providers of §3.6.2 asks for a revoke.
~~The Test button still sends the stored token with no refresh (IN-8a, P2
3).~~ IN-8c changed this. See its fact 4 below.

> **IN-8c BUILT (2026-10-15), dark.** The console half is in
> `src/app/integrations/`, and the BFF route is
> `api/integrations/mcp/[name]/oauth/start`. The card line is rule 10 of
> `orchestrator/_maf_mcp.py`. Row O10 passes, and each fence was red first.
> The fences are `components/mcpConnect.test.ts`, the `route.test.ts` of the
> start, and the IN-8c cases of `test_maf_mcp_confirm.py`. No migration.

**Five facts of IN-8c that the design did not state:**

1. **Two new keys on the console row.** `acts_as` is the `connected_by` of
   an OAuth MCP row. `can_connect` is true for a member with
   `integrations:manage`. Both keep their defaults while
   `MCP_OAUTH_ENABLED` is off, so the console then draws nothing new.
2. **Which row offers a consent.** An OAuth row offers Reconnect. A row with
   no stored header offers Connect. A row with a header map, a disabled row
   and every row that is not MCP offer none.
3. **The provider in the label is the host.** The label reads "Acts as
   <admin> at <host>", and the host comes from the URL of the server. The
   token goes to that host, so the host names the place. A label is only a
   name that an admin typed.
4. **The Test follows the rule of a run.** `oauth_test_header` sends a due
   token through `_oauth_header`, the refresh step of a run. A Test after a
   401 then refreshes the token. A Test of a row in `needs_reconnect` sends
   nothing. No run uses a disabled row, so its Test gets no refresh and
   sends the stored token while it lives. A Test that gets a 401 does not
   mark the row. Only a run marks it.
5. **The card line sits after the hint line, on the same line.** The card
   draws the detail as one line. So the detail reads: the hint line, then
   "Acts as <admin> at <host>.", then the server and the tool.

**The BFF start.** It sends no body upstream, and it refuses a request that
another site sends. It passes on the URL of the gateway only when that URL
is an absolute `https` URL with no user part. Any other answer is a 502, so
the route cannot send a browser to a target that the request chose.

---

## 0. The answer in one paragraph

An admin manages every connection of the organization in one place, the
Integrations app. A member connects a tool inside the app that needs it, such
as "Connect Zoho" inside the CRM. Both places read and write one registry,
`integration_connections`.

A customer credential lives only in that registry, encrypted, and reaches a
run as an argument. It never goes into `os.environ` or `.env`. MCP servers are
connections too, and an agent on MAF must be able to use them. The page that
exists today does none of this, and it has live cross-tenant holes. So the
first slice, IN-0, closes the holes before anything else.

---

## 1. Scope and non-goals

### 1.1 What the owner asked (2026-10-11)

"One place where an admin can manage all of their integrations, MCPs, and so
on." And: should an integration live in its app, or in a separate app? §3.1 is
the answer: both, over one registry.

### 1.2 In scope

- The stopgap that closes the cross-tenant writes and reads (IN-0).
- The registry read model over every connection kind (IN-1).
- The admin console (IN-2), which replaces `/integrations`.
- Customer credentials per request, never in the process environment (IN-3, IN-5).
- MCP servers in the registry (IN-4). The MCP client for MAF agents is WS-8c.
- A decision on custom APIs and plugins, which store data that nothing reads (IN-6).
- GitHub per org (IN-7).
- MCP servers that need an OAuth consent, for an org connection (IN-8, D98).

### 1.3 Non-goals

- **Moving `email_accounts` or `wa_accounts` into the registry.** A mailbox and
  a WhatsApp number stay in their own tables. The read model unions them (IN-1).
- **Operator keys.** The keys Metorite pays for (model providers, the mail
  apps, the Zoho OAuth client) belong to the operator plane (D56, CP-10). The
  console never shows or writes them.
- **A marketplace or a plugin store.** `mcp_plugin_integration.md` Phases B and C
  stay unstarted.
- **A connector for a new provider.** Each provider comes with the app that
  needs it, as Zoho comes with the CRM.
- **A member connection to an MCP server over OAuth.** The owner put it after
  the org connections on 2026-10-12 (§3.6.1). IN-8 builds the org scope only.

---

## 2. Measured state (2026-10-11)

### 2.1 Production

- 0 rows in `mcp_servers`, 0 in `plugins`, 0 in `custom_api_definitions`.
- 1 row in `provider_keys` with `credential_type = 'integration'`, in 1 org.
- 8 orgs other than Fracktal. Each has an `executive`, so each has a member who
  holds `feature:integrations` and the EXECUTIVE role.
- `/integrations` is `preview` (`src/lib/nav.ts:495-503`), so it has no nav
  entry. The routes answer.

So no secret has crossed a tenant yet. The paths below are open all the same.

### 2.2 Defects

Each one is real at `ba6bbb7b6`. The last column names the slice that fixes it.

| Id | Defect | Evidence | Slice |
|---|---|---|---|
| **IN-D1** | 🔴 **A customer key goes into the process environment and `.env`.** Every org on the box then uses it. | `routes/integrations.py:1044,1048` (configure), `:1210,1214` (PUT `/keys`), `:1276` (DELETE `/keys`), `:2195-2196` (GitHub device), `:2389-2390` (GitHub CLI), `routes/oauth.py:255-256`, `acb_llm/key_store.py:459` | IN-0, then IN-5 |
| **IN-D2** | 🔴 **The writers have no role check.** PUT and DELETE `/keys`, `/discover`, `/custom`, `/mcp`, `/mcp/test`, `/plugins`, the GitHub device flow, and the OAuth authorize and refresh check `feature:integrations` only. `integrations:manage` exists, and no route requires it. | `integrations.py:1118,1238,1302,1491,1565,1791,1834,1857,1931,2026,2108,2151`, `oauth.py:126,215`, `acb_auth/permissions.py:156` | IN-0 |
| **IN-D3** | 🔴 **The MCP list reads every org's rows and returns their secrets.** `mcp_servers` is exempt from RLS, and the list opens an unbound session. It returns `headers` and `env_vars`. | `integrations.py:1762-1787` (`:1821-1855` at `713dc84ac`) | IN-0 |
| **IN-D4** | 🔴 **The MCP delete removes a row of any org by name.** | `integrations.py:1844` (`:1978` at `713dc84ac`) | IN-0 |
| **IN-D5** | 🔴 **Server-side request forgery.** `/mcp/test` makes the gateway GET any URL with the caller's headers. Plugin install fetches any URL. | `integrations.py:1857-1887`, `:1948-1983` | IN-0 |
| **IN-D6** | **MCP register and plugin install cannot succeed.** They put `%s` inside `text()`, omit `organization_id`, and use `ON CONFLICT (name)` against a key that migration 158 changed. No test covers them. | `integrations.py:1827-1841`, `:2073-2092` (at `c1850b5d9`) | WS-8c |
| **IN-D7** | **The agent resolvers read only the environment.** A per-org key never reaches a run, and `credential()` lets the environment win over the per-run value. | `acb_skills/integrations.py:63-196`, `:322-339` | IN-3 |
| **IN-D8** | **Status is deployment-wide.** `configured` comes from the environment, and `_is_configured` answers True for an unknown service. `/test` tests the environment. **Closed for `/test` by IN-14** (task 6668). | `integrations.py:388-424` (`:420`), `:744-778`, `:1595-1605` | IN-1 |
| **IN-D9** | **The old OAuth route is dead and unscoped.** Its state binds no org and no member, it writes `.env`, `refresh_access_token` has no caller, and no UI uses it. | `routes/oauth.py:61-119`, `:231-264` | IN-5 (retire), CRM-Z2 replaces it for Zoho |
| **IN-D10** | **GitHub is one token for the deployment**, and connect-cli imports the server's own `gh` token. | `integrations.py:2327-2390` | IN-7 |
| **IN-D11** | **A model-output token writes configure with the internal token and no tenant** (`<<<SETUP:svc:KEY=val>>>`). | `orchestrator/executor.py:5737-5755`, `src/app/api/agent/chat/route.ts:927` (the pattern) and `:937` (the POST), HANDOFF H-244 | IN-0 (e), held behind H-244 |
| **IN-D12** | **MCP on MAF does nothing.** Injection returns early for an agent that is not Copilot, and no MAF MCP client exists. The page says "every agent can discover" the servers. | `orchestrator/_tool_injection.py:2063-2064` (at `c1850b5d9`), `integrations/page.tsx:1333,1407`, H-217 | WS-8c |
| **IN-D13** | **Custom APIs and plugins store data that nothing reads.** `custom_api_definitions.service_id` is unique across every org. **Correction (INT-FIX-1, task 4623):** the configure check of layer C and the status view read the table. Each statement now runs in `tenant_session()`, and migration 563 makes the key `(organization_id, service_id)`. | `12_custom_api_definitions.sql:8`, `integrations.py:732,922,1569` | IN-6 |
| **IN-D14** | **No single registry.** Connections live in `provider_keys`, `email_accounts`, `wa_accounts`, `mcp_servers`, `.env` and a disk token cache. The page fakes WhatsApp's `configured` from a second fetch. | `integrations/page.tsx:816-831`, `zoho/client.py:17` | IN-1 |
| **IN-D15** | **Corrected 2026-12-02 (S4 audit).** The call goes through `acb_llm.client.complete` to the Console Router, which bills the org (task 2449 A6). `api_connections.md` §2.14 S4b adds the names, the 402 answer and the limits. | `integrations.py:1416` | API-8a S4b |
| **IN-D16** | **Stale text.** The page says "credentials encrypted at rest" while it also writes `.env`. The `email_accounts` comment says AES-GCM, and the cipher is Fernet. `mcp_plugin_integration.md` still says injection writes `agent._mcp_servers`. | `integrations/page.tsx:866`, `17_email_accounts.sql:21`, `mcp_plugin_integration.md:12-14` | IN-2 |
| **IN-D17** | **One tenant changes the Copilot model of every tenant.** `POST /settings/llm/copilot-model` writes `COPILOT_CHAT_MODEL` into the `.env` of the deployment. It needs only `feature:models`, and every org admin holds it. The value takes effect for all orgs at the next restart. Found 2026-10-11 in the IN-0 review. | `routes/settings.py:940-956` | IN-5 |
| **IN-D18** | **The GitHub account card shows the operator's account to a member.** `GET /integrations/github/account` reads the deployment `GITHUB_TOKEN` and runs `gh auth status` on the box. It returns the operator's login and scopes to any member with `feature:integrations`. Found 2026-10-11 in the IN-0 review. | `routes/integrations.py:2367-2439` on the IN-0 branch (`:2252-2324` at `b41674ea3`) | IN-7 |

---

## 3. The design

### 3.1 Connect in the app, manage in one place

| Who | Where | Does what |
|---|---|---|
| A member | Inside the app that needs it | Connects their own account: a mailbox, a WhatsApp number, later a calendar |
| An admin | Inside the app that needs it | Connects an org account: Zoho for the CRM |
| An admin | The Integrations console | Sees every connection, with its app, owner, scopes, health and last sync. Reconnects, disconnects, and adds a connection that has no app, such as an MCP server |
| The operator | The Operator Console | Holds the keys Metorite pays for (D56). Never shown to a customer |

The console links to the owning app for setup. It never repeats a connect flow
that an app owns. This is the Email rule (D-EM-1) made general.

**WhatsApp is the exception (D241.18, task 4535).** No page sends a member into
the WhatsApp app. A number links to the API keys view of the console, and only its
owner gets the link. That view disconnects the number. One case differs: when Meta
refuses the sign-in of a number, the panel says the way back, and the owner gets a
link to the Numbers page (`whatsapp_message_manager.md` §12.4.2). Another member sees the name
of the owner and no link. The 409 of a disconnect follows the same rule. Fence:
`tests/unit/test_integrations_connections_r8.py` and `connections.test.ts`.

**The link opens the tile** (task 4575). The link is
`/integrations?view=keys&service=whatsapp`. The API keys view opens the panel of the
tile that `service` names, at each width. That tile is the one pick of `autoPick`
in `lib/honest.ts`. So after the member closes it, no panel opens again. With no tile
of that name, the view selects as before.
The owner of a number reads "You manage this connection." Fence:
`components/whatsappTileLink.test.ts` and `lib/honest.test.ts`.

**The console hides what a member cannot do** (task 4624, 2026-11-30). A member
without `integrations:manage` sees no add, save, test, install or remove
control in API keys and Plugins. A member without `admin:members:read` sees no
connected state there. The WhatsApp panel stays, because it lists the member's
own numbers. The gateway checks stay the guard. Fence:
`components/honestViews.test.tsx`.

### 3.2 One registry

`integration_connections` holds every org-level and member-level connection
that no app table already holds. CRM-Z2 creates it. Its shape is in
`crm_platform.md` §5.3.

The console reads one **read model**, `GET /integrations/connections`. It
unions three sources and gives one row shape:

| Source | Rows |
|---|---|
| `integration_connections` | Zoho, MCP servers (after IN-4), GitHub (after IN-7), the next providers |
| `integration_connections`, GitHub App mode | One `github` row for each org, with `provider_meta.auth` of `app` or `token`. `github_integration.md` (2026-10-18) owns the App, its connect flow and its webhook. The customer-made OAuth App path and the device flow retire in its GH-7 |
| `email_accounts` | Mailboxes. An admin sees each mailbox's owner, provider and health, and never its content (D-EM-4) |
| `wa_accounts` | WhatsApp numbers |

**One row shape:** `id`, `kind`, `provider`, `owning_app`, `scope` (`org` or
`member`), `owner`, `status`, `last_sync_at`, `last_error`, `setup_href`. The
shape holds no credential, ever.

**The link of a missing connection (`ai_studio.md` I8a).** A connection that
nobody connected has no row, so its link cannot come from a row.
`setup_href_for(provider)` in `routes/integrations_connections.py` is the
provider-level map. It reads the owning app of the provider in the connector
list (§3.7 rule 3), then `_SETUP_HREF`. `mcp:<server>` opens the Add form of
the console with the name. The map holds Calendar and Knowledge too, so the
row of a calendar or a Drive connection links to its own app. This change is
live with no flag.

**An ask clears on a connect (`ai_studio.md` §8.2, I8b-1a).** When a store
writer leaves an org row `connected`, it deletes the open asks of members for
that provider.

### 3.3 The credential rule

1. **A customer credential lives in one encrypted row.** It is Fernet through
   `key_store`. One store module per table is its only reader.
2. **It reaches a run as an argument**, through the per-run context that
   `test_integration_env_scoping.py` already fences. It never goes into
   `os.environ`, `.env`, a disk cache, a log or the browser.
3. **The operator's keys stay in the operator plane.** They may stay in the
   environment, because they are one value for every org by design.
4. **The console never returns a stored value.** It returns "set" or "not
   set", and the last 4 characters at most.

Rule 2 for every integration is `work_plan.md` §6 gate (f) work, the end of
process-global credential injection (D58.2, H-43). IN-3 builds it for the
integration resolvers. IN-5 removes the old writes.

### 3.4 MCP

- **An MCP server is a connection** with `kind = 'mcp'` and an org scope. Its
  auth header is a credential, so rule 3.3 applies. IN-4 keeps the header map
  in `credentials_encrypted` only. At rest it is Fernet ciphertext, made with
  the one key of `acb_llm.key_store` (`ACB_MASTER_KEY`). No other column holds
  a header value.
- **MAF agents get an MCP client** (WS-8c, `agent_architecture.md` §12.2).
  Without it, an MCP server reaches no agent, because D92 moves every agent
  to MAF. IN-4 moves the rows and repoints the WS-8c reader.
- **MCP calls are egress.** They pass the egress guard and the per-run
  `integrations:use:<svc>` grant, as every tool does (H-236).
- **The URL of a server can hold a key** (INT-SEC-1a, task 5154). A Zoho
  generated URL holds it in the path (`/mcp/<key>/message`). The registry keeps
  the full URL, because the run sends to it. `GET /integrations/mcp` and the
  error of `POST /integrations/mcp/test` show the mask of
  `acb_common.url_mask.mask_server_url`.
  - A filter on the `httpx` logger and a filter on each root handler mask each
    stdlib log record. They mask the exception text too, from any logger, such
    as the `mcp` library.
  - The mask hides each path segment after the first `mcp` segment on a Zoho
    host, except an endpoint word such as `message`. It hides a query value
    under a name that holds a secret word, and a value of 8 or more
    characters. The name check reads the whole name, brackets included.
  - A plain name such as `version` keeps a long value only when three things
    are true. The value is made of `A-Z a-z 0-9 . _ : -` only. It holds one
    of `. _ : -`. And it is not key-like. So `version=2025-03-26` stays.
    `page=12345678` and `mode=read;sig=abcd` are masked. A name with brackets
    is never plain. `acb_common/url_mask.py` names the list.
  - A save that sends the mask back keeps the stored URL. A save of any other
    URL that holds the mask gets 409, and the row stays.
  - Gaps that stay open: a structlog event of our own code does not pass the
    root handlers. A logger that does not send to the root gets no filter. A
    handler added after the install and the last-resort handler get no filter.
    In free text, a quote inside a URL ends the URL for the mask.
  - **The sealed URL** (INT-SEC-1 release 1, task 4722, the owner's design
    A-prime). For an org on `MCP_URL_SEALED_ORGS`, each writer of the URL also
    seals the full URL in `credentials_encrypted`, beside the headers or the
    OAuth tokens. The writers are the register, the move of an old row, the
    OAuth consent, a register again of an OAuth row, and the token refresh,
    which carries the URL over. Release 1 still writes `provider_meta.url`, so
    the two stay equal. With the flag off, a save writes the blob of before,
    so a sealed URL never goes stale.
  - Each reader that sends to the server prefers the sealed URL, and falls
    back to `provider_meta.url`. They are the run, the console Test, the
    OAuth start and its consent check, a save of the mask, the Test result
    and the sign-in mark. A person still sees only the mask.
  - **The mask-only meta** (INT-SEC-1 release 2, task 5356, BUILT and dark).
    For an org on BOTH `MCP_URL_SEALED_ORGS` and `MCP_URL_MASK_ONLY_ORGS`,
    each writer of the URL keeps only the mask in `provider_meta.url`. It also
    writes `url_sealed: true` and a random `url_ref`. The full URL of that row
    is in the blob only. The move of an old row also clears
    `mcp_servers.url`. With either flag off, a write is the write of release 1.
  - A reader that sends gets the full URL from the blob. A mask-only row
    with no sealed URL fails closed. The run leaves it out, the Test says
    `no_url`, and the OAuth start says `no_server`. A save of the mask then
    gets 409. A save of the mask of a sealed URL keeps the URL.
  - The Studio checks compare a hash of `url_ref`, the `connected_by` and the
    `created_at` (`mcp_tools._identity`). Both reads take `url_ref` from the
    meta. A row of before hashes its meta URL, as before. The run read takes
    each row in one statement: the blob, opened once for its headers and its
    URL, and the meta that holds `url_ref`. A read logs one line for the
    mask-only rows with no sealed URL, with their names and no URL.
  - For an org on `MCP_URL_SEALED_ORGS`, the OAuth consent seals the full
    `resource` in the token blob, and the plain `resource` keeps the mask.
    The pending flow in Redis seals the server URL and the resource too. The
    token exchange and the refresh still send the full resource.
  - `scripts/mcp_seal_urls.py --org <id>` seals the meta URL of each row of
    one org in its blob, and changes nothing else. Then `--strip`, for an org
    on both flags, makes each row whose blob seals the URL mask-only. It
    writes the mask, `url_sealed` and a `url_ref` under the row lock. On an
    OAuth row it first seals the full plain `resource` in the blob, then keeps
    only its mask. It clears the URL of the old `mcp_servers` row of each
    such server. Before the first clear, it locks those old rows in the
    order of the move, `created_at, name` (task 5434). Each mode runs dry
    unless `--apply` is given, is idempotent, and prints counts only.
    `docs/flag_reload.md` holds the order of the steps. The staging export
    clears each MCP server URL.
  - The strip skips a row in three cases, and counts each one: `not_sealed`
    (the blob seals no URL), `unreadable` (the blob does not open) and
    `mismatch` (the meta URL is not the sealed URL or its mask). A skipped
    row keeps its full URL in the meta. A skipped OAuth row keeps its plain
    `resource` too. The repair depends on the kind of row:
    - A header row: an admin saves it. With both flags, the save writes the
      mask-only meta and seals the URL in the blob.
    - An OAuth row with `not_sealed` or `unreadable`: a new consent, then
      the strip again. A new consent seals the URL and the `resource` in the
      blob, and masks the plain `resource`. It keeps the full `meta.url`
      until the strip runs again.
    - An OAuth row with `mismatch`: an admin saves it, then the strip
      again. A new consent does not repair it, because the consent keeps
      the meta URL.
    - A save alone never repairs an OAuth row. A save never changes the
      plain `resource`. A save of a row whose blob does not open keeps the
      full `meta.url`.
  - Two kinds of old `mcp_servers` row keep their URL after the steps of
    `docs/flag_reload.md`:
    - A row that the move never moves: a name that fails `NAME_RE`, or a
      transport that is not HTTP. If the registry holds no server of that
      name, no step clears its URL.
    - The old row of a server that the strip skipped. The strip clears the
      URL of a mask-only server only. The next read of the MCP servers of
      the org clears it, because with both flags the move clears the URL of
      each old row whose name the registry holds.
  - Still open. Release 3 (a guard migration, and the drop of `mcp_servers`)
    is not built. The drop of the table removes each old URL.
- **Zoho's MCP** is the agent action plane for the CRM (`crm_platform.md` §7.2,
  CRM-Z9). It is a member-scoped connection, because Zoho applies each
  member's own roles.

### 3.5 Who may do what

| Act | Floor |
|---|---|
| Read the console | `admin:members:read` (the admin test that `/auth/me` reports as `is_admin`) |
| Add, change or delete an org connection | `integrations:manage` |
| Connect or disconnect your own member connection | The member, in the owning app |
| Disconnect another member's connection | `integrations:manage`, and the member is told |
| See a stored value | Nobody |
| Open the app | Every member (D-EA-9, 2026-10-14). The pane is ungated, and each view gates itself |
| Use Connections, API keys, Plugins and Skills | `feature:integrations`, as before. A member without it sees only the AI agents view |
| See and revoke your own outside agents (AI agents view) | The member. WS-55 owns the routes (`external_agent_access.md` §15 EA-4b) |
| See and revoke every agent connection of the organization | `feature:integrations` and `integrations:manage`. WS-55 owns the routes |

**The Test of an MCP server** (task 4625, 2026-11-30). It is an MCP
`initialize` and `tools/list` through the pinned client of the egress guard,
with the stored headers. It answers the tool count, or a short code. The
deadline is hard, and the MCP SDK logs nothing during a Test. A 400 that
names `invalid_token` reads `unauthorized`, because GitHub answers a bad token
so (task 4721). Fence: `tests/unit/test_integrations_mcp_handshake.py`.

**The last Test on the row** (INT-WALK-2, task 5187). The Test writes
`provider_meta.last_test` of the row: `ok`, a short code and the UTC time. The
write runs in the tenant session of the org, under the row lock. It holds no
header, no token and no message. A save of a header row replaces
`provider_meta`, so a new URL or new headers clear the result. A new OAuth
consent clears it too, and writes a new `consent_id` on the row.

A row that changed during the Test takes no result. For an OAuth row, that
includes a new `consent_id`. So the answer of an old token never lands after a
new consent.

`GET /integrations/connections` returns the result as `last_test`. Each MCP row
also carries `test_state`, which is true when `MCP_TEST_STATE_ORGS` holds the
org. So the flag comes in the same read as the rows.

With the flag on, the console says "Not tested yet" for a connected MCP row
with no result, and the panel adds "Run Test to check this server." It says
"Test failed" and the reason after a failed Test. It says "Connected" only
after a Test that passed. A local connector row keeps its own state. Fences: `tests/unit/test_mcp_last_test.py`,
`tests/unit/test_mcp_last_test_r8.py` (R8) and `mcpTestState.test.tsx`.

### 3.6 MCP OAuth for an org connection (IN-8)

> **Decision:** D98 (`work_plan.md` §3), the owner, 2026-10-12. **Flag:**
> `MCP_OAUTH_ENABLED`, default off. **Verified against code** on 2026-10-12 at
> `origin/main` `713dc84ac`, and against the six providers of §3.6.2 on
> 2026-10-12 at 09:43 UTC. **Needs:** IN-4 merged, because the flow writes the
> registry row of the server.

> **The Studio return (I8f, task 3219).** A consent that starts from a Studio
> add returns to the Studio build. The console keeps the return in
> `sessionStorage` and checks it with `safeStudioReturn`. This section's
> gateway return and BFF route do not change. `ai_studio_rows/I8f.md` owns it.

#### 3.6.1 What it is

Many MCP servers take no static key. They ask for an OAuth consent, and they
issue a token for one user. An admin connects such a server for the whole
org. The connection then acts as that admin at the provider (D98).

IN-8 builds org connections only. The owner said on 2026-10-12: "get the
organization-wide connectors done, and later on we can start working on the
personal connectors." A member connection over OAuth is a later slice.

#### 3.6.2 The providers, measured 2026-10-12

**Method.** One plain HTTPS GET for each URL below, with no credential, at
09:43 UTC. "401 names" means the `resource_metadata` value of the
`WWW-Authenticate` header of the 401 answer. **CIMD** means
`client_id_metadata_document_supported: true` in the auth-server metadata.
**DCR** means that the auth-server metadata has a `registration_endpoint`.

| Provider | MCP endpoint, and its answer to a GET | Protected-resource metadata (RFC 9728) | Auth-server metadata (RFC 8414) | Registration | Notes |
|---|---|---|---|---|---|
| Notion | `https://mcp.notion.com/mcp` → 401. It names `https://mcp.notion.com/.well-known/oauth-protected-resource/mcp`, with `scope="default"` | `https://mcp.notion.com/.well-known/oauth-protected-resource/mcp` → 200. `resource` is `https://mcp.notion.com/mcp`. The auth server is `https://mcp.notion.com` | `https://mcp.notion.com/.well-known/oauth-authorization-server` → 200. `/authorize`, `/token`, `/register`, and revoke at `/token`. S256. `authorization_response_iss_parameter_supported` is true | **CIMD**. DCR also | Token auth: `none`, `client_secret_basic` or `client_secret_post` |
| Linear | `https://mcp.linear.app/mcp` → 401. It names `https://mcp.linear.app/.well-known/oauth-protected-resource/mcp`, with `scope="read write"` | `https://mcp.linear.app/.well-known/oauth-protected-resource/mcp` → 200. `resource` is `https://mcp.linear.app/mcp`. The auth server is `https://mcp.linear.app` | `https://mcp.linear.app/.well-known/oauth-authorization-server` → 200. `/authorize`, `/token`, `/register`, and revoke at `/token`. S256. The `iss` flag is true | **CIMD**. DCR also | The same token auth as Notion |
| Atlassian | `https://mcp.atlassian.com/v1/mcp` → 401, with **no** `resource_metadata` | **Not published.** `https://mcp.atlassian.com/.well-known/oauth-protected-resource/v1/mcp` → 404, and `https://mcp.atlassian.com/.well-known/oauth-protected-resource` → 404 | `https://mcp.atlassian.com/.well-known/oauth-authorization-server` → 200. `/v1/authorize`, `/v1/token`, `/v1/register`, and revoke at `/v1/token`. `plain` and S256. No `iss` flag | **DCR**. No CIMD flag | Discovery needs the fallback of §3.6.4, start step 2 |
| GitHub | `https://api.githubcopilot.com/mcp/` → 401. It names `https://api.githubcopilot.com/.well-known/oauth-protected-resource/mcp/` | That URL → 200. The auth server is `https://github.com/login/oauth`, which is **another origin** | `https://github.com/.well-known/oauth-authorization-server/login/oauth` → 200, by path insertion. `https://github.com/.well-known/oauth-authorization-server` → 404. `/login/oauth/authorize` and `/login/oauth/access_token`. S256. The `iss` flag is true. No revoke endpoint | **Pre-registered only** (IN-8d). No CIMD, no DCR | It also offers the device grant. **Not measured:** whether the IN-7 device token works at this server |
| Slack | `https://mcp.slack.com/mcp` → 401. It names `https://mcp.slack.com/.well-known/oauth-protected-resource` | That URL → 200. `https://mcp.slack.com/.well-known/oauth-protected-resource/mcp` → 404. `resource` is `https://mcp.slack.com`. The auth server is `https://mcp.slack.com` | `https://mcp.slack.com/.well-known/oauth-authorization-server` → 200. The issuer is `https://mcp.slack.com`, but authorize is at `https://slack.com/oauth/v2_user/authorize` and token at `https://slack.com/api/oauth.v2.user.access`. S256. Token auth: `client_secret_post` only. No revoke endpoint | **Pre-registered only** (IN-8d). No CIMD, no DCR | The endpoint names say a user token |
| HubSpot | `https://mcp.hubspot.com/` → 406 with `Accept: application/json`, and 401 with `Accept: application/json, text/event-stream`. The 401 names `https://mcp.hubspot.com/.well-known/oauth-protected-resource` | That URL → 200. `resource` is `https://mcp.hubspot.com`. The auth server is `https://mcp.hubspot.com`. `scopes_supported` is empty | `https://mcp.hubspot.com/.well-known/oauth-authorization-server` → 200. `/oauth/authorize/user` and `/oauth/v3/token`. S256. Token auth: `client_secret_post` only. No revoke endpoint | **Pre-registered only** (IN-8d). No CIMD, no DCR | Its docs: `https://developers.hubspot.com/mcp` |

**Not measured.** No probe sent a credential, so these facts stay open. The
owner's consent test (§3.6.10, act 1) and IN-8a measure them.

- The access-token lifetime, the refresh-token lifetime and the rotation rule
  of each provider.
- Whether each provider honours the `resource` parameter (RFC 8707).
- Whether Notion and Linear accept a CIMD URL on `app.metorite.com` in a real
  consent.
- What a revoke answers, at the three providers that publish one.
- Which provider account a token names. The acts-as label names the Metorite
  admin (§3.6.9), so it does not wait for this fact.

#### 3.6.3 Client registration order

The MCP text sets the order. On 2026-10-12, the client-registration page of
MCP 2026-07-28 and the authorization page of MCP 2025-11-25 gave one list:

1. **Pre-registered.** Metorite uses its own client for that auth server, when
   it holds one (IN-8d).
2. **CIMD**, when the auth server sets two flags:
   `client_id_metadata_document_supported` and
   `authorization_response_iss_parameter_supported`. Each CIMD flow shares
   one `client_id` and one redirect URI. So `iss` (RFC 9207) is the only
   defence against a mix-up of two auth servers. A server that does not send
   `iss` gets DCR, which gives a `client_id` for each auth server. Owner
   decision on the review of #931, 2026-10-13.
3. **DCR**, when the auth server has a `registration_endpoint`. MCP
   2026-07-28 marks DCR deprecated.
4. Else the connect fails with `no_registration`. Metorite asks the admin for
   a client id only on the path of IN-8e (§3.6.12).

⚠️ **The request for this section, and `external_agent_access.md` §5.3
(line 131), put CIMD first.** The MCP text puts pre-registration first, and
this spec follows the MCP text. For the six providers of §3.6.2 the result is
the same. Metorite holds a pre-registered client only where CIMD and DCR are
absent. The order changes the result only if the owner registers a client for
Notion or Linear. WS-55 owns the line in `external_agent_access.md`.

**The CIMD document.** Metorite publishes one JSON document at
`https://app.metorite.com/oauth/mcp-client.json`. The MCP text requires an
`https` URL with a path, and a `client_id` that equals that URL exactly. The
document holds:

- `client_id`: the URL of the document.
- `client_name`: "Metorite". `client_uri`: `https://app.metorite.com`.
- `redirect_uris`: the one callback of §3.6.4.
- `grant_types`: `authorization_code` and `refresh_token`.
  `response_types`: `code`. `token_endpoint_auth_method`: `none`.

The host comes from `_workbench_public_url()`
(`routes/email/transport/oauth.py:784`), so staging serves a document of its
own. A test pins the document against the callback path.

**A DCR client.** The registration answer can hold a `client_secret`. It goes
in the sealed blob only (§3.6.6).

#### 3.6.4 The flow

`POST /integrations/mcp/{name}/oauth/start` needs `integrations:manage`. The
callback is `GET /integrations/mcp/oauth/callback`, and it needs
`integrations:manage` too. Its public URL is
`https://app.metorite.com/api/integrations/mcp/oauth/callback`, on the proxy
path that the Zoho callback uses (`REDIRECT_PATH`,
`routes/crm/connection.py:89`). With `MCP_OAUTH_ENABLED` off, both routes
answer 404.

**The start.**

1. **Discovery.** Send a GET to the MCP URL with no token, and read
   `resource_metadata` from the 401. If no header names one, try the RFC 9728
   well-known URLs, the path-inserted form first.
   `build_protected_resource_metadata_discovery_urls` of `mcp` 1.30
   (`mcp/client/auth/utils.py:70`) gives that list.
2. **The fallback.** If no protected-resource metadata answers, use the
   origin of the MCP URL as the auth server. Atlassian needs this. MCP
   2025-03-26 had this rule, and the later texts dropped it. So the fallback
   applies only when the auth-server metadata is on the origin of the MCP URL.
3. **Checks.** The `resource` of the protected-resource metadata must equal
   the MCP URL, or its origin. The `issuer` of the auth-server metadata must
   equal the auth-server URL (`validate_metadata_issuer`, `utils.py:214`).
   Each endpoint must be `https` on port 443 (§3.6.5).
4. **Registration**, in the order of §3.6.3.
5. **PKCE.** Make a new verifier, and its S256 challenge with `s256`
   (`acb_auth/agent_oauth.py:137`). Send S256 only, also to an auth server
   that offers `plain`.
6. **State.** Call `sign_state(purpose="integrations.mcp.connect", org=…,
   member=…)` (`routes/email/transport/signing.py:233`). The state binds the
   org and the member, and it lives ten minutes. ⚠️ The state is signed, not
   encrypted. Its body is base64 JSON, so the auth server can read the admin
   email and the org UUID. The Zoho state is the same today.
7. **The pending flow.** Write it to Redis through `TenantRedis`
   (`acb_common/tenant_redis.py:420`), under the nonce of the state, for ten
   minutes. It holds the verifier, the issuer, the token endpoint, the client
   id, the server name, the resource and the scopes. The verifier never goes
   into the state or into a URL.
8. **The answer** is the consent URL. It carries `response_type=code`,
   `client_id`, `redirect_uri`, `state`, `code_challenge`,
   `code_challenge_method=S256`, `resource` (RFC 8707) and `scope`. The scope
   comes from the 401 header, else from `scopes_supported` of the
   protected-resource metadata, as the MCP text says.

**The callback**, in the order of the Zoho callback
(`routes/crm/connection.py:338`):

1. **The state, before any other work.** Call `verify_state(state,
   purpose="integrations.mcp.connect")` (`signing.py:261`). A `None`, another
   org or another member answers 400 `invalid_state`.
2. **Take the pending flow once.** Read it and delete it in one step. A
   missing record answers 400 `invalid_state`. So a replayed state fails,
   because its record is gone.
3. **`iss` (RFC 9207).** If the answer carries `iss`, or the metadata says
   that it will, it must equal the recorded issuer. Else answer 400
   `invalid_issuer`, before the code goes anywhere.
4. **An `error` from the provider** redirects to the console with a safe code.
5. **The code for tokens.** Send the code, the verifier, `redirect_uri` and
   `resource` to the token endpoint. The request goes through the guard
   (§3.6.5).
6. **Save** the credential on the registry row of the server, under the row
   lock. Set `connected_by` to the member (§3.6.6).
7. **A reconnect** revokes the old refresh token, best effort, after the
   commit. Only a provider that publishes a revoke endpoint gets the call.

**After the consent** (owner decisions on the review of #931, 2026-10-13):

- **A delete revokes.** `DELETE /integrations/mcp/{name}` and the console
  disconnect delete the row. After the commit, the gateway revokes the
  refresh token at the provider. The revoke is best effort, goes through
  `request_https`, and the log line `mcp.oauth_revoke` names the outcome
  only. A revoke that fails never fails the delete.
- **A register keeps the tokens.** `POST /integrations/mcp` with the name of
  an OAuth server merges the public keys: the label, the description, the
  agent scope, `enabled` and `always_confirm`. The tokens, `auth` and
  `connected_by` stay. A new URL answers 409 "disconnect first", because the
  token is for the old URL. The audit event still fires.
- **The Test button** of an OAuth server sends the stored bearer, the header
  that a run sends. A token that has ended answers `token_expired`. With the
  flag off, the test sends no bearer, as before.

#### 3.6.5 Every fetch goes through the guard

Every discovery, registration, token and revoke request goes through
`gateway/outbound_guard.py`, with `https` on port 443 only.

- **Do not use `mcp_client` (`outbound_guard.py:415`) for these.** Its
  transport refuses a request to another origin (`:392-393`), by design. The
  auth server often sits on another origin. GitHub sends the client to
  `github.com`, and Slack sends it to `slack.com`.
- **Do not use `request` (`:305`) as it is.** It calls `check_url`, which
  allows `http` (`_SCHEMES`, `:63`).
- **Use `check_mcp_url` (`:350`) and then `send` (`:268`)**, one pair for each
  hop. IN-8a adds one helper that does both, `request_https`, and every OAuth
  fetch calls it. A fence fails when an OAuth module calls `request`,
  `mcp_client` or `httpx` itself.
- `send` refuses a 3xx answer, and it caps the answer at 64 KiB and 10 s. A
  metadata answer and a token answer fit.
- The guard checks each URL that a metadata document names. A document can
  name a private address, and the guard refuses it, as it refuses a URL that a
  customer types.
- The consent URL goes to the admin's browser, and the gateway never fetches
  it. It must still be `https`.

#### 3.6.6 Storage

- **Tokens** go in the registry blob, as a `SourceCredential`
  (`crm_sources/base.py:60`), through `save_credential`
  (`connections/store.py:361`).
- ⚠️ **A DCR `client_secret` never goes in `provider_meta`.** `save_credential`
  and `update_tokens` copy `SourceCredential.provider_meta` into the plain
  `provider_meta` column (`store.py:380`, `:400`). So a secret there leaves
  the blob. IN-8a adds a `client_secret` field to `SourceCredential`, with
  `repr=False`. `_seal` (`store.py:232`) writes it, and no SQL parameter reads
  it. A sentinel fence plants a secret and reads the column.
- `provider_meta` holds public facts only:
  - the issuer, the token endpoint and the revoke endpoint.
  - the client id and the registration kind (`pre_registered`, `cimd` or
    `dcr`).
  - the resource.
- **Refresh** goes through `fresh_credential`
  (`connections/shared_token.py:41`). It takes the row with `FOR UPDATE`, so
  one refresh serves two workers. `invalid_grant` sets `needs_reconnect`
  (`_STOP_CODES`, `:38`), and nothing retries a dead token.
- The id and the secret of a pre-registered client are operator keys (D56).
  They live in the operator plane, never in a customer row (IN-8d).

#### 3.6.7 The runtime

- MAF calls `header_provider` synchronously (`agent_framework/_mcp.py:3744`,
  MAF 1.19). So the hook cannot refresh a token.
- Before `connect()`, the injection calls `fresh_credential`. When the token
  expires within `TOKEN_MARGIN_S`, the call refreshes it first.
  `TOKEN_MARGIN_S` is a new constant of 900 seconds. A token with a shorter
  life is due at half its life, and never later than 60 seconds before its end.
- The tool gets a `header_provider` that returns the cached `Authorization`
  value and nothing else. A changed header makes MAF connect the session again
  (the `header_provider` docstring, `_mcp.py:3841-3851`). So the value never
  changes inside a run.
- **A 401 on connect** drops the server from the run, and the run goes on. The
  log line `mcp.oauth_unauthorized` names the server only.
- If the injection refreshed the token in this run, that 401 also sets
  `needs_reconnect`. Else the 401 ends the stored token under the row lock,
  so the next run refreshes, and an `invalid_grant` then sets
  `needs_reconnect`. A token with no refresh token gets `needs_reconnect` at
  once. So one expired token never asks an admin to connect again.
  ⚠️ The request for this section said "a 401 marks needs_reconnect". This
  spec narrows that, for the reason above.
- **As built (task 3866, 2026-11-22):** a row added by URL has no tokens and no
  header. When its connect gets a 401 or 403 with a `WWW-Authenticate` header
  that names `resource_metadata`, the row becomes `needs_reconnect` with
  `last_error = needs_signin`. The console then offers Connect. A 401 with no
  challenge keeps the old path, because the server may only refuse a key. The mark needs `MCP_OAUTH_ENABLED` on, the same URL, and no header on the row. A later run still names the row in the chat (reason `reconnect`) and attaches none of its tools.
- ⚠️ The review of #1011 corrected the item above on 2026-10-14. It said
  that the next run refreshes. That was false. A token answer with no
  `expires_in` is stored for ten years. So the next run saw a live token and
  sent no refresh, and the server stayed dead for ever.
- A run that outlives the margin can get a 401 on a call. The server drops
  out of that run.
- `needs_reconnect` shows in the console, and in the "needs you" item of §5.
- With `MCP_OAUTH_ENABLED` off, the injection leaves out a row with an OAuth
  credential, and logs `mcp.oauth_disabled`.

#### 3.6.8 The library

`mcp` 1.30 (`uv.lock`) has `OAuthClientProvider`
(`mcp/client/auth/oauth2.py:228`). It waits for the code in the same process,
through `redirect_handler` and `callback_handler` (`:241-242`, `:367-370`). A
web flow gets the code in a later request, often on another worker. So the
flow does not use `OAuthClientProvider`.

The flow reuses only the pure helpers of `mcp/client/auth/utils.py` and the
pydantic models:

- `extract_resource_metadata_from_www_auth` (`:57`)
- `build_protected_resource_metadata_discovery_urls` (`:70`)
- `build_oauth_authorization_server_metadata_discovery_urls` (`:132`)
- `validate_metadata_issuer` (`:214`)
- `is_valid_client_metadata_url` (`:285`) and `should_use_client_metadata_url`
  (`:325`)

No helper in this list opens a socket. All I/O goes through §3.6.5. A
contract test pins these names, so an upgrade of `mcp` fails loud.

#### 3.6.9 Acts as the admin (D98)

- **The console** shows "acts as <admin email> at <provider>" on the
  connection row and in its side panel. The admin email is `connected_by`.
- **The Connect dialog** says, before the consent, that the assistant of every
  member use this connection as the admin. It also says that each tool runs
  with no card, so every member can read and change what the admin can read
  and change at the provider (MCP-NC1, owner directive 2026-11-16).
- **The card** (`agent_architecture.md` §12.2 WS-8c, item 14) shows "acts as
  <admin email> at <provider>" for each tool of an OAuth server. The line sits
  under the hint line, and the card escapes it as it escapes the names (item
  19).
- **A tool of a member's run asks no card** (MCP-NC1, `agent_architecture.md`
  §12.2 WS-8c item 33, which amends H-299). So a member can read and change,
  through an agent, what the admin can read and change at that provider. The
  console says so, and this spec says so. WhatsApp still refuses a tool that
  does not say read-only. The H-300 setting `always_confirm`
  puts a card on every tool of one server, and a new server has it off
  (item 31 as item 33 amends it). D98.3 says "read" only, and item 33 widens
  it.
- The label names the Metorite admin, not the provider account. Metorite knows
  the admin. It does not know yet which provider account a token names
  (§3.6.2, not measured).
- A reconnect by another admin changes `connected_by`, and the label follows.

#### 3.6.10 Slices, gates and owner acts

| Slice | What | Gate |
|---|---|---|
| **IN-8a** | Discovery, CIMD and DCR, PKCE, the state, the callback and the store (§3.6.3 to §3.6.6). All dark behind `MCP_OAUTH_ENABLED` | 🟢 AGENT-SAFE |
| **IN-8b** | Refresh at run time, the 401, and `needs_reconnect` (§3.6.7) | 🟢 AGENT-SAFE |
| **IN-8c** | The console Connect button, the BFF route for `POST /integrations/mcp/{name}/oauth/start`, the dialog text, the acts-as label and the card line (§3.6.9) | 🟢 AGENT-SAFE. Visual review |
| **IN-8d** | Pre-registered providers: GitHub, Slack and HubSpot | 🔴 OWNER-GATE. The owner creates each OAuth app, and its secret goes in the operator plane (D56) |
| **IN-8e** | The admin's own client, for a server that refuses registration, such as Salesforce (§3.6.12) | 🟢 AGENT-SAFE to build dark behind `MCP_OAUTH_OWN_CLIENT_ORGS`. The owner chose this path (task 4595, answer `fe08a4bf`). The flip waits for the owner's approval of the captures and for the consent test |

**The order.** IN-4, then H-300, then IN-8a, IN-8b and IN-8c. IN-8d follows
IN-8a, when the owner has made the apps.

**The owner's acts.**

1. **A real consent test against a third-party account**, with Notion or
   Linear, in Fracktal. It reaches a real third party, so it is the owner's act
   (CLAUDE.md §3a rule 3). It measures the open facts of §3.6.2.
2. **For IN-8d**, create one OAuth app at GitHub, at Slack and at HubSpot,
   each with the redirect URI of §3.6.4. Drop each client id and secret into
   `~/.metorite/secrets`. An agent pushes them with `scripts/secrets.sh`.
3. **The flip of `MCP_OAUTH_ENABLED` on production** is gate
   `enforcement-flip`. An agent may do it inside the dev window (CLAUDE.md
   §3a), after act 1 passes.

#### 3.6.11 Acceptance

Each row has a fence test that fails first. All are new, and none exists yet.

| # | Done when | Fence |
|---|---|---|
| O1 | Each hop refuses before a socket opens: an `http` URL, a port that is not 443, `127.0.0.1`, `169.254.169.254`, an RFC 1918 address, and a 3xx answer. The hops are the two metadata fetches, a metadata endpoint that names a private address, registration, token and revoke. | `test_mcp_oauth_guard.py` |
| O2 | No OAuth module calls `outbound_guard.request`, `mcp_client` or `httpx` itself. | `test_mcp_oauth_guard.py` (an AST fence) |
| O3 | A replayed state answers 400 and sends no token request. A state of org A, used by a member of org B, answers 400. An expired state answers 400. A state signed for `crm.zoho.connect` answers 400. | `test_mcp_oauth_state.py` |
| O4 | A code with a wrong verifier fails the exchange and saves nothing. The consent URL carries `code_challenge_method=S256`, also when the server offers `plain`. | `test_mcp_oauth_flow.py` |
| O5 | An `iss` that differs from the recorded issuer answers 400 before the token request. | `test_mcp_oauth_flow.py` |
| O6 | A sentinel access token, refresh token and client secret show in no log line, no response body, no redirect URL and no `provider_meta` column. | `test_mcp_oauth_secrets.py` |
| O7 | Two workers find one token near its expiry. One refresh request goes out, and both workers get the new token. R8. | `test_mcp_oauth_refresh_r8.py` |
| O8 | A refresh that answers `invalid_grant` sets `needs_reconnect`. The next run sends no refresh, and the console shows the row as `needs_reconnect`. R8. | `test_mcp_oauth_refresh_r8.py` |
| O9 | Orgs A and B connect one server name. A run in A sends the token of A, and a run in B sends the token of B. The admin of A cannot see or disconnect the row of B. R8, two orgs. | `test_mcp_oauth_org_scope_r8.py` |
| O10 | The console row and its side panel show "acts as <email> at <provider>". The card for a tool of an OAuth server shows the same line. | A vitest under `src/app/integrations`, and `test_maf_mcp_confirm.py` |
| O11 | The `client_id` of the CIMD document equals its own URL, and its one redirect URI equals the callback. | `test_mcp_oauth_cimd.py` |
| O12 | With `MCP_OAUTH_ENABLED` off, start and callback answer 404, and a run leaves out an OAuth row. | `test_mcp_oauth_flow.py` |
| O13 | A contract test pins the `mcp` helpers of §3.6.8 and the signature of `header_provider`. | `test_mcp_oauth_contract.py` |
| O14 | A 401 on connect drops the server, and the run goes on. A 401 after a refresh in the same run sets `needs_reconnect`. | `test_mcp_oauth_refresh_r8.py` |

**Verify IN-8.** (IN-8e has its own list in §3.6.12.)

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_mcp_oauth_guard.py tests/unit/test_mcp_oauth_state.py \
  tests/unit/test_mcp_oauth_flow.py tests/unit/test_mcp_oauth_secrets.py \
  tests/unit/test_mcp_oauth_refresh_r8.py tests/unit/test_mcp_oauth_org_scope_r8.py \
  tests/unit/test_mcp_oauth_cimd.py tests/unit/test_mcp_oauth_contract.py \
  tests/unit/test_maf_mcp_confirm.py -v -rs
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations
```

No R8 suite may skip.

#### 3.6.12 The admin's own client (IN-8e, task 4595)

> **Status: BUILT, dark (2026-11-30, task 4595).** Rows O15 to O27 pass. The
> flip of `MCP_OAUTH_OWN_CLIENT_ORGS` waits for the owner's approval of the captures.

> **Asked:** the owner, 2026-11-30 (task 4592), to connect Salesforce by MCP
> and by API. **Flag:** `MCP_OAUTH_OWN_CLIENT_ORGS`, default empty, and
> `MCP_OAUTH_ENABLED` must also be on. On 2026-11-30 the owner chose that the
> admin pastes the company's own app key (task 4595, answer `fe08a4bf`). The
> answer does not flip a flag. **Rung** (`orchestration_playbook.md` §6d): the owner connects a
> Salesforce Developer Edition org on production and reads a record in the
> chat. Verified against the code at `origin/main` `c8ddca7f0`.

**Why.** Salesforce hosted MCP servers refuse dynamic client registration.
Salesforce says so on the `forcedotcom/mcp-hosted` wiki, page "Configuring an
External Client App" (read 2026-11-30). An admin of each Salesforce org makes
an **External Client App** and gives the client its consumer key. A Connected
App does not work. The Salesforce metadata still names a
`registration_endpoint`, so IN-8a would try DCR and fail.

**The measured facts (2026-11-30, no credential).**

| Fact | Value |
|---|---|
| MCP URL, Developer Edition and production | `https://api.salesforce.com/platform/mcp/v1/platform/sobject-all` (read, write, delete). `…/platform/sobject-reads` is read only |
| MCP URL, sandbox | `https://api.salesforce.com/platform/mcp/v1/sandbox/platform/sobject-reads` |
| Protected-resource metadata | Path-inserted form. The auth server is `https://login.salesforce.com`. Scopes `mcp_api refresh_token` |
| Auth-server metadata | `/.well-known/oauth-authorization-server` answers 404. `/.well-known/openid-configuration` answers. S256. Token auth methods `client_secret_post`, `client_secret_basic`, `private_key_jwt` and `tls_client_auth`. `none` is not listed |
| The app settings that the wiki asks for | PKCE required. JWT access tokens for named users. Every flow checkbox off. A client secret is optional |

**Non-goals.** The API connection to Salesforce (`api_connections.md` §2.13).
`private_key_jwt` and `tls_client_auth`. A Salesforce app that Metorite owns
(IN-8d). A member connection (§1.3).

**The ask.** The start route takes an optional JSON body with the keys
`client_id`, `client_secret` and `token_host`. The handler reads the raw body
by hand, at most 4096 bytes. The route declares no body model, so its OpenAPI
schema does not change, and no 422 can echo a secret.

| Case | Rule |
|---|---|
| Flag off for the org | The body is not read. A body of any shape gives the answer of IN-8a. The route of the form answers 404 |
| A bad body | 400 `bad_client`. Not JSON, not an object, another key, a value that is not a string, or more than 4096 bytes |
| A bad value | 400 `bad_client`. A `client_id` is 1 to 512 printable ASCII characters with no space. A `client_secret` is 0 to 512 of the same. A secret with no `client_id` is bad |
| A body with `client_id` | The start uses the client and sends no registration request. The registration kind is `customer` |
| `token_host` | It must equal the host of the discovered token endpoint, when the body holds a `client_id`. Else 409 `client_changed`. So the admin sees where the key goes before it goes there |
| A secret that the start sends | Token auth is `client_secret_post` when the server lists it, else `client_secret_basic` when it lists it, else `client_secret_post` |
| No secret | Token auth is `none`. Only a server that says it sends `iss` (RFC 9207) takes a client with no secret. Else 400 `client_secret_required`, because the shared redirect URI then has no defence against a mix-up of two auth servers. Salesforce sends no `iss` flag (measured 2026-11-30), so Salesforce needs the secret |
| No body, and no stored `customer` client | IN-8a's order (§3.6.3) |

**The secret cases.** "Stored" means a `customer` client on the row.

| Client ID in the body | Secret in the body | The start uses |
|---|---|---|
| A new ID, or no stored client | Given | The given pair |
| A new ID, or no stored client | Empty | A client with no secret (the `iss` rule above) |
| The stored ID | Given | The stored ID with the new secret |
| The stored ID, or no body | Empty | The stored client, with its secret if it has one |

**The reuse rule.** Each use of a stored secret, with a body or with no body,
needs four equal values: the issuer, the authorization endpoint, the token
endpoint and the resource. The row stores all four. If one differs, the start
answers `client_changed`, and the stored secret goes nowhere. So a changed row
URL or changed metadata cannot take the secret, or a token of the real server.
To move a row from a secret to no secret, the admin disconnects first.

**A failed consent.** The pending record holds the new client. The row keeps its
old client until the callback saves the new tokens.

**The form.** `GET /integrations/mcp/{name}/oauth/client` needs
`integrations:manage`. It runs discovery, and it answers `{redirect_uri,
client_id, has_secret, token_host, error}`. `client_id` is the stored
`customer` client id, else empty. `token_host` is empty and `error` holds a
short code when discovery fails. It never answers a secret. With either flag
off it answers 404, and the console then draws the Connect dialog as before.

**The console.** The Connect dialog shows "Use your own app" with the redirect
URI to copy, the client ID and the secret field. It names the host that gets the
secret. When the row holds a client, the ID shows and the secret field says
"Stored. Leave empty to keep it." A refusal `no_registration` or
`registration_failed` says that this server needs the company's own app.

**Rules.**

- The secret goes only into the sealed pending record in Redis, the sealed
  blob of the row, and the token endpoint of the discovered issuer. It never
  reaches `provider_meta`, a log line, a response, a URL or the browser again.
- A `customer` row keeps a revoke endpoint only on the host of its token
  endpoint. The start drops another one, and `revoke` refuses another one for
  a stored row. So a revoke never sends the secret or a refresh token to a
  host that the admin did not confirm (review of #3216).
- The client ID is public. It is in `provider_meta` and in the consent URL.
- Each org gives its own client. Metorite shares no customer client across
  orgs. The org comes from the session (R5).
- Where the server sends `iss`, IN-8a still checks it.
- A refresh and a revoke of a `customer` row use the stored client also when
  the flag is off. The refresh does not read this flag. `MCP_OAUTH_ENABLED`
  still applies.
- No new Metorite secret, no environment value and no migration.

**The flag.** `Settings.mcp_oauth_own_client_orgs`, default empty. Its one
reader is `gateway.connections.mcp_oauth.own_client_allowed`. It is a `*_ORGS`
key, so a SIGHUP reload applies it. A flip is owner-only (`work_plan.md` §6
D4).

**Acceptance.**

| # | Done when | Fence |
|---|---|---|
| O15 | A Salesforce test double connects end to end: discovery with the 404 then OpenID form, no registration call, S256, the token answer with a JWT access token, no `expires_in`, and then a refresh with the stored client | `test_mcp_oauth_own_client.py` (new) |
| O16 | With the flag off for the org, a body with a client is ignored, DCR runs as before, and the GET route answers 404 | The same file |
| O17 | A reconnect with no body uses the stored client | The same file |
| O18 | A sentinel secret shows in no log line, response, redirect URL or `provider_meta` column. A member without `integrations:manage` gets 403 on both routes. Org B cannot read or use org A's client (R8) | The same file, `test_mcp_oauth_org_scope_r8.py` (extended) |
| O19 | The BFF relays pass only `client_id`, `client_secret` and `token_host`, only from the same origin | A vitest beside each route |
| O20 | A changed issuer, authorization endpoint, token endpoint or resource answers `client_changed`, with and without a body. No outbound request carries the sentinel secret, and no token request goes out | `test_mcp_oauth_own_client.py` |
| O21 | A bad body answers 400 `bad_client`. No response carries the sentinel, and no request gives 422 | The same file |
| O22 | With the flag off, a malformed body gives today's answer, and the OpenAPI schema of the start is unchanged. A refresh of a `customer` row works with the flag off | The same file |
| O23 | Each row of the secret cases holds | The same file |
| O24 | A client with no secret at a server with no `iss` flag answers `client_secret_required`. A `token_host` that differs answers `client_changed` | The same file |
| O25 | A failed or abandoned consent leaves the stored client of the row unchanged | The same file |
| O26 | `mcp_oauth_own_client_orgs` is a reloadable flag | `test_flag_reload.py` |
| O27 | A revoke endpoint on another host than the token endpoint gets no request on a reconnect, a delete or `server_gone`, so no secret and no refresh token go there | `test_mcp_oauth_own_client.py` |

**Done when** also: `docs/salesforce_connect.md` names the owner's steps. This
slice delivers that page.

**Verify IN-8e.**

```bash
export METORITE_SCRATCH_SLOT=6 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run ruff check apps/services/gateway/gateway/connections/mcp_oauth.py apps/services/gateway/gateway/routes/integrations_mcp_oauth.py
uv run pytest -rs tests/unit/test_mcp_oauth_own_client.py tests/unit/test_mcp_oauth_flow.py \
  tests/unit/test_mcp_oauth_secrets.py tests/unit/test_mcp_oauth_org_scope_r8.py \
  tests/unit/test_mcp_oauth_guard.py tests/unit/test_flag_reload.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations src/app/api/integrations
```

**The owner's morning steps** are in `docs/salesforce_connect.md`.

### 3.7 After a connect, and before a disconnect (D220)

The owner asked on 2026-11-14 (task 3164) that AI Studio builds on connections. `ai_studio.md` §8.1 owns the Studio side. This section owns the console side. Each rule binds when its slice merges.

1. **The result card (IN-9).** After any connect, in any app or in the console, one card says what works now: the apps and features that use the connection, and what Mira can do with it. It then names the templates for it. Last, it offers "Build an app on <provider>", only for a provider whose data no built-in app shows. The card is never a modal, and it never starts a build. CE-10d (task 3069) is the model. **IN-9b covers the MCP and API connects only. IN-9c BUILT (2026-12-04), dark behind the same flag `NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD`. The mailbox OAuth return page shows the card for `mailbox`. It shows it on a success only. IN-9d BUILT (2026-12-04), dark behind the same flag. The CRM return (`/crm?connected=zoho`) shows the card for `zoho`. The calendar return (`?calendar_connected=`) shows it for `google_calendar` or `outlook_calendar`. Each shows it on a success only, with no build offer. The three returns of the "OAuth" part are now done. The Studio link with the connection picked waits on a Studio param that `ai_studio.md` must specify. IN-10c BUILT (2026-12-05) fills the apps for the console connects. The templates need a provider-to-template source that no spec names yet.**
2. **Used by, and the disconnect preview (IN-10).** The sheet of a connection lists each app, workflow and skill that uses it. A disconnect shows that list first, and asks once.
   - **Who sees a name (IN-10a).** The read shows a name if the caller may open the item, else a count. The rule of each kind is the rule of its own reader, and IN-10a adds no rule. An app shows when `resolve.visible_installs` of the caller holds an install of it. A workflow shows when the caller holds `feature:workflows`, because each member of the Workflows app sees each workflow. A skill shows when `skills_store.loadable_versions` of the caller holds it. Each other item counts in `hidden`, and its name never leaves the gateway.
   - **What counts as a user (IN-10a).** An app names the connection in the `connections` of the manifest of an active install. A workflow names it in a trigger config of its live version (`workflow_versions.graph` at `latest_version`), never in the draft. A skill names it in a version body that runs. A mailbox, a WhatsApp number and a key row have no connection name, so they show no list.
   - **The route (IN-10a).** `GET /integrations/connections/{id}/users` needs `admin:members:read`. While `STUDIO_CONNECTION_GATE_ORGS` does not hold the org, it answers `{"available": false}` and reads nothing. The sheet and the dialog then stay as before. The chat reads it with `read_integrations` kind `used_by`.
3. **The connector list (IN-11).** One curated file lists each provider that a member can connect. Each row gives its sign-in kind, its owning app, what it unlocks, whether a built-in app shows its data, and where to find a key. The console, Studio, the result card and the chat read that file. It is not a marketplace (§1.3). **BUILT (2026-11-14, task 3174). Studio I8a (task 3168) is the first caller. It reads the label and the scope of a provider.** The file is `packages/acb_common/acb_common/connector_list.json`, with 16 rows. `acb_common.connector_list` reads it in Python. `src/lib/connectors.ts` reads it in TypeScript through `connectors.generated.ts`, which `scripts/gen_connectors.py` writes. Left: the Studio name check (I8, I1b), the console swap and the result card (IN-9).
4. **A connection outlives its person (IN-12).** An org connection over OAuth acts as the admin who connected it (D98). The member removal names each such connection of the leaver, and an admin connects it again as another person.

### 3.8 Local connectors: a program on the customer's machine (WS-LNK, task 3653, APPROVED)

> **Status: ✅ APPROVED, 2026-11-25 (D232).** The owner approved this section on task 3653 (answer `ccf82fd8`): "Approve §3.8, start TLY-2 first". It is the contract now. The epic is task 3654.

> TLY-2, the program's side, goes first, against a fake link. Each LNK slice of the Metorite side still asks the owner for its own "Approve the merge". The open points of §3.8.12 stay open.

> **Verified against code** on 2026-11-17 at `origin/main` `1128df4ed`. The owner's approval is D232 (`work_plan.md` §3).

> 📝 **§3.8.15 is a PLAN** (BC-OP-1, 2026-12-08, task 5603). It adds Business Central on-premises as one more kind of this connector.

#### 3.8.1 The ask and the rule

| Who | Words |
|---|---|
| The owner, 2026-11-17 | "this should be done in a way in which this particular connector, whatever we are building, can be set up inside any of our customers' Tally servers as well. They can connect their own Tally to Metorite. Basically, every customer sets up their own personal Tally MCP server by downloading this program and setting it up with their company domain" |
| The owner's standing rule, 2026-10-01 | A customer never does technical setup: no app registration, no keys, no Integrations plumbing |

So a customer does not run a tunnel, own a DNS zone, open a port or edit a file. The customer does three things. They install one program, type the company domain, and ask their Metorite admin to approve the code that the program shows. Metorite does the rest. LNK-Q1 (§10) settles what "company domain" means: a label only (owner, 2026-12-01).

**The reading.** The program is an MCP server on the customer's machine, and it reads Tally there. Metorite cannot reach that machine, and the customer opens nothing. So the program opens an outbound HTTPS link to Metorite, and Metorite sends each MCP call down that link.

#### 3.8.2 What exists (code survey, 2026-11-17)

| Fact | Evidence |
|---|---|
| One registry. An MCP server is one org row with the provider `mcp:<name>`. Its plain fields sit in `provider_meta`: the url, the label, the transport, the agent scope and the two switches | `245_integration_connections.sql:40-68`, `connections/mcp.py:6-10` and `_meta` |
| A header value is Fernet ciphertext in `credentials_encrypted` | `connections/store.py:12-15`, `save_headers`, `_seal_headers` (`:565`) |
| The routes sit under `/integrations/mcp`. A register needs `integrations:manage` | `routes/integrations.py:2082-2312`, `:2112-2115` |
| A run uses a server only with `integrations:use:mcp-<name>`. Every seeded role except `guest` holds `integrations:use:*`. A per-member deny is an override row, and a write of one needs `admin:access:manage` | `acb_auth/permissions.py:28-46`, `:171`, `:241-247`, `decide` (`:423-442`). `PUT /admin/members/{email}/overrides` in `routes/admin/members.py`. The guest role: `200_provision_org_roles_tenancy.sql:142-144` |
| The transports are `http-sse` and `http` only, in three lists. The register refuses stdio (D85) | `routes/integrations.py:2141`, `connections/mcp.py:93`, `_tool_injection.py:6877` (`_MAF_HTTP_TRANSPORTS`, refreshed 2026-12-01) |
| The chat client is MAF `MCPStreamableHTTPTool` over an injected `httpx.AsyncClient`. It gives 10 s to connect and list, and 30 s to one call. It takes 1,000 tools, 100 list pages and 20 servers at most (CAPS-2, task 5429). Above 12 tools or 1,500 tokens, the tools load on demand | `orchestrator/_maf_mcp.py` `CONNECT_BUDGET_S` (`:205`), `MAX_TOOLS` (`:220`), `MAX_SERVERS` (`:229`), the client at `:1267` (refreshed 2026-12-01) |
| `check_mcp_url` allows `https` on 443 to a global address only. It pins the DNS answer and refuses each 3xx. So an MCP row cannot point at an internal relay by URL | `gateway/outbound_guard.py:304-320`, `acb_common/public_address.py` (`is_local_address`, `:52`) |
| `_PinnedTransport` is a custom `httpx` transport. It is the precedent for a new transport | `outbound_guard.py:497`. `AnswerBudget` is at `:458` and `mcp_client` at `:562` (refreshed 2026-12-01) |
| Studio builds its own MCP client from the URL. It checks the grant in `_may_use` through `has_permission` | `connections/mcp_tools.py:410`, `_may_use` (`:1396`) (refreshed 2026-12-01) |
| Only native MAF agents get MCP servers, and only in an org on `MAF_MCP_ORGS` (`*` on production). An untrusted-input agent and a run that holds the email pack get none | `_tool_injection.py` `_inject_mcp_servers` (`:6897`, the two refusals at `:6955-6970`) (refreshed 2026-12-01) |
| A run on a minted thread gets no MCP server, and a delegated run gets none either. ⚠️ Corrected by the LNK-3 audit (2026-12-01): a batch run on a NAMED chat thread, such as a WhatsApp run, DOES get the org's MCP servers (`_BatchMcp`). A run that still reaches the injection with no member gets no per-member filter. `_integration_authorizer` returns `None`, and `_maf_servers` then keeps every server | `orchestrator/executor.py:6712` (`_batch_thread`), `:7004-7013` (`_BatchMcp`), `:8484` (the stream path), `_integration_authorizer` (`:6027`, `None` at `:6084` and `:6091`), `_tool_injection.py` `_maf_servers` (`:7420`) |
| The gateway runs one uvicorn process. A deploy drains runs for up to 60 s, then cuts open streams. D7 keeps the gateway SSE-only | `deploy/hostinger/acb-gateway.service:24`, `gateway-drain.sh:18`, `note_taker_app.md:254, 407` |
| The agent edge is the door for outside programs. It is its own unit, one uvicorn process. It checks a hashed bearer and takes the tenant from the token row only. It already uses the tenant Redis wrapper, and it calls the gateway with an HMAC signature | `acb-agent-edge.service:45`, `agent_edge/bearer.py:29-31, 128-164`, `agent_edge/idempotency.py:66`, `acb_auth/agent_signing.py` |
| The tenant Redis wrapper cannot build a key with no tenant, by design. A ratchet fails a new direct Redis client. The wrapper has `rpush`, `getdel`, `xadd`, `xrange`, `xdel`, `xread` with a block, `xreadgroup`, `publish` and `subscribe`, and no `lpop` or `blpop`. ⚠️ Corrected by the LNK-3 audit (2026-12-01): its blocking pool holds 32 connections in each process, and its main pool holds 24 (task 7574) | `acb_common/tenant_redis.py` `TenantMismatch` (`:178`), `BLOCKING_POOL_MAX_CONNECTIONS` (`:865`), the main pool (`:908`, `POOL_MAX_CONNECTIONS`), `tests/unit/test_tenant_redis.py` |
| Cross-worker routing exists for the chat stop. `dispatch_control` publishes, waits for an ack and tries once more. It uses raw keys, and the ratchet lists it as a follow-up | `orchestrator/stream_relay.py:991-992`, `:1111` |
| A box token is `mbt_` and 43 characters, 256 random bits. Metorite stores only its SHA-256. A member mints it for the tenant of their own session | `acb_auth/agent_tokens.py:206-212`, `:2131`, `external_agent_access.md` §10.9 |
| A token lookup runs with no tenant bound, and it returns the org. `agent_token` is RLS-exempt for that reason. It has a foreign key to `agent_connection`, which names a member, and a kind check of `access`, `refresh` or `code`. A box token is kind `access`. Its type sits in `agent_connection.credential`, which allows `oauth` and `box` only | `agent_tokens.py:1942`, `248_agent_access_tokens.sql:148-181`, `348_agent_connection_revoke_reason.sql:72` |
| A short code from before the tenant is known has a precedent. The sign-in code table is RLS-exempt. It stores a hash of the code with a server secret, and its rate limits count its own rows | migration 186 (`auth_email_otp_token`), `scripts/gen_tenant_migration.py:86`, `acb_auth/email_otp.py` |
| The phone link code is 10 characters, lives 15 minutes, and Metorite stores only its hash. No device flow (RFC 8628) exists | migration 235 (`whatsapp_member_links`), `external_agent_access.md:1678` |
| `organization.domain` is plain text that nothing verifies. More than one org can claim one domain | `acb_auth/access.py:344-370` |
| No rule covers customer accounting data that goes to a model vendor. D126 covers issue reports only. The router chain holds more than one vendor | `work_plan.md` §3 |
| Studio names a connection as `"mcp:tally"` | `ai_studio.md:695` (I1, I8) |
| MCP-NC1 (PR 2530) is merged. A new server has Always confirm off, and a tool in a member's run asks no card | §3.6.9, `agent_architecture.md` §12.2 WS-8c item 33 |

#### 3.8.3 The shape: one more MCP row

**A local connector is an `mcp:<name>` row of `integration_connections` with the transport `link`.** It has no URL. The chat, Studio (I1, I8), the grant `integrations:use:mcp-<name>`, the console, IN-10 and IN-12 then treat it as any MCP server. This section adds no registry, no loader and no grant word (`building_blocks.md` §6.1).

| Field | Value |
|---|---|
| `provider` | `mcp:<name>`, under the name rule `NAME_RE`. The admin names it at the approval, such as `tally` or `tally-pune` |
| `scope_kind`, `owning_app` | `org`, `integrations` |
| `provider_meta.transport` | `link`, a new value |
| `provider_meta.url` | None. A `link` row never has one |
| `provider_meta.connector` | The kind (`tally`), the machine name, the program version, the typed domain, `notice_version` and `notice_accepted_at`. Each is a display fact. `mcp.save_link` refuses any other key |
| The switches in `provider_meta` | `always_confirm`, `read_only_key`, `agent_scope` and `label`, as for any MCP server |
| `credentials_encrypted` | Empty. The link credential is a hash in its own table, `connector_link_credential` (§3.8.4) |
| The connector id | The id of the row. The program gets it at the pairing and logs it. It is not a secret |

**The one branch.** One function picks the client for a row. A URL row gets `outbound_guard.mcp_client`, as today. A `link` row gets an `httpx.AsyncClient` over a new link transport (§3.8.5). The chat (`_maf_mcp.py:1267`) and Studio (`mcp_tools.py:410`) call that one function, so a third caller cannot skip the guard.

**What else changes.**

- One transport list accepts `link`: `_MAF_HTTP_TRANSPORTS` (`_tool_injection.py:6877`). Its three readers also test `srv.url`: `_row_may_attach` (`:6474`, the old `_mcp_may_attach`), `_oauth_wanted` (`:7364`) and `_maf_servers` (`:7426`). The LNK-3 audit refreshed these anchors on 2026-12-01. The first and the last accept a `link` row with no URL. `_oauth_wanted` keeps it out, because a `link` row has no OAuth.
- The other two lists stay as they are. So `POST /integrations/mcp` (`routes/integrations.py:2141`) and the store writer `save` (`connections/mcp.py:93`, `:908`) still refuse `link`.
- LNK-1 adds one store writer for a `link` row. Only an approval calls it.
- A re-pair keeps what an admin set, as `save` does (MCP-NC1 review, F7). The writer keeps the stored keys, such as the description, the agent scope and the label. It drops `url` and `auth`. A stored "always confirm" stays on, and the two switches are never both on. A new row gets the read-only key on, "always confirm" off and the scope `*`. The write clears no ask of a member, because the row stays `needs_reconnect`.
- A name holds one row, and `save` replaces a row of the same name. So a URL register over a `link` row answers 409. An approval over a URL row answers 409 too.
- A run leaves out a `link` row whose program has not polled in the last 60 seconds. So a closed machine never costs a turn its 10-second connect budget.
- The program serves its MCP layer stateless, with JSON answers. So each request has one answer, and the link carries no stream. The link transport answers a GET for a server stream with 405 itself.

#### 3.8.4 Pairing (the shape of RFC 8628)

The customer types a code on another screen, so the pairing follows the device grant of RFC 8628.

1. The program sends `POST /connectors/pair/start` with the typed domain, the machine name, its version and the kind.
2. Metorite answers with a device code, a user code, an `expires_in` of 600 seconds and an `interval` of 5 seconds.
3. The program keeps the device code private. It shows the user code, and the customer sends it to their admin.
4. An admin with `integrations:manage` types the code in the console.
5. The approval screen shows the machine, the kind, the version, the typed domain, the source address and the start time.
6. The admin names the connector, picks who may use it (§3.8.8) and accepts the data notice. Then the admin approves.
7. The approval writes the registry row in the tenant of the admin's session.
8. The program polls `POST /connectors/pair/poll` with the device code. The first poll after the approval takes the pending record once.
9. That poll mints the link credential and saves its hash. It returns the credential, the connector id and the company name.
10. The program shows that company name on its setup page. It serves no call until the customer confirms the name.
11. If the customer refuses the name, the program calls `/connectors/link/revoke` and deletes the credential.
12. Before the approval, a poll gets `authorization_pending`. A poll too soon gets `slow_down`, and a poll after 10 minutes gets `expired_token`.

**Why the customer confirms.** The approving org gets read access to the books. Anybody with `integrations:manage` in an org on the flag can type a code that reached them by mistake or by a trick. The confirmation lets the owner of the books refuse a company that they do not know (rule j).

**The codes.**

| Code | Shape | Life |
|---|---|---|
| Device code | 256 random bits. Metorite stores only its SHA-256 | 10 minutes |
| User code | 8 characters of Crockford base 32 (no `I`, `L`, `O` or `U`), shown as `XXXX-XXXX`. That is 40 bits. The form ignores case and the dash, reads `O` as `0`, and reads `I` or `L` as `1`. Metorite stores a hash of it with a server secret, as the sign-in code does. A plain SHA-256 of a 40-bit code is easy to reverse by trying each code | 10 minutes |
| Link credential | `mlc_` and 43 characters, 256 random bits, the shape of a box token. Metorite stores only its SHA-256, and the program sees it once | It ends after 90 days with no poll. An admin revokes it at any time |

**The rules of the pairing.**

- **The org comes only from the approving admin's session.** It never comes from the domain. Nothing verifies `organization.domain`, and two orgs can claim one domain.
- **The domain grants nothing.** When it differs from `organization.domain`, the approval screen says so and asks the admin to confirm again.
- **The start names no org.** Its answer has one shape for every domain, so a stranger cannot learn who uses Metorite.
- **Before the approval, the pending record holds no tenant data.** It holds the two hashes, the display fields, the typed domain and the source address. The approval adds the org id and the connection id only. Path B below is still an exception to R5: a table that the EXEMPT map records with its reason. The reason of `agent_token` is the model: a lookup before the tenant is known.
- **Rate limits.** The start allows 10 calls an hour from one source address. The approve form allows 5 wrong codes in the rolling 15 minutes for one org, and then it locks until that count falls below 5. Across all orgs, more than 200 wrong codes in the rolling 60 minutes pause the form. Each org counts at most 10 of them (row (a) of §3.8.12). The pause lasts until that count is 200 or less, and the operator gets an alert. At 2000 starts an hour from all sources, the operator gets an alert, and the starts still succeed. At 20000, the start refuses (row (b) of §3.8.12). The owner chose this on task 5797 (answer 5211849a, 2026-12-09). The LNK-2 audit set the numbers (below).
- **Single use.** The approval and the poll each take the record with one conditional update. A second try gets the wrong-code answer or `expired_token` (rule k).
- **Remote phishing (RFC 8628 §5.4).** A stranger can start a pairing and ask a real admin to type the code. The screen shows the machine, the source address and the domain warning. The default access is "Only these people", and rung 2 reaches no write tool. Rule (d) treats each answer as outside text. The customer also confirms the company name before the program serves a call (step 10).

**Where the pending record lives.** The plan asked for Redis with a 10-minute TTL under a platform namespace. The wrapper cannot build that key today (§3.8.2), and the start limit needs the same kind of key. So LNK-1 takes one of two paths, and its audit picks.

| Path | Cost | Precedent |
|---|---|---|
| **A. Redis.** One narrow builder in the wrapper, for a fixed set of platform namespaces under `cc:_platform:`. No org id can match it, because `_ORG_ID_RE` needs a letter or a digit first | A change to a SAFETY seam. `test_tenant_redis.py` must pin the set, so a new namespace fails the build | `cc:_unattributed:cost:<day>` (`acb_common/activity.py:78-81`) |
| **B. Postgres.** One RLS-exempt table, listed in `gen_tenant_migration.EXEMPT` with its reason. Its rows also count the rate limits, and a sweep deletes the old ones | One migration (R1, R6) and a sweep | Migration 186 and `acb_auth/email_otp.py` |

**Recommendation: B.** It has the whole precedent, the limits included, and it changes no SAFETY seam. Path A is right only if the audit shows that the sweep costs more than the change to the wrapper.

**Decided (LNK-2 audit, 2026-12-01): path B.** Migration 582 adds two RLS-exempt tables, and `gen_tenant_migration.EXEMPT` gives each its reason.

| Table | What a row holds | Rules |
|---|---|---|
| `connector_pairing` | A pending record (kind `pairing`): the SHA-256 of the device code, the keyed hash of the user code, the kind, the machine, the version, the typed domain, the source address and its key. Or one wrong code of an org (kind `miss`) | `(approved_at IS NULL) = (organization_id IS NULL)` on a pairing row. A claim needs the connection. A miss row holds the org and no hash. A row lives 10 minutes at most. No column holds an address of a person or other tenant text (rule h) |
| `connector_link_credential` | The SHA-256 of one link credential, the org, the connection, the pairing id and the revoke | One live credential for each connection. `revoked_reason` has no CHECK, as `agent_connection.revoked_reason` |

- A unique index on `integration_connections (id, organization_id)` is the target of a composite foreign key in each table. So a row names a connection of its own org only, and a delete of the connection cascades to both.
- `acb_auth/connector_pairing.py` is the one store of both tables. The start, the poll and the credential lookup open the unbound session of `agent_tokens`. The approval runs in the admin's `tenant_session(org)`.
- Each start deletes up to 500 rows older than 2 hours (`sweep`). No loop of its own runs.
- The user code hash is HMAC-SHA256 with a key that HMAC derives from each key of `agent_signing.usable_keys()`, with the label `metorite/connector-pairing/user-code/v1`. An insert uses the current key, and a lookup tries the current key and the key before it. With no usable key, the start and the approve answer 503.

**Decided (LNK-2 audit, 2026-12-01): the credential lives in its own table.** The audit refuses the recommendation below (a new value of `agent_connection.credential`). A row of `agent_token` authenticates on `/mcp` as the member of its connection (`agent_edge/bearer.py`). A link credential there would act as the approving admin. `test_connector_pairing_r8.py` holds the hole fence: a link credential gets nothing from `agent_tokens.lookup_token`, from `bearer.authenticate` and from `sandbox_capabilities.lookup`, and a box token gets nothing from `lookup_link_credential`.

**Decided (LNK-2 audit, 2026-12-01): the numbers and the door of the pairing.**

| Point | The rule |
|---|---|
| The door | `POST /connectors/pair/start` and `POST /connectors/pair/poll` live on the agent edge (`agent_edge/connector_pairing.py`). The edge gate of `agent_access_enabled` answers first, so both need that flag too. Each answers 404 while `LINK_CONNECTOR_ORGS` is empty. The body is JSON of at most 4096 bytes, with no query string. Each answer says `Cache-Control: no-store` |
| The source | `request.client.host` only, never `X-Real-IP`. The key of the start limit is the IPv4 address, or the /64 of an IPv6 address |
| The start limit | 10 an hour from one source key, counted under an advisory lock, so 20 starts at once give exactly 10. Then 429. The count of all sources in the hour runs under one global lock, after the lock of the source. At `START_ALERT` (2000), a start still succeeds, and it writes the ERROR line `connector_pair.start_ceiling`. At `START_CEILING` (20000), a start gets the same 429, with a `Retry-After` of the seconds until the count falls under 20000. Each start at 2000 or more, also a refused one, can write the line. One process writes it at most once in 10 minutes. The owner chose this on task 5797 (answer 5211849a, 2026-12-09) (LNK-OPEN-ab). While `AGENT_DOOR_LIMIT_ENABLED` is on, a wider request count runs before it, with the same 429 (EA-7d, `external_agent_access.md` §15). |
| The poll | 200 once, with `credential`, `connector_id` and `company_name` (the display name of the org, else its slug). Else 400 with `authorization_pending`, `slow_down` or `expired_token`. A poll sooner than the interval less 1 second gets `slow_down`, and the interval grows by 5 seconds. While `AGENT_DOOR_LIMIT_ENABLED` is on, a poll from an address over its request count gets `slow_down` too (EA-7b, `external_agent_access.md` §15). A poll never gets 429, and gets 5xx only for an outage of the database |
| The lockout | 5 wrong codes of one org in 15 minutes lock the lookup and the approve of that org. The answer is 429 `locked` with `Retry-After`, and the route tries no code |
| The pause | More than 200 wrong codes of every org in the rolling 60 minutes give 429 `paused` to each org with 1 or more wrong codes in the same 60 minutes. An org with none passes (LCJ-10, task 5684). Each org counts at most `ORG_PAUSE_SHARE` (10) of its wrong codes toward the 200, its newest ones (LNK-OPEN-ab, task 5803, owner answer 5211849a). The pause of an org ends at the earlier of two times. One is when the capped count is 200 or less, from the time of the miss that takes the count back to 200. The other is when the newest wrong code of that org is 60 minutes old. `Retry-After` names the earlier time. The wrong code that crosses the line writes one ERROR line, `connector_pair.paused` |
| A malformed code | 422 `malformed_code`, and no miss. A wrong, used or expired code is 422 `wrong_code`, and one miss |
| The approve | `POST /integrations/connectors/pair/approve` in `routes/integrations_connectors.py`, behind the flag, the feature and `integrations:manage`. One transaction takes the record, writes the row with `mcp.save_link`, revokes each live credential of that row (`replaced`), writes the access rule with the one rule writer `integration_access.write_rule`, and names the connection on the record |
| The access | `chosen` needs `admin:access:manage`. `admins` needs nothing more. `everyone` needs it only when the org holds a rule of the server, because it clears that rule |
| The notice | The approve sends `notice_version`. A missing one is 422, and one that is not `DATA_NOTICE_VERSION` (`lnk-q2-draft`) is 409 `notice_changed`. The version and the time go into `provider_meta.connector` and the audit line `integrations.connector_paired` |
| Disconnect and delete | Disconnect of a `link` row deletes it through `mcp.remove`, and the cascade of migration 582 deletes its credentials and its records. No path sets `disconnected` on a `link` row today. `lookup_link_credential` refuses such a row all the same, so a re-enable never revives a credential |
| The lock order | The lookup, the approve, a claiming poll and `mcp.remove` each take the form lock of the org first. Then `mcp.remove` takes the old `mcp_servers` row before the registry row, as every other writer does. So a Disconnect, an approval and a claim of one name never deadlock |

**The credential store.** The link credential follows the rule of `agent_tokens.lookup_token`. A lookup by hash runs with no tenant bound, and it returns the org and the connection. The caller binds that tenant before it reads anything else. `integration_connections` has FORCE RLS, so it cannot serve that lookup. So the credential also needs a table outside RLS, as `agent_token` is.

- **Reused:** `agent_tokens.hash_token` for the two 256-bit secrets, the shape of the lookup, and the refusals of `bearer.authenticate`. Those are 401 for a missing, long, unknown or revoked token, and 503 for a database outage. The user code takes the keyed hash above, because 40 bits are too few for a plain hash.
- **Not reused:** the gates for outside agents in `bearer.authenticate`. Those are `agent_access_orgs`, the box flag and the agent audience. The link checks its own flag, `LINK_CONNECTOR_ORGS`, and its own audience.
- **The table.** A box token shows the way. It is kind `access`, and its type sits in `agent_connection.credential` (migration 348). **Recommendation:** a new value of that column, such as `connector`, and no second token table. The connection then names the approving admin. So the LNK-1 audit checks that a member removal names the connector (IN-12) and does not cut it in silence. It also checks that the AI agents view shows it as a connector. If this does not fit, LNK-1 adds one RLS-exempt lookup table, or stops and asks (`building_blocks.md` §6.1 step 4).

#### 3.8.5 The link: HTTPS long poll, not a WebSocket

| Reason | Evidence |
|---|---|
| The gateway is one process | `acb-gateway.service:24` |
| A deploy cuts a held stream after the drain, and Caddy does not retry it. A poll ends in 25 s anyway, and the program polls again | `gateway-drain.sh:18` |
| Office proxies often block a WebSocket. A plain POST passes them | The Tally build brief of task 3655, §6.8 |
| D7 keeps the gateway SSE-only | `note_taker_app.md:407` |
| A request that waits in Redis outlives a restart of the door | §3.8.2 |

**The three routes.**

| Route | Who calls | What it does |
|---|---|---|
| `POST /connectors/link/poll` | The program, with the link credential | It carries "Tally up" or "Tally down" and the version. Metorite holds it up to 25 s and answers with the waiting MCP requests, or with none |
| `POST /connectors/link/reply` | The program, with the link credential | It carries the answer to one request, by its request id |
| `POST /connectors/link/revoke` | The program, at uninstall | It revokes the credential of the caller. An unknown credential gets 200, as RFC 7009 says |

**One call, step by step.**

1. A run calls a tool of a `link` server. The link transport writes the HTTP request to the queue of the connection.
2. The queue item holds a request id, the method, the allowed headers, the body and a deadline.
3. The held poll takes the item and answers the program.
4. The program runs the request against its own MCP layer, in the same process. Then it posts the reply.
5. The door checks that the request id belongs to the connection of the credential. It writes the reply under that id.
6. The transport reads the reply and returns it to the MCP client as an HTTP answer.
7. With no reply in 30 s, the transport raises a timeout. The call then fails as any MCP timeout fails.

Each key goes through the tenant Redis wrapper. The door binds the org of the credential row, and the gateway binds the org of the run. The reply cap is 1 MiB (D7 below). `acb_auth.connector_link` holds it, because the edge cannot import `outbound_guard.AnswerBudget`. The door drops a reply that comes late, and an item whose deadline has passed. The link transport refuses a 3xx answer and an answer for another origin, as `_PinnedTransport` does.

The MCP client keeps speaking Streamable HTTP. Only its transport changes. So `MCPStreamableHTTPTool`, the card, the hints, Always confirm and the read-only key work as they work for a URL server.

**Capacity.** A held poll is one asyncio task and one open request on one process. A held `xread` with a block also holds one connection of the blocking pool for its whole wait. That pool holds 32 connections in each process (`tenant_redis.py:865`, corrected by the LNK-3 audit), so the plain design serves at most 32 connectors in a process. LNK-2 must not ship that limit. Its audit picks one of these:

- Short reads with no block, in a loop of about 250 ms.
- One blocking reader in each process for many connectors. It needs a wrapper change, because a key of one tenant fails while another tenant is bound (`TenantMismatch`).
- A separate pool for the link, with a measured ceiling.

The gateway side waits too. If its wait for a reply blocks in Redis, it takes a connection of the same blocking pool of 32 that the live activity feed uses.

The audit measures each choice at 50 and at 500 connectors on one process. It records the Redis connections held on each side and the Redis commands each second. It records the memory of one held poll and the time that the link adds to a call, at p50 and p95. It times the three round trips of a connect (`initialize`, the initialized notice and `tools/list`) against the 10-second budget. It also records the open connections at Caddy, and how long the programs take to come back after a restart of the door.

**The door.** The recommendation is the agent edge. It is the door for outside programs, with the hashed-bearer check and the tenant-from-row rule. It already reaches the tenant Redis wrapper. It is its own unit, so held polls do not load the one gateway process, and a gateway deploy does not cut them. If the audit refuses the edge, a gateway route serves the link with the same lookup.

The LNK-2 audit decides with seven facts:

1. The public host, the Caddy route for `/connectors/*`, and each timeout on that path for a 25 s hold.
2. What a deploy does to the edge unit, and how soon the programs come back.
3. Whether the edge can write the health state with no import of the gateway. Its `pyproject.toml` forbids that import.
4. Whether held polls slow the MCP traffic of outside agents on the same process.
5. Whether the door sees the real source address behind Caddy. The start limit and the approval screen use it.
6. Where the reply cap lives. The edge cannot import `outbound_guard.AnswerBudget`, because its `pyproject.toml` forbids an import of the gateway.
7. How the link transport refuses a 3xx answer and another origin, with no URL to pin.

The pairing start and the pairing poll use the same door, because they come before the tenant is known. The approval is a console route of the gateway, in the admin's session.

**Decided (LNK-3 audit, 2026-12-01): the door, the queue and the reply.** The audit picks choice 1 of the capacity list: short reads with no block. LNK-3 ships in three pull requests. LNK-3a builds the door, LNK-3b builds the client branch, and LNK-3c builds rules d and g.

| # | Point | The rule |
|---|---|---|
| D1 | The door | The agent edge, host `mcp.metorite.com`. The Caddy block of that host (`deploy/hostinger/caddy/Caddyfile`) sets no read timeout, so a hold of 25 s passes. `agent_edge/connector_link.py` holds the three routes, and `agent_edge/app.py` adds them beside the pairing routes |
| D2 | The shared code | The edge cannot import the gateway. `acb_auth/connector_link.py` is the one place of the link wire: the key builders, the item frame, the header allow list, the caps and the timers. The edge and the gateway (LNK-3b) both import it |
| D3 | The queue | One Redis stream for each connection, `tenant_redis.key("lnk", "q", <connection_id>)`. The producer sends `xadd` with an approximate `maxlen` of 64, and `expire` 60. The door reads with `xrange` and a count of 32, every 250 ms, for up to 25 s. It uses no blocking pool. The door takes an item when `xdel` returns 1, so two pollers never hand out one item. The wrapper has no `lpop` or `blpop`, so the queue is not a list, and this slice does not change that SAFETY seam |
| D4 | The pollers | The program runs one loop of polls. The door allows more than one poller, because the `xdel` claim makes them safe. No poller lock |
| D5 | The item | JSON `{id, method, headers, body, deadline_at}`. The poll answer maps it to the shape of §3.8.14: `deadline_s` of 30 or less, and 32 items or fewer. The door deletes an item whose `deadline_at` has passed, and does not send it |
| D6 | The reply | The producer sets a pending marker `lnk:p:<connection>:<id>` with a TTL of 30 s. On a reply, the door calls `getdel` on that marker with the connection of the credential row. No marker gives 404: another connection, another org and a late reply all get it (rule b). With the marker, the door writes `lnk:r:<connection>:<id>` with the time left as its TTL. The gateway (LNK-3b) reads the reply key with `getdel` every 100 to 200 ms on the main pool, and raises `httpx.ReadTimeout` after 30 s |
| D7 | The reply cap | 1 MiB on the `body` of a reply, after the JSON decode, in `acb_auth/connector_link.py`. A larger body gets 413. The program cuts a body at 1,000,000 bytes (§3.8.14) |
| D8 | The origin and a 3xx (LNK-3b) | The link client uses the fixed URL `https://link.invalid/mcp`. The transport refuses any other origin and any answer from 300 to 399. It answers a GET and a DELETE with 405 itself |
| D9 | The health | The Redis hash `lnk:h:<connection>` holds `at`, `tally`, `version` and `copy_at`, with a TTL of 7 days. A missing key reads as "no poll". The door writes the health key only, and it writes no registry row. LNK-3b writes `last_sync_at` and `last_error` on the registry row from the gateway, through `connections/store.py`, on a change of state. The orchestrator decided this on 2026-12-02. It avoids a second pinned widening of the SAFETY fence `test_crm_connection_scan.py`. Both columns exist (`245_integration_connections.sql`), so no migration. The 60 s filter of the runs (§3.8.3, LNK-3b) reads the key |
| D10 | The idle clock | No code writes `connector_link_credential.last_used_at`, so each credential would end 90 days after its pairing. The door writes it, at most once an hour |
| D11 | The flag and the revoke | `lookup_link_credential` does not read `LINK_CONNECTOR_ORGS`. So the door calls `link_connector_allowed` with the org of the credential row, and answers 403 for an org off the flag, never 401. Only a credential that the lookup refuses gets 401 `{"error": "revoked"}`. Before it answers a held poll, the door looks up the credential again (§3.8.6) |
| D12 | Disconnect (LNK-3b) | `mcp.remove` of a `link` row also deletes the `lnk:q`, `lnk:h` and `lnk:p` keys of that connection |

**LNK-Q7 (§10): the safe default.** The owner has not answered LNK-Q7. The audit builds the refusal: a run with no verified member gets no `link` tool (rule c, LNK-3b).

**Built (LNK-3a, 2026-12-01, repair round 1 on 2026-12-02): the door.** `acb_auth/connector_link.py` and `agent_edge/connector_link.py` hold it. The build changed these details of the decisions.

| Point | What the build does | Why |
|---|---|---|
| D2 | `acb_auth/connector_link.py` also holds the Redis acts: `enqueue`, `look`, `claim`, `answer`, `take_reply`, `note_health` and `first_use_this_hour`. Each act takes the org and the connection, and binds the org itself | Edge rule 17 lets one edge module reach Redis, `idempotency.py`. With the acts in `acb_auth`, the edge module names no Redis client |
| D7 | The cap of 1 MiB applies to the `body` of a reply after the JSON decode. The raw read of a reply takes 2 MiB and 64 KiB at most. Above that, the door answers 413 before the read ends | The body travels as a JSON string, and the escape of each quote makes it longer. So a raw cap of 1 MiB can refuse an answer that is under the cap of the program |
| D11 | A missing or badly shaped bearer gets 401 `invalid_token`, so the program keeps its credential. A well-formed credential that the lookup refuses gets 401 `revoked`. While `LINK_CONNECTOR_ORGS` is empty, the three routes answer 404, as the pairing routes do | A Disconnect deletes the credential row, so a deleted credential and an unknown one look the same. Both are gone |
| §3.8.6 | The door looks the credential up once at the start of a poll. It looks it up again in each step of 250 ms whose read finds a waiting entry, before it takes the entry. It also looks it up once at the end of an empty hold. A step that finds entries and takes none reads the database again at the next such step. Repair round 1 bounds the outage case: a claim that a Redis fault stopped with no item ends the hold with 503, so a broken `xdel` costs one lookup, not one in each step. A step whose entries another poller took first still costs a lookup. D4 makes that rare, because the program runs one loop of polls | A lookup in each step of 250 ms costs too much. A revoke during the hold still gets 401, and the entry stays for the next poll |
| The revoke | `POST /connectors/link/revoke` calls `revoke_link_credential` with the reason `program`. It reads no body | §3.8.5 lists it, and the program calls it for rule j |
| D6 | The door writes the reply key with `SET NX` and the time left first. Then it takes the marker with `getdel`. When another reply took the marker first, the door deletes its own reply again with `delete_if`, and answers 404 | A Redis fault between `getdel` and the write lost the reply, and the next try got 404. Now a fault before the write leaves the marker for the next try, and a fault after it leaves the reply for the gateway |
| The reply read | The door checks the credential and the flag of the org before it reads the body of a reply. A reply with no declared length, or with more than 64 KiB, then takes one of 16 slots of the process, and one of 8 of its connection (the program sends 8 replies at once). A full slot answers 503 with `Retry-After`. Each read of a body ends in 20 seconds, or the door answers 408. A body that nests too deep gets 400 | A caller with no live credential costs one indexed lookup and no buffer. The program keeps its credential on 408 and 503 (§3.8.14), drops the reply, and the call fails at its deadline |
| Text only | `enqueue` and the reply check refuse a body that does not encode as strict UTF-8, such as one with a lone surrogate (`BodyNotText`). The door drops such an item of the stream, and it renders each answer with `ensure_ascii` | A poll answered 500 and lost the items it took, because the render failed after `xdel`. Now a bad item never costs a good item |

**Decided (orchestrator, 2026-12-02): the row write of D9.** The door writes the health key only, and it logs `connector_link.state` on a change of the Tally state. It writes no `last_sync_at` and no `last_error`. LNK-3b writes them from the gateway, through `connections/store.py`. The reasons:

1. `tests/unit/test_crm_connection_scan.py` lets only `connections/store.py` write `integration_connections`, and LNK-2 pinned the one other use to a plain SELECT. The edge cannot import the store. A write from `acb_auth` needs a second pinned widening of that SAFETY fence, and the gateway write needs none.
2. §3.8.6 implies that the first poll moves the stored status from `needs_reconnect` to `connected`. It also implies that a program revoke moves it back. The audit does not record that status write. LNK-3b builds it with the row write, from the health key.

**Built (LNK-3b, 2026-12-02): the client branch.** `gateway/connections/link_transport.py` holds the link transport, and `outbound_guard.client_for` picks the client. The build changed these details of the decisions.

| Point | What the build does | Why |
|---|---|---|
| The one branch (§3.8.3) | `outbound_guard.client_for(server, *, budget=None)` gives a URL row `mcp_client`, so `check_mcp_url` still runs for each URL row. A `link` row gets an `httpx.AsyncClient` over `LinkTransport`, with the org and the connection of the registry row. It refuses a `link` row that names no connection, and a row of an org off `LINK_CONNECTOR_ORGS`. The chat (`_maf_mcp.py`) and Studio (`mcp_tools._pinned`) call it once each | The link ships dark. No request input names the org or the connection (R5) |
| The fields | `StoredServer` and `McpServer` carry `transport`, `connection_id` and `organization_id`. `mcp._server` reads a `link` row as `link`, whatever its case and spaces | The org comes from the row. Each filter and `client_for` read one value |
| Rule c | `_tool_injection._link_member_present` keeps a `link` row only with a verified member (`executor._verified_run_member`) and a grant check that is not `None`. `_row_may_attach` and `_maf_servers` both call it. `_oauth_wanted` never takes a `link` row | `_integration_authorizer` returns `None` for a run with no active member. So a `None` check refuses too |
| The 60 s filter (§3.8.3) | The run read `mcp.servers_for_org` keeps a `link` row only when it is `connected`, its org is on the flag, and its health `at` is 60 s old or less. A Redis fault drops each `link` row. The Studio live read uses the same read, so it gets the filter too. The Studio catalog (`enabled_meta`) does not | A closed machine never costs a turn its connect budget |
| D9, the row write | The run read writes the row on a change of state only, through `store.set_status` and `store.mark_synced_at`, under a row lock. A waiting row with a fresh poll, and a live credential claimed before that poll, moves to `connected`. Tally down writes `link_source_down`. No poll in 60 s writes `link_no_poll`. No live credential (`connector_pairing.live_credential_at`) moves a `connected` row to `needs_reconnect` with `link_revoked`. `last_sync_at` takes the time of the poll | The decision of the orchestrator above. The three codes are values of `last_error`, not new statuses. A program revoke shows on the row only after the health is 60 s old, because the door refuses each poll of a revoked credential |
| D6, the reply read | The transport reads the reply key in steps of a random length from 100 to 200 ms. Each Redis act of the link in one gateway process takes a slot of `LINK_REDIS_SLOTS` (8). The acts are the enqueue, each reply read, the health read and the delete of the keys. The enqueue tries once more only after a fault of the marker, before the `xadd`. A fault of the `xadd` is not tried again, because Redis can hold the item. A fault of the `expire` only logs. So no reply goes to the wrong call, and the transport and MAF never send one call twice by themselves. After an `xadd` fault or a timeout, the program can still run the call while the caller sees a failure. In MAF that failure is the 30 s timeout. A model that calls the tool again then makes a second run | The measurement below. 20 calls at once filled the main pool of 16, and the pool refuses a 17th connection at once |
| D8 | Each method that is not POST gets 405 from the transport, GET and DELETE too. Nothing goes to the queue | The program serves its MCP layer stateless |
| D12 | `mcp.remove` calls `connector_link.forget` after the delete commits. It deletes the queue, the health, each pending marker and each reply key of the connection. A fault only logs | Each key ends at its TTL anyway. The reply keys go too, because they belong to the same connection |

**Measured (LNK-3b, 2026-12-02).** Three processes ran on one machine with 32 cores. The first was the real edge app under uvicorn, and the second ran N fake programs. The third ran the real `LinkTransport` through the real tenant wrapper. A private Redis 7 served all three.

Each program answers at once, so each time below is the time that the link adds. The door kept its production timers: a read every 250 ms and a hold of 25 seconds. Each process used the main pool of the wrapper (16 connections). The scripts lived outside the repo.

| Measure | 50 connectors | 500 connectors |
|---|---|---|
| Redis commands each second, with no call | 200 (4 reads each second for each held poll) | 713. A full run would be about 2,000, so most reads failed |
| Redis connections held: door, gateway | 16 (the whole pool), 8 | 16 (the whole pool), 7 |
| Door CPU, with no call | 4% of one core | 18% of one core |
| Door memory of one held poll (RSS) | about 51 KiB | about 31 KiB |
| Redis memory | 1.5 MiB | 1.8 MiB |
| One call, p50 and p95 | 185 ms and 345 ms, 0 of 200 failed | 831 ms and 8.6 s, 2 of 40 timed out at 30 s |
| 20 calls at once, p50 and p95, and Redis commands each second | 198 ms and 357 ms, 0 of 540 failed, 936 a second | 859 ms and 30 s, 2 of 40 timed out, 696 a second |
| A connect (initialize, the notice, `tools/list`), p50 and p95, against 10 s | 733 ms and 903 ms, 0 of 20 over 10 s | 1.2 s and 8.7 s, 1 of 20 over 10 s |
| Every program polls again after a kill of the door | 0.6 s | 14.8 s (1.5 s in a second run) |

The reading:

1. **50 connectors fit one edge process.** A call adds about 0.2 s, and a connect takes under 1 s of its 10 s budget.
2. **500 connectors do not fit one edge process today.** The door filled its main pool of 16. In one run of 500, the door logged 4,927 failed reads and 1,283 failed health writes. Each was the "Too many connections" refusal of the pool. Calls timed out, and some connects took more than 10 seconds. The door CPU stayed at 18%, so the pool is the limit. The door code is LNK-3a, so LNK-3b does not change it. §3.8.12 row (i) holds the follow-up.
3. Before the slot limit, 20 calls at once on the gateway side failed 6 times in 560. The cause was the same pool error. With 8 slots, none failed, and the gateway held 8 connections.
4. Not measured: the open connections at Caddy, because no Caddy runs on this machine. The time to come back after a restart depends on the backoff of the real program (TLY-2). The fake program retries after 1 s.

**Measured (LNK-4a, 2026-12-05).** The box was aroh-dev-1, with 32 cores and a load from 15 to 27 during the runs. A private Redis 7.4.12 in Docker served them. `scripts/link_load.py` ran the real edge app, the fake programs and the real `LinkTransport` in three processes, through the tenant wrapper. Each run sent 10 rounds of 20 calls at once (200 calls), and then 20 connects at once. "Main" is the code before LNK-4a, and "LNK-4a" adds the 8 door slots.

| Measure | Main, 50 | LNK-4a, 50 | Main, 500 | LNK-4a, 500 (two runs) |
|---|---|---|---|---|
| "Too many connections" in the edge | 0 | 0 | 57,737 | 0 |
| Failed calls of 200 | 0 | 0 | 10 timed out at 30 s | 0 |
| One call, p50 and p95 | 0.205 s and 0.352 s | 0.199 s and 0.355 s | 0.266 s and 0.494 s, for the calls that passed | 0.198 to 0.205 s and 0.363 to 0.364 s |
| A connect, p95, and connects over 10 s | 0.911 s, 0 of 20 | 0.866 s, 0 of 20 | 31.9 s, 6 of 20 | 0.838 to 0.972 s, 0 of 20 |
| Polls and replies that got 503 | 0 | 0 | 336 polls and 16 replies | 0 |
| Redis clients, and commands each second | not read | not read | 25, and about 1,750 | 17, and about 2,000 |

The reading:

1. **With the door slots, 500 connectors fit one edge process.** The door holds 8 connections of the main pool at most. So the edge MCP path keeps 8.
2. **The owner confirmed the bar on 2026-12-05 (answer 93160019, task 4954).** The bar at 500 has three parts. No "Too many connections" occurs. The call p95 is 2 s or less. No connect of 20 takes over 10 s. LNK-4a meets it in both runs.
3. One shared HTTP client for 500 fake programs slowed their loop by up to 2.9 seconds. Then a connect took 14 seconds, and the door was fast. Now each fake program has its own client, as a real program has.

#### 3.8.6 Health and revoke

The door writes the last poll time and the Tally state to a tenant Redis key on each poll. It writes the registry row (`last_sync_at`, `last_error`) only when the state changes. The read model reads the key, and a missing key reads as "no poll". This section adds no status string. The status check allows four values: the three of migration 245 (`245_integration_connections.sql:61-63`) and `needs_reset`, which migration 252 added.

| What the door saw | Stored status (`store.py:63-69`) | The read model | The state of `building_blocks.md` §4.4 | The admin sees |
|---|---|---|---|---|
| A poll in the last 60 seconds, and Tally up | `connected` | `connected` | connected | "Connected. Last call 2 minutes ago." |
| A poll in the last 60 seconds, and Tally down | `connected` | `error`, with the code `link_source_down` | failing | "TallyPrime is closed on OFFICE-PC." With a local copy (§3.8.13): "Reads use the copy of 14:05." |
| No poll for 60 seconds. A run then leaves the server out | `connected` | `error`, with the code `link_no_poll` | failing | "The program on OFFICE-PC has not called for 12 minutes." |
| An admin approved, and the program has not polled the link yet | `needs_reconnect` | `needs_reconnect` | needs consent | "Waiting for OFFICE-PC. The customer confirms there." With no credential taken after 10 minutes: "Pair this machine again." |
| The credential is revoked | `needs_reconnect` | `needs_reconnect` | needs consent | "Pair this machine again." |
| An admin pressed Disconnect | No row (LNK-2: Disconnect deletes a `link` row) | No row | none | Nothing. The admin pairs the machine again to add it back |

**The first poll in the console (LCJ-1b, task 5826).** The run read writes `connected` at the first fresh poll, but only an agent run calls it. The list does not change the status of the row. Four readers see `needs_reconnect` until a run writes the row: the Test of the row (`link_revoked`), `enabled_meta`, `needs_reconnect_meta` and the lookahead of the orchestrator. A list that said `connected` would contradict them.

So the list route adds one field, `link_first_poll_at`, to the row. The field is an ISO time. It means: the program polled, and the next run read saves the row as `connected`. `mcp.link_display_state` derives it for a `needs_reconnect` row of an org on `LINK_CONNECTOR_ORGS`.

The read takes the health key. It takes the live credential only for a fresh poll. It decides with `_link_write_wanted` and `_link_target`, as the run read does. It uses one copy of the kind gate (`_kind_gated_off`). The route sets the field only for a fresh poll with the source up.

The field is top level, and not a `detail` key, because the sheet draws each `detail` key as a line of text. Only `liveLine` of the connect guide reads it. `enabled_meta` and `needs_reconnect_meta` do not change. `_link_test` changes in task 5860: the Test of a waiting row applies the row write of the run read (D9) to that one row, so a fresh poll makes it `connected`. Only a row with `link_revoked` answers `link_revoked`. The status, `last_error` and `last_sync_at` of the row stay as stored.

The read writes no row and takes no lock. A fault of the health read or of the credential read logs the class name and gives no field. So the list never loses its MCP rows. Fence: `test_link_display_state_r8.py` and `test_integrations_connections.py`.

"Quiet" in `company_context.md` §6.2 means a source with no new records. A link carries no records, so it never reads as quiet.

**Revoke.**

- Disconnect deletes a `link` row through `mcp.remove`, as it deletes every MCP row (LNK-2, §3.8.4). The cascade of migration 582 deletes each credential and each pairing record of that row in the same transaction. The next poll gets 401, and the program shows "Disconnected by your admin".
- A delete is at least as strong as a revoke and a `disconnected` status. No credential row is left to revive, and no re-enable or status write can make one live again. A new pairing makes a new row and a new credential. `lookup_link_credential` also refuses a row with the status `disconnected`, in case a later slice keeps the row.
- The door checks the revoke again before it answers a held poll. So a poll that waits during a Disconnect gets 401 and no request.
- Disconnect also deletes the queue of the connection.
- A request that waits when the credential ends gets no reply. It fails at its 30 s deadline.
- An uninstall calls `/connectors/link/revoke` while the link is up.

#### 3.8.7 Rules

Each rule names its fence, or says advisory. Each fence file is new, except where the row says "existing".

| # | Rule | Fence | Slice |
|---|---|---|---|
| a | A `link` row never takes a URL. A URL row never skips `check_mcp_url`. `POST /integrations/mcp` and the store writer `save` refuse `link`. Only the approval writes a `link` row. A URL register over a `link` row of the same name answers 409, and so does an approval over a URL row | `test_connector_link_shape.py` | LNK-1, LNK-2, LNK-3 |
| b | A link credential reaches only the queue of its own connection. A reply with the request id of another connection gets 404 | `test_connector_link_r8.py`: R8, two orgs, the app role with NOBYPASSRLS | LNK-3 |
| c | A run with no member gets no `link` tool. Today a run on a minted thread gets no MCP server, and a delegated run gets none either (`executor.py:6712`). A batch run on a named chat thread does get them (`executor.py:7004-7013`, LNK-3 audit). Rule c covers a run that still reaches the injection with no member, such as a `system:` principal on the stream path (`executor.py:8484`). There `_integration_authorizer` returns `None` (`:6084`, `:6091`), and no grant filter runs. The LNK-3 audit lists each kind of run that reaches the injection, and its member. **This blocks rung 2.** Without it, "Only these people" is false for such a run | `test_connector_link_injection.py` | LNK-3 |
| d | LNK-3 frames each link answer and marks the session. **This blocks rung 2.** After MCP-NC1, text in a ledger narration could otherwise drive a write of another server with no card. **Built (LNK-3c, 2026-12-02).** Task 1444 already frames each MCP answer, each server-side error and the index of the list loader with `acb_skills.untrusted.UntrustedFrame`, the class that `frame_untrusted` wraps. LNK-3c adds the mark for a `link` row: `_maf_mcp._mark_link_answer` calls `egress.mark_untrusted_answer`. Each later MCP call of the session then asks a card, a read of the same connector too. The answer shows only when the mark is durable: a Redis write, or the process store of a session that a batch run minted. A Redis write fault, a run with no session and a fault each hide the answer (repair round 1). The mark is the one `egress-mark` key of an email answer, so the chat also takes each effect of the email mark (§3.8.12 row (m)). The mark records the source `program` (LNK-OPEN-m), so the texts of those effects name a connected program. A URL server gets no mark, and that is a finding for the board | `test_connector_link_injection.py` | LNK-3c |
| e | A write connector (rung 3) has Always confirm on, and the approval sets it. Since MCP-NC1, a new server has it off. `PATCH /integrations/mcp/{name}` (`routes/integrations.py:2208`) cannot turn it off for a write connector | `test_connector_link_shape.py` | Rung 3, task 3664 |
| f | A run that holds the email pack gets no MCP server, so it gets no `link` tool either. This is a stated limit, and this section does not change it | `test_pack_guards.py` (existing) | none |
| g | "Only these people" also holds for a member who joins later (§3.8.8). It binds both grant checks: the chat (`is_authorized` in `_maf_servers`) and Studio (`mcp_tools._may_use`, `:1400`, through `has_permission`). **Built (LNK-3c, 2026-12-02).** No new check: the rule of §3.9 puts a deny of the exact permission in the resolved access, so both checks refuse, and the shared session keeps the deny | `test_connector_link_access_r8.py` | LNK-3c |
| h | Before the approval, the pending record holds no tenant data. The approval adds the org id and the connection id only. The start answer names no org and has one shape for every domain | `test_connector_pairing.py` | LNK-2 |
| i | The flag `LINK_CONNECTOR_ORGS` is empty by default. For an org off the flag, the approve route answers 404 and the door refuses the credential | `test_connector_pairing.py`, `test_connector_link_door.py` | LNK-2, LNK-3 |
| j | The program serves no call before the customer confirms the company name that the approval returned. A refusal calls `/connectors/link/revoke` | A test of the program in TLY-2 | TLY-2 |
| k | The approval and the poll each take the pending record with one conditional update. A second try gets the wrong-code answer or `expired_token` | `test_connector_pairing_r8.py` | LNK-2 |

#### 3.8.8 What the customer's admin decides

The approval screen asks three things. The program cannot decide them.

| Choice | Default | Notes |
|---|---|---|
| **Who may use it** | "Only these people", offered first, with the approving admin chosen | The grant stays `integrations:use:mcp-<name>`. A role holds `integrations:use:*`, so a deny for each other member leaves a later joiner open (rule g). **A candidate fix, not verified:** LNK-3 marks the row, and the injection accepts only an exact allow override for that server. A new member holds none. `decide()` already tells an exact override from a role grant: it returns `allow-override` or `role` (`permissions.py:423-442`). The open point is the shared session, which folds the access of each member into one yes or no. The candidate binds both grant checks of rule g. A write of an override needs `admin:access:manage`. An approver with `integrations:manage` only cannot pick people. Then the row stays closed to every member, and the screen names an admin who can open it. ⚠️ §3.9 (task 3985) replaces this candidate. LNK-3 uses the rule of §3.9 |
| **The data notice** | The admin must accept it to approve | The words are LNK-Q2 |
| **Read only** | Fixed in rung 2: `read_only_key` on, Always confirm off | Writes need rung 3, a second connector and Always confirm on |

**Where this sits in the console.** The build brief names "Admin → Integrations → Connectors". No view has that name. The console has the views Connections, API keys, Plugins, Skills and AI agents (§3.5, §7.2 IN-2). LNK-4 adds "Pair a local connector" to the Add menu of Connections, and the row joins the one list. It adds no view.

#### 3.8.9 The ladder (D211)

| Rung | The demo | Slices | Metorite code |
|---|---|---|---|
| 0 | None open | None | None |
| 1 | Our office, through a tunnel. A member asks the chat for a ledger balance, and the answer equals the Tally screen. Demo task 3655 | TLY-1 (task 3656) | None. The program registers as a URL server |
| 2 | Any customer, through the link. A second company installs the program and types its domain. Its admin approves the code, and its chat reads its own Tally. Demo task 3657 | LNK-0 (task 3653, this section), LNK-1 (task 3658), LNK-2 (task 3659), LNK-3 (task 3660), LNK-4 (task 3661), TLY-2 (task 3663). LNK-5 (task 3662) is off the demo path | Yes |
| 2a | The program keeps working when TallyPrime closes. A member asks for a ledger balance after TallyPrime closes, and the answer comes from the local copy with its age (§3.8.13). Demo task 3770 | TLY-4 (task 3769), TLY-3 (task 3768) | No Metorite code, except the age in the console |
| 3, Later | Writes. A member asks for a sales voucher, approves the card, and the voucher shows in Tally | Task 3664 | Yes |
| Later | Other local systems, such as Busy or a local SQL database, reuse the link and the setup screen. A sync of Tally data into Metorite needs a spec of its own | None yet | Yes |

Rung 1 already uses the product program. Only its transport differs from rung 2 (D211 rule 2). An unsigned or OV-signed test build serves the demo of rung 2. The signed build of LNK-5 gates the general release, not the demo.

#### 3.8.10 Changes to the draft contract of the build brief

The local build brief of task 3655 (version 2) holds a draft contract in its §6.8. The owner approved this section (D232), so it is the contract, and it wins where the two differ.

| The brief says | This section says | Why |
|---|---|---|
| A user code such as `KMTR-4821` | 8 characters of Crockford base 32, shown as `XXXX-XXXX` | `KMTR-4821` holds about 32 bits. The plan asks for 40 |
| §3.1: Always confirm is on for a new server | It is off since MCP-NC1 | PR 2530 is merged |
| §3.2: PR 2530 is open | It is merged | `d99180486` on `main` |
| "Admin → Integrations → Connectors" | The Add menu of Connections | No Connectors view exists (§3.8.8) |
| The poll returns a connector id and a credential | It also returns the company name, for step 4 of the setup screen. The credential shows once | The setup screen names the company only after the approval |
| Setup step 3 only shows the company name | The program serves no call until the customer confirms that name. A refusal revokes the credential | An admin of another org can approve a code (§3.8.4, rule j) |
| The Tally state goes up "each minute" | It goes up on each poll | A poll already runs at least every 25 s |
| The consent names "its AI model provider" | The words wait for LNK-Q2 | The router chain holds more than one vendor |
| `https://<metorite>/connectors/link` | The host waits for the LNK-2 audit. The paths stay. `/connectors/pair/start`, `/connectors/pair/poll` and `/connectors/link/revoke` are new | §3.8.5 |

#### 3.8.11 Decisions that stay closed

- **D85.** Metorite runs no stdio server and no customer command. The program runs on the customer's machine.
- **D7.** The gateway stays SSE-only. D7 binds the gateway, and the recommended door is the edge. On either door, the link uses plain HTTPS requests and no WebSocket.
- **§1.3.** A local connector is an MCP server of the org, which D96.2 puts in the console. It is not a marketplace, and it is not a member connection.

#### 3.8.12 What this section could not settle

| Open point | Who settles it | Recommendation |
|---|---|---|
| Where the pending pairing lives | Settled by the LNK-2 audit (2026-12-01) | Path B, Postgres, migration 582 (§3.8.4) |
| The credential store | Settled by the LNK-2 audit (2026-12-01) | Its own table, `connector_link_credential`. A value of `agent_connection.credential` would let the credential act as the admin on `/mcp` (§3.8.4) |
| The door: the edge or a gateway route | Settled by the LNK-2 audit (the pairing) and the LNK-3 audit (the link, 2026-12-01) | The edge, for both (§3.8.4, §3.8.5 D1) |
| The queue primitive and the capacity ceiling | The primitive: settled by the LNK-3 audit (2026-12-01). The measures: recorded by LNK-3b (2026-12-02) | One Redis stream for each connection, short reads every 250 ms, and the `xdel` claim (§3.8.5 D3). The measures are in §3.8.5, "Measured (LNK-3b)". One edge process holds 50 connectors and does not hold 500 (row i) |
| The reply cap, the flag answer, the health key and the idle clock | Settled by the LNK-3 audit (2026-12-01) | §3.8.5 D7, D9, D10 and D11 |
| Whether the frame and the session mark of rule d also bind a URL server | The board | A finding of its own. This section binds the link only. Task 1444 already frames the answer of a URL server, so only the mark is open there |
| Whether "Only these people" works for a later joiner | Closed by §3.9. Proved by LNK-3c (2026-12-02) | The rule of §3.9 adds a deny at resolve time, and the shared session keeps a deny. The R8 suite `test_connector_link_access_r8.py` proves it for a `link` row |
| The questions LNK-Q1 to LNK-Q9 | The owner | §10 |
| (a) The global pause before `LINK_CONNECTOR_ORGS=*` (LNK-2 review) | Settled by LCJ-10 (task 5684, 2026-12-09) and LNK-OPEN-ab (task 5803, 2026-12-09) | About 11 orgs that each send their 5 wrong codes and wait 15 minutes, 4 times in one hour, can feed the pause of every org. Two rules answer it, and both bind. **LCJ-10:** the pause takes only an org with a wrong code in the window, so an org with none passes. The remainder: during a pause, each org gets at most 1 guess in each 60 minutes, and then it pauses again. So K orgs get about K guesses in one hour, and the 200 is no longer a limit on the total. At 32^8 codes, 1000 orgs give about 9e-10 for each pending code in one hour, which is negligible. Each org on the flag also needs an admin with `integrations:manage`. **LNK-OPEN-ab:** each org counts at most `ORG_PAUSE_SHARE` (10) wrong codes toward the 200, and the SQL of the gate sums min(misses of the org, 10). The lock of one org holds an org to about 20 wrong codes an hour, so a share binds only under 20. A pause now needs ceil(201 / share) orgs that each send the share or more, which is 21 orgs at a share of 10. The R8 suite proves both cases through the lookup route. The owner accepted the share on task 5797 (answer 5211849a, 2026-12-09). |
| (b) The start limit has no global ceiling (LNK-2 review) | A slice before a public launch | The limit counts 10 an hour for each IPv4 address or IPv6 /64. A sender with a large IPv6 prefix can grow `connector_pairing` between two sweeps, and no alert fires. Add a global ceiling of starts an hour, with an alert. **Built (LNK-OPEN-ab, task 5803, 2026-12-09).** Alert at 2000, refuse at 20000: the owner chose this on task 5797 (answer 5211849a, 2026-12-09). At `START_ALERT` (2000) starts from all sources in the rolling hour, a start still succeeds, and it writes the ERROR line `connector_pair.start_ceiling`. At `START_CEILING` (20000), a start answers the 429 of the limit of one source. Its `Retry-After` is the seconds until the count falls under 20000. One process writes the line at most once in 10 minutes |
| (c) A re-pair near the 10-minute end (LNK-2 review) | LNK-3 or LNK-4 | An approve revokes the old credential at once. When the program then polls after the record expires, it gets `expired_token`, and the connector stays unpaired until a new pairing. Revoke at the claim only, or show the admin the state |
| (d) An access rule in an org off `INTEGRATION_ACCESS_ORGS` (LNK-2 review) | LNK-4, with the owner | An approve with `chosen` or `admins` writes a rule, and the resolver applies it whatever the flag says. An org off that flag has no console control to change the rule. Offer only `everyone` there, or turn the flag on with `LINK_CONNECTOR_ORGS` |
| (e) The row write of D9, and the status of a `link` row after the first poll (LNK-3a build) | Settled by the orchestrator (2026-12-02). Built by LNK-3b (2026-12-02) | §3.8.5 D9, "Decided (orchestrator, 2026-12-02)" and "Built (LNK-3b)". The door writes the health key only. The run read of the gateway writes the row and the status, through `connections/store.py`, so the SAFETY fence `test_crm_connection_scan.py` needs no second widening |
| (f) The claim race on a real Redis (LNK-3a review) | A CI slice | `TestTheClaimOnARealRedis` of `test_connector_link_r8.py` runs only when `LINK_R8_REDIS_URL` is set. No CI file sets it, as for the other `*_R8_REDIS_URL` suites. The hermetic fake now interleaves two pollers between `xrange` and `xdel`, so it catches a claim that ignores the result of `xdel`. Give the R8 job a Redis 7 and set the variable. **Built (LNK-R8P, task 5796, 2026-12-09).** The pr-check `test` shards, the deploy.yml `r8-suite` and the local lane each start a Redis 7 and set `LINK_R8_REDIS_URL`. The guard reads "LINK_R8_REDIS_URL unset" as a disarmed gate. Fence: `test_deploy_pipeline.py`, `test_ci_pc.py` |
| (g) The body cap of the program (LNK-3a review) | Note for the owner of the program. Metorite changes nothing | `tally_bridge/transport/link/dispatch.py` (about lines 73 to 79) counts the raw bytes of the MCP answer against 1,000,000. The reply then carries `answer.text`, decoded and sent as UTF-8, which can be longer for another charset or for bytes that are not UTF-8. A reply over 1 MiB then gets 413, and the program drops it. Count the bytes of the text that the reply sends |
| (h) A closed socket after a claim (LNK-3a review, P3-5) | A known gap, not in LNK-3a | When the program closes its socket after the door took the items, the answer never arrives. Those requests fail at their 30 s deadline. **Accepted as a known gap, with no build. The owner decided on task 5797 (answer 5211849a, 2026-12-09).** The reason: a re-queue of the items could run a write twice |
| (i) The door at 500 connectors (LNK-3b measurement) | A slice before more than about 50 connectors share one edge process | The door runs about 4 Redis reads each second for each held poll on the main pool of 16. At 500 connectors that pool refused connections, and calls timed out. Give the door a limit of slots, as the gateway side has (`LINK_REDIS_SLOTS`), or a pool of its own for the link (choice 3 of the capacity list). Then measure again. **Chosen by the LNK-4a audit (2026-12-05): the slots.** A pool of its own changes `tenant_redis.py`, the one wrapper (R5), and that is a second seam. Slice LNK-4a (task 4954) in §7.4. **Built (LNK-4a, 2026-12-05).** Each Redis act of the door takes one of 8 slots (`DOOR_REDIS_SLOTS`), and waits for a slot for `DOOR_SLOT_WAIT_S` (25 s) at most. At 500 connectors the door got no "Too many connections", and the call p95 was 0.364 s. No connect of 20 took over 10 s. The owner confirmed the bar on 2026-12-05, in answer 93160019 of task 4954 (§3.8.5, "Measured (LNK-4a)") |
| (j) A program revoke and the run filter (LNK-3b build) | A known gap, not in LNK-3b. LNK-4 owns it | After a program revoke, a run can still list the row for up to 60 s, until its health ages. A call in that time fails at its 30 s deadline. A `connected` row can already hold `link_no_poll`. When its credential then ends (a revoke, or 90 idle days), the door answers the next poll with 401 before it writes the health. So the health does not change, and the row stays `connected` with `link_no_poll`. LNK-4 reads the credential for a `link_no_poll` row. The Studio catalog (`enabled_meta`) lists a `link` row with no 60 s filter. ⚠️ **Corrected by the LNK-4a audit (2026-12-05):** LNK-4 does not read the credential. `_link_write_wanted` skips the read for a stale `link_no_poll` row. Also, the console Test answers `no_url` for a `link` row. Slice LNK-4b (task 5190) in §7.4 |
| (k) The text of the program at the attach (LNK-3c build) | Built (LNK-OPEN-k, task 5800, 2026-12-09). The owner accepted the design on task 5797 (answer 5211849a, 2026-12-09) | Rule d marks the session after a tool call and after the index of the list loader. At the attach, the run also reads the program's `instructions` and its tool descriptions. The brief and the schemas carry them to the model with no mark. Decide if the attach of a `link` row marks the session too. A server with few tools shows its tools directly (`_maf_mcp._choose_disclosure`), so this text reaches the model before the first link call. Then MCP-NC1 could run a write of another server with no card. The run mark of SBX-20c does not close this, because the MCP gate reads only the session mark. Built: the attach of a `link` row marks the chat session before its text reaches the model (`_maf_mcp._mark_link_attach`). A row with no durable mark does not attach, and a URL row takes no mark. Fence: `test_connector_link_injection.py` |
| (l) The Studio live read of a `link` row (LNK-3c build) | The board | `mcp_tools.call_read_tool` serves a preview of a page, not a chat, so rule d does not bind it. If a model ever reads that answer, it needs the frame and a mark. The owner or the board checks this row before `LINK_CONNECTOR_ORGS` serves rung 2. **Built (LNK-OPEN-l, task 5801, 2026-12-09).** The answer goes to the HTTP reply of the door only, and `shape_result` cleans it. No model reads it, so it needs no frame and no mark. `tests/unit/test_studio_live_read_no_model.py` fails when a model path names `call_read_tool`, or when its set of callers changes. The owner accepted this on task 5797 (answer 5211849a, 2026-12-09) |
| (m) The email effects of the link mark (LNK-3c review) | **Built (LNK-OPEN-m, task 5802, 2026-12-09).** The owner accepted the design on task 5797 (answer 5211849a, 2026-12-09) | Rule d uses the one `egress-mark` key, so for the life of the mark (`egress.MARK_TTL_S`, 400 days) the chat also takes each effect of the email mark. `save_memory` answers `MAIL_STORE_WRITE_REFUSED` ("This chat holds text from email"). A delegated run is held with `EGRESS_HELD_MAIL_ANSWER`. `EGRESS_CALL_TOO_LONG_TEXT` names the email assistant. `run_holds_mail` skips the memory extraction, Graphiti and the trace body, and the past-chat search drops the chat. The direction is safe, but the reason that the model gives the member is false. Pointers: `acb_skills/egress.py` (`run_holds_mail`, `MAIL_STORE_WRITE_REFUSED`, `EGRESS_CALL_TOO_LONG_TEXT`, `EGRESS_HELD_MAIL_ANSWER`), `orchestrator/_tool_injection.py` (`_run_holds_mail_here`), `orchestrator/executor.py`, `gateway/main.py`, `routes/agent.py`, `gateway/chat_fold.py` (`_run_holds_mail`) and `gateway/chat_search.py` (`marked_sessions`). LNK-OPEN-m keeps the one key and each effect. The Redis value of the key now holds the source of the mark, `email` or `program`, and a program mark writes only where no mark is, so email wins. An old value `"1"` reads as email. The three texts and the held answer now name a connected program for a program mark. Follow-up LNK-OPEN-m2 (task 5809) gives a program form to the held-run note, the held pack texts, `held_param_refusal` and two WhatsApp texts. It also gives one to the web card detail, the Copilot withheld reason and `cut_refusal`. Fence: `test_connector_link_injection.py` |
| (n) The wait of each chat turn for the program (task 7228) | Built dark, behind `MCP_LINK_LAZY_ORGS` (default empty) | The attach sends four messages, and each one waits for the one before it. With the flag on, a `link` row attaches from the answers of an earlier live connect of the same org, and sends nothing. The first call of one of its tools connects, reads the live list, and then goes to the gate. A tool with another schema or other hints does not run. The first turn after a restart, and after 12 hours, attaches live. After a changed tool, each turn attaches live for 1 hour. A Stop during that first connect ends it, sends no call and closes what it opened (task 7539). Fence: `test_mcp_link_lazy.py` |

#### 3.8.13 The program on the customer's machine (owner, 2026-11-18)

The owner asked two things on 2026-11-18, in chat. The words are the owner's, so they sit in a block that the linter does not read.

```text
We need to have some sort of Electron app or some sort of persistent app,
right, for the Tally connector?

Maybe this particular Metorite connector can keep a local copy of the Tally
backup even if Tally is off, and can specify the age of the Tally backups so
that we can sync periodically.
```

**The shape: a Windows service, not a browser tab and not Electron.**

- The installer of LNK-5 installs the program as a Windows service. The service starts with Windows, before anyone signs in, and restarts itself after a crash.
- The program has no window. A closed browser or a signed-out user does not stop it.
- The plan uses no Electron. Electron runs only while a user is signed in, and it carries a whole browser.
- The program runs on the same machine as TallyPrime. Port 9000 of Tally has no password, so a firewall rule keeps it to that machine (build brief §5.2).
- The program stores its link credential with Windows DPAPI at machine scope. No credential is in plain text on disk.
- The program only calls out (§3.8.5). The office opens no port and changes no router.

**The setup page.** The program serves it at `http://127.0.0.1:8765/setup`, and the installer opens it once. It has four steps: find Tally, choose the companies, pair (§3.8.4), and done.

- The page binds to `127.0.0.1` only.
- Each request carries a random secret that the installer made, and the `Origin` of the page. The page refuses every other request, because any web page in the browser can call `127.0.0.1`.
- The page never shows a stored secret again.

**Keep Tally reachable.** TallyPrime answers on port 9000 only while it runs with the company open. TallyPrime is a desktop program, and it cannot run as a service.

1. The setup page offers two settings, and the customer turns each one on. The first starts TallyPrime at sign-in with the chosen companies loaded. The second keeps the machine awake.
2. The program reports "Tally up" or "Tally down" on each poll (§3.8.6). The console then says "TallyPrime is closed on OFFICE-PC", and the chat says that Tally is closed. It never fails in silence.
3. An office that runs TallyPrime on an always-on server, or a hosted Tally, installs the program there.

**The tray icon (TLY-3).** A small icon in the Windows tray shows one of three states: Connected, Tally closed or Not connected. A click opens the setup page. The icon is a separate small program that reads the state of the service, and the service does not need it. The owner may drop this slice.

**The local copy (TLY-4).** The program does not read the backup file of Tally, because only a running TallyPrime reads that file. The program keeps its own readable copy.

1. **What it copies.** It copies the read data of the allowed companies only. That is the masters (groups, ledgers and stock items) and the vouchers of this financial year and the last one. It copies the fields that the read tools return, and no more.
2. **When.** While TallyPrime is open, at the interval that the customer's admin sets (LNK-Q9). After the first full copy, it copies only the records that changed, by the change number of each record (`AlterID`).
3. **How a read uses it.** With Tally up, a read goes to Tally. With Tally down, a read answers from the copy. Each answer from the copy names its age, for example "From the copy of 14:05 today. TallyPrime is closed." The chat repeats the age to the member. A ledger balance comes from the copy too. The copy keeps the opening balance of each ledger, and never the closing. A read works the closing out. It adds the entries of that ledger in the copied vouchers to the opening. A ledger statement does the same for its range. Two guards keep the balance right. The books of the company must start inside the copy window. The opening is the opening at the start of the books. Every copied voucher must sum to zero. A cancelled and an optional voucher count for nothing. A failed guard, or a ledger with no opening, gives "not given" and the reason (TLY-4b).
4. **The maximum age.** The admin sets it (LNK-Q9). A copy older than that answers nothing, and the chat says how old the copy is.
5. **Writes.** A write never uses the copy. Writes are rung 3 (task 3664).
6. **Protection.** The program encrypts the copy with DPAPI at machine scope. It deletes the copy of a company that leaves the allow-list. It deletes the whole copy at Disconnect and at uninstall.
7. **Health.** Each poll also carries the time of the last good copy. The console then shows "TallyPrime is closed on OFFICE-PC. Reads use the copy of 14:05."
8. **Where it stays.** The copy stays on the customer's machine, so nothing answers while that machine is off. A copy inside Metorite would answer with the machine off, but the books then leave the customer's machine. LNK-Q8 asks the owner.

#### 3.8.14 The program's wire format (TLY-2a, for the LNK-2 audit to confirm)

TLY-2a builds the program's side first, against a fake link (`tests/unit/test_tally_bridge_link.py`). So the program fixes the bodies of the five routes. LNK-1 and LNK-2 build the Metorite side to these bodies, or they change both sides in one pull request. Each body is JSON. The program follows no redirect.

| Route | Auth | The program sends | Metorite answers |
|---|---|---|---|
| `POST /connectors/pair/start` | none | `domain`, `machine`, `version`, `kind` (`tally` or `business-central`, §3.8.15) | 200: `device_code` (32 characters or more), `user_code` (8 characters of Crockford base 32, a dash allowed), `expires_in`, `interval` |
| `POST /connectors/pair/poll` | none | `device_code` | 200: `credential` (`mlc_` and 43 characters), `connector_id`, `company_name`. 400: `error` is `authorization_pending`, `slow_down`, `expired_token` or `access_denied` |
| `POST /connectors/link/poll` | `Bearer <credential>` | `tally` (`up` or `down`): the state of the local source of the connector kind (TallyPrime or Business Central, §3.8.15 BC-D6), `version`, `copy_at` (the time of the oldest last good copy of the allowed companies, ISO 8601, or `null`) | 200: `requests`, a list of at most 32 items. Each item has `id`, `method`, `headers`, `body` (text) and `deadline_s`, the seconds left at hand-out (at most 30). 401 with `{"error": "revoked"}` when the credential is revoked. 429 `rate_limited` past the request count of EA-7d (`external_agent_access.md` §15). |
| `POST /connectors/link/reply` | `Bearer <credential>` | `id`, `status`, `headers`, `body` | 200. 404 for an id of another connection or a late reply. The program drops a 404. 429 as at the poll. |
| `POST /connectors/link/revoke` | `Bearer <credential>` | nothing | 200, also for an unknown credential. 403 `too_many_requests` past the request count of EA-7d, and then the credential still lives |

**401 means revoked, and nothing else.** Only a 401 with the body `{"error": "revoked"}` makes the program delete its credential. The door answers a pause of the org (rule i), a closed gate or an error of the lookup with 403 or 503. A 401 with another body gets the same answer. The program then keeps its credential and tries again later.

**What the program does with a request.**

- It runs the request in its own process, on `/mcp` only, with at most 8 requests at once. It polls again at once, so a slow request does not hold up a connect.
- Only `POST` passes. The MCP layer runs stateless with JSON answers, so it needs no `GET` stream and no `DELETE`.
- Only the MCP headers pass, in each direction: `content-type`, `accept`, `mcp-session-id`, `mcp-protocol-version` and `last-event-id`.
- A body over 1,000,000 bytes, a redirect or a failure of the MCP layer gets an error reply with the same id.
- A request with no time left gets no reply.

**The rest of the behaviour.**

- A poll fails when the network fails or Metorite answers 5xx. The program then waits 1 s, 2 s, 4 s and so on up to 60 s, with 20 % jitter. The first good poll resets the wait.
- A revoke deletes the credential on the machine and ends the loop. It deletes only a stored credential that is still the same, so a new pairing stays.
- The program reads its stored state before each poll. An `unlink` or a new pairing ends a running loop at once.
- An answer that comes back at once with no requests makes the program wait 1 s before the next poll.
- Each poll carries `copy_at` (TLY-2b). The console can then say "Reads use the copy of 14:05" (§3.8.13 point 7). It is `null` when the copy is off or empty.

#### 3.8.15 Business Central on-premises (BC-OP, task 5603)

> **Status: 🔨 BUILDING, dark (2026-12-08).** Ishaan's fleet builds it under D243. The epic is task 5603. BC-OP-1, this spec (task 5604), merged as 5ff367dd25. BC-OP-4a (task 5607), the Metorite side, is BUILT and dark behind `BC_CONNECTOR_ORGS`, with migration 654. BC-OP-4b (task 5609), the program side, is BUILT and dark behind `bc_enabled`. The PR of each later slice records that slice here.

> BC-FIX R1 (task 7227) adds the totals, the document lines, the lookup by number, the cursor and the cut reason to the read tools (§3.8.15.5). It is program version 0.2.0. A new version reaches a customer only when a person installs it (§3.8.15.12).

> BC-OP-BJ1 (task 5793) and BC-OP-BJ3 (task 5795) apply Bjain's answers of 2026-12-09 (§3.8.15.11). BC-OP-BJ4 (task 5907) records the port 1095 that Bjain confirmed on 2026-12-10.

> **Verified against code** on 2026-12-08 at `origin/main` `07359b0a6`. Each code anchor below was read at that commit. Each Microsoft fact names its page on learn.microsoft.com, read on 2026-12-08. A fact that this section could not read says "to confirm", and §10 holds its question.

**The ask.** The first customer runs Microsoft Dynamics 365 Business Central on-premises, with no Microsoft Entra ID and no cloud. Ishaan chose option 1 on 2026-12-08: the local connector of this section. The Entra path of task 5534 (`mcp.businesscentral.dynamics.com`) does not apply here.

**Scope.** Read only. One more connector kind of the program of §3.8.13, over the link and the pairing of §3.8.4 to §3.8.6.

**Non-goals.**

- No write tool. Writes stay rung 3 (task 3664).
- No Business Central online, no OAuth and no Entra ID.
- No NAV 2018 or older.
- No local copy. TLY-4 copies Tally only, so the BC kind sends `copy_at: null`.
- No sync of BC data into Metorite. LNK-Q8 holds for BC too.
- No second program, no second link, no second installer and no second registry row shape. The Metorite Foreman is not a second connector (`metorite_forge.md` §13 row 13). It runs as one person and starts coding tools, and it reads no data of a company. The two share no credential and no user.

##### 3.8.15.1 The shape: one more connector kind

| # | Decision | Why |
|---|---|---|
| BC-D1 | **One program.** The program of §3.8.13 serves BC as one more connector kind, `business-central`. It keeps the installer, the Windows service, the setup page, the tray icon, the DPAPI stores, the link, the pairing and the signed update | §3.8.9 "Later" row: other local systems reuse the link and the setup screen. A second program doubles the signing and update path (LNK-5) |
| BC-D2 | **The kind flows through the existing fields.** A new setting `kind` (`tally` or `business-central`) replaces the constant `KIND` (`transport/link/protocol.py:27`). `pair_start` sends it (`transport/link/api.py:59`). The door checks it against `CONNECTOR_KINDS` (`acb_auth/connector_pairing.py:63`, `:316`). The pending record keeps it in `connector_kind`. The approval writes it to `provider_meta.connector.kind` (`connections/mcp.py:158`) | Each hop exists for Tally today. The value is new, the path is not |
| BC-D3 | **The console label.** The console shows the kind `business-central` as "Business Central (on-premises)". The row detail carries it as `connector_kind` | `_LINK_DETAIL_KEYS` (`routes/integrations_connections.py:526`) holds `machine`, `version` and `notice_accepted_at` only. The name `connector_kind` does not clash with the row field `kind` |
| BC-D4 | **One kind for each pairing, and one pairing for each install.** The setup page asks for the kind first. A change of kind unlinks first. The program keeps one link file (`windows/stores.py:126`, `LINK_FILE`) | The link runner serves one MCP app (`transport/link/runner.py:81`). One kind for each row keeps the grant, the label and the health plain |
| BC-D4a | **Amended by CONN-D4 and CONN-D5 (§3.8.16, 2026-12-08).** The BC kind also runs on macOS, with the sign-in mode `basic` only | One program for Windows and macOS (task 5626) |
| BC-D5 | **A machine with both Tally and BC.** The Tally kind stays on the TallyPrime machine, because Tally answers on loopback only (`settings.py:77-80`). The BC reader reaches the BC server over the office network. So the office installs the BC kind on a second Windows machine that reaches the BC port | One install with two profiles changes the controller, the runner and the stores. BC-Q9 asks for it only if a customer needs it |
| BC-D6 | **The poll body does not change.** The program of the BC kind sends the BC state in the field `tally` (`up` or `down`). The console picks the words from `connector_kind` | `check_poll` (`acb_auth/connector_link.py:348`) and `TALLY_STATES` (`:203`) accept `up` and `down` only. A new field is a change of both sides (§3.8.14). The field name is wrong for BC, but the meaning holds: the state of the local source |
| BC-D7 | **The code lives in a new package of the program.** `tally_bridge/bc/reader/` reads BC. `tally_bridge/bc/tools/` holds the MCP tools, and `bc/tools/guard.py` maps the BC errors to sentences. `tally_bridge/bc/credentials.py` holds the credential stores. `tally_bridge/setup/bc_routes.py` holds the BC routes of the setup page | Rule 3 of `apps/connectors/AGENTS.md` holds. `bc/reader/` imports only `settings`. `bc/tools/` imports `bc/reader/`, `settings` and `tools/base.py` (BC-D8). Neither imports the transport, the setup page, the Tally reader or `tools/common.py` |
| BC-D8 | **Kind-neutral tool helpers move once, to `tools/base.py`.** BC-OP-3 moves these names of `tools/common.py`: `READ_ONLY` (`:37`), `NONE_ALLOWED` (`:46`), `MAX_ANSWER_BYTES` (`:50`), `TOO_LARGE` (`:51`), `TEXT_LIMIT` (`:52`), `Refusal` (`:55`), `day` (`:66`), `day_range` (`:76`, the rule of `max_range_days`), `short` (`:87`), `iso` (`:98`), `answer` (`:102`), `refuse` (`:107`), `pick_company` (`:119`) and `CALL_CODE` (`:171`). It also moves `_BridgeMCP` (`tools/server.py:262`) and `_compact_schemas` (`:333`). The words of `NONE_ALLOWED` stop naming the bridge of Tally. `guarded` (`tools/common.py:136`) becomes `base.guarded`, which takes a map from an error class to a code and a sentence. `tools/common.py` keeps the Tally map and re-exports each moved name, so each Tally import still works. `bc/tools/guard.py` is a thin BC map over `base.guarded`. `tools/base.py` imports no reader | `tools/common.py` imports the Tally reader errors (`:25-32`). A copy of these helpers in `bc/tools/` is a second seam. Fence: `test_tally_bridge_fences.py` fails when `bc/tools/` defines `pick_company`, `day_range` or a `CALL_CODE` of its own, and when `tools/base.py` imports a reader |

**Shared files that the later slices touch.** The Tally lane owns the files of the program. Each BC slice names the file in its pull request and tells the Tally lane before the merge.

| File | Slice | The change |
|---|---|---|
| `apps/connectors/tally_bridge/tally_bridge/settings.py` | BC-OP-2 | New fields `kind`, `bc_enabled`, `bc_url`, `bc_instance`, `bc_auth`, `bc_tls`, `bc_cert_sha256` and `bc_mode`, with their checks. `validate` refuses `kind = business-central` while `bc_enabled` is off. The loopback check of `tally_url` (`:77-80`) stays for Tally |
| `apps/connectors/tally_bridge/tally_bridge/windows/stores.py` | BC-OP-2 | A new name `BC_FILE = "bc.bin"` beside `LINK_FILE` (`:126`). It reuses `DpapiBlobFile` (`:129`) |
| `apps/connectors/tally_bridge/tally_bridge/__main__.py`, `linkcli.py` | BC-OP-2 | The flag `--dev-bc-file` beside `--dev-link-file` (`__main__.py:83`). A BC store builder beside `link_store` (`linkcli.py:39`) |
| `apps/connectors/tally_bridge/pyproject.toml`, `uv.lock` | BC-OP-2 | New dependencies `pyspnego` and `truststore` |
| `pyproject.toml` (root), `uv.lock` (root) | BC-OP-2 | `pyspnego` and `truststore`, both by name in the `dev` group (`pyproject.toml:46-47`), so that CI runs the NTLM and TLS tests with no skip |
| `apps/connectors/tally_bridge/installer/tally_bridge.spec` | BC-OP-2 | Hidden imports of the two new packages, if PyInstaller needs them |
| `tests/unit/test_tally_bridge_fences.py` | BC-OP-2, BC-OP-3 | The rules of BC-D7 (BC-OP-2) and BC-D8 (BC-OP-3) |
| `apps/connectors/AGENTS.md`, `apps/connectors/tally_bridge/README.md` | BC-OP-2 | The folders of `bc/` |
| `apps/connectors/tally_bridge/tally_bridge/tools/common.py`, `tools/server.py` | BC-OP-3 | The move of BC-D8 |
| `packages/acb_auth/acb_auth/connector_pairing.py` | BC-OP-4a | `business-central` in `CONNECTOR_KINDS` (`:63`). A new `bc_connector_allowed(org)` beside `link_connector_allowed` (`:223`), the one reader of `BC_CONNECTOR_ORGS` |
| A new migration in `infra/postgres/` | BC-OP-4a | `DROP CONSTRAINT IF EXISTS connector_pairing_connector_kind_known`, then `ADD CONSTRAINT` with `('tally', 'business-central')` (`582_connector_pairing.sql:104-105`). Expand only (R6). The number is the highest on `main` plus one, taken at build time (R1). The highest is 651 on 2026-12-08. The slice also regenerates `infra/postgres/schema.generated.sql` |
| `apps/services/gateway/gateway/outbound_guard.py` | BC-OP-4a | Gate site 1. `client_for` (`:614`) raises `OutboundRefused` for a `link` row of the kind `business-central` when `bc_connector_allowed` is false, beside the check of `link_connector_allowed` (`:636`) |
| `apps/services/orchestrator/orchestrator/_maf_mcp.py` | BC-OP-4a | `McpServer` (`:298`) gets `connector_kind`, so `client_for` can read the kind. `StoredServer.connector` (`connections/mcp.py:317`) already holds it |
| `apps/services/orchestrator/orchestrator/_tool_injection.py` | BC-OP-4a | `_maf_servers` (`:8871-8894`) is the one place that builds an `McpServer`. It copies `srv.connector.get("kind")` into `connector_kind`. A missed copy leaves the kind empty, and `client_for` then fails open on the chat path. `outbound_guard` gets one helper that reads the kind from either shape (`McpServer.connector_kind` or `StoredServer.connector["kind"]`) |
| `apps/services/gateway/gateway/connections/mcp.py` | BC-OP-4a | Gate site 2: `_link_pass` (`:1438`, the run read) drops a `business-central` row of an org off the flag, beside `:1456`. Gate site 3: `_link_meta_pass` (`:1509`, the meta read of the Studio catalog) does the same, beside `:1529`. `LINK_SOURCE_DOWN` (`:1253`) stays the one code. A later word fix: the docstring of `_link_code` (`:1258-1260`) says "Tally up" |
| `apps/services/gateway/gateway/routes/integrations_connectors.py` | BC-OP-4a | Gate site 4: the lookup (`_lookup_in`, after `find_pending` at `:179`) and the approve (`_approve_in`, after `find_pending` at `:259`) refuse a `business-central` record for an org off the flag. `require_link_connectors` (`:90`) stays the gate of `LINK_CONNECTOR_ORGS` |
| `apps/services/gateway/gateway/routes/integrations_connections.py` | BC-OP-4a | `connector_kind` in `_LINK_DETAIL_KEYS` (`:526`) |
| `packages/acb_common/acb_common/flag_registry.py`, `env_guard.py` | BC-OP-4a | The flag `BC_CONNECTOR_ORGS`, beside `LINK_CONNECTOR_ORGS` (`flag_registry.py:1461`, `env_guard.py:291`) |
| `workbench/control_plane/src/app/integrations/lib/connectorPairing.ts` | BC-OP-4a | `suggestName` (`:240`) gives `bc-<machine>` for the BC kind |
| `workbench/control_plane/src/app/integrations/components/ConnectorPairModal.tsx` | BC-OP-4a | The label of the kind (`:270`). No "Tally release" fact (`:272`) and the placeholder "Office Business Central" (`:310`) for the BC kind |
| `workbench/control_plane/src/app/integrations/lib/connectorLink.ts` | BC-OP-4a | The source-down line (`:46`) follows the kind |
| `apps/connectors/tally_bridge/tally_bridge/transport/link/protocol.py`, `transport/link/api.py` | CONN-2 (task 5628) | The kind comes from the settings (BC-D2), through the plug-in registry of §3.8.16 |
| `apps/connectors/tally_bridge/tally_bridge/linkcli.py` | CONN-2 (task 5628) | `link_controller` (`:158`) takes the state check of the plug-in, not `reader.is_up` |
| `apps/connectors/tally_bridge/tally_bridge/__main__.py` | CONN-2 (task 5628) | `_serve` (`:525`) builds the reader and the MCP app of the plug-in of the kind. Today it builds `TallyClient` only (`:555`) |
| `apps/connectors/tally_bridge/tally_bridge/transport/address.py` | CONN-2 (task 5628) | `build_address_app` (`:44`) takes the MCP app of the plug-in |
| `apps/connectors/tally_bridge/tally_bridge/setup/routes.py`, `setup/static/setup.html`, `setup.js`, `setup.css` | BC-OP-4b | The kind step, and the mount of `setup/bc_routes.py` beside the routes at `:97-107` |
| `apps/connectors/tally_bridge/tally_bridge/plugins/` | BC-OP-4b | The BC factories in `plugins/factories.py` (§3.8.16.2). CONN-2 adds the catalog row of BC. The `build_mcp` of BC is `bc.tools.build_bc_server`. BC-OP-4b adds no test of the kind outside the registry |
| `apps/connectors/tally_bridge/tally_bridge/tray/status.py` | CONN-2 (task 5628) | The words of `TALLY_CLOSED` (`:36`) follow the plug-in |

##### 3.8.15.2 The reader contract (BC-OP-2)

**The two URL forms.** The reader sends GET only. It reads API v2.0 first, and OData V4 only where API v2.0 has no entity, or on a server with no API v2.0.

| Form | URL | Microsoft page |
|---|---|---|
| API v2.0 | `<scheme>://<server>:<port>/<instance>/api/v2.0/companies(<id>)/<entity>` | "Endpoints for the APIs for Dynamics 365 Business Central On-Premises and Online" |
| OData V4 | `<scheme>://<server>:<port>/<instance>/ODataV4/Company('<name>')/<service name>` | "Publish a Web Service in Business Central" (the on-premises root `https://<Host>:<ODataPort>/<ServerInstance>/ODataV4`) |

- The company name in an OData V4 URL doubles each single quote, and the reader encodes the URL path. No tool input reaches a URL as raw text.
- Each string literal in a `$filter` doubles each `'`, and the reader then URL-encodes the whole query value. So `O'Brien & Co` goes as `'O''Brien & Co'`, and its `&` cannot start a second query key.
- The default port is 7048 ("Enabling APIs for Microsoft Dynamics 365 Business Central"). The setup page offers it, and the admin can change it.

**The settings of the reader.**

| Setting | Value | The check |
|---|---|---|
| `bc_url` | A scheme, a host and a port only, such as `https://bc01.office.lan:7048` | No path, no query and no user part. `http` only to a loopback or private address, and only with `bc_tls = plain`. A global address needs `https` |
| `bc_instance` | The server instance, such as `BC230` | Letters, digits, `-` and `_` only, 1 to 64 characters |
| `bc_auth` | `basic` or `windows` | §3.8.15.3 |
| `bc_tls` | `verify`, `pin` or `plain` | §3.8.15.3. `pin` needs `bc_cert_sha256` |
| `bc_mode` | `api` or `odata` | The first connect sets it (§3.8.15.4) |

**Paging.** The reader asks for `$top=<cap + 1>` and sends `Prefer: odata.maxpagesize=100`. It follows `@odata.nextLink` until it has `cap + 1` rows, or after 10 pages. It answers `cap` rows at most, with `"more": true` when it saw one row past the cap. The cap is `max_rows` (200, `settings.py:46`). The reader refuses a `nextLink` to another scheme, host, port or instance, and the call fails with `bc_unreadable`.

**The full scan (BC-FIX R1).** `bc_totals` and `bc_document_lines` read all rows with `api_scan`. It sends no `$top`, asks for 500 rows a page, and follows 100 pages at most. The deadline of the call does not grow. The scan is complete only when BC sends a page with no `@odata.nextLink`. No other tool has this limit. Fence: `test_bc_finance.py`.

- Microsoft: "Server-Driven Paging in OData Web Services". The default page size is 20,000 entities, and the `odata.maxpagesize` preference cannot be larger than `ODataServicesMaxPageSize`.

**Timeouts.** Each request gets 5 s to connect, 15 s to read, 5 s to write and 5 s to get a pooled connection. One tool call has a total deadline of `call_deadline_s` (25 s, `settings.py:44`). That fits the `deadline_s` of 30 s or less of a link request (§3.8.14).

**Retries.**

| Case | Try again? |
|---|---|
| A connect error or a connect timeout | Yes |
| 429 | Yes. The reader obeys `Retry-After` in seconds or as an HTTP date |
| 502, 503 and 504 | Yes. A 503 with `Retry-After` obeys it |
| 400, 401, 403, 404 and 405 | Never |
| A read timeout, a TLS error, a refused certificate pin, any other status | Never |

- At most 2 tries again, so 3 requests in all.
- The waits are 0.5 s and then 1 s, each times a random factor from 0.8 to 1.2.
- A wait from `Retry-After` replaces the computed wait.
- The reader tries again only when more than the wait and 6 seconds stay in the deadline. Else the call fails at once with the last error.

**The errors.** Each error becomes one plain sentence for the member, as the Tally tools do (`tools/common.py:136`, `guarded`). The log keeps the detail. Each code is the result code of the call log.

| Code | Cause | The member sees |
|---|---|---|
| `bc_down` | No connect, after the tries | "Business Central does not answer at <server>. Check that the Business Central server runs." |
| `bc_timeout` | The deadline passed | "Business Central did not answer in 25 seconds. Try again in a minute." |
| `bc_busy` | 429, 502, 503 or 504, after the tries | "Business Central is busy. Try again in a minute." |
| `bc_auth` | 401 | "Business Central refused the sign-in. An admin checks the user and the key in the program setup." |
| `bc_forbidden` | 403 | "The Business Central user of the program has no permission to read this." |
| `bc_service_off` | 405 | "The API or the OData services are off on the Business Central server. Its admin turns them on." |
| `bc_not_found` | 404 on a path that the reader knows. In `api` mode, a 404 on `companies` | "Business Central has no such page. Check the server instance name in the program setup." |
| `bc_page_missing` | 404 on an OData V4 service name | "The page <number> is not published as a web service in Business Central. Its admin publishes it." |
| `bc_tls` | A certificate that the machine does not trust, or a pin that does not match | "The certificate of the Business Central server is not trusted. An admin checks it in the program setup." |
| `refused` | A company that is not on the allow-list | The sentence of `pick_company` (`tools/common.py:119`) |
| `bc_unreadable` | An answer that does not parse, or a `nextLink` to another place | "Business Central sent an answer that the program cannot read." |

- Microsoft ("Enabling APIs for Microsoft Dynamics 365 Business Central"): an on-premises server with SOAP, OData or the API turned off answers 405. To confirm with the recorder (§3.8.15.8).

##### 3.8.15.3 Sign-in, the credential and TLS (BC-OP-2)

**The sign-in modes.**

| Mode | BC credential type | The wire | Decision |
|---|---|---|---|
| `basic` | `NavUserPassword` or `AccessControlService` | HTTP Basic: the BC user name, and the web service access key as the password. A BC password is the same wire | **The default** (BC-OP-BJ1, task 5793). The setting default is `basic`, and the setup page shows it first, as "BC user and key (recommended)". Bjain uses `NavUserPassword` (§3.8.15.11) |
| `windows` | `Windows` | Negotiate (Kerberos or NTLM) with a domain user and its password, through `pyspnego` | The second choice. It stays in the code and on the page. A saved `windows` value stays `windows` |

- **Microsoft facts (read 2026-12-08).** "Web services authentication" says that Microsoft deprecated access keys (Basic auth) in October 2022, and that BC online does not take them. The endpoint page for on-premises still names "Basic authentication. Username and web service access key as password" as the sign-in of the on-premises API. "Deprecated features in the application" names no removal of the key on-premises. So the build takes the key as supported on-premises. BC-Q2 asks which type Bjain uses.
- **Microsoft fact, to confirm.** The `UserName` (Digest) credential type serves OData only up to version 20. The program does not offer it.
- **Microsoft fact.** Basic auth fails with a user name or a password that holds a Unicode character. The setup page refuses such a value with a sentence.
- **The library for `windows`.** `pyspnego`. The bridge `pyproject.toml` pins no NTLM library today. A small `httpx.Auth` flow in `bc/reader/auth.py` runs the handshake on one kept connection. `httpx-ntlm` is not chosen, because it adds a second wrapper for one handshake.
- **No sign-in as the service's own account in this plan.** The installer installs the service with `--startup auto install` and names no account (`installer/tally_bridge.iss:29`). So `win32serviceutil.HandleCommandLine` (`windows/service.py:118`) installs it as LocalSystem, its default. On a domain, that is the computer account, which a BC user list rarely holds. BC-Q8 keeps it open.

**The credential.**

- The admin types it on the local setup page only (§3.8.13).
- `bc/credentials.py` follows the pattern of the link store (`transport/link/store.py`). It has a protocol (`:57`) and a memory store (`:65`). It also has a store over a `Blob` (`:81`, `:91`) and a dev file store (`:109`). It adds no new store family.
- On Windows, the blob store keeps it in `bc.bin`, a `DpapiBlobFile` at machine scope beside `link.bin`, in `%ProgramData%\TallyBridge`.
- A dev box uses the dev file store, with the flag `--dev-bc-file` and mode 600. The program logs "DEV ONLY" for it, as for the dev link file.
- The program never sends it to Metorite. It is not in `pair/start`, the poll, a reply, `provider_meta`, a log line, `status.json` or a tool answer.
- The setup page never shows it again. It shows "Saved" and the user name.
- Unlink keeps it, because it belongs to the BC server and not to the link. Uninstall deletes it.

**TLS.**

| Choice | What the reader does | Decision |
|---|---|---|
| `verify` | It checks the certificate against the Windows certificate store, through `truststore`. So a certificate of the office's own CA passes | The default |
| `pin` | The Test shows the SHA-256 fingerprint of the server certificate. The admin confirms it, and the program stores it. The reader then accepts only that leaf certificate. It checks the pin after the handshake and before the first byte of the request, so no credential reaches a wrong server | For a self-signed certificate |
| `plain` | It sends HTTP with no TLS | Only by an explicit choice, only to a loopback or private address. The page warns that the key crosses the office network in clear |

##### 3.8.15.4 Versions (BC-OP-2)

| Server | Mode | What works |
|---|---|---|
| BC 17 (2020 release wave 2) and later | `api` | Every tool of §3.8.15.5 |
| BC 14 to 16 | `odata` | Only the tools whose OData V4 page the admin published. Each other tool answers "This tool needs Business Central 17 or later." The reader does not read `api/v1.0`. That is a choice of this plan, to keep one API shape |
| NAV 2018 and older | None | The setup Test says "This server is not supported." |

- **Microsoft facts.** "Deprecated features in the application" says that 2020 release wave 2 brought API v2.0. "Version numbers in Business Central" says that 17 is the 2020 release wave 2 update.
- **The first connect.** The Test of the setup page, and the start of the service, read `api/v2.0/companies` with `$select=id,name,displayName,systemVersion`. A 200 sets `bc_mode = api` and gives the version from `systemVersion`. What `systemVersion` holds is to confirm with the recorder. A 404 or a 405 makes the reader read `ODataV4/Company`. A 200 there sets `bc_mode = odata`. Anything else is an error of §3.8.15.2.
- In `api` mode, a 404 on `companies` makes the reader detect the mode once more. A changed instance then shows at once.
- The reader cannot tell BC 14 from NAV 2018 by the API. So `odata` mode is best effort, and only a recorded fixture proves it.

##### 3.8.15.5 The read tools (BC-OP-3)

Each tool is read only (`READ_ONLY`), and has the prefix `bc_`. Each tool but `bc_companies` takes `company`, a name from the allow-list. With one allowed company, the input is optional, as in `pick_company`.

- A date is `YYYY-MM-DD`, and a range is 92 days at most (`max_range_days`, `settings.py:45`).
- A `query` is 100 characters at most and matches a name or a number.
- Each answer is compact JSON with `company`, `rows`, `count` and `more`.
- An amount is a decimal as text with its currency code, never a float.
- One answer is 20,000 bytes at most (`MAX_ANSWER_BYTES`). `tools/list` for all tools is 1,500 tokens at most (see "The budget of tools/list").

| Tool | Inputs | Reads | Filter | Rows | Output of each row |
|---|---|---|---|---|---|
| `bc_companies` | none | API `companies` | The allow-list | All allowed | `name`, `display_name`, and `open: true`. The answer also has `mode`, `bc_version` and `program_version` |
| `bc_customers` | `company`, `query`, `limit` (50 or fewer) | API `customers` | With `query`, two reads: `startswith(number,'<q>')`, then `contains(displayName,'<q>')` | `limit` | `number`, `name`, `balance_due`, `credit_limit`, `currency`, `blocked` |
| `bc_vendors` | `company`, `query`, `limit` | API `vendors` | As `bc_customers` | `limit` | `number`, `name`, `balance`, `currency`, `blocked` |
| `bc_items` | `company`, `query`, `limit` | API `items` | As `bc_customers` | `limit` | `number`, `name`, `inventory`, `unit_price`, `unit_cost`, `base_unit` |
| `bc_gl_entries` | `company`, `from_date` and `to_date`, or `document_no`. Optional: `accounts` (a list, 20 at most), `after` | API `generalLedgerEntries` | `postingDate` in the range, `documentNumber eq '<d>'`, and `accountNumber eq '<a>'` joined by `or` | 200 | `entry`, `date`, `document_type`, `document_no`, `account`, `description`, `debit`, `credit` |
| `bc_customer_ledger` | `company`, `customer`, `from_date`, `to_date`, `open_only`, `after` | OData V4 page 25 "Customer Ledger Entries" | `Customer_No`, `Posting_Date` in the range, and `Open eq true` | 200 | `entry`, `date`, `document_type`, `document_no`, `description`, `amount`, `remaining`, `due_date`, `open` |
| `bc_vendor_ledger` | `company`, `vendor`, `from_date`, `to_date`, `open_only`, `after` | OData V4 page 29 "Vendor Ledger Entries" | As `bc_customer_ledger`, with `Vendor_No` | 200 | As `bc_customer_ledger` |
| `bc_sales_documents` | `company`, `type` (`order`, `invoice` or `credit_memo`), and `from_date` with `to_date`, or `number`. Optional: `customer`, `after` | API `salesOrders`, `salesInvoices` or `salesCreditMemos` | The document date in the range, `number eq '<n>'`, and `customerNumber` | 200 | `number`, `date`, `customer_number`, `customer_name`, `status`, `amount_excl_tax`, `amount_incl_tax`, `currency`. An invoice adds `due_date` and `remaining` |
| `bc_vendor_documents` | `company`, `type` (`order`, `invoice` or `credit_memo`), and `from_date` with `to_date`, or `number`. Optional: `vendor`, `after` | API `purchaseOrders`, `purchaseInvoices` or `purchaseCreditMemos` | The document date in the range, `number eq '<n>'`, and `vendorNumber` | 200 | `number`, `date`, `vendor_number`, `vendor_name`, `status`, `amount_excl_tax`, `amount_incl_tax`, `currency` |
| `bc_balance_at_date` | `company`, `date`, `account` (optional) | API `trialBalances` | `dateFilter` at `<date>`, and `number eq '<a>'`. The operator, `eq` or `le`, is to confirm with the recorder | 200 | `account`, `name`, `account_type`, `balance_debit`, `balance_credit`. With no `account`, the rows are the trial balance at that date |
| `bc_document_lines` | `company`, `type` (`sales_order`, `sales_invoice`, `sales_credit_memo`, `purchase_order`, `purchase_invoice` or `purchase_credit_memo`), `number`, `after` | API: the document, then `<documents>(<id>)/<document>Lines` | `number eq '<n>'` | All lines | `line`, `line_type`, `number`, `description`, `quantity`, `unit`, `unit_price`, `discount`, `invoice_discount`, `amount_excl_tax`, `tax_code`, `tax_percent`, `tax_amount`, `amount_incl_tax`, `net_excl_tax`, `net_incl_tax`. The answer also has `status` and `currency` |
| `bc_totals` | `company`, `type` (the six types above, or `gl`), `from_date`, `to_date`, `party` (optional), `accounts` (only with `gl`) | The API entity of the type | The date in the range, the party, or the accounts | All rows, see "The totals" | Documents: `currency`, `documents`, `amount_excl_tax`, `amount_incl_tax`, `by_status`. G/L: `account`, `entries`, `debit`, `credit`, `net` |

- **Read in the API v2.0 list (2026-12-08), to confirm with the recorder.** The list of resource types holds `company`, `customer`, `vendor`, `item`, `generalLedgerEntry`, `itemLedgerEntry`, `trialBalance`, the sales and the vendor documents, and `agedAccountsReceivable`. It has no resource type for customer or vendor ledger entries. So those two tools read OData V4 pages. The entity set names, such as `trialBalances` and `agedAccountsReceivables`, come from a recorded `$metadata`.
- **`company.systemVersion`** is a field of the API v2.0 `company` resource. The version in `bc_companies` comes from it. What it holds is to confirm.
- **The two OData pages.** The admin publishes page 25 and page 29 in the BC "Web Services" page. The defaults of the service names are `CustomerLedgerEntries` and `VendorLedgerEntries`, and the setup page can change them. The Test lists a missing one. A tool then answers `bc_page_missing`. The page numbers and the field names (`Customer_No`, `Posting_Date`, `Open`, `Remaining_Amount`) are to confirm with a recorded `$metadata` (BC-Q5).
- **The balance at a date.** `trialBalances` gives `balanceAtDateDebit` and `balanceAtDateCredit` for the end of its `dateFilter`. Microsoft's example filters a range with `ge` and `le`. A wrong operator gives a wrong balance with no error, so BC-OP-3 takes the operator that the recorder proves. Microsoft's example shows these as formatted text, such as `"72,893.84"`. The reader parses them with the separators of a recorded answer. A value that does not parse gives `bc_unreadable`, never a wrong number. The format for each region of the BC user is to confirm (BC-Q1).
- **The document date.** A sales or vendor order filters on `orderDate`, an invoice on `invoiceDate`, and a credit memo on `creditMemoDate`.
- **Drafts and posted documents.** Each API document row names its `status`, so the chat can tell a draft from a posted document. Which states each list holds is to confirm with a recorded answer.
- **No tool takes a URL, a path or an OData filter as input.** The reader builds each filter from checked values.

**One document by its number (BC-FIX R1).** `number` and `document_no` need no dates. When a call gives both dates too, the range also applies. A call with no number and no whole range is refused. BC removes an order when it is fully invoiced, so such an order is there only as an invoice. To confirm with the recorder.

**The cut (BC-FIX R1).** An answer with `more: true` says why, and what to do next. An answer that is whole has none of these fields. Fence: `test_bc_finance.py`.

| Field | Meaning |
|---|---|
| `cut_by` | `size`: the rows did not fit in 20,000 bytes. `pages`: the reader stopped at 200 rows or at its page limit. `limit`: a list tool stopped at its own `limit`. `time`: a total passed the deadline |
| `kept` | The number of rows in this answer |
| `next_after` | The `after` of the next call, with the same other inputs. Only the tools with `after` give it |
| `hint` | One sentence with the next step |

**The cursor (BC-FIX R1).** Each range tool sorts by one key and continues with `gt` on that key.

- The key is `entryNumber` or `Entry_No` for entries, and `number` for documents. `bc_document_lines` reads every line, and the program sorts and cuts by `sequence`.
- The cursor is one field on purpose. Microsoft ("Using Filter Expressions in OData URIs") says that BC refuses an `or` over two fields. So a cursor on a date and a number is not possible.
- Two documents can have one number, such as a draft and a posted invoice. A cut never stands between two rows with one key.
- A row at the cursor in the next answer means that BC did not apply it. The call then fails with `bc_unreadable`, and the list never repeats in silence.
- Rows out of order mean that BC did not sort. The call then also fails with `bc_unreadable`, because a cut would lose rows in silence. Two entry numbers compare as numbers.
- Document numbers compare inside one series: the numbers that differ in digits alone, such as `SO-0009` and `SO-0010`. The collation of the database decides the order of two series, and the program cannot check it.
- One number on more rows than one answer holds has no cursor. The answer then has `next_after: null` and a `hint`.
- `$orderby` and `gt` on `number` are to confirm with the recorder. Microsoft shows `gt` on a number field only.

**The totals (BC-FIX R1).** `bc_totals` reads all rows and adds in `Decimal`.

- `complete: true` means that BC sent its last page. Only then does the answer hold sums.
- With `complete: false`, `rows` is empty. The answer has `rows_read`, `cut_by` (`pages` or `time`) and a `hint`. A part is never given as a total.
- A row with no amount, a row with no `id` or a row that comes twice gives `bc_unreadable`.
- Each document currency has its own row. A blank currency code is the local currency. When BC does not give that code, a `note` says that two rows can be one currency.
- The main amounts count each status, drafts and canceled documents too. `by_status` splits each row. The chat can then say which documents it counted.
- `net` of a G/L account is debit minus credit. An account with no entry in the range has `entries: 0`, and a `note` names it. BC posts nothing to a heading or total account, so its zero is not an answer.
- A `party` with no document gives a `note`: the input is a number, not a name.
- `date_field` names the BC date of the range. An invoice counts by `invoiceDate`, and a G/L entry by `postingDate`. So the two can differ at the end of a month.
- A total of invoices does not subtract the credit memos. They are a type of their own.
- One call sends 100 requests at most, one after the other. The limit of 60 calls a minute does not limit scans that run at the same time.

**The lines (BC-FIX R1).** `amount_excl_tax` is the line amount before the invoice discount. `net_excl_tax` and `net_incl_tax` are after all discounts (Microsoft, `netAmount`). So a sum of the lines uses the net fields. A line that comes twice gives `bc_unreadable`.

**The query of a list tool (task 7240).** BC refuses an `or` over two fields, so `bc_customers`, `bc_vendors` and `bc_items` read two times. The rows of the number come first. A row that both reads find comes one time. `limit` holds for the sum, and `more` is true when a read or the sum is cut. A text of more than 20 characters is longer than a number, so it reads the names only. That a real BC accepts both filters is to confirm with the recorder, which sends a query to each tool. Fence: `test_a_query_finds_a_number_and_a_name_with_no_or_over_two_fields`. The fake server of the tests refuses such an `or` too.

**A wrong or blank input (BC-FIX R1).** Both could turn a read of one customer into a read of all, so both are refused.

- Each schema says `additionalProperties: false`. Metorite then refuses an input name that the schema does not have, and the program refuses it too. Without that line, both drop the name in silence.
- The Tally tools have the same line since task 7279. Only `status` and `bc_companies` have no input, so a wrong name there is dropped and can lose no filter. Fence: `test_a_wrong_input_name_is_refused_before_any_read`.
- A text input with nothing in it is refused. A blank `company` and an empty `query` count as not given.
- An empty list in `accounts` is refused too.
- Metorite refuses the call before the program sees it. The model then gets a short error with no input name, and it must read the schema again. Only a direct call gets the list of right names.
- Fence: `test_a_wrong_input_name_is_refused_and_never_widens_a_read`, `test_metorite_refuses_a_name_that_the_schema_does_not_have` and `test_a_blank_input_never_means_all`.

**GST and TDS (BC-FIX R1).** The API v2.0 pages of Microsoft for the six line types, read on 2026-12-29, hold `taxCode`, `taxPercent`, `totalTaxAmount` and `amountIncludingTax`. They hold no field for GST (CGST, SGST, IGST), TDS or TCS. The document pages hold none either.

- The tools give the tax fields as BC gives them, and they name no GST and no TDS amount.
- If the India version puts its GST into `totalTaxAmount` is not known. It is to confirm with the recorder. Until then, `amount_incl_tax` can be without GST.
- A posted document posts its GST and its TDS to G/L accounts. `bc_gl_entries` with `document_no` shows those entries, and `bc_totals` with `gl` adds the tax accounts for a range.
- OData V4 pages 25 and 29 hold no GST or TDS field that this plan knows. A tax page needs a web service that the BC admin publishes, and that is a later slice.

**The budget of tools/list (BC-FIX R1).** All schemas of the twelve tools cost 1,500 tokens at most, with the count of the orchestrator. The old limit was 5,000 bytes.

- The reason: Metorite shows the tools of a server directly only with 12 tools or fewer and 1,500 tokens or fewer (`agent_architecture.md` items 23 and 24). Above that, the model sees loaders and 80 characters of each description.
- Metorite puts the connector name before each tool name, and the name counts. The limit holds for the longest name, 50 characters.
- The schema leaves out the defaults. `accounts` takes the place of the old input `account` of `bc_gl_entries`. A direct call, and a run that holds the old schema, can still send `account`, and it filters. Under the new schema, Metorite refuses it. Fence: `test_the_old_account_input_still_filters`.
- Each description says in its first 80 characters which question the tool answers. A list tool names `bc_totals` there.
- An input with a clear name has no description. A wrong date gets a sentence with the right form, and a cut answer says how to go on.
- A thirteenth tool ends the direct view. So a new question goes into a tool that exists.
- Fence: `test_metorite_shows_the_tools_directly` in `test_bc_tools.py`.

##### 3.8.15.6 The Connectors type (BC-OP-4a and BC-OP-4b)

**The interaction.** The BC admin at the customer installs the program and opens its setup page. The admin picks "Business Central (on-premises)", types the server details, and presses **Test connection**. The page then shows the BC version and the companies. The admin picks the companies and pairs. The Metorite admin then approves the code in Admin, Integrations, and sees "Business Central (on-premises)" as the kind.

**The steps of the setup page for BC.** The page keeps the guard of §3.8.13: `127.0.0.1` only, the setup key, and the `Origin` check (`setup/guard.py`).

1. **The kind.** TallyPrime or Business Central (on-premises). The page shows this step only when `bc_enabled` is on.
2. **The server.** The server name, the port (default 7048), the server instance, and the TLS choice. An empty port saves as 7048. While the port is empty or 7048, the page says "7048 is the usual port of Business Central. Ask your Business Central admin to confirm it." Bjain confirmed port 1095 on 10 Dec 2026 (§3.8.15.11). No default changes. Fence: `test_bc_setup.py` (the `bj1` cases).
3. **The sign-in.** `basic` is the default: the BC user name and the web service access key. `windows` is the second choice: the domain user (`DOMAIN\user`) and its password.
4. **Test connection.** The page shows the mode, the BC version, the companies, and each missing OData page. With an untrusted certificate, it shows the fingerprint and offers `pin`.
5. **The companies.** The admin picks the companies that the tools may read. The page picks none by default.
6. **Pair.** The steps of §3.8.4, with the kind `business-central`.
7. **Confirm the company name** of the Metorite org (rule j), then **Done**.

**The admin page in Metorite.**

- The approval screen shows the kind as "Business Central (on-premises)". It shows no "Tally release" fact.
- The name suggestion is `bc-<machine>`, and the label placeholder is "Office Business Central".
- The row line for `link_source_down` says "Business Central does not answer from OFFICE-PC." The other lines of §3.8.6 stay.
- **The health.** The program checks BC with a read of `companies` and `$top=1`, with the 5 s limit of `_tally_state` (`transport/link/runner.py:202-204`). It keeps the result for 30 s, so each poll does not load the BC server. A wrong key reads as `down`, and the setup page and the local log say why.

##### 3.8.15.7 Flags

| Side | Gate | Default | What it stops | Fence (R7) |
|---|---|---|---|---|
| Metorite | `LINK_CONNECTOR_ORGS` (existing) | Empty | The door, the approve, the client pick and the run read, for every kind (rule i) | `test_connector_pairing.py`, `test_connector_link_door.py` (existing) |
| Metorite | `BC_CONNECTOR_ORGS` (new, a comma list of org ids or `*`) | Empty | The four gate sites of §3.8.15.1 (BC-OP-4a rows). The lookup and the approve of a `business-central` record answer 404. The run read and the meta read drop a `business-central` row. `client_for` raises `OutboundRefused` for it | `test_connector_pairing.py` (BC cases), `test_connector_link_transport.py` (BC cases), `test_flag_registry.py` (existing) |
| The program | `bc_enabled` (setting, env `TALLY_BRIDGE_BC_ENABLED`) | Off | The setup page offers no BC kind, and `Settings.validate` refuses `kind = business-central` | `test_bc_settings.py` (BC-OP-2, the `validate` rule), `test_bc_setup.py` (BC-OP-4b, the page) |

- **A refused lookup or approve.** It answers 404, as an org off `LINK_CONNECTOR_ORGS` gets. It calls no `record_miss`, so it adds no wrong code to the lockout of the org. It keeps the pending record, which ends at its 10 minutes.
- **What `BC_CONNECTOR_ORGS` is.** It is a product gate for an honest program. The program declares its own kind in `pair/start`, and nothing proves that kind. The security gate stays rule i (`LINK_CONNECTOR_ORGS`) and the admin's approval of the code.
- The pairing start still accepts the kind for every caller. The start comes before the tenant is known, and its record holds no tenant data (rule h).
- The program gate `bc_enabled` guards against a wrong click. It is not a security gate.
- **The flip.** A flip of `BC_CONNECTOR_ORGS` or `LINK_CONNECTOR_ORGS` on production is an `enforcement-flip`. A merge does not flip it. The flip follows CLAUDE.md §3a and D243.6, with the flag, the box and the evidence on the task. It waits for each of these:
  1. The owner answers LNK-Q2. `DATA_NOTICE_VERSION` is still `lnk-q2-draft` (`acb_auth/connector_pairing.py:59`).
  2. The board closes §3.8.12 row (k) and row (l).
  3. The recorded suite of BC-OP-5 passes on a recording from a real BC.
  4. The first install at Bjain is done, and its setup Test passes.
  5. An ask to the owner on the task, under CLAUDE.md §3a rule 3. The flip reaches a live org and a third party.

##### 3.8.15.8 The test plan

**The gap.** No Windows host is free for BcContainerHelper, which needs Windows containers. aroh-dev-1 is Linux. So CI never talks to a real BC.

**What a person must do.** On a Windows machine with a BC container, or on Bjain's test server, a person runs the recorder of BC-OP-5. It sends a fixed list of GET requests and writes each scrubbed answer to `fixtures/bc/recorded/RECORDED_SCRUBBED_<id>.json`. The person runs it once for `basic` and once for `windows`, and also against a server with the API off. Sahil or the BC admin of Bjain runs it, with Ishaan on the call. This needs a person and is not AGENT-SAFE.

**The facts that the recorder captures.** Each one stays "to confirm" until a recorded answer shows it.

| Fact | The recorder request | Why it matters |
|---|---|---|
| The entity set names `trialBalances` and `agedAccountsReceivables` | `GET api/v2.0/$metadata` | A wrong name gives 404 for each call |
| The operator of `trialBalances.dateFilter`: `eq` or `le` | The same account and date with `eq`, then with `le`, beside the balance on the BC screen | A wrong operator gives a wrong balance in silence |
| The format of the `trialBalances` amount strings | A `trialBalances` read | The parse of §3.8.15.5 |
| What `company.systemVersion` holds | A `companies` read | The version of `bc_companies` and the mode detect |
| No `customerLedgerEntries` or `vendorLedgerEntries` in API v2.0. API v2.0 has `generalLedgerEntries` and `itemLedgerEntries` | `GET api/v2.0/$metadata` | The two ledger tools read OData V4 pages 25 and 29 |
| Page 25 and page 29, their service names and their fields | `GET ODataV4/$metadata` | The two ledger tools |
| `$orderby` and `gt` on a document number and on an entry number | The list calls with `after` (BC-FIX R1) | The cursor of the range tools |
| What `totalTaxAmount` of a line holds with the India version | A `bc_document_lines` read, beside the document on the BC screen | The words on GST of §3.8.15.5 |
| A server with the API off answers 405 | Any API path, on a server with `ApiServicesEnabled` off | The code `bc_service_off` |
| The `UserName` (Digest) type serves OData only up to version 20 | None. The setup page offers no such mode | The list of modes of §3.8.15.3 |

**CI.**

- A fake BC server on `127.0.0.1` in the tests (BC-OP-2). It serves the API v2.0 and OData V4 paths and `@odata.nextLink` paging. It answers 401 for a wrong key, 405 with the API off, and 429 with `Retry-After`. It also runs an NTLM handshake. The NTLM acceptor of `pyspnego` on Linux is to confirm (BC-Q10). If it cannot accept, the fake replays a recorded handshake.
- A replay mode serves the recorded fixtures (BC-OP-5).
- A fixture that we wrote by hand has SYNTHETIC in its file name (`apps/connectors/AGENTS.md` rule 5). A SYNTHETIC match never counts as a pass of a recorded case.

##### 3.8.15.9 The slices

Each slice is AGENT-SAFE to build. The flag flip waits for the conditions of §3.8.15.7. The order is BC-OP-2, BC-OP-3, BC-OP-4a, CONN-2 (task 5628, §3.8.16), BC-OP-4b, then BC-OP-5 (Ishaan, 2026-12-08, amended by task 5626). BC-OP-2 brings the fake BC server and the SYNTHETIC fixtures, because the reader tests need them. BC-OP-5 adds the recorder, the replay and the recorded suite.

| Slice | Task | Tier | Scope | Files | Done when | Fences | Flag |
|---|---|---|---|---|---|---|---|
| BC-OP-1 | 5604 | LOW | This section | `integrations_console.md`, `INDEX.md` | The spec audit passes the seven points of `work_plan.md` §1 | `ste-lint.mjs` | None |
| BC-OP-2 | 5605 | HIGH | The reader: URLs, paging, timeouts, retries, errors, the mode detect, the sign-in modes, TLS and the credential stores. The `bc_enabled` rule of `validate`. The fake BC server and the SYNTHETIC fixtures | `tally_bridge/bc/reader/`, `tally_bridge/bc/credentials.py`, `tests/unit/bc_fake_server.py`, `apps/connectors/tally_bridge/fixtures/bc/`, the BC-OP-2 rows of the shared files | Each rule of §3.8.15.2 to §3.8.15.4 has a passing case against the fake. A pin that does not match sends no `Authorization` header. No log line, body or file outside `bc.bin` holds the key. A filter for the customer `O'Brien & Co` reaches the fake as `'O''Brien & Co'`, URL-encoded, and finds that row. `validate` refuses the BC kind while `bc_enabled` is off | `test_bc_fake_server.py`, `test_bc_reader.py`, `test_bc_reader_auth.py`, `test_bc_credentials.py`, `test_bc_settings.py`, `test_tally_bridge_fences.py` | `bc_enabled` |
| BC-OP-3 | 5606 | HIGH | The read tools of §3.8.15.5, and the move of BC-D8 | `tally_bridge/bc/tools/`, `tally_bridge/bc/tools/guard.py`, `tally_bridge/tools/base.py`, `tools/common.py`, `tools/server.py` | Each tool answers its shape against the fake. The tools refuse a company off the allow-list. `tools/list` is 5,000 bytes or less (a token budget since BC-FIX R1). Each Tally tool test still passes. The fence of BC-D8 fails on a `pick_company`, `day_range` or `CALL_CODE` in `bc/tools/` | `test_bc_tools.py`, `test_tally_bridge_tools.py`, `test_tally_bridge_fences.py` | `bc_enabled` |
| BC-OP-4a | 5607 | HIGH | The Metorite side: the migration, `CONNECTOR_KINDS`, the flag, the four gate sites and the console words | The BC-OP-4a rows of the shared files | The approve writes a `business-central` row for an org on `BC_CONNECTOR_ORGS`. An org off it, with a stored BC row, gets no BC row in the run read, none in the meta read, and `OutboundRefused` at `client_for`. An `McpServer` that `_maf_servers` builds from a BC `StoredServer` also gets `OutboundRefused` at `client_for` for such an org. A refused lookup or approve answers 404, calls no `record_miss` and keeps the record. The R8 suite proves that each value of `CONNECTOR_KINDS` passes the CHECK, and that an unknown kind fails. The console shows "Business Central (on-premises)". Captures in light and dark mode | `test_connector_pairing.py`, `test_connector_pairing_r8.py`, `test_connector_link_transport.py`, `test_connector_link_injection.py`, `test_connector_list.py`, `test_flag_registry.py`, the three vitest files | `BC_CONNECTOR_ORGS` |
| BC-OP-4b | 5609 | HIGH | The program side: the BC entry of the plug-in registry of CONN-2 (task 5628, §3.8.16), the setup kind step with Test connection, and `setup/bc_routes.py`. `_serve`, the pair kind and the tray words read the registry, which CONN-2 builds first. It starts after CONN-2 (task 5628) merges. The kind step hides each kind that `catalog.offered` does not hold on this system, so macOS shows no Tally (CONN-D4) | `tally_bridge/setup/bc_routes.py`, the BC-OP-4b rows of the shared files | A program with `kind = business-central` pairs against the fake link and sends that kind. Its poll sends the BC state in `tally`. The setup steps of §3.8.15.6 pass against the fake BC. No setup answer holds the key | `test_bc_setup.py`, `test_tally_bridge_link.py`, `test_tally_bridge_tray.py`, `test_tally_bridge_fences.py` | `bc_enabled` |
| BC-OP-5 | 5608 | STANDARD | The recorder, its scrub and its replay, and the recorded suite. It captures each fact of §3.8.15.8 | `apps/connectors/tally_bridge/recorder/record_bc.py`, `apps/connectors/tally_bridge/fixtures/bc/recorded/` | The recorder writes scrubbed files, and its scrub check finds no address, phone or mail. The replay serves a recorded file through the fake. Each BC tool answers its shape against each recorded fixture, and the suite skips with a reason while none exists | `test_bc_fixtures.py`, `test_bc_recorded.py` | None |
| BC-OP-BJ1 | 5793 | HIGH | Bjain's defaults: `basic` stays the default mode and shows first, as "(recommended)". An empty port saves as 7048, and the page asks the admin to confirm 7048 | `setup/static/setup.html`, `setup/static/setup.js`, `tests/unit/test_bc_setup.py` | The key mode is the first option and the setting default. A saved `windows` stays `windows`. An empty port saves 7048. The note shows for an empty port and for 7048 | `test_bc_setup.py` (the `bj1` cases) | `bc_enabled` |
| BC-OP-BJ2 | 5794 | STANDARD | The installer, the service and the BC reader tests on the GitHub image `windows-2022` (Windows Server 2022, Bjain's machine) | `.github/workflows/tally-bridge-windows.yml` | A green run on `windows-2022` installs the build, starts the service, reads `/health`, and passes `test_bc_*.py` | The workflow itself | None |
| BC-OP-BJ3 | 5795 | LOW | Bjain's answers and the open points in §3.8.15.11 | This file | §3.8.15.11 lists each answer and each open point | None (docs) | None |
| BC-FIX R1 | 7227 | HIGH | One document by its number, `bc_totals`, `bc_document_lines`, the cursor, the cut reason and the list of accounts | `tally_bridge/bc/`, `tools/base.py`, `recorder/`, the fake, this file | A day with 500 orders gives the exact sum with `complete: true`. A number gives one row. A cut list with `after` gives each row once. Each request is a GET | `test_bc_finance.py`, `test_bc_tools.py`, `test_bc_fixtures.py` | `bc_enabled` |
| BC-OP-BJ4 | 5907 | LOW | Bjain's OData port is 1095. The default stays 7048 | `tests/unit/test_bc_settings.py`, `tests/unit/test_bc_setup.py`, `tests/unit/test_bc_reader.py`, this file | The settings, the setup save and the reader work on port 1095. The note hides for 1095 | The `test_bjain_port_1095_*` cases | None |

**The go-live walk (task 7229).** A connector goes live for a customer only after a walk on production passes. A person asks 5 real questions in chat. The customer or a named person checks each figure in the books program. Each figure must be equal, or the chat must say that its figure is a part, and why. The checklist is on task 5610. **Advisory.** `evals/bc_finance` (its README) asks 20 such questions against invented books before the walk.

**The daily count of answers (task 7239).** The box counts each call of a local connector by one word: whole, cut, a failure kind, or other. It is off unless `CONNECTOR_HEALTH_ORGS` names the org. It keeps no text. A day with no count reads "not measured", never zero. `not_connected` counts each agent run that left a connector out, and it also needs `CONNECTED_SYSTEMS_ORGS`. A connector that attached from memory (`MCP_LINK_LAZY_ORGS`) counts there when its late connect fails, once for each run. That count does not need `CONNECTED_SYSTEMS_ORGS` (task 7327, `test_connector_health_lazy.py`). The sender and the console block come after the usage work of task 7054. Fence: `tests/unit/test_connector_health.py`.

**The verification commands of each slice.** Each slice runs its named files, at `-n 2` at most, and pr-check runs the rest.

The commands of BC-OP-2.

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_bc_fake_server.py tests/unit/test_bc_reader.py tests/unit/test_bc_reader_auth.py tests/unit/test_bc_credentials.py tests/unit/test_bc_settings.py tests/unit/test_tally_bridge_fences.py
timeout 300 uv run ruff check apps/connectors/tally_bridge tests/unit/test_bc_*.py
```

The commands of BC-OP-3.

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_bc_tools.py tests/unit/test_tally_bridge_tools.py tests/unit/test_tally_bridge_reports.py tests/unit/test_tally_bridge_fences.py
timeout 300 uv run ruff check apps/connectors/tally_bridge tests/unit/test_bc_*.py
```

The commands of BC-OP-4a.

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_connector_pairing.py tests/unit/test_connector_link_transport.py tests/unit/test_connector_link_injection.py tests/unit/test_connector_list.py tests/unit/test_flag_registry.py
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -n 2 tests/unit/test_connector_pairing_r8.py
timeout 300 uv run ruff check apps/services/gateway packages/acb_auth packages/acb_common apps/services/orchestrator/orchestrator/_maf_mcp.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations/lib/connectorPairing.test.ts src/app/integrations/lib/connectorLink.test.ts src/app/integrations/components/ConnectorPairModal.test.tsx
```

The commands of BC-OP-4b.

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_bc_setup.py tests/unit/test_tally_bridge_link.py tests/unit/test_tally_bridge_tray.py tests/unit/test_tally_bridge_fences.py
timeout 300 uv run ruff check apps/connectors/tally_bridge tests/unit/test_bc_*.py
```

The commands of BC-FIX R1.

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_bc_finance.py tests/unit/test_bc_tools.py tests/unit/test_bc_reader.py tests/unit/test_bc_fixtures.py tests/unit/test_bc_recorded.py tests/unit/test_tally_bridge_tools.py tests/unit/test_tally_bridge_fences.py
timeout 300 uv run ruff check apps/connectors/tally_bridge tests/unit/test_bc_*.py
```

The commands of BC-OP-5.

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_bc_fixtures.py tests/unit/test_bc_recorded.py
timeout 300 uv run ruff check apps/connectors/tally_bridge tests/unit/test_bc_*.py
```

**The ladder (D211).** Rung BC-1: at Bjain, a member asks the chat for the balance of a customer, and the answer equals the customer card in BC. It needs BC-OP-2 to BC-OP-5, a recorded fixture, and the flip of both org flags for Bjain's org (§3.8.15.7). Its demo task is 5610.

##### 3.8.15.10 Rules that bind BC too

Each rule of §3.8.7 (a to k) binds the BC kind as written. These bind it as well. This section does not copy them.

- The data notice (LNK-Q2) and the row of §3.8.2 on accounting data and model vendors (the D126 note). The books of Bjain leave the machine only as tool answers.
- The frame and the session mark of rule d, and the refusal for a run with no member (rule c, LNK-Q7).
- "Only these people" (rule g, §3.8.8 and §3.9).
- The setup page guard, and DPAPI at machine scope (§3.8.13).
- The wire format, the 401 rule and the backoff of the poll (§3.8.14).
- The open rows of §3.8.12, chiefly row (k) and row (l), which gate rung 2 for every kind.

##### 3.8.15.11 Bjain's answers (2026-12-09, BC-OP-BJ3, task 5795)

Bjain's IT team answered through Sahil on 2026-12-09. Task 5603, comment `2b10c742`, holds the text.

| Question | Answer | What the build does |
|---|---|---|
| BC-Q1, the version | **BC 25** (2024 release wave 1), on-premises | `api` mode. The first connect still tries API v2.0 first, then OData V4 (§3.8.15.4) |
| BC-Q2, the credential type | **`NavUserPassword`** (user name and password). Windows sign-in is not used | `basic` is the default mode (BC-OP-BJ1, task 5793). `windows` stays as the second choice |
| BC-Q3, the services and the port | **OData is on.** The port is **1095**. Bjain confirmed it on 10 Dec 2026. Ishaan relayed it on task 5603, and task 5907 records it | The default stays 7048, the Microsoft default. The admin of Bjain types 1095 and the page hides the port note. `test_bc_setup.py`, `test_bc_settings.py` and `test_bc_reader.py` pin it by the name `test_bjain_port_1095_*` (BC-OP-BJ4, task 5907) |
| BC-Q6, the machine | **Windows Server 2022.** It stays on, and it reaches the BC server | CI proves the installer, the service and the BC reader on the `windows-2022` image (BC-OP-BJ2, task 5794) |
| The network | The BC server answers **only inside the office network**. No VPN and no internet route | The local connector is the only route. It makes outbound calls only (§3.8.15.1) |

**Still open with Bjain.**

1. The company names (BC-Q4). The admin of Bjain picks them on the setup page, and the page picks none by default.
2. Question 6 of Ishaan's list to Bjain. Task 5603 holds its text and its answer when it comes.

**Still open for the demo (task 5610).** The demo needs four more things. They are the code-signing certificate, the install on Bjain's server, and a recorded fixture from a real BC (BC-OP-5, BC-Q7). The fourth is Vijay's flip of `BC_CONNECTOR_ORGS` after the conditions of §3.8.15.7.

##### 3.8.15.12 How a new version reaches the customer (BC-FIX R1, task 7227)

**A person installs it.** The program does not update itself today. `update/pinned.py` ships with no public key, and an empty key turns updates off. No code starts `UpdateChecker`, and its install step is a stub (LNK-5, task 3662).

1. A person starts the workflow `tally-bridge-installer` on `main`, with `publish=true` and the brand. It reads the version from `tally_bridge/__init__.py`.
2. A pull request sets the new pin in `deploy/gcp/connector_dist.json` for Aroh (CONN-11b, §3.8.16). The next release of the box then offers the new file on the pairing screen.
3. An administrator of the customer downloads the file and runs it on the machine that runs the connector. The build has no signature, so Windows shows a warning.
4. The installer stops the service, replaces the program, and starts the service. The settings, the BC key and the pairing stay in `%ProgramData%\TallyBridge`.
5. Check the version: `bc_companies` gives `program_version`, and it must be `0.2.0`.

The publish run, the release and each install on a customer machine need the yes of Ishaan first, each time. The new tools add no setting. `bc_enabled` stays the gate of the kind (§3.8.15.7), and an old program keeps its ten tools until the install.

#### 3.8.16 The Aroh Connector: one program, plug-ins, Windows and macOS (CONN, task 5626)

> **Status: 🔨 BUILDING (2026-12-09).** Ishaan's fleet builds it under D243. The parent task is 5626. CONN-1 (PR 4050), CONN-2 (PR 4060), CONN-3a (PR 4057), CONN-3b (PR 4053), CONN-3c (PR 4067), CONN-3d (PR 4109) and CONN-4 (PR 4058) are built. CONN-5 and CONN-6 are not built.

> **Verified against code** on 2026-12-08 at `origin/main` `5ff367dd25`. Each code anchor below was read at that commit. The setting `kind` does not exist at that commit. BC-OP-2 (PR 4036, task 5605) adds it, and CONN-2 starts after that merge.

**The ask.** On 2026-12-08 Ishaan asked for one connector program that people install on a Mac and on Windows. Ishaan tests macOS, and Vijay tests Windows.

**Scope.** The program of §3.8.13 gets one shown name, one seam for its connector kinds, and a macOS build. It stays outbound only and read only, and the credentials stay on the device. A cloud system does not use it, because it connects by OAuth.

**Non-goals.**

- No second program, no fork of the bridge and no second installer job. The Metorite Foreman is a separate program for another job (`metorite_forge.md` §13 row 13). The two share no credential and no user.
- No rename of the Python package `tally_bridge`. A rename changes each file that two live lanes edit.
- No rename of the Windows service, the Inno Setup `AppId`, the tray mutex or the data folder `TallyBridge`. A rename breaks an installed copy and the update path of LNK-5. Only the shown name and the file name of the installer change (CONN-D1).
- No Tally on macOS in this release (CONN-D4).
- No signed build. Signing waits for the person steps of §3.8.16.7.
- No signed update on macOS. `update/pinned.py` ships empty, so the update check is off. The install step of `update/check.py` is a Windows stub. A macOS update path is later work.
- No keep-awake on macOS. Keep-awake keeps TallyPrime reachable (§3.8.13), and macOS has no Tally.
- No SAP plug-in. SAP is a later plug-in through the same seam.
- No Linux build and no Intel Mac build.

##### 3.8.16.1 Decisions

| # | Decision | Why |
|---|---|---|
| CONN-D1 | **The name.** The program shows `<product name> Connector`: "Aroh Connector" for the brand `aroh`, and "Metorite Connector" for `metorite`. A new function `connector_name()` in `tally_bridge/brand.py` is the one home of the word. The installer files take the name: `<Brand>ConnectorSetup-<version>.exe` and `<Brand>Connector-<version>-arm64.pkg` | The brand layer exists (AROH-3d, task 4272). One program serves more than Tally, so a Tally name misleads |
| CONN-D2 | **The plug-in seam, in two parts.** `tally_bridge/plugins/catalog.py` is a pure table: the kind, the label, the systems and the closed words of each plug-in. It imports nothing of the program. `tally_bridge/plugins/factories.py` holds the factories: the state check of the local source and the MCP app of each kind. Only the entry point (`__main__.py`) imports `factories.py`, and each factory imports its reader and tools inside its body. `_serve`, `link_controller`, `build_address_app`, the pair kind and the tray words read the plug-in of `settings.kind` | One table keeps one kind for each install (BC-D2, BC-D4) with no `if` on the kind at each site. The split stops an import cycle: `settings.py` checks the kind against the catalog, and the tools import `settings` |
| CONN-D3 | **The import rules.** `plugins/catalog.py` imports nothing of the program. `settings.py` and each reader import `plugins.catalog` at most, and never `plugins.factories` or a tools module. `plugins/` imports no transport and no setup page. The fences of BC-D7 and BC-D8 stay as they are | Rule 3 of `apps/connectors/AGENTS.md` |
| CONN-D4 | **The macOS matrix.** Business Central runs on Windows and on macOS. Tally runs on Windows only. On macOS the catalog does not offer Tally, and the setup page hides it. This amends BC-D4 and BC-D5, which plan BC on a Windows machine only | TallyPrime is a Windows program. Port 9000 of Tally has no password, so `Settings.validate` keeps `tally_url` on loopback (`settings.py:77-80`). A Mac that reads a Tally on the LAN breaks that rule |
| CONN-D5 | **Business Central on macOS.** The sign-in mode is `basic` only. The `windows` mode (SSPI, Kerberos and NTLM through `pyspnego`) stays on Windows. TLS `verify` uses the system trust store through `truststore`, which reads the macOS Keychain trust settings. The BC credential is `bc.bin`, through the same blob class as on Windows, with the protector of CONN-D7. CONN-3a owns the `--macos` branch of `linkcli.bc_store`. CONN-2 owns the rule of `Settings.validate` that refuses `bc_auth = windows` on macOS. BC-OP-2 owns the dependencies `truststore` and `pyspnego`, and they do not change | A Mac in an office domain is rare, and Kerberos on macOS needs a ticket from the person. `basic` with a web service key works on each BC server |
| CONN-D6 | **macOS runs as the user, not as a service.** A LaunchAgent starts `serve --macos` at login for the person who installed it, and restarts it after a crash. The data, the logs and the status file are in `~/Library/Application Support/<connector name>/`, and the folder has mode 700. The Windows-only parts are not used on macOS: `serve_until` (the Windows service), `windows/acl.py` (the Tally folder check) and `windows/system.py` (`KeepAwake` and the sign-in task) | A Mac is a personal machine in this release. A LaunchDaemon runs as root, and the program needs no root right |
| CONN-D7 | **macOS keeps its key in the login Keychain.** A `KeychainProtector` implements the `Protector` interface (`windows/dpapi.py:32`). It encrypts each store file with AES-256-GCM. The 32-byte key lives in the login Keychain, service `com.<brand>.connector`, account `store-key`, through the `keyring` package. CONN-3a moves `Protector`, `ProtectError` and the three store classes (`DpapiSecretStore` `:68`, `DpapiKeyProvider` `:106`, `DpapiBlobFile` `:129`) to a neutral module `tally_bridge/protected.py`, with new names and with re-exports in `windows/`. So the store classes stay the one home of the file formats | DPAPI does not exist on macOS. A key on a command line shows in `ps`, so the program never passes it to `/usr/bin/security`. A `macos/` package that imports `windows/` reads as a Windows dependency |
| CONN-D8 | **The macOS package.** One app bundle `<connector name>.app` holds the command line, the server and the menu-bar program. `LSUIElement` is true, so the app shows no Dock icon. An unsigned `.pkg` installs it in `/Applications`. Its `postinstall` runs `apply-macos` as the console user, never as root. `apply-macos` writes the LaunchAgent and opens the setup page once | A `.pkg` can run the step after the install. A `.dmg` needs the person to drag the app and then start it |
| CONN-D9 | **The menu-bar icon.** A new `run_tray_macos` in `tray/` shows the three states of `tray/status.py` through the `pystray` macOS back end. A click runs `setup-link --macos --url-file` as the same user, with no consent prompt, because the user owns the data folder. Then it opens the address. `Tray`, `title`, `LABELS` and the status file do not change. `run_tray` and `elevated_launch` stay Windows only. A second LaunchAgent, `com.<brand>.connector.menubar`, starts the menu-bar program at login. `apply-macos` and `uninstall-macos` write and remove it through a function of CONN-3c. The entry file is `installer/macos/menubar_entry.py` (CONN-3b). CONN-3d: with no command, the entry starts `tray --macos`. A file lock allows one icon. A double-clicked icon runs setup through `tally_bridge`, the program that made the Keychain item | `run_tray` uses a named mutex through `kernel32`, and `elevated_launch` uses the `runas` verb. Neither exists on macOS |
| CONN-D10 | **arm64 first.** The CI job builds on `macos-15`, an Apple silicon runner. GitHub retired the macOS 14 runners on 2026-11-02 (actions/runner-images issue 13518) | The testers use Apple silicon |
| CONN-D11 | **One CI job.** The job of task 5221 (`.github/workflows/tally-bridge-installer.yml`) builds both installers. It writes a `.sha256` file for each and one `SHA256SUMS.txt`. The artifacts are private and stay 7 days | A second workflow forks the build path |

##### 3.8.16.2 The plug-in record (CONN-2)

| Field | Part | Tally | Business Central |
|---|---|---|---|
| `kind` | catalog | `tally` | `business-central` |
| `label` | catalog | "TallyPrime" | "Business Central (on-premises)" |
| `systems` | catalog | `windows` | `windows`, `macos` |
| `closed_words` | catalog | "TallyPrime is closed" | "Business Central does not answer" |
| `source(settings)` | factories | `TallyClient` | The BC reader of BC-OP-2 |
| `build_mcp(source, live, copy)` | factories | `tools/server.py` `build_read_server` | `bc.tools.build_bc_server` (BC-OP-3) |

- `catalog.get(kind, system)` returns the record, or raises one plain error for an unknown kind or a kind that this system does not offer.
- `catalog.offered(system)` returns the kinds that the setup page shows.
- `Settings.validate` refuses a kind that `catalog.offered` does not hold on this system. CONN-2 owns this check. BC-OP-2 owns the checks of `_check_bc`, and its rule that refuses `business-central` while `bc_enabled` is off stays.
- CONN-2 registers Tally, and the catalog row of BC. BC-OP-4b (task 5609) adds the BC factories. The catalog holds one row for each kind.

##### 3.8.16.3 The commands (CONN-3a)

| Command | Windows | macOS |
|---|---|---|
| The product stores | `--windows` (exists) | `--macos` (new) |
| The machine steps after the install | `apply-windows` (exists) | `apply-macos` (new): the LaunchAgent, then the setup page once |
| Undo every change | `uninstall-windows` (exists) | `uninstall-macos` (new): `launchctl bootout`, the plist, the Keychain item and the data folder |

CONN-3a adds these to `__main__.py` with the modules that they call. CONN-2 changes `_serve` only. The two slices edit separate functions of `__main__.py`, and the later merge takes `main` first.

##### 3.8.16.4 Files of each slice

| Slice | Files |
|---|---|
| CONN-2 | New `tally_bridge/plugins/` (`catalog.py`, `factories.py`). Changed: `__main__.py` (`_serve`), `linkcli.py` (`link_controller`), `transport/address.py` (the MCP app of the plug-in), `transport/link/protocol.py` and `transport/link/api.py` (the kind from the settings), `settings.py` (the offered check), `tray/status.py` and `tray/app.py` (the closed words), `brand.py` (`connector_name`). Tests: `test_connector_plugins.py` (new), `test_tally_bridge_fences.py`, `test_brand_backend.py`, `test_tally_bridge_link.py`, `test_tally_bridge_tray.py` |
| CONN-3a | New `tally_bridge/protected.py` (the move of CONN-D7, with re-exports in `windows/dpapi.py` and `windows/stores.py`). New `tally_bridge/macos/` (`stores.py`, `keychain.py`, `launchagent.py`). `__main__.py` (the three macOS commands and the `--macos` branch of the stores). `linkcli.py` (the `--macos` branch of `link_store` and `bc_store`, not `link_controller`). BC-OP-2 (PR 4036) changes the same `uv.lock` and merges first, so CONN-3a merges `main` and locks again. `pyproject.toml` and `uv.lock` of the bridge: every macOS dependency (`keyring`, `pystray`, `pillow` and the PyObjC parts, each on `sys_platform == 'darwin'`). Test: `test_connector_macos.py` (new) |
| CONN-3b | New `installer/macos/` (`connector_macos.spec`, `build_macos.sh`, `scripts/postinstall`, `uninstall.sh`, the entry files). Test: `test_connector_macos_package.py` (new) |
| CONN-3c | `tray/app.py` (`run_tray_macos`), `installer/macos/menubar_entry.py` (CONN-3b makes the file), the menu-bar LaunchAgent in `macos/launchagent.py`. Test: `test_tally_bridge_tray.py`, `test_connector_macos.py` |
| CONN-4 | `.github/workflows/tally-bridge-installer.yml`, `installer/build.ps1` and `installer/tally_bridge.iss` (`OutputBaseFilename` only, from an ISCC define `/DSetupBase=<Brand>ConnectorSetup` that `build.ps1` passes from its `-Brand`), `README.md`, `CHECK.md`, `SETUP_GUIDE.md`. As built: also `installer/smoke.ps1` and `tally-bridge-windows.yml` (the new file name), and `build_macos.sh` with `connector_macos.spec` (`-l`, the `LINK_URL` default of CONN-7c). Tests: `test_tally_bridge_installer.py`, `test_connector_macos_package.py` |
| CONN-5 | New `apps/connectors/tally_bridge/TESTING-<system>.md`, one page for `windows` and one for `macos`. Links from `README.md` and `CHECK.md`. Test: `test_connector_testing_docs.py` (new) |

**Shared files.** After the hand-over of §3.8.15.1, CONN-2 owns the kind sites in `__main__.py` (`_serve`), `linkcli.py`, `transport/address.py`, `transport/link/` and `tray/status.py`. BC-OP-4b owns `setup/routes.py`, the setup static files and `setup/bc_routes.py`, and it hides the kinds that `catalog.offered` does not hold. The Tally lane (ishaan-tally) and the BC lane (ishaan-bc) still edit `__main__.py`, `settings.py`, `tray/` and the two `pyproject.toml` files for their own work. Each CONN pull request that edits one of them writes a line in `~/lanes/ishaan-orch.reports` and a comment on task 5626 before the merge. CONN-2 does not edit `tools/base.py`, `tools/common.py`, `tools/server.py` or `bc/` before BC-OP-3 (PR 4038) merges.

##### 3.8.16.5 Fences (R7)

| Rule | Fence |
|---|---|
| `__main__.py` and `linkcli.py` do not compare `kind` to a text value, and import `plugins` but not `bc` | `test_tally_bridge_fences.py` (CONN-2) |
| `plugins/catalog.py` imports nothing of the program. `settings.py` and each reader do not import `plugins.factories` or a tools module. `plugins/` imports no transport and no setup page | `test_tally_bridge_fences.py` (CONN-2) |
| macOS does not offer Tally. An unknown kind is refused. `bc_auth = windows` is refused on macOS | `test_connector_plugins.py` (CONN-2) |
| `connector_name()` gives "Aroh Connector" and "Metorite Connector" | `test_brand_backend.py` (CONN-2) |
| No store file on macOS holds the key or a plain secret. A wrong key fails with `ProtectError`. The data folder has mode 700 | `test_connector_macos.py` (CONN-3a) |
| The LaunchAgent plist holds no secret and starts `serve --macos` | `test_connector_macos.py` (CONN-3a) |
| The `--macos` path imports no `tally_bridge.windows` module and no `win32` module, with `sys.platform` set to `darwin` | `test_connector_macos.py` (CONN-3a) |
| The menu-bar LaunchAgent starts the menu-bar entry at login, and `uninstall-macos` removes it | `test_connector_macos.py` (CONN-3c) |
| The app name and the package name in `installer/macos/` equal `PRODUCT_NAMES` of `brand.py` plus " Connector", the same rule as `connector_name()` | `test_connector_macos_package.py` (CONN-3b) |
| `postinstall` runs `apply-macos` as the console user, not as root. `LSUIElement` is true | `test_connector_macos_package.py` (CONN-3b) |
| The installer workflow has a `windows-latest` job and a `macos-15` job, a `.sha256` step in each, and `SHA256SUMS.txt`. The file names are `<Brand>ConnectorSetup-<version>.exe` and `<Brand>Connector-<version>-arm64.pkg`. `test_box_runner_routing.py` only refuses a `self-hosted` or `metorite-box` runner, so it does not prove this | `test_tally_bridge_installer.py` (CONN-4) |
| Each file name, command and menu path in the two TESTING files exists in the code or the workflow | `test_connector_testing_docs.py` (CONN-5) |

##### 3.8.16.6 The test kit (CONN-5, CONN-6)

- The two `TESTING-<system>.md` pages tell a tester how to download the build, how to pass SmartScreen or Gatekeeper, how to pair, how to do the three-number check, and how to remove the program.
- The pairing uses the short code that the program shows, and an admin approval in Admin → Integrations → Connectors. Nobody posts a code or a credential on a task.
- Vijay tests Windows on-premises, with Tally or Business Central. Ishaan tests macOS with Business Central and `basic`.
- A BC test needs BC-OP-4a (task 5607) and BC-OP-4b (task 5609) merged and released, `bc_enabled` on the machine, and a BC server that the machine reaches. A Tally test needs only `LINK_CONNECTOR_ORGS`.
- A flip of `LINK_CONNECTOR_ORGS` or `BC_CONNECTOR_ORGS` for the test org follows CLAUDE.md §3a and D243.6, with the flag, the box and the evidence on the task. A flip for a customer org follows §3.8.15.7.

##### 3.8.16.7 Person steps

Only a person can do these. The comment of 2026-12-08 on task 5626 lists them. Until they are done, each build is unsigned and is for tests only.

1. Buy a Windows code-signing certificate (LNK-Q3).
2. Get an Apple Developer ID (an Application and an Installer certificate) and a notarization profile.

##### 3.8.16.8 The slices

| Slice | Task | Tier | Gate | Rung | Done when | Needs |
|---|---|---|---|---|---|---|
| CONN-1 ✅ PR 4050 | 5627 | LOW | AGENT-SAFE | CONN-R1 | This section passes the spec audit | None |
| CONN-2 ✅ PR 4060 | 5628 | HIGH | AGENT-SAFE | CONN-R1 | Each Tally test passes with `kind = tally` (`test_tally_bridge_*.py`). An unknown kind, and Tally on macOS, are refused with one plain sentence. The CONN-2 fences of §3.8.16.5 pass | CONN-1. BC-OP-2 (PR 4036) for `settings.kind` |
| CONN-3a | 5629 | HIGH | AGENT-SAFE | CONN-R1 | The cases of `test_connector_macos.py` pass on Linux with a fake Keychain and a fake `launchctl`. Each `windows` store test still passes after the move | CONN-1. BC-OP-2 (PR 4036), which adds `linkcli.bc_store` and `bc.bin` |
| CONN-3b | 5630 | STANDARD | AGENT-SAFE | CONN-R1 | The scripts pass `bash -n`. `test_connector_macos_package.py` passes | CONN-3a (the dependencies and the lock) |
| CONN-3c | 5637 | STANDARD | AGENT-SAFE | CONN-R1 | `run_tray_macos` shows each state with a fake icon, and a click runs `setup-link --macos` with no elevation | CONN-3a, and CONN-2 (both edit `tray/app.py`) |
| CONN-3d | 5758 | STANDARD | AGENT-SAFE | CONN-R1 | ✅ PR 4109. A double click starts the macOS icon and no second icon. `uninstall.sh -f` removes both LaunchAgents. `test_connector_macos_package.py` and `test_tally_bridge_tray.py` pass. A real Mac proves it in CONN-6 | CONN-3c |
| CONN-4 | 5631 | STANDARD | AGENT-SAFE | CONN-R1 | `test_tally_bridge_installer.py` passes. One dispatch on the branch makes the `.exe`, the `.pkg`, a `.sha256` for each and `SHA256SUMS.txt`, and `sha256sum -c` passes. The run link is on task 5626 | CONN-3b, CONN-3c |
| CONN-5 | 5632 | LOW | AGENT-SAFE | CONN-R1 | `test_connector_testing_docs.py` passes. ste-lint is clean | CONN-4 |
| CONN-6 | 5633 | HIGH | OWNER-GATE (person: the testers install and pair, and §3.8.16.7) | CONN-R1 | Each tester has the steps and the download link on the task, and no secret is on a task. Each tester reports the three numbers | CONN-5. For BC: BC-OP-4a and BC-OP-4b released, and the flags of §3.8.16.6 |

##### 3.8.16.9 The Metorite name (CONN-10)

On 2026-12-12 the owner asked: "for Metorite, call it the Metorite connector." A build with `brand: metorite` shows "Metorite Connector" in each place, and an Aroh build keeps "Aroh Connector". CONN-9 (PR 4184) and CONN-9b (PR 4190) made the Windows names follow the brand. CONN-10a removes the last hard-coded brand word in the build files.

| Slice | Task | Tier | Gate | Done when | Needs |
|---|---|---|---|---|---|
| CONN-10a | 6329 | LOW | AGENT-SAFE | The smoke script takes the window title from the setup file name. The installer dispatch takes `metorite` by default. A test fails when a Metorite name says Aroh. The console words come from `programName()` | CONN-9b |
| CONN-10b | 6330 | STANDARD | AGENT-SAFE | The Integrations page offers the download of the installer through `getLinkDownloadFlag` | CONN-10a |
| CONN-10c | 6331 | STANDARD | AGENT-SAFE | The Integrations search shows a Tally tile and a Business Central tile. The rail has an On-prem option | CONN-10a |

Fence: `test_a_metorite_build_says_metorite_in_each_name` in `tests/unit/test_tally_bridge_installer.py`.

**The verification commands.**

```bash
timeout 900 uv run pytest -n 2 tests/unit/test_connector_plugins.py tests/unit/test_connector_macos.py tests/unit/test_connector_macos_package.py tests/unit/test_tally_bridge_fences.py tests/unit/test_brand_backend.py
timeout 900 uv run pytest -n 2 tests/unit/test_tally_bridge_link.py tests/unit/test_tally_bridge_tray.py tests/unit/test_tally_bridge_installer.py tests/unit/test_connector_testing_docs.py
timeout 300 uv run ruff check apps/connectors/tally_bridge
cd apps/connectors/tally_bridge && timeout 300 uv lock --check
bash -n apps/connectors/tally_bridge/installer/macos/build_macos.sh
```

**The ladder (D211).** Rung CONN-R1: Ishaan installs the Aroh Connector on a Mac, and Vijay installs it on a Windows machine. Each pairs it, and each sees a correct answer in the chat. Its demo task is 5626.

##### 3.8.16.10 The download on both products (CONN-11, task 6371)

Ishaan asked on 2026-12-17: Tally connect must be live on both products. Aroh shows the Aroh brand, and its installer connects to Aroh. Metorite shows the Metorite brand, and its installer connects to Metorite. It is one program with two brands.

**What the audit found (2026-12-17).** `/connectors/download/installer` answers 404 on `mcp.metorite.com` and on `mcp.aroh.si`.

- On both boxes, `LINK_DOWNLOAD_ON` is off and `CONNECTOR_DIST_DIR` is empty. No folder holds `tally-bridge-setup.exe`. No release step places it.
- On Aroh, the whole edge answers 404. The edge template has no `AGENT_ACCESS_ENABLED`, no `REDIS_URL` and no `LINK_CONNECTOR_ORGS`. So the pairing fails too.
- The installer workflow takes `link_url` as a free input that defaults to Metorite. An Aroh build with the default pairs with Metorite.
- The workflow builds an unsigned installer and keeps it for 7 days. It publishes nothing to a box.

**The design.** Each brand has one build. It writes a record (`dist-windows.json` or `dist-macos.json`) with the brand, the link URL, the version, the SHA-256, the size, the commit and the run id.

A GitHub Release holds the file of each brand and version. One pin file for each box names the asset and its SHA-256. The placement step of the deploy downloads the asset and checks the SHA-256 and the brand. It writes the file as `tally-bridge-setup.exe` in the dist folder of the box.

The edge reads only its own env file, so `CONNECTOR_DIST_DIR` goes in the edge file. `LINK_DOWNLOAD_ON` goes in the gateway file and in the edge file.

| Slice | Task | Tier | Gate | Done when | Needs |
|---|---|---|---|---|---|
| CONN-11a | 6372 | STANDARD | AGENT-SAFE | The workflow takes `LINK_URL` from the brand, drops the free input and writes the record of each build. A test fails when the brand and the link URL disagree | CONN-10a |
| CONN-11b | 6373 | STANDARD | AGENT-SAFE (deploy-write) | A release asset for each brand, a pin file for each box and a placement script. `test_connector_dist_brand.py` fails on a wrong brand or a wrong SHA-256 | CONN-11a |
| CONN-11c | 6374 | HIGH | PRODUCTION ACT (deploy, env-write) | The Metorite box places the file and turns the download on. `curl -sI` answers 200 with the pinned size | CONN-11b, LNK-Q4 |
| CONN-11d | 6375 | HIGH | PRODUCTION ACT (deploy, secrets) | The Aroh edge starts with the deploy and its template holds the keys of the door. A fence test reads the template | Answers of Ishaan |
| CONN-11e | 6376 | STANDARD | PRODUCTION ACT (deploy) | The Aroh box places the file. `curl -sI` on `mcp.aroh.si` answers 200 | CONN-11b, CONN-11d |
| CONN-11f | 6377 | STANDARD | AGENT-SAFE (owner preview) | The door serves the pkg on `/connectors/download/installer-macos`. The button "Download for macOS" shows. A second flag, `LINK_DOWNLOAD_MACOS_ON`, gates the door route and the button, so the button never shows before the pkg is placed. **BUILT 2026-12-17, branch `conn11f-macos`, awaits owner preview** | CONN-11b |
| CONN-11g | 6758 | STANDARD | AGENT-SAFE | The code screen names the host of `LINK_URL`, and warns when it is not the host of the brand. The diagnostics hold the host only. A version that a pin publishes with another SHA-256 is refused. **BUILT 2026-12-29, branch `conn-6758`, not released** | CONN-11b |

**Fence (R7).** `tests/unit/test_connector_dist_brand.py`. It checks four things:
- the pin file of each box names the brand of that box,
- the link URL of each pin equals `https://` plus the `mcp_host` of the brand,
- the placement script refuses a pin of the wrong brand and a wrong SHA-256,
- the workflow derives `LINK_URL` from the brand.

**CONN-11d and CONN-11e as built (2026-12-17).** `tests/unit/test_aroh_edge_connector.py` is the fence.
- The edge file holds `AGENT_ACCESS_ENABLED=true`, `AGENT_EDGE_SIGNING_KEY`, `REDIS_URL`, `LINK_CONNECTOR_ORGS=*`, `CONNECTOR_DIST_DIR` and `LINK_DOWNLOAD_ON`. It holds no `GATEWAY_INTERNAL_TOKEN` (EA3-1).
- The gateway file holds the same signing key, `LINK_CONNECTOR_ORGS=*` and `LINK_DOWNLOAD_ON`. The pairing hashes the user code with that key on both sides.
- The render writes `LINK_DOWNLOAD_ON=true` only when the pin says `published`. So the button stays hidden while no file exists.
- Deploy step 4c places the file in `/opt/aroh/shared/connector-dist`. An unpublished pin is a skip. Each other refusal stops the deploy.
- The edge restarts right after the gateway, and its failure stops the deploy. The metadata key `aroh-edge-required=off` turns the stop off.
- A person runs `infra.sh secrets` once, to make the secret `agent-edge-signing-key`. Until then, each pairing refuses.

**CONN-11g as built (2026-12-29).** `tests/unit/test_tally_bridge_link_host.py` is the fence.
- A code works only on the server that gave it. The code screen, the `pair` command and the diagnostics name that host.
- The program holds no domain of ours (brief test 17). A host of a brand has the brand key as one label. A build also packs its exact host, and that host wins.
- **Limit of the warning.** A build with no packed default checks the label only. So it does NOT warn for a host such as `aroh.attacker.com`. A release build from the installer workflow packs a default, and it warns there when the shown brand is the build brand. When the `BRAND` setting differs from the build brand, the program checks the label only. The person must read the host on the screen.
- A long host wraps on the code card, so its end stays visible. A dot at the end of a host changes nothing.
- The warning never blocks. A test box uses another host.
- The version has one source, `tally_bridge/__init__.py`. It was 0.1.1 in this slice. BC-FIX R1 makes it 0.2.0.
- A pin names the published asset of one version. `dist-json` and `pin` refuse that version with another SHA-256. They compare one kind of file only. The pins hold the Windows `.exe`, so a macOS `.pkg` of that version still builds.
- The pins stay at 0.1.0. A later publish run makes the 0.1.1 asset and the new pin.

**Owner steps that stay with a person.**
- The code-signing certificate and the Apple identity (LNK-Q3). Until then the installer has no signature. Windows shows "Unknown publisher" and macOS asks for Open Anyway.
- The words of the data notice (LNK-Q2). They wait on Vijay for Metorite.
- LNK-Q4 for Metorite: the place that serves the door.
- No lane makes an IAM role or a service account key.

**The ladder (D211).** Rung CONN-R2: an admin on each product opens Integrations and downloads the installer of that brand. The admin installs it, pairs it and gets an answer in the chat. Its demo task is 6371. A walk on production with a real Tally pairing closes the rung (D265).

#### 3.8.17 Download and connect from the Integrations page (CONN-10b, CONN-10c)

The owner asked on 2026-12-12 for a download on the Integrations page, and for
a plain way to connect Tally. Tasks 6330 and 6331 build it. Task 6329 owns the
slice rows in §3.8.16.

**CONN-10b (task 6330).** `components/ConnectorDownloadButton.tsx` is the ONE
download button. The app bar, the pairing dialog and the guide draw it, with
the label "Download for Windows". The page reads `getLinkDownloadFlag` once.
The button shows when `linkOn` holds and `link_download` is true. The address
comes from `downloadUrl()`. No macOS button shows, because the edge serves
only `tally-bridge-setup.exe`. The route takes no sign-in. No public page links
to it, and it answers 404 while `LINK_DOWNLOAD_ON` is off. The installer has no signature
until LNK-Q3. Fences: `ConnectorPairModal.test.tsx`, `connectGuide.test.ts`
and `api.test.ts`.

**CONN-10c (task 6331).** Two shapes ride the gate of the guide entries:
`LINK_CONNECTOR_ORGS`, `CONNECT_GUIDE_ORGS` and `integrations:manage`.

1. **The tile.** Browse holds a card for Tally and for Business Central
   (on-premises), under the pill On-prem. A search for "Tally" or "Business
   Central" finds it. Connect opens `ConnectGuideModal`: download, install,
   then the code. Browse needs `INTEGRATIONS_CATALOG_ORGS` too.
2. **The rail.** The view On-prem sits after Connections. It lists the
   `link` rows through `ConnectionList`, with the computer name, and offers
   Connect for each kind. The anchor `integrations.onprem` of the shell
   manifest names the rail row. No new handler, job or palette is added.

Ishaan kept both shapes (2026-12-14, in chat).

**A failed read is not "off".** `getLinkConnectorsFlag` throws on a failed
read, and a 404 still reads as off. The Add menu then shows the row "Connect a
computer did not load". Before, the menu hid the entry with no word.
Fences: `onPrem.test.tsx`, `connectorMenu.test.ts`, `api.test.ts` and
`test_shell_manifests.py`.

### 3.9 Who can use an integration (task 3985, ACC-1 and ACC-2 MERGED, ACC-3 and ACC-3b BUILT)

> **Status:** ✅ **ACC-1 MERGED** (task 3987, #2889), dark behind `INTEGRATION_ACCESS_ORGS`. The flag flip waits for the owner preview.

> ✅ **ACC-2 MERGED** (task 3988, #2900, and the follow-on #2909), the console control of §3.9.5, dark behind the same flag.

> 🔨 **ACC-3 BUILT** (2026-11-27, task 3989, branch `mt-fbef9dab-my-integrations`), the backend only: `GET /auth/me/integrations` (§3.9.4), dark behind the same flag. Another member builds the People tab. Review fix 1 (2026-11-27): an API row follows the grant of the call route (§3.9.4).

> 🔨 **ACC-3b BUILT** (2026-12-05, task 4093), dark behind the same flag. The "My access" tab lists the integrations (§3.9.5), through the relay `GET /api/me/integrations`. Its chat parity row is debt of the wave P-5. The repair: a disabled MCP server shows no row now (§3.9.4).

> ACC-4 is a 📝 PLAN. The owner approved teams on 2026-11-26 (ACC-Q2), and ACC-Q4 in §10 is open.

This section holds the one rule of "who may use a connection". §3.8.8 and rule g of §3.8.7 use it.

**Five facts of ACC-1 that the design did not state:**

1. **The write casts the service.** `jsonb_build_object` takes any type. So on asyncpg the SQL of §3.9.2 fails with "could not determine data type of parameter $1". So the write binds `CAST(:svc AS text)`. The bare removal passes on asyncpg, and it keeps the same cast.
2. **A stale rule.** A rule can outlive its MCP server. `GET` lists it with `listed: false`, and `PUT` with `everyone` clears it. Any other mode on it gets 422.

   *Amended by INT-WALK-4 (task 5189).* `mcp.remove` deletes the rule of the server in the same transaction (`integration_access.forget_rule`). The key of a rule is the server name. So a rule that stayed would bind a new server of the same name. A rule from before this change still shows with `listed: false`. Fence: `tests/unit/test_integration_access_r8.py::test_5189_a_removed_server_takes_its_rule_and_org_b_keeps_its_own`.
3. **The API route.** Each API connection holds `grant = admin` today, so only a holder of `integrations:manage` reaches it. Such a member passes each rule. So a rule changes the API route only when a member grant exists. The R8 suite opens one to prove the route reads the narrowed access.
4. **The admin floor.** Both routes also take the `/admin` floor `require_admin_user` (`admin:members:read`). The `admin` role holds all three rights.
5. **The preview lists.** `granted` and `denied` stay the member's own grants and overrides. A rule shows on its row of `integrations`, with the source `integration-rule`.

#### 3.9.1 What exists

| Fact | Evidence |
|---|---|
| An MCP server reaches a run, and an API connection answers, only with `integrations:use:<service>`. An MCP server is `mcp-<name>` and an API connection is `api-<template>`. A built-in tool reads its credential with no such check (§3.9.2) | `executor._integration_authorizer`, `_maf_mcp.mcp_service`, `routes/api_connections.py` |
| Each check ends in `EffectiveAccess.has`, so a deny pattern in the resolved access stops each of them | `acb_auth/permissions.py` (`decide`) |
| The roles `admin`, `manager` and `member` hold `integrations:use:*`. `guest` does not | migrations 131, 179 and 200 |
| The only control is one switch for all integrations on one member page | `settings/members/[email]/page.tsx` |
| A shared session folds each member's access. The fold keeps every deny | `EffectiveAccess.intersect`, `resolve_session_access` |
| A run with no member gets no integration filter | `_integration_authorizer` returns `None` |

#### 3.9.2 The model

**Rule.** An organization may hold one access rule for each service. The rule only narrows. It never grants.

**The services, a closed list.** Any other service gets 422.

| Kind | Service name | Source |
|---|---|---|
| MCP server of the organization | `mcp-<name>` | `connections/mcp.py` (`mcp:<name>`) |
| API connection | `api-<template>` | `connections/api/template.py` (`TEMPLATE_ID_PATTERN`) |

**Not in scope.** The app connections have no rule: the CRM Zoho sync, mailboxes, WhatsApp and Google. No check of `integrations:use` gates their app screens (`routes/crm/import_zoho.py`, `routes/crm/stage_metadata.py`). ACC-Q4 asks about the app connections.

**Not on the list: the built-in agent connectors** (the keys of `_REGISTRY` in `acb_skills/integrations.py`, ACC-1 fix round 2). A tool reads such a credential through `credential()`. That function reads the process environment first, and it checks no access (`web_tools._serpapi_search`, for example). So a rule on `serpapi`, `litellm` or `smtp` would stop nothing, and the console would show a control that does nothing. The PUT answers 422 for each key. ACC-Q4 asks about them too.

| Mode | Who may use the service |
|---|---|
| No rule (everyone) | Each member whose roles and overrides allow it. This is today, and it is the default |
| Chosen people | A member on the list of email addresses |
| Chosen teams (ACC-Q2, approved) | A member of a listed `group:<slug>`, or on the list of addresses |
| Admins only | A member who holds `integrations:manage`. It is a chosen rule with an empty list |

The word `org` is not stored, because it is the same as no rule.

1. A member who holds `integrations:manage` passes each rule. So an admin cannot lock out every admin.
2. A member who fails a rule gets a deny of the exact permission `integrations:use:<service>` in the resolved access. So no check changes, and no second check exists.
3. A rule never gives a permission. A `guest` on the list still has no integration. A per-member deny still wins.
4. An exact allow override of one member does not pass a rule. The list is the one place.
5. A member who joins later is not on a list. So the rule holds for a new member.
6. A group change takes effect at the next resolve.
7. A rule that the code cannot read means admins only for that service.

**Storage.** The rules sit in `organization.settings` under `integration_access`, one key for each service:

```json
{"integration_access": {"mcp-tally": {"subjects": ["a@x.com"], "set_by": "b@x.com", "set_at": "..."}}}
```

This needs no table and no migration. `organization` has no row security, so each statement names the organization id of the session (R5). No other code writes this key.

**The write.** One statement sets the key, and it creates the parent object when none exists. A plain `jsonb_set` on a missing parent changes nothing and reports success.

```sql
UPDATE organization SET settings = jsonb_set(settings, '{integration_access}',
       COALESCE(settings->'integration_access', '{}'::jsonb) || jsonb_build_object(:svc, CAST(:rule AS jsonb)))
 WHERE id = CAST(:org AS uuid)
```

The route checks that one row changed, and it reads the rule back. A removal deletes the key.

**The read.** The read is a separate statement, and never a part of `_ACCESS_SQL`. A failure in `_ACCESS_SQL` removes all access, and it can mark the access tables as missing until a restart. The statement returns the raw JSON and the member's group slugs. It joins `org_group` with `g.organization_id = u.organization_id`, because `org_group` has row security since migration 776, and a role that bypasses RLS reads every company. `org_group_member` has the same row policy as `user_role`, so the group read agrees with the role read.

- One pure function parses the rules and narrows the access. It never raises, because an exception in the run authorizer means "no filter".
- A failed read refuses `integrations:use:*` to each member who holds no `integrations:manage`. It changes no other permission.
- `resolve_access`, `resolve_access_in_org` and the access preview of one member use the same function. The preview shows the source `integration-rule`, and it lists each ruled service.

**Group writes.** A group member write needs only `admin:members:manage` today, and a chat tool calls the same route. So the team mode has two more rules (`groups_sessions_authority.md` §1 and §5):

1. A member write to a group that a rule names also needs `admin:access:manage`.
2. Nobody can delete a group that a rule names.

`org_group` rows scope and never authorize today. A team here decides who keeps a service. It never gives a permission. The owner accepted this on task 3985 (2026-11-26).

#### 3.9.3 The sites that obey it

Each site below reads the resolved access, so the rule reaches it with no change. The R8 suite proves each row.

| Site | Effect of a refusal |
|---|---|
| Chat MCP injection (`_maf_servers`, `is_authorized`) | The server is not attached |
| Integration credentials of a run (`acb_skills.integrations.build_integrations`). **Stored rules only** (ACC-Q4): it reads the keys of `_REGISTRY`, and the PUT accepts no rule on one | For a rule that a row already holds: no credential, and the agent gets a warning |
| API connection calls (`routes/api_connections.py`) | 404, as for an unknown name |
| MCP tool list refresh and live read (`connections/mcp_tools._may_use`) | Refused |
| A shared session | The fold denies when one member fails the rule. The second limit below names the exception |
| A delegated run | It acts as the member of its parent |

**Limits, stated.**

- A run with no member gets no filter, and every server attaches. The stream path adds MCP servers to each run, and the batch path adds them on a named chat thread. LNK-Q7 and rule c of §3.8.7 own this gap for link connectors.
- An org-visible room expands to every member. So one restriction removes the service from each such room.
- A room that expands past 200 members gets no run (task 6173, `_MAX_PARTICIPANT_EXPANSION` in `acb_auth/access.py`). A failed read of the room members does not narrow. `resolve_session_access` then falls back to the access of the actor, so the actor's own rule still applies. The access of the other members does not.
- Replay redaction reads the denies of a rule too (task 6875, `groups_sessions_authority.md` §4), while `CHAT_REPLY_LABEL_ORGS` holds the org. With the flag off, a member that a rule refuses can still read the tool output of an earlier shared run. A member who was in the room at that run reads it again in both states.
- A key of `_REGISTRY`, such as `litellm` or `smtp`, takes no rule (§3.9.2). The resolver still narrows a rule that a row already holds, but a tool reads the credential with no check. `GET` shows such a rule with `listed: false`, and `PUT` with `everyone` clears it.
- A member purge takes the address off each rule, in the purge transaction (`members.purge_member_rows`, the admin door and the operator door). A rule that becomes empty stays, and it then means admins only, plus its teams. An org purge deletes the org row, and its rules go with it. No other path deletes an `app_user` row.
- A rule write, a member write to a group, a group delete and a member purge each lock the org row first. The rule write takes `FOR NO KEY UPDATE`, and the group writes take `FOR SHARE` (`_common.ORG_RULE_LOCKS`). So a rule check and its write never interleave with another of them.
- The room caps read allow overrides only (`routes/rooms.py`). So they do not name the rule as the cause.
- A rule controls use through the assistant and agents. It does not hide data that a sync already copied into Metorite, such as CRM records.
- A member-scoped connection (`scope_kind = 'member'`) has no rule. The `grant = admin` mark of an API connection (`api_connections.md` §2.3a) still applies on top.
- Tasks 2959 and 3351 are existing gaps, and this section does not close them.

**How fast.** The rule holds at the next run. The one gateway process holds the only access cache, and the orchestrator runs inside it. A write clears the cache. A run in flight keeps its access, and a retry keeps its credential names.

#### 3.9.4 Routes, audit and the flag

- `GET /admin/integration-access` lists each service of the closed list with its rule. `PUT /admin/integration-access/{service}` takes `{"mode": "everyone"|"chosen"|"admins", "groups": [], "people": []}`.
- Both need `integrations:manage` **and** `admin:access:manage`, because a rule is an access write.
- A group must exist in the organization, and a person must be a member of it. An unknown service, group or address, and the word `org`, get 422.
- Without either permission the answer is 403.
- Each write calls `record_admin_change` with the service, the mode and the subjects, and then `invalidate()` for all members.
- The flag `INTEGRATION_ACCESS_ORGS` is empty by default. For an organization off the flag, each route answers 404 and the console shows no control. The resolver applies a rule that exists, whatever the flag says. So a flag change never widens access.

**The self view (ACC-3).** `GET /auth/me/integrations` tells a member if they may use each integration, and why. `routes/admin/my_integrations.py` attaches it to `me_router`. It needs a signed-in member only, and no feature or admin right. It takes no parameter.

1. An organization off `INTEGRATION_ACCESS_ORGS` gets 404 before any session opens.
2. A caller with no address, or with access that is not active, gets 403.
3. `get_org_id` gives the organization. The member row is the caller's own `app_user` row, from `find_member` with the session's address. The route does not use `user.user_id`, because it is an identity id under `IDENTITY_CUTOVER`. No row gets 403.
4. A failed read of the closed list, of an API connection or of the rules gets 503. The route never sends a list with no reasons.

The answer is `{"services": [...], "source": "integration-rule"}`. Each row is exactly `{"service", "kind", "name", "allowed", "reason"}`, and the rows are in the order of `service`. `kind` is `mcp` or `api`, and `name` is the service without its prefix.

- The list is `closed_list` of `integration_access.py`, with `connected_only=True` (ACC-3b). A stored rule of a service off the list does not show.
- An MCP row shows for each MCP server of the list whose status is `connected`. The chat attaches no other row (`connections/mcp.py` `_read`). Its `allowed` is `user.access.has(integrations:use:<service>)`. It is the same resolver and the same cache that the chat's `_integration_authorizer` reads.
- An API row shows only when the call route can serve it. `API_CONNECTIONS_ORGS` must hold the organization, because each `/connections/api` route answers 404 when it does not. The organization must also hold the org-scope row of the template, with the status `connected` or `needs_reconnect`. The view reads the row with `api_connections.read_row` and `served`, the reads of the call route. So a template that the organization did not connect does not show.
- The `allowed` of an API row is `api_connections.granted` over the access of the session. It is the one grant of the call route: the use right, and then the grant mark of the row. The mark `grant = admin` asks for `integrations:manage` (D-API-3). So a plain member reads No on a connected API row today.
- The reason comes from `_common.member_rule_access`. It is the one step of roles, overrides and `narrow`, and the admin preview calls it too.
- When that step and `allowed` do not agree (the cache window of 60 seconds), `allowed` stays and the reason is `updating`. An API row compares `granted` over both accesses.
- A caller whose roles and allow overrides match no service of the closed list (a guest) gets `{"services": [], "source": ..., "blocked": "no-role"}`. The test reads the list before the API filter, so a guest is blocked also when no row is left. So a guest does not see the names of the MCP servers. A member with no row left gets `{"services": [], "source": ...}`.
- The answer never holds a mode, a team, a person, `set_by`, `set_at` or an address. That includes the caller's own team slugs.

| Allowed | Case | Reason |
|---|---|---|
| Yes | A rule names the service, and the member holds `integrations:manage` | `admin` |
| Yes | A rule names the service, and the member passes it | `on-rule` |
| Yes | No rule, and a role gives it | `role` |
| Yes | No rule, and an allow override gives it | `allowed-for-you` |
| No | The member row is not active | `inactive` |
| No | A rule refuses it, and the roles and overrides allow it | `rule` |
| No | The code cannot read the rules, and the roles and overrides allow it | `rules-unreadable` |
| No | A deny override | `denied-for-you` |
| No | No role gives it | `no-role` |
| No | An API row: the use right holds, and the grant mark of the row asks for `integrations:manage`, which the member does not hold | `admin-only` |
| No | An API row that the grant allows, whose template gained ops that the admin did not approve (API-10a-ui) | `operations-changed` |
| Either | The cache and a fresh read do not agree yet | `updating` |

A No row follows the order of `members._explain_ruled`. When the code cannot read the rules at all, a holder of `integrations:manage` sees `admin` on each row.

`admin-only` comes after each other No. The call route reads the use right first and the grant mark second. So an inactive row, a rule, an unreadable rule, a deny override or a missing role keeps its own reason. A member who is on the list of a rule, and who holds no `integrations:manage`, reads `admin-only`.

**Limits of a row, stated.** A disabled MCP server shows no row (ACC-3b), because the chat does not attach it. The console list of `GET /admin/integration-access` keeps it, so an admin can still set a rule on it. A `connected` MCP row can still fail at run time: a `link` row with no live machine, or an OAuth row with no token. A `needs_reconnect` API row shows, and its call answers 409. The scope of an agent and `MAF_MCP_ORGS` are also outside the answer. A template that gained ops is inside it (`operations-changed`), and a template that does not load gives no row.

#### 3.9.5 The screens and the chat

- **Console (slice b).** Each row of Connections gets "Who can use", with the three modes, a group picker and a people picker. A row with no rule says "Everyone".
  - **Built (ACC-2).** The control sits under each MCP row and each API connection of the organization that the `GET` lists. No other row gets one. The screen calls a group a "team".
  - A `GET` that answers 404 or 403 draws no control and no error. Another failure draws one line with "Try again".
  - On a cold load, the list keeps its skeleton until the `GET` answers or fails, so no row grows under the pointer. This holds only when a row can take a rule. The wait ends 2 seconds after the list arrives (`ACCESS_WAIT_MS`). A later answer then adds the controls.
  - A stored rule that no row control covers sits under the list, in "Other stored rules". This holds when no filter is on. A rule with `listed: false` offers only "Set to Everyone", behind a confirm. A listed one offers "Change".
  - With `readable: false`, a banner says that only members with `integrations:manage` can use each integration. Each row then shows "Admins only" as text, with no control, because no save can repair the value.
  - "Chosen" with no team and no person warns before the save, and the button reads "Save as admins only".
  - A refused save keeps each choice and shows the words of the gateway.
  - The open editor never replaces a rule that the admin did not see. With no choice yet, it follows a newer rule. After a choice, it shows "This rule changed", and Save stays off until "Reload the rule".
  - Each save and each "Set to Everyone" reads the rule first, and writes nothing if it changed. The `PUT` has no version check, so a write between that read and the `PUT` is still replaced.
  - A stopped save moves the focus to "Reload the rule", or to the line that says why.
  - Fences: `app/integrations/lib/whoCanUse.test.ts`, `app/integrations/lib/accessSave.test.ts`, `app/integrations/components/WhoCanUse.test.tsx` and `app/integrations/components/accessWiring.test.ts`.
- **My access (slice c).** The People app tab "My access" lists the integrations of the organization for the member, each with "Yes" or "No" and the reason. It never shows another member's name or list.
  - **Backend built (ACC-3).** The tab reads `GET /auth/me/integrations` (§3.9.4).
  - **Tab built (ACC-3b, task 4093).** The section "Integrations" sits at the end of `app/people/access/page.tsx`, and the page stays ungated. It reads the relay `app/api/me/integrations/route.ts`. Each row shows the name, Yes or No in the hues of `statusAccent.ts`, and the reason in member words.
  - A fixed line under the list says that a shared chat can still refuse an integration that shows Yes.
  - A 404 or a 403 draws no section and no error. Another failure draws one line with "Try again". An empty list, which a guest gets, draws one short line and no names.
  - **Chat built (ACC-3c, task 5235).** The people pack tool `people_my_integrations` sends `GET /auth/me/integrations` as the member of the run. It takes no argument. It gives each row with its name, Yes or No, and the reason in the member words of the tab, and the fixed line about a shared chat. A 404 gives one line, and a guest gets no names. The chat parity row is COVERED. Fence: `tests/unit/test_people_tools.py`.
  - Fences: `app/people/lib/myIntegrations.test.ts` and `app/api/me/integrations/route.test.ts`.
  - The tab lists an API connection only when the organization connected it, and only with `API_CONNECTIONS_ORGS` on. A plain member reads "No" on it with the reason `admin-only`, because each API connection holds `grant = admin` today.
  - The answer is the member's solo access, and never the access of a room or a session. A shared room can still refuse a "Yes". A room of more than 200 members gets no run, and a failed read of a room does not narrow. A delegated run acts as its parent, and a run with no member gets no filter. No field of the answer says these.
- **Chat (slice d).** An admin asks the assistant to change a rule, and a card confirms it. This waits for the owner decision of PAR-6b (task 3932).

---

### 3.10 The catalog console (INT-UX, task 4698)

> **Status: BUILT, dark (2026-12-01).** Folds task 4670 (the Salesforce card).
> **Flag:** `INTEGRATIONS_CATALOG_ORGS`, default empty.

**The flag.** The shell read answers `integrations_catalog` (`GET
/auth/me/shell`, lane gcp-int). A missing field reads as off. With the flag off,
the console of §3.1 to §3.5 draws as before. The owner approves the captures
before the flip (D145).

**The ask.** The owner, 2026-12-01, asked for an MCP plugins page where an admin
connects MCP servers. It has a menu card of the known servers, as the API keys
view has. The owner also asked for a better UI and UX of Integrations.

**What exists.** An admin adds an MCP server in the bare form of `AddMcpModal`
and types the URL by hand. Only the API keys view has cards. No search finds a
provider across the views.

**Not in this slice.** No gateway route and no BFF route. No read of the flag
outside the shell field. No change to a connect flow of an app. No Zoho MCP URL
with a key in it (§3.10.3).

#### 3.10.1 The views

> §3.12 (INT-SHAPE, 2026-12-23) replaces this table of views.

| View | Address | What it shows |
|---|---|---|
| Browse | `?view=browse`, home with the flag on | One search over each provider of the connector list (`rows` and `mcp_catalog`) and each installed plugin. Pills: All, Apps, MCP servers, APIs, Plugins |
| Connected | `?view=connections` | The Connections list of today, unchanged |
| MCP servers | `?view=mcp` | The org's MCP rows, then the catalog cards. "Custom MCP server" is last |
| API connections | `?view=apis` | The API cards (the `api:` rows) and the path to add another API |
| Plugins | `?view=plugins` | Unchanged |
| Keys | `?view=keys` | The API keys view of today. Its links keep working |
| Built-in skills, AI agents | as today | Unchanged |

With the flag on, `/integrations` with no query opens Browse. An address that
carries an ask or a connect return opens Connected. Those queries are
`mcp_connected`, `mcp_connect_error`, `api_pick`, `api_connected`,
`api_connect_error`, `add` and `do=add-mcp`. The GitHub return already sends
`view=connections`. So no return from a provider lands on Browse.

`viewHref` and `homeView` (`lib/views.ts`) take the flag. With the flag on,
`viewHref("connections")` writes `?view=connections`. Else the rail entry
Connected opens Browse. The shell job `review-integrations` changes its href to
`/integrations?view=connections`. Inside the console, a link of a row to the
bare `/integrations` also opens Connected.

**The shell job.** Edit `app_manifests/shell/integrations.json` and run
`uv run python scripts/gen_shell_manifests.py`, and update the two pinned rows
of `test_shell_manifests.py`. With the flag off, that address still opens
Connections.

#### 3.10.2 One card for one provider

- A card has the logo, the name, one line, a state chip and its ways.
- A provider with an app, an API and an MCP server shows ONE card with each way.
  Salesforce shows "Connect by MCP (the chat can use it)" and "Connect by API".
- The search matches the name, the aliases and the one line. "sfdc" and "sales
  force" find Salesforce.
- A card matches an `mcp` row when the server name of the row is a server name
  of one of its variants (§3.10.3). It matches an API row through `connector`.
- An `oauth` or `oauth_own_app` card reads Connected only when its row has
  `acts_as`. A `key` card reads Connected only after a Test that passed on this
  page. A row in `needs_reconnect` reads "Needs reconnect". Any other matched
  row reads "Added". An enabled row reads `connected` before any consent, so
  the status alone never says Connected.
- The logo comes from `ServiceLogo`. It moves from `ApiKeysView.tsx` to
  `components/ServiceLogo.tsx`, and both views import it. No second logo seam
  exists.

**Who sees what.** The three new views need `feature:integrations`, as the other
org views do. The org rows and every state chip need `admin:members:read`.
Without it, the views show the cards only. Each connect control needs
`integrations:manage` and a connections list that answered.

#### 3.10.3 The catalog data

The catalog is data in `connector_list.json`, under the key `mcp_catalog`. It is
the curated list of §3.7 rule 3, so no second registry exists. A connection still
lives in `integration_connections` (§3.2). `rows` keeps its meaning and its
readers.

| Field | Meaning |
|---|---|
| `id` | The server name that the add form fills in. It passes the MCP name rule |
| `label`, `line` | The name, and one sentence that says what an agent can do |
| `aliases` | Other words that the search matches |
| `domain` | The vendor domain, for the logo |
| `connector` | The id of the `rows` entry of the same provider, or empty |
| `signin` | `oauth` (the server registers the client), `oauth_own_app` (your company makes an app and pastes its ID and secret) or `key` (a header key) |
| `variants` | A list of `{id, label, url}`. The first one is the default |
| Server name | The first variant fills in the `id`. Each other variant fills in `<id>-<variant id>`. Each name passes the MCP name rule |
| `header` | `{name, hint}`, for `key` only |
| `note` | One sentence on what the customer turns on first, or empty |
| `docs_url` | The vendor page that names the URL |
| `checked` | The date that the URL was read on that page |

Each URL comes from the vendor's own current page. An entry that no vendor page
backs does not ship. A vendor that accepts only its own listed clients does not
ship either, because the connect would always fail.

**An address of each customer (task 7128).** The server of Odoo is at the address of the
customer's own Odoo plus `/mcp`. Such an entry has the field `own_address`:
`{label, placeholder, path, needs}`. Its variant has an empty `url`. The panel asks for the
address, takes its https host with no port and adds `path`. `needs` names the minimum version, and the
panel shows it again when no MCP server answers. An entry with a key inside its URL still
does not ship.

**What AI discovery offers (task 7128).** `POST /integrations/discover` returns no key that
`POST /integrations/custom` refuses. Both use `env_guard`. The labels of the other keys go in
`not_saved`, and the window names them. The prompt asks for the address too, because the
window can name only what the model lists. A service with no other key goes to `left_out`.
When no service is left, the answer is a 422 that names the MCP way. The window also shows `chat_use`, because no chat path reads a saved
custom API. Fences: `test_integrations_discover_routed.py`, `test_connector_list.py`,
`catalog.test.ts` and `catalogViews.test.tsx`.

**GitHub.** The GitHub MCP address is on `githubcopilot.com`. The AI vendor
fence (D90, `test_no_direct_ai_vendor_calls_web.py`) refuses that host in a web
file. So the catalog does not ship GitHub, and the custom server form takes it.
An entry needs the owner's decision on the fence.

**Zoho.** A generated Zoho MCP URL holds its key in the path. The registry keeps
a URL in `provider_meta` in clear (§7.2, IN-4), so the catalog does not ship that
URL. The fixed endpoints of Zoho Projects ship.

#### 3.10.4 The connect flow of a card

1. The card opens the connect panel with the name, the label and the URL filled
   in. A provider with variants shows a choice, such as production or sandbox.
2. The panel says the sign-in kind in plain words and links the vendor page.
3. The admin selects "Add and connect". The console adds the server through
   `POST /integrations/mcp`. No new route exists.
4. For `oauth` and `oauth_own_app`, the console opens the sign-in dialog of
   IN-8c. A provider of your own app shows the fields of IN-8e.
5. For `key`, the panel holds the header field. The console then runs the Test
   of task 4625.
6. The result reads "Connected" with the tool count, or the cause and the next
   step. The panel offers the retry.

A name that the org already uses shows the replace warning of task 4624. Each
add sends `create_only: true`, so a stale list never replaces a server (task
5186). The gateway answers 409 `name_taken`, and the panel then shows the same
warning. Only a confirmed replace sends the register with no flag. The
"Custom MCP server" card opens the add form of today, empty.

**A way that is off.** When a way is off for the org, the card or the panel says
that this way is not on yet. It names no flag. No part of the surface says "needs
sign-in" for a way that is off (`personalization.md` §18.6 rule 5).

**How the console knows.** It reads answers that exist today.

1. Your own app: before the add, the panel reads the client form route with the
   entry `id`. The code `not_available` means off. Any other answer means on.
2. MCP sign-in: when `mcpOAuthOn(rows)` is true, it is on. Else the panel adds
   the server and reads `can_connect` on the new row. False for a member who
   holds `integrations:manage` means off, and the panel offers to remove the
   server.
3. API: a 404 or a 403 of the status route means off.

**Built as (2026-12-01).** The MCP servers page shows only the MCP way of a
card, and the API connections page only the API way. A server that asked for a
sign-in and never had one reads "Added", not "Needs reconnect". "Finish
sign-in" shows only where something says that a sign-in is needed.

**The panel.** A new add or a failed Test ends an earlier pass of that name. The panel asks before it removes
a server, and it never removes one that it replaced. Fences: `catalog.test.ts`
and `catalogViews.test.tsx`.

**One URL page.** The two `sobject-all` addresses of Salesforce are on the
sibling page `sobject-all.html`. The `docs_url` of the entry names the
`sobject-reads` page.

#### 3.10.5 Acceptance

| # | Done when | Fence |
|---|---|---|
| C1 | With the flag off, the page and its rail draw as before | vitest |
| C2 | "Salesforce", "sfdc" and "sales force" each give one card with both ways. "Notion" and "Linear" find their cards | vitest |
| C3 | Each catalog entry passes the data rules: https URL, unique `id` and server name, name rule, https `docs_url`, a date, no credential, copy style. `gen_connectors.py` writes `mcp_catalog` to the TypeScript twin, and a stale twin fails | `test_connector_list.py` |
| C4 | A card opens a filled-in panel. The custom card opens the empty form | vitest |
| C5 | A way that is off says so, names no flag and never says "needs sign-in" | vitest |
| C6 | The captures in light and dark, compact, a changed accent, 1440 and a phone are on the task | visual review |
| C7 | A new OAuth row with status `connected` and no `acts_as` does not read Connected | vitest |
| C8 | With the flag on, the Connected rail entry and the review job open Connected | vitest, `test_shell_manifests.py` |

**Verify.**

```bash
uv run pytest tests/unit/test_connector_list.py tests/unit/test_connector_chat_reach.py \
  tests/unit/test_shell_manifests.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations src/lib/connectors.test.ts
```

---

### 3.12 The shape of the app (INT-SHAPE, task 6557)

> **Status: MERGED** (PR 4831, 2026-12-23). **Rung 2** (task 6591, Keys) is built. The owner asked
> for the final shape and delegated the design. This section changes the views
> of §3.10.1. The cards, the connect flows and the rights of §3.10 stay.

**The rule.** One job has one entry in the rail. How a tool connects is a filter
of Browse, because an admin looks for "Notion" and not for "an MCP server".

| Entry | The job |
|---|---|
| Browse | Find a tool and connect it. Pills: All, Apps, MCP servers, APIs, On-prem |
| Connected | See what is connected, and repair or remove it |
| AI agents | Let an outside AI agent act as the member |
| On-prem | See the office computers (§3.8.17). It shows only while its gate is on |

**What left the rail.**

- **MCP servers and API connections** are filters of Browse. The org's own
  servers still show above the cards of the MCP servers filter.
- **Plugins** retired (D-API-6). Production held 0 rows on 2026-12-23. The table
  and the routes stay until the contract migration of `api_connections.md` §2.14.
- **Built-in skills** is now "What the assistant can do". D99 made one assistant,
  and WS-67 loads its tools by itself. So the page shows no internal agent, no
  tool id and no token count. Studio links to it. Each member may open it, because
  it holds no company data.

**The old addresses still work.** `?view=mcp` and `?view=apis` open Browse on that
filter. `?view=plugins` opens Browse. `?view=agents` and `?view=skills`
keep their place. `?view=keys` opens Browse on APIs. The filter is in the address as `?kind=`.

**The key panel (rung 2, task 6591).** Keys left the rail. A card of Browse and
a key row of Connected open one side panel, `KeyDrawer`. The panel sets, tests
and removes the key. It never shows a stored value.

- The address holds the panel as `?service=<id>`. Back closes it.
- `?view=keys&service=<id>` still opens it. The gateway sends that address to
  the owner of a WhatsApp number.
- Browse has one card for each service of `GET /integrations/status` that the
  company can set up. An API that the company added had no card before.
- A service that only the operator sets shows "Details" and no form. Microsoft
  OAuth has no card, and its address still opens it.
- The owner of a WhatsApp number sees "Manage numbers" with no manage right.
- A stored key reads "Key saved" on each screen. "Connected" needs a proof.
- A public API that needs no key never reads "Key saved", and it shows no form.
- A second read of the services never empties a half-typed key.
- A failed read of the WhatsApp numbers says so, and it offers "Try again".
- No view lists the agents that use a key, because D99 made one assistant.
- The old API keys view stays while `INTEGRATIONS_CATALOG_ORGS` does not hold
  the organization.

**The rail waits.** The page draws no rail before the shell read answers. Before
this slice it drew the old rail first, and then the entries moved. On-prem is the
last entry, because its gate answers later. So nothing moves when it arrives.

**A filter shows only when it can narrow the list.** Connected hides a row of
pills that holds one choice.

**No screen asks for agent names.** The Add form of an MCP server sends the scope
`*`. "Who can use" limits a server to people and groups. A server that holds an
older, narrow scope still shows it in its panel, as "Limited to".

**A state and its button agree.** A connected card offers "Open" or "Manage", and
never "Connect". A row that needs a new sign-in shows Reconnect on the row.

**Fences:** `WhoCanUse.test.tsx`, `catalog.test.ts`, `catalogViews.test.tsx`, `console.test.ts`,
`keyServices.test.ts`, `assistantView.test.tsx`, and rule U2 of `uxLint.test.ts`.

### 3.11 The connection lifecycle

> **Epic:** task 5236 (owner, 2026-12-05). **Slice:** FLOW-0 (task 5239), this
> text. **Decision:** D256 (`work_plan.md` §3). The slices are in §7.6.
> **This section is the target.** §3.11.1 says what the code does today.
> Verified at `origin/main` `f68a9cec0f` (2026-12-05).

**Scope.** The API connections of `api_connections.md` (`api:` rows).
**Out of scope:** a mailbox reconnect, a new provider and writes (API-9). A row
of another kind gets no `attention` value, and it draws as today.

#### 3.11.1 What exists today

- The registry status is `connected`, `needs_reconnect`, `disconnected` or
  `error`. FLOW-1 (task 5240) adds `attention`, `reasons` and `missing` to
  the answers (§3.11.3). FLOW-3 (task 5242) reads them on each surface.
- A changed approval reads `needs_reconnect` with `last_error`
  `operations_changed` (`routes/integrations_connections.py`, near line 267).
- A missing scope also reads `needs_reconnect` (the same file,
  `_api_scope_missing`, line 298, and `routes/integrations_api_connect.py` line 297).
- A pending organization pick has no row on a first connect. It waits in Redis
  for 600 seconds (`api_connections.md` §2.11 step 5).
- **PR 3803 is merged** (tasks 5232 and 4278). A Zoho Books or Salesforce row
  that is `disconnected` or `needs_reconnect` has "Connect again", on the row
  and in the sheet. A member without `integrations:manage` reads "Ask an admin
  to connect it again." The toast of a disconnect has Undo, which starts the
  sign-in again (`lib/apiConnect.ts` line 140, `ConnectionsView.tsx` line 280).
- **PR 3799 is open and not merged** (2026-12-05). It puts "Connect by API" and
  "Connect again" on the card of the API connections view.
- The chat gives a `reconnect` line to a row that is not usable
  (`orchestrator/api_tools.py` `_note_line`). While `API_RECONNECT_ORGS` holds
  the org, the line says what the row needs and has the link (FLOW-5). A row
  with a missing scope stays usable there, and only its op refuses.
- The one needs provider of Integrations (`routes/shell/needs.py`) gives the
  connection asks and the Tally rows. FLOW-6 adds one item for each API
  connection that needs an admin, while `API_RECONNECT_ORGS` holds the org.

#### 3.11.2 The states

| State (`attention`) | Reason codes | The act | Surface |
|---|---|---|---|
| `none`, with no row (not connected) | none | Connect | Card, "Connect an API" dialog |
| `none`, row connected | none | No act is asked. Disconnect stays | Card, Connected row, side panel, dialog |
| `finishing` | `pick_organization` | Finish setup (pick the organization) | Card, dialog, the pick sheet |
| `reconnect` | `token_refused`, `operations_changed` | Connect again | Card, Connected row, side panel, dialog, chat, bell |
| `more_access` | `missing_scope`, `new_operations` | Give more access (a consent) | Card, Connected row, side panel, dialog, chat, bell |
| `disconnected` | `disconnected` | Connect again | Card, Connected row, side panel, dialog |

**A row with status `error`.** It reads `attention` `reconnect`, so it never
reads as usable.

| The row | Reason code | The act |
|---|---|---|
| Its template does not load (`last_error` `template_unavailable`) | `template_unavailable` | Connect again, by the path of its kind |
| A Zoho Books, Salesforce or org template row in `error` for another cause | `connection_error` | Connect again, by the path of its kind |

The path of Zoho Books is its consent, and the path of Salesforce is its form.
The path of an org template is the add-API path (`api_connections.md` §2.14). An
org template gets no deep link (§3.11.4).

**One state, one act.** Each surface shows one state and one act for a
connection. Two surfaces never show two different acts for one row.

**A live connection can take a new sign-in.** The side panel of a connected Zoho
Books or Salesforce row holds a second button, "Sign in again", for a manager.
No state asks for it. An admin uses it before a secret ends. The old sign-in
works until the new one passes its test read.

**The one exception is `finishing`.** Only the status response sends it, and
only to the admin who started the consent (§3.11.3). In the same moment, the
list row of that connection reads the state of the row, such as
`disconnected` or `reconnect`. The Connected row and the side panel draw a
row of the list, so they use the list row. The card, the "Connect an API"
dialog and the pick sheet use the status response.

#### 3.11.3 The gateway field

The gateway computes the state in one function. No client computes it again.
The connection list `Row` and the two status responses (`StatusOut` of Zoho
Books and `SalesforceStatusOut`) hold three keys.

| Key | On the list `Row` | On a status response |
|---|---|---|
| `attention` | `none`, `reconnect`, `more_access` or `disconnected`. `null` on a row that is not `api:` | Never `null`. `none` with no row. It can be `finishing` |
| `reasons` | A list of codes of the closed list below. Empty for `none` and for `null` | The same |
| `missing` | `{"scopes": [{"id", "title"}], "operations": [{"id", "title"}]}`, always present. Both lists are empty unless `attention` is `more_access` | The same |

- `missing.scopes` holds one item for each scope that the row lacks
  (`connect.missing_scopes`). `id` is the scope name. `title` is the name of the
  module for a person, such as "Contacts".
- The scope titles come from one gateway table in `connections/api/connect.py`,
  beside `ZOHO_BOOKS_SCOPE_OF_MODULE`. It has one title for each scope of
  `ZOHO_BOOKS_SCOPES`. The UI keeps no second map.
- `missing.operations` holds one item for each template operation that needs one
  of those scopes (`connect.scope_missing`), sorted by `id`. `id` is the
  operation name. `title` is the title of the template operation
  (`Operation.title`).

**`reasons` is a closed list.** The gateway sends no other code. A new code
needs a change of this table first.

| Code | Meaning |
|---|---|
| `pick_organization` | The consent is done, and the admin has not picked the organization |
| `token_refused` | The sign-in expired or the provider revoked it |
| `operations_changed` | The actions of the connection changed or the template added some. An admin approves them again |
| `new_operations` | The template added or changed actions that need an approval. Only those actions refuse (FLOW-2) |
| `missing_scope` | The connection needs new access |
| `template_unavailable` | The template of the connection does not load |
| `connection_error` | The row is in `error` for another cause |
| `disconnected` | An admin disconnected the connection |

**Who reads the three keys.**

- Each member who can read the connections list gets `attention`, `reasons` and
  `missing` on those rows. The list needs the feature `integrations` and the
  permission `admin:members:read` (`routes/integrations_connections.py` lines
  74 to 80 and 616). FLOW-1 changes neither.
- So a reader without `integrations:manage` sees the state and "Ask an admin to
  connect it again." A member who cannot read the list gets none of the keys.
- The two status routes keep their gate, `integrations:manage`
  (`routes/integrations_api_connect.py` lines 736 and 968).
- No key holds a token, a secret or a credential value.

- FLOW-1 never sends `new_operations`. FLOW-2 owns that code. Until FLOW-2
  merges, a changed write reads `reconnect` with `operations_changed`.

- When two states apply, the first of this order wins: `finishing`,
  `disconnected`, `reconnect`, `more_access`, `none`. `reasons` keeps each code.
- `finishing` comes only from the status route, in a request with no `?pick`.
  The list never sends it. The route reads the caller's index
  (`PICK_MEMBER_NAMESPACE`, under a hash of the member). The index holds only
  the nonce of the newest pending pick. The route then reads the entry of that
  nonce (`PICK_NAMESPACE`) and compares the member of the entry with the
  caller. So only the admin who started the consent reads it. Each other member
  reads the state of the row. An index entry whose pending pick is gone gives
  the state of the row.
- A Redis failure or timeout in that read gives the state of the row. The status
  route then answers as usual, with no 503.
- FLOW-3 reads `attention` on each surface. It does not derive the state from
  `status`.
- `status` and `last_error` stay as they are (R6). A later slice may retire a
  use of them.
- No value holds a token, a secret or a text of the provider.
- The name is not the table `integration_attention` or the module
  `connections/attention.py`. Those hold the member asks and the broken rows of
  Studio. FLOW-1 adds no row to that table.

#### 3.11.4 The deep link

```
/integrations?view=apis&connect=<template id>
/integrations?view=apis&connect=zoho_books
```

- `connect` takes the id of a first-party template that the console can start:
  `zoho_books` or `salesforce` (`lib/apiConnect.ts` `hasConsent`). Each other
  value does nothing.
- The link opens the "Connect an API" dialog on that provider. It never starts
  a consent and never changes a row. The admin clicks.
- The page removes `connect` from the address after it opens the dialog.
- A member without `integrations:manage` sees the line "Ask an admin to connect
  it again." and no button.
- The link must work with `INTEGRATIONS_CATALOG_ORGS` off too. Today `view=apis`
  exists only with the catalog on (`lib/views.ts` `parseView`).
- An org that `API_CONNECTIONS_ORGS` does not hold sees no dialog.

#### 3.11.5 The chat line and the admin bell

- **The chat.** For `reconnect` and `more_access`, the chat names the
  connection and says what it needs. For a member who holds
  `integrations:manage`, it gives the deep link. Each other member reads "ask an
  admin". The gateway builds the link, never the model and never provider text.
- A connection with `more_access` keeps its tools. Only the refused operation
  gets the line.
- `connect.connect_href` builds the link, and `api_tools._connect_link` gives it.
  In WhatsApp the link is a full address of the brand with `org=`, because a
  path opens nothing there. The page then opens in the account of that org.
- A 401 of the API marks no row, so the console shows no sign-in for it. That
  refusal keeps the text of before and gives no link.
- The page shows the "Ask an admin" words with no check of
  `API_CONNECTIONS_ORGS`, because that member cannot read the switch.
- **Today a member without `integrations:manage` gets no line at all.** Each
  grant asks for that right (D-API-3), so the chat never names the connection
  to that member. The "ask an admin" words wait for a wider grant.
- **The bell.** One item for each connection that reads `reconnect` or
  `more_access`, for members who hold `integrations:manage`. The item has the
  deep link.
- **One bell until the state changes.** The same state never makes a second
  item or a second alert, also after a failed call. A new state replaces the
  item. `none` and `disconnected` remove it.
- The item comes from the needs provider of Integrations (R9). No app builds a
  bell. The item must not depend on the two Studio flags of the ask rows.
- `api_connections.attention_rows` reads the rows with `connect.attention`, the
  rule of the console. `API_CONNECTIONS_ORGS` and `API_RECONNECT_ORGS` gate it.
- The item id is `integrations:api:<name>:<state>`, and the item has no date. A
  token refresh writes the row each hour, so a date would move in one state.
- An org template has no deep link. Its item opens the Connections view.
- **One failed part keeps the rows of the others** (FLOW-6b, task 7255). The
  provider reads the asks, the Tally rows and the API connections. A part that
  raises writes one log line, and the count becomes a floor. With no row left,
  the source reads `failed`, and never an empty `ok`. Fence:
  `TestOnePartOfTheIntegrationsBellFails`.

#### 3.11.6 A member who is not an admin

Each surface shows the state. It shows no button that the member cannot use.
In place of the act it says "ask an admin". It sends no deep link to that
member, and the bell item does not go to that member.

---

## 4. Security and tenancy

1. Every table that holds a connection has FORCE RLS. If it does not, only a
   store that binds the tenant reads it (R5).
2. No tenant and no identity come from the request.
3. The gateway fetches a URL that a customer typed only through its one URL
   guard, `gateway/outbound_guard.py`. The guard refuses a private, loopback,
   link-local or metadata address, and it does not follow a redirect. Do not
   use `acb_skills/egress.py` here, because it classifies tools, not URLs.
   WS-8c adds the MCP client of the guard, which allows `https` on port 443
   only.
4. A write to a connection writes one audit row: who, what, when, which org.
5. The old routes that write the environment stop doing it in IN-0. They keep
   the per-org store write.

---

## 5. Shell manifest (R9)

| Field | Value |
|---|---|
| `href` | `/integrations` |
| `label` | Integrations |
| `feature` | none (each view gates itself), since D-EA-9 on 2026-10-14. `HREF_FEATURES` keeps `/integrations`, and `ALWAYS_ALLOWED` lists the exact path |
| `launch` | `live` since 2026-10-13, by owner decision |
| `team` | `admin` |
| `blurb` | "Every tool your company has connected" |
| `jobs` | `integrations.add_mcp`, `integrations.review` (a link to the list), and `connect-agent` of WS-55. The first two need `feature:integrations` |
| `needs` | `integrations`. A connection in `needs_reconnect` or `error`, for admins. After I8b-1b, the ask of a member for a connection, for admins (`ai_studio.md` §8.2) |
| `agent` | none |

---

## 6. Owner setup

| Act | Why it is the owner's | Slice |
|---|---|---|
| ✅ Confirm or overrule D96 | Product shape. The owner confirmed D96 on 2026-10-11. The owner chose "build the console after the CRM is in use". | Before IN-1 |
| Decide the fate of custom APIs and plugins (Q2) | A feature leaves the product | IN-6 |
| Promote `/integrations` to `live` | §6.0 C3, H-21 | After IN-2 |

---

## 7. Tickets

### 7.1 The order

```
IN-0 ─► IN-1 ─► IN-2 ─► (owner) promote
  │       ▲
  │   CRM-Z2 (creates integration_connections)
  ├─► IN-3 ─► IN-5
  ├─► IN-4 (needs IN-1 for the row, and WS-8c merged)
  └─► IN-6, IN-7 in any order
```

IN-0 comes first and alone, because it closes live holes.

### 7.2 Slices

| Id | What | Gate | Done when |
|---|---|---|---|
| **IN-0** ✅ merged 2026-10-11 (#859), (e) held behind H-244 | **Close the holes.** (a) Six routes stop writing `os.environ` and `.env`: configure, PUT and DELETE `/keys` keep the per-org store write. The GitHub device poll stores `github:token` for the org. connect-cli answers 410. The old OAuth authorize, callback and refresh are retired (410). A failed store write in configure answers 503. (b) Every writer requires `integrations:manage`. (c) The MCP list and delete filter on the caller's tenant, and the list returns key names only, never a `headers` or `env_vars` value. (d) `/mcp/test` and plugin install fetch only through `gateway/outbound_guard.py`. (e) **Held behind H-244 [OWNER]:** the `<<<SETUP:...>>>` path stops writing configure. After (a) it can write no env value, so holding it leaves no cross-tenant hole | 🟢 AGENT-SAFE for (a) to (d). ⚠️ It changes behaviour: a key set on the page stops reaching agents until IN-3. On prod the startup copy is already inert (9 orgs), so the cost is close to zero | A planted `os.environ` write in any of the six routes fails a fence. A member without `integrations:manage` gets 403 on each writer. Org B's MCP list shows none of org A's rows and no secret value. `/mcp/test` to `http://127.0.0.1` and to `http://169.254.169.254` is refused with no request sent. Each test red first |
| **IN-1** ✅ merged 2026-10-11 (#878) | **The read model.** `GET /integrations/connections` over the three sources of §3.2. Status per org, not per deployment. `_is_configured` answers False for an unknown service | 🟢 AGENT-SAFE. Needs CRM-Z2 for the table | Two orgs see only their own rows. No response holds a credential (a sentinel fence). A mailbox row shows owner and health and no message |
| **IN-2** ✅ merged 2026-10-11 (#880) | **The console.** It replaces the five tabs with one list of connections, filters by app and status, and opens a side panel with reconnect, disconnect, and a link to the owning app. MCP gets an "Add" form. The stale text goes (IN-D16). ⚠️ The MCP "Test" button sends `s.headers || {}`, and since IN-0 the list returns no headers. So a server that needs an auth header tests without it. The console must test with the stored headers | 🟢 AGENT-SAFE | Visual review passes. Every action reaches the store through the routes of IN-0 and IN-1. `AppTopBar` and the shared controls only ⚠️ **Built as:** `/integrations` opens with `AppTopBar` and a rail of four views: Connections, API keys, Plugins and Skills. The Email and MCP tabs are gone. The Add menu offers an MCP form and a link to API keys. Disconnect, Test and Add need `integrations:manage`, and the list needs `admin:members:read`. A 404 from the list route shows the API keys view with a notice. **Left:** the page still calls the MCP test by `detail.name`, so IN-1 must put the server name there. The `add-mcp` and `review-integrations` jobs are in the shell registry. The nav entry stays `preview` until the owner promotes it. The `stdio` transport is dropped on purpose, because a customer command must not run on our server (WS-8c allows https only). MCP edit is out of scope for v1. The stale text in `17_email_accounts.sql` and `mcp_plugin_integration.md` (IN-D16) is not touched. |
| **IN-3** (task 3176) | **Per-run credentials for the integration resolvers.** `acb_skills` resolvers read the per-run context, filled from the per-org store, and the environment stops winning | 🔴 §6 gate (f) | A run in org A gets org A's key and a run in org B gets org B's, on one process at one time (R8) |
| **IN-4** ✅ MERGED 2026-10-12 (#905), org scope only | **Move the org MCP servers into `integration_connections`, and repoint the WS-8c reader.** Owner direction, 2026-10-12: "get the organization-wide connectors done". **Non-goal:** a personal (member) MCP connection. That is a later ticket. **The key.** Each server is one org row: `provider = 'mcp:<name>'`, `owning_app = 'integrations'`, `scope_kind = 'org'`. The unique index `integration_connections_one_live_idx` (`245_integration_connections.sql:70`) includes the provider, so one org can hold many servers. The name rule of `POST /mcp` makes `mcp:<name>` unique, and no other provider starts with `mcp:`. **Encryption at rest.** The header map is a credential. `connections/store.py` seals it as `{"headers": {...}}` into `credentials_encrypted`, as Fernet ciphertext through `acb_llm.key_store` (`ACB_MASTER_KEY`). The url, label, description, transport and agent scope are not secret, so they go into `provider_meta`. `enabled` is the status, `connected` or `disconnected`. `env_vars` does not move, because Metorite runs no stdio server (D85). **One reader.** `connections/mcp.py` opens `tenant_session(org)` for each call. The org comes from the run binding or the caller's tenant, never from input (R5). The orchestrator and the routes read through it. A Copilot agent still gets no registry server. **Expand only (R6).** Writes go to the registry only. A read moves each old `mcp_servers` row of the org into the registry once, encrypted. A delete removes the old row too, so a removed server cannot come back. `mcp_servers` stays readable for one release. H-301 drops it. **H-300 (2026-10-12).** `provider_meta.always_confirm` holds the admin's "always confirm" switch. A new server gets `true`. A row with no key, and a moved row, read as `false` (`agent_architecture.md` §12.2 WS-8c, item 31). *Amended by MCP-NC1 (2026-11-16): a new server gets `false` (item 33).* No migration. **Paths at `713dc84ac`:** `connections/store.py` (`_seal` :232), `connections/mcp.py` (new), `_tool_injection._inject_mcp_servers` (:2139, `_MCP_ROWS_SQL` :2113), `routes/integrations.py` (:1808, :1821, :1862, :1885, :1959), `routes/integrations_connections.py` (`_registry_row` :137, `_mcp_rows` :224, the disconnect branch :496, the stored test :509-560) | 🟢 AGENT-SAFE | Rows A to H of §7.3 pass. The WS-8c fences pass against the new store |
| **IN-5** | **Retire the old writes.** Remove the env-write code, `_persist_tokens`, the dead OAuth route, and `configure_integrations`'s copy into the environment for customer keys. Move `COPILOT_CHAT_MODEL` out of the deployment `.env` (IN-D17) | 🔴 §6 gate (f) | `os.environ[` with a customer key appears nowhere outside the operator plane (fence) |
| **IN-6** | **Custom APIs and plugins.** Keep them with a reader and per-org keys, or retire them. D-API-6 answers Q2: they retire when T2 lands (`api_connections.md`). **Answered, amended 2026-12-01 (owner, task 3766):** AI Discovery stays the way to connect a new API. An admin approves each drafted read operation, and the old key-only rows retire (`api_connections.md` §2.14, API-8a). | ✅ answered (D-API-6, amended 2026-12-01) | `api_connections.md` §2.14 |
| **IN-7** ✅ merged 2026-10-11 (#891) | **GitHub per org.** The device flow writes a member or org connection, not the deployment token. connect-cli goes. `GET /github/account` shows the org's own connection, never the operator's account (IN-D18). **Built as (2026-10-11):** The device poll saves an org connection (`github`, `integrations`) through `connections/store.py`. The login and the scopes sit in the row. `connections/github.py` is the one reader, `token_for_org(org)`. The agent config fetch reads it, and with no connection it sends no token. `GET /github/account` and `GET /test` read the org row only and run no `gh`. `DELETE /integrations/github` deletes the blob. GitHub cannot revoke a device-flow token without the client secret, so the answer says `revoked_at_github: false`. An old `provider_keys` `github:token` row moves into the store on the next read. That fallback read stays for one release. The slice adds no migration. The operator plane keeps `GITHUB_TOKEN`: the model list, the runtime check, the self-mutation PR, the LiteLLM route, the Copilot SDK runtime and the agent-repo clone in `loader.py`. A clone of a private customer repo waits for IN-3. A token that a member saves through configure or `PUT /keys` still lands in `provider_keys`, and the reader moves it. IN-5 retires that path. Fence: `tests/unit/test_github_per_org_r8.py`. | 🟢 AGENT-SAFE | Two orgs hold two tokens. The server's own `gh` token is never imported |
| **IN-8** 📝 PLAN 2026-10-12 (D98) | **MCP OAuth for an org connection.** An admin connects an MCP server that needs an OAuth consent. The connection acts as that admin at the provider, and the console and each card say so. Dark behind `MCP_OAUTH_ENABLED`, default off. The design, the provider table and the acceptance are in §3.6. It needs IN-4 merged. A member connection over OAuth is out of scope (§1.3) | See IN-8a to IN-8e | Rows O1 to O14 of §3.6.11 pass, each red first. No R8 suite skips |
| **IN-8a** 🔨 BUILT 2026-10-13, PR #931 | Discovery, CIMD and DCR, PKCE, the signed state, the callback and the store (§3.6.3 to §3.6.6), dark | 🟢 AGENT-SAFE | O1 to O6, O9 and O11 to O13 |
| **IN-8b** 🔨 BUILT 2026-10-14 | Refresh at run time, the 401 on connect, and `needs_reconnect` (§3.6.7), dark | 🟢 AGENT-SAFE | O7, O8 and O14 |
| **IN-8c** 🔨 BUILT 2026-10-15 | The console Connect button, the BFF route for `POST /integrations/mcp/{name}/oauth/start`, the dialog text, the acts-as label and the card line (§3.6.9), dark | 🟢 AGENT-SAFE | O10. Visual review passes |
| **IN-8d** | Pre-registered providers: GitHub, Slack and HubSpot (§3.6.2) | 🔴 OWNER-GATE. The owner creates each OAuth app, and its secret goes in the operator plane (D56) | The owner's consent with each provider stores an org connection in Fracktal |
| **GH-0 to GH-8** 📝 SPECIFIED 2026-10-18 | **GitHub through a Metorite-owned GitHub App.** `github_integration.md` owns the slices, the acceptance and the gates. The customer-made OAuth App client id path and its device flow retire (GH-7), and a pasted token stays as "Advanced". The GitHub OAuth app of IN-8d is a separate registration, for the GitHub MCP server | 🔴 OWNER-GATE: GH-0 (register the Apps) and the install in GH-8. The rest is 🟢 AGENT-SAFE | See `github_integration.md` §16 |
| **IN-9** (task 3172) | **The result card after a connect** (§3.7 rule 1). 🔨 **MODEL BUILT (2026-11-14, IN-9a): `acb_common/connector_result_card.py` makes the card and the chat line from the connector list. IN-9b BUILT (2026-12-02), dark behind `NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD`: the console shows the card after an MCP server connect (key test passed, or OAuth return). `lib/connectResult.ts` makes it from the connector list, and `tests/fixtures/connector_result_card_cases.json` holds the cases that the Python and TS models both pass. An MCP connect is always the `mcp:<name>` card. IN-9c BUILT (2026-12-04), dark behind the same flag: the mailbox OAuth return page (`src/app/email/oauth/callback/page.tsx`) shows the card for `mailbox`, on a success only, with no build offer. IN-9b covers MCP and API connects only. IN-9d BUILT (2026-12-04), dark behind the same flag: the CRM page shows the card for `zoho` after `?connected=zoho`. The calendar settings sheet shows it for `google_calendar` or `outlook_calendar` after `?calendar_connected=`. Each is on a success only, with no build offer. Every provider has a row, so none is skipped. Left: the Studio link with the connection picked waits on a Studio param that `ai_studio.md` must specify. IN-10c BUILT (2026-12-05) fills the apps for the console connects. The templates need a provider-to-template source that no spec names yet.** API-5 (task 3791, `api_connections.md` §2.12) draws the first screen of the card, for an API connection, dark: `ConnectResultCardView`. IN-9b reuses it for each other connect. What works now, then the templates, then "Build an app on <provider>" where it fits. In chat, Mira says the same after a connect | 🟢 AGENT-SAFE. After IN-11 | A mailbox connect shows no build offer. An MCP server that no app uses shows it. The card reads the connector list. Visual review in four contexts |
| **IN-10** (task 3173) | **Used by, and the disconnect preview** (§3.7 rule 2). The sheet lists the apps, workflows and skills that use a connection. A disconnect names them and asks once. The chat answers "what uses this connection?" The names of an app come from `package_host/resolve.connection_names` (`ai_studio.md` I1a). API-5 (task 3791) adds the used-by line and the disconnect words of an API connection, dark. Its list is empty, because no reader of an API connection exists before API-4 | 🟢 AGENT-SAFE. After `ai_studio.md` I1 | The sheet lists two apps and one workflow of a test connection. The disconnect dialog names them. A connection that nothing uses asks with no list |
| **IN-10a** (task 3173) 🔨 BUILT 2026-12-05, dark | **The used-by read, the sheet and the dialog** (§3.7 rule 2). `connections/used_by.py` and `GET /integrations/connections/{id}/users`. The sheet lists the users, and `disconnectCopy` says "N apps and M workflows stop working." with the names. The chat reads it through `read_integrations` kind `used_by`. Rung 7 | 🟢 AGENT-SAFE. HIGH tier, because the read counts the private items of other members. Dark behind `STUDIO_CONNECTION_GATE_ORGS` | Two apps and one workflow show in the read and the sheet. The dialog names them and asks once. A connection with no users asks with no list. A private item of another member is a count. Org B sees no row of org A (R8). Flag off reads nothing. A mailbox or key row shows no list |
| **IN-10b** (task 5215) 🔨 BUILT 2026-12-05, dark | **The chat disconnect card names the users.** The card of `disconnect_integration` reads the same route, and lists the users before the approval. It uses the words of the console dialog, with a name only for an item that the member may open. With `STUDIO_CONNECTION_GATE_ORGS` off, the card does not change, and a failed read says that the list did not load. Fence: `tests/unit/test_integrations_admin_tools.py`. Rung 7 | 🟢 AGENT-SAFE. After IN-10a | The card names two apps and one workflow, and asks once |
| **IN-10c** (task 5216) 🔨 BUILT 2026-12-05, dark | **The result card shows what works now.** The result card after a connect (`connector_result_card.py` `apps=`, and the card UI of IN-9b to IN-9d) fills "what works now" from the IN-10a read. It uses the same visibility rule. Rung 7 | 🟢 AGENT-SAFE. After IN-10a. Dark behind `NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD` and `STUDIO_CONNECTION_GATE_ORGS`. `ConnectResultCardView` takes the row of the connect and reads `getConnectionUsers`. It lists the apps only, and the card draws first. A name hides the build offer. Gaps: the mailbox has no list. The CRM and calendar returns carry no connection id, and a provider can have many rows. The chat `apps=` is IN-10b. A hidden item has no line on the card | Done when: a connect of a provider that two apps name shows both apps on the card, and a provider with no users shows no app row. Task 5216 |
| **IN-11** (task 3174) | **The connector list** (§3.7 rule 3). One curated file of the providers that a member can connect. Studio checks each name of `connections` against it, and `ai_studio.md` I1a checks the grammar only | 🟢 AGENT-SAFE. 🔨 **BUILT (2026-11-14). Studio I8a (task 3168) is the first caller.** Fence: `tests/unit/test_connector_list.py`. Readers: §3.7 rule 3. The manifest validator still checks the grammar only | A test holds a row for each provider with a connect flow, and an owning app or the console for each row. The console, Studio and the result card read the one file |
| **IN-12** (task 3175) | **A connection outlives its person** (§3.7 rule 4). The member removal names each org connection that acts as the leaver, with its apps | 🟢 AGENT-SAFE. HIGH tier | A removal of a member who owns one org connection lists it and its apps. After a reconnect, the row names the new person. R8: the list holds only the rows of the org |
| **IN-13** (task 4698, folds 4670) 🔨 BUILT 2026-12-01, dark | **The catalog console** (§3.10). Browse, the MCP servers page and the card connect flow, dark behind `INTEGRATIONS_CATALOG_ORGS`. The catalog data is in the connector list. The flag reader is lane gcp-int | 🟢 AGENT-SAFE. STANDARD UI. The flip is the owner act | Rows C1 to C8 of §3.10.5 pass. **Demo** (`orchestration_playbook.md` §6d): after the flip, the owner searches "Salesforce" on production and connects one server from a card |
| **IN-14** (task 6668) 🔨 BUILT 2026-12-24 | **The Test uses the key of the organization.** `GET /integrations/test` reads the saved key of Apollo, Google Maps and Instantly from the key store, with the bound tenant. With no saved key it says so and sends nothing. A saved key that does not decrypt gets its own words, which ask for a new save (task 6805). It never reads the key of the operator. The route needs `integrations:manage`. No answer repeats the text of a provider or of an exception. A service with no test says that it cannot be tested. Apollo answers 200 for a wrong key, so the test reads `is_logged_in` of the body. The Google test calls Places API (New), the API of our setup guide. **One exception:** the probes of `gmail-oauth` and `microsoft-oauth` check the mail apps of the deployment, because Metorite owns them (D-EM-1). **Known limit:** `ProviderKeyStore.get` keeps a found key in its process, so a second gateway process can test the old key after a save. The units start one process | 🟢 AGENT-SAFE. HIGH tier | `test_integrations_test_key_r8.py` (R8): two organizations, two keys, each Test sends its own. `test_integrations_test_key.py`: no answer and no log line holds the key |

### 7.3 IN-4 acceptance

Each test fails first, and then passes. The file is
`tests/unit/test_mcp_registry_r8.py`, unless the row names another file.

| Row | Acceptance |
|---|---|
| **A** | The WS-8c suites pass against the registry with no skip: `test_maf_mcp_injection`, `test_maf_mcp_org_scope_r8`, `test_mcp_outbound_pin`, `test_no_mcp_stdio`, `test_mcp_register_r8`, `test_mcp_servers_org_scope`, `test_maf_mcp_confirm` and `test_maf_mcp_lifecycle` |
| **B** | A run in org A gets only the servers of org A. The test is R8 with two orgs, and it runs as the app role, because the owner role bypasses RLS |
| **C** | Org A registers two MCP servers, and both reach the agent |
| **D** | A sentinel header value never shows in plain text. The test reads `credentials_encrypted`, `provider_meta`, each GET response, the read-model rows and the logs |
| **E** | Only `store.py` names the table. `test_crm_connection.py::test_only_the_store_names_the_connections_table` stays green |
| **F** | A read moves one old `mcp_servers` row into the registry once. A second read moves nothing, and the old row stays |
| **G** | `POST /integrations/mcp/{name}/test` sends the stored header, decrypted, through `outbound_guard` |
| **H** | The read model shows each MCP server once |

### 7.4 Local connector slices (WS-LNK)

The owner approved §3.8 on task 3653 (D232). A fence file is new, except where the row says "existing". TLY-2 ships in three parts:

- TLY-2a (task 3663): the link client, against a fake link (§3.8.14).
- TLY-2b (task 3968): the pair step of the setup page, and the copy time on each poll.
- TLY-2c (task 3969): the setup guide, `apps/connectors/tally_bridge/SETUP_GUIDE.md`.

```
LNK-0 ─► LNK-1 ─► LNK-2 ─► LNK-3 ─┬─► TLY-2 ─► rung 2 demo (task 3657)
                                  └─► LNK-4 ─┘
LNK-Q2 (owner) ─► LNK-4
TLY-1 (rung 1, no Metorite code)
LNK-5 (gates the general release, not the rung 2 demo)
TLY-2 ─► TLY-3 (the tray icon) and TLY-4 (the local copy, after LNK-Q8 and LNK-Q9)
```

The board numbers the slices: LNK-1 is task 3658, the `link` row and its writer. LNK-2 is task 3659, the pairing. LNK-3 is task 3660, the door and the client branch. LNK-3 needs LNK-2, because the door checks the credential that LNK-2 mints. TLY-2 needs LNK-3 and LNK-4.

| Slice | Task | Scope | Done when | Fence | Tier | Needs |
|---|---|---|---|---|---|---|
| **LNK-0** | 3653 | This section, §3.8, the questions LNK-Q1 to LNK-Q9 and the INDEX row. Docs only | The owner approves §3.8 on task 3653 and answers LNK-Q1 and LNK-Q7 | `test_index_completeness.py`, `test_doc_names_resolve.py` (existing) | LOW | None |
| **LNK-1** | 3658 | ✅ **MERGED (2026-11-30, `07ddae694`).** The `link` row and its one writer: the store writer `mcp.save_link`, the name lock, the 409 of a URL register over a `link` row and the fence `test_connector_link_shape.py` | A URL register over a `link` row answers 409. A `link` row never reaches a URL client | `test_connector_link_shape.py` | HIGH: the registry | LNK-0 |
| **LNK-2** | 3659 | 🔨 **BUILT (2026-12-01), dark.** Pairing (§3.8.4): start and poll on the edge, lookup and approve in the console routes, the pending record and the credential table (migration 582), the codes, the rate limits, the lockout and the pause. The mint, the lookup and the revoke of the credential. The only caller of `mcp.save_link`. Disconnect and a delete end the credential, and `mcp.remove` takes the old row before the registry row. The flag `LINK_CONNECTOR_ORGS` | A pairing that an admin of org A approves writes a row in A only. The start names no org. Five wrong codes lock the form. The credential shows once. A different domain shows the warning. A link credential opens no other door | `test_connector_pairing.py`, `test_connector_pairing_r8.py`, `test_connector_link_shape.py` | HIGH: identity, a credential and a migration | LNK-1 |
| **LNK-3** | 3660 | 🔨 **LNK-3a BUILT (2026-12-01, repair round 1 on 2026-12-02), dark:** the door, with `test_connector_link_door.py` and `test_connector_link_r8.py`. 🔨 **LNK-3b BUILT (2026-12-02, task 4852), dark:** the client branch, the 60 s filter, the row write of D9, rule c, the delete of the keys at Disconnect and the measures of §3.8.5, with `test_connector_link_transport.py`, `test_connector_link_injection.py` (rule c) and `test_connector_link_transport_r8.py`. 🔨 **LNK-3c BUILT (2026-12-02, task 4853), dark:** rule d, with `test_connector_link_injection.py`, and the R8 of rule g, `test_connector_link_access_r8.py`. The door (§3.8.5, §3.8.6) and the client branch (§3.8.3). The door: poll, reply and revoke, with `lookup_link_credential`, the queue keys, the health key, the row write on a change of state, and the audit of the door, the queue primitive and the capacity (§3.8.5). The client branch: the one client function, the link transport, the transport lists, the row filters and the Studio client. Rules b, c, d and g, with the check of rule g that the audit picks (§3.8.8) | A credential of org A cannot take or answer a request of org B. A revoked credential gets 401 at its next poll. The door drops a reply after its deadline. The audit records the measures and the seven facts of §3.8.5. A member asks the chat, and a tool call goes through the link to a test program and back inside 30 seconds. A run with no member gets no `link` tool. A later joiner gets no tool of an "Only these people" row. A link answer reaches the model framed, and it marks the session | `test_connector_link_r8.py`, `test_connector_link_door.py`, `test_connector_link_transport.py`, `test_connector_link_injection.py`, `test_connector_link_access_r8.py` | HIGH: a credential, the tenant boundary, a concurrency path, three services and the untrusted frame | LNK-2 |
| **LNK-4** | 3661 | ✅ **MERGED (#3475), and the owner preview is open.** The console (§3.8.6, §3.8.8): "Pair a local connector" in the Add menu, the code form, and the approval screen with the machine, the domain warning, who may use it and the data notice. The row states and Disconnect | Visual review passes in four contexts. The owner sees the preview and approves it | A vitest under `src/app/integrations` | STANDARD: UI, with an owner preview | LNK-2 and LNK-3. The owner's answer to LNK-Q2 |
| **LNK-4a** | 4954 | The door at 500 connectors (§3.8.12 row (i)). A limit of slots for the door, in `acb_auth/connector_link.py` (the one home of the caps and timers, D2). It has parity with the gateway's `LINK_REDIS_SLOTS` (8, `gateway/connections/link_transport.py`). Each Redis act of the door takes a slot: the look, the claim, the answer, the health write and the hour count. A slot is never held across the sleep of a held poll. A full slot waits, and does not refuse. The load script `scripts/link_load.py` (new) runs N fake programs against the edge and a private Redis 7 on one box, with no production. No new flag: each door route answers 404 while `LINK_CONNECTOR_ORGS` is off. Out of scope: row (j), the pool sizes of `tenant_redis.py`, the gateway slot count, and the flag flip | A test proves that a burst of door acts never runs more than the cap at once, and that a full slot waits. A structural test proves that each Redis act of the door runs under the slot. **The bar at 500 connectors (proposed, the owner confirms on task 4954):** the door logs no "Too many connections", the p95 of one call is 2 s or less, and 0 of 20 connects take more than 10 s. The 50 and 500 numbers go into "Measured" in §3.8.5 | `test_connector_link_door.py` (the cap and the structural test), R8 `test_connector_link_r8.py` | HIGH. 🟢 AGENT-SAFE build. 🔒 OWNER-GATE merge (D232.3) | LNK-3 |
| **LNK-4b** | 5190 | 🔨 Part (c) is built and dark (PR 3741). Part (b) is built and dark (PR 3749). Part (a) is built and dark (PR 4023): the door calls `pairing.revoke_link` and then `connector_link.drop_health` under a door slot. Part (d) is built and dark (PR 4043): the Test of a `link` row makes no call, and answers from `link_view`. The owner chose "flag" (the flag only) for `facts.connection_facts`, `approve_tool` and the catalog check of a skill (`skills._catalog_ids`) on 5 Dec 2026 (task 5190). An unknown filter raises `ValueError`. The revoke and the run filter of a `link` row (§3.8.12 row (j)). (a) The door's revoke deletes the health key of its connection, so a run stops listing the row at once. (b) `enabled_meta` keeps a `link` row only when `link_connector_allowed(org)` is true and `read_health` is fresh (60 s), as `_link_pass` does. It takes `redis_slots()` and writes no row. A Redis fault drops each `link` row and keeps every other row. An org with no `link` row reads no Redis. The callers that take the filter are `_attachable_rows` (and its 5 callers), `mcp_tools.refresh`, `catalog_tools`, `call_read_tool` and `org_read_run`. `approve_tool`, `facts.connection_facts` and the catalog check of a skill take the flag only, because they make no call through the link: an admin can approve a tool while the machine is off, the chat keeps the approved facts, and a skill stays valid. The Studio refresh of a stale `link` row answers 403 `mcp_not_allowed`, as for no such server. (c) A stale `link_no_poll` row reads its credential, and an ended credential moves the row to `needs_reconnect` with `link_revoked`. The read runs at most once in each 60 s for each connection. A `SET NX EX 60` marker under `lnk` holds the bound. The read takes the row lock only when it writes. (d) The Test of a `link` row makes no call through the link. It reads the row and `read_health`. It answers `ok: true` with no tool count for a fresh poll with the source up. It answers `error` with `link_source_down` or `link_no_poll`, with `link_revoked` for a row in `needs_reconnect` that carries `link_revoked`, and with `link_off` for an org that is off `LINK_CONNECTOR_ORGS`. Task 5860: the Test of a waiting row applies the row write of the run read (D9) to that one row, so a fresh poll makes it `connected`. A waiting row with no fresh poll answers `link_no_poll`. A Redis fault gives `link_no_poll`, because the Test cannot see a fresh poll. The list keeps the stored row on a fault, so the two can differ for a short time. `TEST_TEXT` in `lib/connections.ts` gets one line for each code. Out of scope: a poll that read its credential before the revoke can write the health once after the delete (`poll` in the edge). Then the row lists for up to 60 s, as today. Also out of scope: the door slots (LNK-4a), a re-pair and an admin Disconnect (`forget` covers them), and the flag flip | Each of (a) to (d) has a test that fails before the fix. (d) has the owner preview (D145) | `test_connector_link_door.py`, `test_connector_link_transport.py`, R8 `test_connector_link_transport_r8.py`. (d): `test_integrations_connections.py` and `src/app/integrations/lib/connections.test.ts` | HIGH for (a) to (c). STANDARD UI for (d). 🟢 AGENT-SAFE build. 🔒 OWNER-GATE merge of each PR (D232.3). (d) also needs the owner preview (D145). (a) needs LNK-4a merged. Rung 2 (§3.8.9) | LNK-4 |
| **LNK-4c** | 5572 | 🔨 Built and dark (PR 4021). The console list shows the health of a `link` row (§3.8.6 table, §3.8.13 point 7). For an org on `LINK_CONNECTOR_ORGS`, the list route reads the health of each `connected` `link` row, once, under `redis_slots()`. It maps the health with `_link_code`. A fresh poll with Tally down gives `error` with `link_source_down`. No fresh poll gives `error` with `link_no_poll`. The route sends the poll time in `last_sync_at` and the age of the copy in `detail.copy_at`. A Redis fault keeps the stored row. An org off the flag reads no Redis. `linkStateLine` then says "TallyPrime is closed on OFFICE-PC. Reads use the copy of 14:05.", with the date when the copy is not from today. Out of scope: the flag flip | A test fails before the fix for each state, for an org off the flag, and for a Redis fault | `test_integrations_connections.py` and `src/app/integrations/lib/connectorLink.test.ts` | STANDARD UI, dark. Owner preview before the flag flip (D218) | LNK-4 |
| **LNK-5** | 3662 | 🔨 **BUILT (2026-12-04), dark.** Three public GET routes on the agent edge serve the update file, its detached Ed25519 signature and the installer (`connector_download.py`, `/connectors/download/manifest`, `/manifest.sig` and `/installer`). They read three fixed file names in the folder of `CONNECTOR_DIST_DIR`, take no path from the request, and answer 404 while `LINK_DOWNLOAD_ON` is off. The program (`tally_bridge/update/`) checks the update file once a day. It installs an update only when the signature holds under its pinned key, the version moves forward (no downgrade, no replay), and the sha256 and the size of the installer match. The pinned key ships EMPTY, and an empty key turns updates off with one log line. The real install step is a stub behind a seam, and it is off. The Connectors page shows a Download button in the pairing dialog while the signal `link_download` is true. Fences: `test_connector_download.py`, `test_tally_bridge_update.py`, `connectorPairing.test.ts` and `ConnectorPairModal.test.tsx`. **Waits on the owner:** LNK-Q3 (buy the code-signing certificate, so the build can sign the installer and the manifest, and so the pinned key and the build can ship) and LNK-Q4 (choose the place that serves the folder, then set `CONNECTOR_DIST_DIR` and `LINK_DOWNLOAD_ON` on the box). **Before the flip:** the gateway and the edge each read `LINK_DOWNLOAD_ON` from their own env, so set both. The runbook step before the flip is a `curl -I` on the installer path of the edge. It must answer 200. **Waits on the Windows job:** the real install step, the wire of the check into the service, and the clean Windows 11 test with no SmartScreen block. Advice for that job: hash the installer again from the handle that it executes. Or write it to a folder that only SYSTEM can write. Distribution: the signed installer, the update file and its signature check, and the address where Metorite serves them | A clean Windows 11 machine installs the program with no SmartScreen block. The program refuses an update with a bad signature | The tests of the program | STANDARD. Owner gate: the code-signing certificate (LNK-Q3). It gates the general release, not the rung 2 demo | LNK-0, LNK-Q3, LNK-Q4 |
| **LCJ-1b** | 5826 | 🔨 **BUILT (2026-12-09).** The console list carries `link_first_poll_at` on a paired `link` row after its first fresh poll with the source up, with no agent run (§3.8.6). The status of the row stays as stored. `mcp.link_display_state` shares `_link_write_wanted`, `_link_target` and the kind gate with the run read, and it writes no row. The connect guide reads the field. No flag. | `test_link_display_state_r8.py`: R8, two orgs, and a test that the display and the write agree. `connectGuide.test.ts` | HIGH | LCJ-1 |
| **LCJ-1e** | 5838 | 🔨 **PART BUILT (2026-12-10), dark.** **Built (1):** the page mounts the job `connect-tally` only when `guideEntries` holds the Tally entry. That needs `integrations:manage`, the connection list, `LINK_CONNECTOR_ORGS` and `CONNECT_GUIDE_ORGS`. The job opens the Connect Tally dialog, and `doJob.tsx` takes `do` out of the address. The command bar has no row for it, so the job is `ungated` (the shell bar flag does not apply). **Built (2):** the second step of the guide is an `open` step to `/integrations?view=connections&do=connect-tally`, in place of the point step on Add. The guide runner pushes a job link also when the member is already on the page (`guide.ts` `namesJob`). **Moved (3):** the admin offer is LCJ-1f (task 5998) | The job opens the dialog with both flags on, for a manager. It does nothing with a flag off, for a member with no `integrations:manage`, and before the list is read | `connectGuide.test.ts`, `guide.test.ts`, `test_guides.py`, `test_guide_tools.py` | STANDARD UI, dark. Owner preview before the flag flip (D218) | LCJ-1d |
| **LCJ-1f** | 5998 | 🔨 **BUILT (2026-12-10), dark.** Option C of LCJ-1e part 3. The guide manifest has no condition field, so the offer is one line in the chat block, beside the computer line of LCJ-3+4. `_tool_injection._tally_offer` gives the line `server_brief.TALLY_OFFER_LINE` when four things hold. The org is on `CONNECTED_SYSTEMS_ORGS`, `GUIDE_ORGS`, `CONNECT_GUIDE_ORGS` and `LINK_CONNECTOR_ORGS`. The folded check of the run grants `feature:integrations` and `integrations:manage`, the rights of the Add menu. `mcp.tally_link_present` reads False: no Tally `link` row in a state other than `disconnected`. That read is one `tenant_session(org)` read with the org of the run (R5). A member with no right gets no line, and a flag off keeps the block byte for byte. A fault gives no line. The line also needs the agent `orchestrator`, the one agent with `show_guide`, and a pass of `guide_tools.may_run`, which needs `admin:members:read` | A manager of an org with no Tally row gets the line as the last line of the block. A live, a stale or a waiting Tally row, a member with no right, a flag off and a fault give no line | `test_tally_offer.py`, `test_tally_offer_r8.py` (R8) | HIGH, dark. Owner preview before the flag flip (D218) | LCJ-1e, LCJ-3+4 |
| **LCJ-10** | 5684 | 🔨 **BUILT (2026-12-09).** The pause of the pairing form takes only an org with 1 or more wrong codes in the rolling 60 minutes (§3.8.12 row (a)). `gate()` in `acb_auth/connector_pairing.py` reads the count and the newest miss of the org in the same one statement, `_GATE_SQL`. `Retry-After` is the earlier of the end of the rolling count and the newest miss of the org plus 60 minutes. The ERROR line `connector_pair.paused`, `record_miss` and `_MISS_COUNT_SQL` do not change. No migration. Out of scope: the `LINK_DOWNLOAD_ON` flip, rows (b) to (m) and task 4953 | With more than 200 misses over 11 orgs, an org with 0 misses gets 200 or 422, never 429 `paused`. An org with 1 miss gets 429 `paused`, with the earlier `Retry-After`. The crossing org and the contributing orgs pause, a clean org does not, and the ERROR line comes once. The gate stays one statement | `test_connector_pairing.py`, R8 `test_connector_pairing_r8.py` | HIGH. 🟢 AGENT-SAFE build. 🔒 OWNER-GATE merge (D232.3). Rung 2 (§3.8.9) | LNK-2 |
| **LCJ-3+4** | 5680 | 🔨 **PART BUILT (2026-12-09).** STANDARD. 🟢 AGENT-SAFE build. 🔒 OWNER-GATE merge (D232.3). **Built (1):** a `connected` `link` row with no poll in 60 s gets one line in the chat block. The line reads "<computer> has not answered since <time>". The reader is `mcp.link_stale_meta`, and the row rule is `_row_may_attach`, so a member with no grant gets no line. The flags are `LINK_CONNECTOR_ORGS` and `CONNECTED_SYSTEMS_ORGS`. **Built (2):** the brief of a live Tally row asks the model to end its answer with "From TallyPrime on <computer>, <time>". A row with Tally closed gets none, because a copy answer names its age (TLY-4). The time is the last poll, in UTC. The computer name is data: it is folded, neutralised and quoted. **Not built (3):** the ask line and the Request access act. No such act exists yet. **Not built (4):** Try it in chat on the Connections row. The row holds no chosen company, and the program is not in this repo. Task 5622 is not touched. A row is in `needs_reconnect_meta` or in `link_stale_meta`, never both | The chat block holds the two lines with these exact words. Flag off, org off, no grant and a Redis fault give no line | `test_link_first_answer.py` | STANDARD. Rung 2 (§3.8.9) | LNK-4b, 5622 |
| **LCJ-5** | 5879 | 🔨 **BUILT (2026-12-10), dark behind `CONNECT_GUIDE_ORGS`.** The `integrations` needs source gives one `connection_attention` item for each `link` row that needs an admin (§3.11.5). `needs_pairing`: the credential ended, or no program took the approval in 10 minutes. `not_polling`: a `connected` row with no poll for more than 120 minutes of the company week (`work_schedule.working_minutes_between`). The one rule is `mcp.link_down_states`, and the Connections row reads it as `link_attention`. That row offers "Connect again", which opens the guide dialog on the code step. The item id is `integrations:link:<name>:<state>`, and its link is `/integrations?view=connections&reconnect=<name>`. No migration | One item for each connection, none for a member without `integrations:manage`, none with the flag off, and the same id on each read | `test_link_bell.py`, R8 `test_link_bell_r8.py`, `connectGuide.test.ts`, `needs.test.ts` | STANDARD | LCJ-1, LNK-4c |
| **TLY-1** | 3656 | Rung 1: the Tally program in address mode, through our tunnel, with read tools only. No Metorite code | The owner sees the demo of task 3655. The rung 1 tests of the build brief pass | The tests of the program | STANDARD | None |
| **TLY-2** | 3663 | Rung 2: the Tally program in link mode, as a Windows service with the setup page and the Tally checks of §3.8.13 | A second test org pairs, approves and reads its own Tally. After a restart of Windows with no user signed in, the service serves again. The program serves no call before the customer confirms the company name (rule j). A cut link comes back with no manual step. Disconnect stops the tools. The program ships a one-page setup guide (task 3663). A person outside the team follows it on a clean Windows machine and reaches a correct chat answer with no help. The guide asks for no router change and no open port | The tests of the program, with the test of rule j. Also `test_connector_link_contract.py`, if LNK-Q6 puts the program in this repo | STANDARD | LNK-3, LNK-4 |
| **TLY-3** | 3768 | The tray icon (§3.8.13): three states, and a click that opens the setup page | The icon shows each state within 10 seconds of a change. With the user signed out, the service still serves | The tests of the program | LOW. The owner may drop it | TLY-2 |
| **TLY-4** | 3769 | The local copy (§3.8.13): the first copy, the copy of changes by `AlterID`, the read from the copy with its age, the maximum age, the encryption and the deletes. The time of the last good copy on each poll | With TallyPrime closed, a read answers from the copy and names its age. A copy older than the maximum age answers nothing. The copy on disk is not plain text. Disconnect deletes it | The tests of the program, on a synthetic company with a known set of changes | STANDARD: book data on disk | TLY-2, LNK-Q8, LNK-Q9 |
| **TLY-4b** | 5571 | A ledger balance from the copy (§3.8.13 point 3): the ledger names request also fetches `OpeningBalance` (never `ClosingBalance`, never a period), `find_ledgers` and `ledger_statement` work the closing out from the copy and name its age | With TallyPrime closed, a member asks for a ledger balance and for a ledger statement, and each answer holds the balance and the age of the copy. A ledger with no opening answers "not given". The same holds when the books start before the copy window. It holds too when a copied voucher does not sum to zero. Past the maximum age, the answer is the same sentence as for the other tools | The tests of the program (`test_tally_bridge_copy_balance.py`). The re-record row R03c in `RERECORD.md` | STANDARD: program only, no Metorite code, no flag | TLY-4 |
| **CONN-1 to CONN-6** | 5627 to 5633, and 5637 | The Aroh Connector: one program with plug-ins, for Windows and macOS (§3.8.16). Parent task 5626 | §3.8.16.8 | §3.8.16.5 | LOW to HIGH, §3.8.16.8 | §3.8.16.8 |

### 7.5 Access rule slices (§3.9, task 3985)

ACC-1 comes first. ACC-2 and ACC-3 need it.

| Id | Rung | What | Gate | Done when |
|---|---|---|---|---|
| **ACC-1** (task 3987) 🔨 BUILT 2026-11-26, dark | 1 | Backend: the storage, the resolver step, the two routes, the audit line and the flag (§3.9.2 to §3.9.4). Modes: everyone, chosen people, chosen teams and admins only, with the two group-write rules | 🟢 AGENT-SAFE to build dark. HIGH risk. The flag flip waits for the owner preview | Rows ACC-a to ACC-g below |
| **ACC-2** (task 3988) 🔨 BUILT 2026-11-26, dark | 1 | The "Who can use" control on each connection (§3.9.5) | 🟢 AGENT-SAFE to build. STANDARD: UI, with an owner preview | Visual review passes in four contexts |
| **ACC-3** (task 3989) 🔨 backend BUILT 2026-11-27, dark. ACC-3b (task 4093) 🔨 tab BUILT 2026-12-05, dark | 1 | The integrations list in My access, and `GET /auth/me/integrations`. ACC-3 builds the route. ACC-3b builds the tab, the relay and the repair of a disabled MCP server | 🟢 AGENT-SAFE to build. HIGH: it shows access | A member sees their own result only. Each reason of §3.9.4 maps to its case. The `allowed` of an MCP row equals the resolver and the chat authorizer. The `allowed` of an API row equals the `_resolve` of the call route, and only a connection of the organization shows, with `API_CONNECTIONS_ORGS` on. A member of the seeded role reads `admin-only` on a connected API row. No body names another member, a team or `set_by`. A guest sees no service name. Org B changes nothing in org A (`test_auth_me_integrations.py`, `test_auth_me_integrations_r8.py`, which is on `r8.must_run`) |
| **ACC-4** (task 3990) | 2 | The chat tool for admins, behind a card | 🔴 Waits for the owner decision of PAR-6b | Chat parity row |

**ACC-1 acceptance, R8** (`test_integration_access_r8.py`, two organizations, a real database):

- **ACC-a.** With no rule, the resolved access of each of the five roles is the same as today.
- **ACC-b.** For a refused member, the run authorizer refuses `mcp-x`, and `_maf_servers` drops the server. The `api-y` route answers 404. `_may_use` answers False. `build_integrations` drops a `_REGISTRY` key that a stored rule refuses, but the route takes no such rule (§3.9.2).
- **ACC-i (fix round 2).** A PUT on each `_REGISTRY` key answers 422. A stored rule of one shows with `listed: false`, and `everyone` clears it.
- **ACC-c.** A listed person passes. A new member is refused. A listed group member passes, and a removal refuses at the next resolve with no restart.
- **ACC-d.** A holder of `integrations:manage` passes. A member with an exact allow override is refused. A guest on the list is refused.
- **ACC-e.** A shared session with a refused participant denies, for an email, group or org subject. A delegated run also denies.
- **ACC-f.** Organization B does not change. The first write on empty settings persists, and a second key keeps the first.
- **ACC-g.** A malformed rule and a failed read refuse integrations only. Neither raises, and neither marks the access tables as missing.
- **ACC-h (fix round 1).** A purge takes the address off each rule, and the resolver refuses the same address when it joins again. A PUT waits for a member write that passed the gate, and a gate waits for a rule write, then reads it.

**ACC-1 acceptance, hermetic** (`test_integration_access_rules.py`):

- Both routes answer 404 for an organization off the flag, and 403 without either permission.
- An unknown service, group or address, and `org`, answer 422. So does each key of `_REGISTRY`.
- Each write records the audit line and clears the cache.
- Each service name equals the output of `mcp_service` in both modules, and of `api-<template>`.
- The preview shows the rule as the source.
- The group-write gate of §3.9.2 holds.

### 7.6 Connection lifecycle slices (§3.11, epic task 5236)

**Nothing in this table is built unless its row says so.** FLOW-0 (task 5239)
is the spec. Each fence is the rule of R7. Until the test lands, the rule is
advisory.

| Id | What | Tier | State | Fence of each rule |
|---|---|---|---|---|
| **FLOW-1** (task 5240) | The granted scopes of the token answer (`api_connections.md` §2.2), and the three keys of §3.11.3 | HIGH, 🟢 AGENT-SAFE | **Built** (2026-12-05), gateway only. `connect.attention` is the one function | The scopes of an answer with and without `scope`: `test_api_ops_approval.py` (extended). The order of the states, `missing`, no secret: `test_integrations_connections.py` (extended). Two orgs: `test_api_connections_r8.py` (R8) |
| **FLOW-2** (task 5241) | The rest of the soft re-approval (`api_connections.md` §2.2): a new write refuses only itself, and the org templates follow | HIGH | **Part built** by PR 3798 (task 5219). The rest is not built | `test_api_ops_approval.py` and `test_api_org_templates.py` (extended) |
| **FLOW-3** (task 5242) | One state and one act on the card, the Connected row, the side panel and the "Connect an API" dialog. No client computes a state | STANDARD (UI) | **Built** (2026-12-27). `lib/connectionActs.ts` is the one table. PR 3799 and PR 3803 were its first parts. **Finish setup** starts the sign-in again, because no answer carries the pick. An org template gets its state and no button, because the console has no add-API path for it yet | `connectionActs.test.tsx`: one case for each state of §3.11.2 on each surface, and the non-admin case. `e2e/integrations-connection-acts.spec.ts`: the disconnect, then Connect again, then the consent |
| **FLOW-4** (task 5243) | Safe disconnect, Undo, and one-click reconnect (`api_connections.md` §2.11) | HIGH, AGENT-SAFE. The flip of `API_RECONNECT_ORGS` waits for the owner preview | **Built dark** (2026-12-27): the reconnect and the mark in the pick sheet. On main before: the Undo (PR 3803), the two audit events, and the used-by text of the confirm (IN-10a, PR 3780) | The same row, the kept grant, the auto-pick: `test_api_connect_reconnect.py` and `test_api_connect_r8.py` (R8). Undo: `connections.test.ts`. The mark: `apiConnect.test.ts`, `ApiConnect.test.tsx` and `e2e/integrations-connection-acts.spec.ts` |
| **FLOW-5** (task 5244) | The deep link and the chat reconnect line (§3.11.4, §3.11.5) | STANDARD | **Built** (2026-12-28). The chat line is dark behind `API_RECONNECT_ORGS`. The page answers the link with no flag, and nothing gives the link while the flag is empty | The link grammar and the non-admin line: `apiConnect.test.ts`. The dialog, one time, then the consent: `e2e/integrations-connection-acts.spec.ts`. The chat line by permission: `test_api_chat_tools.py` (`test_flow5_*`) |
| **FLOW-6** (task 5245) | The admin bell (§3.11.5) | STANDARD | **Built** (2026-12-28), dark behind `API_RECONNECT_ORGS`. No migration | One item until the state changes, admins only: `test_shell_needs.py` (`TestTheApiConnectionBell`), and R8 `test_api_connect_r8.py` (`test_flow6_*`) |
| **FLOW-6b** (task 7255) | One failed part of the bell keeps the other rows (§3.11.5) | LOW | **Built** (2026-12-30). It has no flag of its own, and each part keeps its flags. No migration | The other two parts keep their rows, and no empty `ok` after an error: `test_shell_needs.py` (`TestOnePartOfTheIntegrationsBellFails`) |
| **NAV-1** (task 5237) | The sidebar is dead after a reload | LOW | **Built** (2026-12-27), a test only. The cause was not reproduced. The page reloads one time when a release removed its code file (`UpdateNotice.tsx`), and the rail waits for the shell read | `e2e/integrations-rail.spec.ts` |
| **CONN-7h** (task 5791) | Scope: the Windows service serves a local named pipe (`windows/setup_pipe.py`). The tray click asks it first, then falls back to the consent prompt. The installer records the SID of the person in its session. The setup guard takes the live pipe key through one extra key check. Acceptance: (1) the installer, and an administrator whose token is elevated or has UAC off, open setup with no consent prompt. (2) Each request makes a new key, which ends the older key, and a key ends after 15 minutes. (3) The service and the WebView2 window never put the key in a file, in the log or on a command line. Open gap: on a PC with no WebView2, the browser fallback starts the browser with the address, so the key is on that command line and in the browser history for 15 minutes. (4) The pipe DACL admits SYSTEM, the administrators and the installer SID, and nobody else. (5) When the pipe fails, the click shows the consent prompt, and the stored setup secret works as before. Open gap: an administrator with a filtered token gets the consent prompt | HIGH: secrets, identity | **Built** (2026-12-09), program only. The Windows job must run the real pipe tests | `test_tally_bridge_setup_pipe.py`. The real pipe tests run only on Windows, and the "must pass, not skip" step of `tally-bridge-windows.yml` holds them |

**The rung (D211).** The epic has one rung. Its demo task is 5246. The demo, on
production: an admin sees one state and one act for Zoho Books, disconnects it,
and connects it again with one click. The chat and the bell give the link when
it needs an admin.

---

## 8. Verification commands

**FLOW-1 (task 5240, §3.11).** Run from the repo root. The R8 files must show
no skip.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -p no:xdist -rs tests/unit/test_api_ops_approval.py \
  tests/unit/test_integrations_connections.py tests/unit/test_api_connect_zoho_books.py \
  tests/unit/test_crm_sources_zoho.py tests/unit/test_api_connect_salesforce.py \
  tests/unit/test_api_connections_r8.py tests/unit/test_api_connect_r8.py \
  tests/unit/test_integrations_connections_r8.py
```

**The earlier slices.**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_integrations_env_hardening.py \
  tests/unit/test_integrations_mail_app_keys.py \
  tests/unit/test_credential_tenant_threading.py \
  tests/unit/test_mt0d_per_org_credentials.py \
  tests/unit/test_mcp_servers_org_scope.py \
  tests/unit/test_integration_env_scoping.py \
  tests/unit/test_org_access_credentials.py \
  tests/unit/test_integrations_in0.py \
  tests/unit/test_integrations_mcp_tenant_r8.py \
  tests/unit/test_mcp_registry_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/missingIntegrations.test.ts src/app/integrations
```

Each slice adds its own test file to this list.

**Verify IN-10a (§3.7 rule 2).** No R8 suite may skip.

```bash
export METORITE_SCRATCH_SLOT=<a free slot>
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_integrations_used_by.py \
  tests/unit/test_integrations_used_by_r8.py tests/unit/test_integrations_connections.py \
  tests/unit/test_integrations_admin_tools.py tests/unit/test_chat_parity.py -q -rs
cd workbench/control_plane && npx vitest run src/app/integrations
```

**Verify ACC-1 (§3.9).** The first two files are new. No R8 suite may skip.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_integration_access_rules.py tests/unit/test_integration_access_r8.py \
  tests/unit/test_org_access_credentials.py tests/unit/test_delegated_integration_filter.py \
  tests/unit/test_maf_mcp_injection.py tests/unit/test_maf_mcp_confirm.py tests/unit/test_api_connections_r8.py \
  tests/unit/test_admin_groups.py tests/unit/test_identity_pool_timeout.py tests/unit/test_member_of_org_read.py \
  tests/unit/test_session_authority.py tests/unit/test_org_access_control.py \
  tests/unit/test_org_access_enforcement.py tests/unit/test_studio_live_preview.py -v -rs
uv run ruff check packages/acb_auth apps/services/gateway/gateway/routes/admin
```

**Verify ACC-3 (§3.9.4).** The first two files are new. No R8 suite may skip.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_auth_me_integrations.py tests/unit/test_auth_me_integrations_r8.py \
  tests/unit/test_integration_access_rules.py tests/unit/test_integration_access_r8.py \
  tests/unit/test_org_access_enforcement.py tests/unit/test_auth_me_features.py \
  tests/unit/test_api_call_egress.py tests/unit/test_api_call_limits.py tests/unit/test_api_connections_r8.py -v -rs
uv run ruff check packages/acb_auth apps/services/gateway/gateway/routes/admin \
  apps/services/gateway/gateway/routes/api_connections.py
```

**Verify ACC-3b (§3.9.5).** Run the ACC-3 block first. Then run these.

```bash
timeout 540 uv run pytest tests/unit/test_chat_parity.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run \
  src/app/people/lib/myIntegrations.test.ts src/app/api/me/integrations/route.test.ts src/lib/theme/
```

**Verify ACC-2 (§3.9.5).**

```bash
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations
cd ../.. && uv run pytest tests/unit/test_chat_parity.py
```

**Verify WS-LNK (§3.8, APPROVED, D232).** Each test file below is new, except `test_pack_guards.py` and `test_tenant_redis.py`. LNK-1 to LNK-3 write the new files. LNK-2 also changes `test_connector_link_shape.py`, `test_tenant_coverage.py`, `test_db_engine_seam.py`, `test_crm_connection_scan.py` and the two staging suites.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_connector_pairing.py tests/unit/test_connector_pairing_r8.py \
  tests/unit/test_connector_link_shape.py tests/unit/test_connector_link_r8.py \
  tests/unit/test_connector_link_door.py tests/unit/test_connector_link_transport.py \
  tests/unit/test_connector_link_injection.py tests/unit/test_connector_link_access_r8.py \
  tests/unit/test_pack_guards.py tests/unit/test_tenant_redis.py -v -rs
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations
```

No R8 suite may skip.

**Verify LNK-3a (§3.8.5).** No R8 suite may skip. `LINK_R8_REDIS_URL` names a private Redis 7. Without it, the class `TestTheClaimOnARealRedis` skips, and the rest of the R8 file runs on a fake under the real tenant wrapper.

```bash
export METORITE_SCRATCH_SLOT=<a free slot>
eval "$(bash scripts/dev_db.sh --export)"
docker run -d --rm --name lnk3-r8-redis -p 127.0.0.1:16407:6379 redis:7-alpine
LINK_R8_REDIS_URL=redis://127.0.0.1:16407/0 timeout 1200 uv run pytest \
  tests/unit/test_connector_link_door.py tests/unit/test_connector_link_r8.py \
  tests/unit/test_connector_pairing.py tests/unit/test_connector_pairing_r8.py \
  tests/unit/test_tenant_redis.py tests/unit/test_crm_connection_scan.py \
  tests/unit/test_db_engine_seam.py tests/unit/test_tenant_coverage.py -v -rs
uv run ruff check packages/acb_auth apps/services/agent_edge
```

**Verify LNK-3b (§3.8.3, §3.8.5).** No R8 suite may skip. `LINK_R8_REDIS_URL` names a private Redis 7. Without it, the R8 file runs on the fake under the real tenant wrapper, and the R8 class of LNK-3a skips.

```bash
export METORITE_SCRATCH_SLOT=<a free slot>
eval "$(bash scripts/dev_db.sh --export)"
docker run -d --rm --name lnk3-r8-redis -p 127.0.0.1:16407:6379 redis:7-alpine
LINK_R8_REDIS_URL=redis://127.0.0.1:16407/0 timeout 1200 uv run pytest \
  tests/unit/test_connector_link_transport.py tests/unit/test_connector_link_injection.py \
  tests/unit/test_connector_link_transport_r8.py tests/unit/test_connector_link_shape.py \
  tests/unit/test_connector_link_door.py tests/unit/test_connector_link_r8.py \
  tests/unit/test_studio_live_preview.py tests/unit/test_studio_mcp_tools.py \
  tests/unit/test_studio_preview_sends_nothing.py \
  tests/unit/test_maf_mcp_injection.py tests/unit/test_mcp_outbound_pin.py \
  tests/unit/test_crm_connection_scan.py tests/unit/test_studio_connection_ask.py -v -rs
uv run ruff check packages/acb_auth apps/services/gateway/gateway/connections \
  apps/services/gateway/gateway/outbound_guard.py
```

**Verify LNK-3c (§3.8.7 rules d and g).** No R8 suite may skip. `LINK_R8_REDIS_URL` names a private Redis 7, as for LNK-3b.

```bash
export METORITE_SCRATCH_SLOT=<a free slot>
eval "$(bash scripts/dev_db.sh --export)"
LINK_R8_REDIS_URL=redis://127.0.0.1:16407/0 timeout 1200 uv run pytest \
  tests/unit/test_connector_link_injection.py tests/unit/test_connector_link_access_r8.py \
  tests/unit/test_mcp_result_untrusted_frame.py tests/unit/test_mcp_tool_error_text.py \
  tests/unit/test_integration_access_r8.py -v -rs
```

**Verify LNK-4b (§3.8.12 row (j)).** No R8 suite may skip. `LINK_R8_REDIS_URL` names a private Redis 7, as for LNK-3b. Check the gate first: 10 GB or more free, and a 1-minute load under 60.

```bash
free -g; uptime
export METORITE_SCRATCH_SLOT=<a free slot>
eval "$(bash scripts/dev_db.sh --export)"
LINK_R8_REDIS_URL=redis://127.0.0.1:16408/0 timeout 1200 uv run pytest \
  tests/unit/test_connector_link_transport.py tests/unit/test_connector_link_transport_r8.py \
  tests/unit/test_connector_link_door.py tests/unit/test_connector_link_r8.py \
  tests/unit/test_connector_pairing.py tests/unit/test_connector_pairing_r8.py \
  tests/unit/test_connector_link_injection.py tests/unit/test_crm_connection_scan.py -v -rs
uv run ruff check packages/acb_auth apps/services/agent_edge apps/services/gateway/gateway/connections
# (b) also: test_enabled_meta_link_filter, test_studio_mcp_catalog(_r8), test_studio_mcp_tools(_r8), test_studio_live_preview(_r8),
#   test_connection_facts, test_connected_systems_block, test_skill_mcp_reach,
#   test_unknown_tool_withheld, test_pack_choose_server_words, test_loader_replaces_handoff
# (d) also: test_integrations_connections(_r8), and in workbench/control_plane:
#   npx tsc --noEmit && npx vitest run src/app/integrations
```

**Verify LNK-2 (§3.8.4).** No R8 suite may skip.

```bash
# Slots are shared between lanes, and the H3 fixture drops a database.
# Pick a free slot: one whose containers `docker ps` does not list.
export METORITE_SCRATCH_SLOT=<a free slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 1800 uv run pytest tests/unit/test_connector_pairing.py tests/unit/test_connector_pairing_r8.py \
  tests/unit/test_connector_link_shape.py tests/unit/test_tally_bridge_link.py \
  tests/unit/test_integration_access_rules.py tests/unit/test_integration_access_r8.py \
  tests/unit/test_mcp_registry_r8.py tests/unit/test_integrations_connections_r8.py \
  tests/unit/test_tenant_coverage.py tests/unit/test_db_engine_seam.py \
  tests/unit/test_crm_connection_scan.py tests/unit/test_org_access_enforcement.py \
  tests/unit/test_staging_export.py tests/unit/test_staging_minimise_r8.py -v -rs
uv run python scripts/gen_tenant_migration.py --dry-run
```

---

## 9. Fences (R7)

| Rule | Fence | Slice |
|---|---|---|
| No integrations route writes the process environment | A new AST fence over `routes/integrations.py` and `routes/oauth.py` | IN-0 |
| Every integrations writer requires `integrations:manage` | A route walk, in the shape of the `GATED_ROUTERS` walk in `test_org_access_enforcement.py` | IN-0 |
| The MCP list binds the tenant and returns no secret | R8, two orgs | IN-0 |
| A customer-typed URL passes the egress guard | A test with private and metadata addresses | IN-0 |
| No response of the read model holds a credential | A sentinel fence | IN-1 |
| A customer key reaches only its own org's run | R8 | IN-3 |
| A local connector row never takes a URL, and a URL row never skips the guard | `test_connector_link_shape.py` (new) | LNK-1, LNK-3 |
| A link credential reaches only the queue of its own connection | R8, two orgs, `test_connector_link_r8.py` (new) | LNK-3 |
| Only a credential that the lookup refuses gets 401 `revoked`. An org off the flag gets 403, and an outage gets 503. A reply over 1 MiB gets 413 | `test_connector_link_door.py` (new) | LNK-3a |
| The door takes the org and the connection from the credential row, never from a body field, a header or a query | `test_connector_link_door.py` and R8, `test_connector_link_r8.py` (the `..._with_the_ids_of_org_b_...` cases) | LNK-3a |
| A run with no member gets no link tool | `test_connector_link_injection.py` (new) | LNK-3 |
| One function picks the client of an MCP row. The chat and Studio call it, and neither calls `mcp_client` itself | `test_connector_link_shape.py`, `test_studio_live_preview.py`, `test_studio_mcp_tools.py` | LNK-3b |
| A link client sends only to the link URL, refuses a 3xx, answers GET and DELETE with 405, caps a reply at 1 MiB, and raises `ReadTimeout` after 30 s | `test_connector_link_transport.py` (new) | LNK-3b |
| A run leaves out a `link` row with no poll in 60 s, and the first poll moves the row to `connected` through the store | `test_connector_link_transport.py` and R8, `test_connector_link_transport_r8.py` (new) | LNK-3b |
| Disconnect deletes the link keys of the connection, and no key of another | `test_connector_link_transport.py` and R8, `test_connector_link_transport_r8.py` | LNK-3b |
| "Only these people" holds for a member who joins later, in the chat, in Studio and in a shared session | R8, `test_connector_link_access_r8.py` | LNK-3c |
| The pairing start names no org, and the pending record holds no tenant data | `test_connector_pairing.py` | LNK-2 |
| The gate frames each link answer, and the answer marks the session. With no mark, the gate does not show the answer | `test_connector_link_injection.py` | LNK-3c |
| The pending record serves one approval and one poll | R8, `test_connector_pairing_r8.py` | LNK-2 |
| A link credential opens no other door: not `/mcp`, not an agent token, not the sandbox door. A box token is not a link credential | R8, `test_connector_pairing_r8.py` (the hole fence) | LNK-2 |
| Only the approval calls `mcp.save_link`, also through an alias, a bare reference or `getattr` | `test_connector_link_shape.py` | LNK-2 |
| The MCP list, the test error and a log record at a root handler show only the mask of an MCP server URL, and the run gets the full URL. A save of a stale or changed mask gets 409. No route returns a raw server URL in the shapes that the docstring of the reader fence names. The fence is advisory beyond them (R7) | `test_mcp_url_mask.py`, `test_mcp_url_reader_fence.py` and R8, `test_mcp_url_masked_r8.py` (new) | INT-SEC-1a |
| The self view names no other member | R8, `test_auth_me_integrations_r8.py` (new), and the sentinel of `test_auth_me_integrations.py` | ACC-3 |

---

## 10. Decision and questions

### D96 — Integrations: connect in the app, manage in one console, over one registry (2026-10-11)

*The owner asked on 2026-10-11 whether an integration belongs in its app or in a
separate app, and asked the orchestrator to decide. The orchestrator decided
and told the owner the same day. The owner may overrule it.*

- **D96.1** A connect flow lives in the app that needs it. The console links to
  it and never repeats it.
- **D96.2** The Integrations app is an admin console over one registry. It also
  holds the connections that have no app, such as MCP servers.
- **D96.3** A customer credential never enters the process environment or
  `.env`. It reaches a run as an argument.
- **D96.4** An MCP server is a connection, and MAF agents get an MCP client
  (WS-8c).

**Why not one central connect page.** The app knows its scopes, its mode and its
import. Email already proved the in-app flow (D-EM-1). And the central page of
today is where every hole of §2.2 lives.

### Questions

| Id | Question | Recommendation |
|---|---|---|
| **Q1** | Ship IN-0 now, although a key set on the page stops reaching agents until IN-3? | **Decided: yes** (orchestrator, 2026-10-11, a security fix inside the dev window). The startup copy is already inert on prod, so almost nothing stops working |
| **Q2** | Custom APIs ("Add API" with a model-written schema) and plugins: keep, or retire? | Retire. 0 rows on prod, no reader, an unmetered model call. Bring them back on the registry when a customer asks. **Answered 2026-12-01 (D-API-6, amended):** AI Discovery stays on the template seam. The key-only rows and the plugins retire (`api_connections.md` §2.14) |
| **Q3** | Should a member see the console, read-only, for their own connections? | No. A member sees their connections in each app. The console is for admins |

### Local connector questions (WS-LNK, §3.8, 2026-11-17)

The owner answers these on task 3653. LNK-Q1 gated LNK-2, and the owner answered it on task 3659. LNK-Q7 gates LNK-3. LNK-Q2 gates LNK-4. LNK-Q3 gates the general release, not the rung 2 demo. LNK-Q8 and LNK-Q9 gate TLY-4.

| Id | Question | Recommendation |
|---|---|---|
| **LNK-Q1** | What does "company domain" mean? | ✅ **Answered (owner, task 3659, 2026-12-01): a label only.** Metorite shows the typed domain to the approving admin. When it differs from `organization.domain`, Metorite warns and asks the admin to confirm again. It grants nothing. The org comes only from the approving admin's session. The other reading, each customer's own web address with a tunnel, stays an advanced option for a customer with its own IT team |
| **LNK-Q2** | What does the data notice say? May the books go to every vendor of the router chain? | The notice names each vendor that can read the data, and the admin accepts it at the approval. No rule covers accounting data today, because D126 covers issue reports only. The owner decides whether a connector pins its calls to some vendors |
| **LNK-Q3** | Which code-signing certificate: EV or OV? | EV, for the general release. It stops the SmartScreen warning at once. An OV certificate builds trust over weeks of downloads. An unsigned or OV-signed test build serves the rung 2 demo. The owner buys the certificate |
| **LNK-Q4** | Where does Metorite serve the installer and the update file? | A path on the public host of the link door, so the program trusts one host. The update file carries the signature that LNK-5 checks |
| **LNK-Q5** | What product name does a customer see in the installer and in Metorite? | The owner picks it. The build uses a working name until then |
| **LNK-Q6** | Which repository holds the program? | This repository, so CI tests both sides of the link contract in one run |
| **LNK-Q7** | May a run with no member use a link tool? | No. Refuse it (rule c of §3.8.7). **The safe default is built (LNK-3 audit, 2026-12-01):** the refusal, until the owner answers. A batch, scheduled or webhook run gets no MCP server today. Rule c closes the rest: a run that reaches the injection with no member, such as a `system:` principal. A later slice can give such a run a named member |
| **LNK-Q8** | Does a copy of the books also live in Metorite, so that reads work while the customer's machine is off? | No, not now. The copy stays on the customer's machine (§3.8.13). A copy in Metorite moves the books into our database, and the data notice of LNK-Q2 must then say so. Ask again if customers' machines are off too often |
| **LNK-Q9** | The default interval of the local copy, and its default maximum age | Every 30 minutes while TallyPrime is open, and a maximum age of 7 days. The admin can change both. Each answer from the copy names its age, so the member judges it |

### Business Central on-premises questions (BC-OP, §3.8.15, 2026-12-08)

Ishaan asks BC-Q1 to BC-Q7 of Bjain through Sahil. The build does not wait.

Bjain answered BC-Q1, BC-Q2, BC-Q6 and part of BC-Q3 on 2026-12-09. §3.8.15.11 holds the answers. The port of BC-Q3, and BC-Q4, BC-Q5 and BC-Q7, stay open. Each row names the default that the build takes until the answer comes. BC-Q8 to BC-Q10 are for Ishaan's fleet.

| Id | Question | Default until the answer |
|---|---|---|
| **BC-Q1** | Which BC version and update runs on the server? Which region and language does the BC user of the program have? | BC 17 or later, so `api` mode. The reader also builds `odata` mode. The parse of the `trialBalances` amounts takes the format of the first recorded answer |
| **BC-Q2** | Which credential type does the BC server instance use: `Windows` or `NavUserPassword`? | Both modes get built. `basic` with a web service access key comes first |
| **BC-Q3** | Are `ODataServicesEnabled` and `ApiServicesEnabled` on? Which OData port, and is it HTTPS with a trusted certificate? | Port 7048 is the default. Bjain uses port 1095 (10 Dec 2026). HTTPS and `verify`. The Test of the setup page names each missing setting |
| **BC-Q4** | Which companies may the chat read? | None. The admin of Bjain picks them on the setup page |
| **BC-Q5** | Are page 25 and page 29 published as web services, and under which service names? | `CustomerLedgerEntries` and `VendorLedgerEntries`. The two tools refuse with the page number until the admin publishes them |
| **BC-Q6** | Which Windows machine runs the program? Can it reach the BC OData port? | A machine in the office that is on all day. The Test proves the reach |
| **BC-Q7** | Is there a BC test server, or a copy, where a person can run the recorder of BC-OP-5? | The SYNTHETIC fixtures and the fake server. A recorded case stays open until the person runs it |
| **BC-Q8** | Does the program also offer the sign-in as the service's own Windows account, with no stored password? | No. The service runs as LocalSystem, and a BC user list rarely holds a computer account |
| **BC-Q9** | Does one install serve both Tally and BC? | No. One install serves one kind (BC-D4, BC-D5) |
| **BC-Q10** | Can `pyspnego` accept an NTLM handshake on Linux for the fake server? | BC-OP-2 checks it. If it cannot, the fake replays a recorded handshake |

### Access rule questions (§3.9, task 3985)

The owner answers these on task 3985. The default is not open: the owner ask of 2026-11-26 names "everyone" as the default. The agent decides that an admin always keeps access, because an admin can open any rule again. The owner may overrule it.

| Id | Question | Recommendation |
|---|---|---|
| **ACC-Q2** | May a team decide who keeps an integration? A change of that team's members then also needs the access right | ✅ **Yes** (owner, task 3985, 2026-11-26, answer to "Yes to all three"). A team only narrows, and it gives no permission |
| **ACC-Q4** | Do the app connections (CRM Zoho, mailboxes, WhatsApp, Google) get a rule in a later slice? Do the built-in agent connectors (the keys of `_REGISTRY`) get one? | Later, one app at a time. The assistant and agents come first. A built-in connector first needs a check in `credential()` or in each tool that reads it. Today `credential()` reads the process environment first, so a rule would stop nothing (ACC-1 fix round 2) |
