# CONN-3

Tier: HIGH

Gate: AGENT-SAFE. After CONN-2 and API-8b. Part of O12. Dark behind `STUDIO_CONNECTION_READS_ORGS`. A flip is the `enforcement-flip` act. No migration.

🔨 **BUILT, dark (2027-01-01, task 7440).** Demo: an installed app shows the rows of one read operation of an "Add API" connection.

The name CONN-3 in this file means task 7440. `integrations_console.md` §3.8.16 uses the same CONN names for other work.

## What

**A published app reads from an "Add API" connection of the company.** The app names the connection and the operation. The gateway calls the API with the credential of the company. The credential never reaches the app. `api_connections.md` owns the call, the limits and the credential.

    "connections": [{"name": "api:zoho_books", "as": "org"}],
    "actions": [{"id": "read_invoices", "uses": "integration:zoho_books.list_invoices"}]

A screen reads with `door.read({action: "integration:zoho_books.list_invoices", args})`. The answer is one row, `{result, truncated}`, the shape of CONN-1.

## The decisions (2027-01-01)

The auditor asked for six decisions. Each one takes the strict default.

1. **B1, the right of the viewer.** The door uses `granted()` of `routes/api_connections.py` with no change. The viewer needs `integrations:use:api-<name>`, and `integrations:manage` while the connection says `grant = admin`. Each connect flow writes `grant = admin`. So today only an admin sees rows. Another member gets one plain sentence. A wider grant is a slice of `api_connections.md`, not of Studio.
2. **B2, the pin.** The admin approved one connection and one consent (I9b-2). The door passes `connection_id` and `consent_id` to `read_for`. The read compares both in the row, and again under the lock of the credential. `connect.ops_approved` runs at each read too. The pin needs no migration.
   **The limit, D-API-10.** A template with scopes, such as Zoho Books, closes only when a write operation changes. A release that moves a class A operation to another path of a known scope does not close the read.
3. **B3, the limits.** The counters are those of the API seam: 60 calls a minute for a member, and 300 for an org. The daily budget of the connection counts each read too. The chat and the apps share these counters. Each app also has its own daily share (CONN-3b). The door keeps no answer, so each read is one call.
4. **B4, the answer.** The answer is `{result: <data>, truncated: false}`. An answer over the cap is a 502 `api_too_large`, and never a part. An operation with kept fields answers a table, `{<items>: {columns, rows}}`.
5. **B5, the flags.** `STUDIO_CONNECTION_READS_ORGS` and `API_CONNECTIONS_ORGS` must both hold the org. An org template also needs `API_DISCOVERY_ORGS`. The door checks `API_CONNECTIONS_ORGS` itself, because `read_for` does not.
6. **B6, the non-goals.** See below.

## The rules

1. **Class A only.** The class comes from the template at the read, and never from the catalog.
2. **A person at a screen only.** This is rule 2 of CONN-1, with the same direct proof.
3. **An approved org install only.** This is rule 3 of CONN-1.
4. **One egress seam.** The door calls `read_for`, and it copies no step of it. Fence: `tests/unit/test_api_call_egress.py`.
5. **No text of the API in a refusal.** `upstream_error` holds words of the API. The door drops them, and it answers a fixed sentence. Each code of a failed API read starts with `api_`.
6. **The no-save rule** of CONN-1 counts an API read too. An action counts only when a version names `api:<name>` under `connections`. A tool of a workflow has the same shape and no such name, so its app still saves. The page uses the same test. The save stays closed while `API_CONNECTIONS_ORGS` is off and `STUDIO_CONNECTION_READS_ORGS` is on. Such an app reads nothing more, but an open tab can still hold rows of the time before.
7. **The read mark.** With `connection=1`, the door runs an `mcp:` action or an `integration:<name>.<op>` action of an API. It runs nothing else. The page sends that read with `connection_reads` of CONN-1. With `API_CONNECTIONS_ORGS` off, the gateway refuses it.
8. **A clash of names closes the read.** A workflow tool and an API operation can have one id. Then the catalog holds the tool only, and the door refuses the read.

## Non-goals

A write. A `total` or a `summary` of an operation. A live read in a draft preview. A member account. A wider grant (B1). A Reconnect in the app (CONN-4).

## Known limits

- The MCP edge reads its own env file, as in CONN-1. The guide needs both flags there too. A flip with `scripts/flag_flip.py` writes both there (CONN-3b).
- A viewer with no grant and a connection that is gone give one sentence, because the seam gives one answer for both.
- The queue of approvals says "account" or "key" from the template. It does not name the person who signed in.
- `provider_label` drops `api:` for each caller, and not for an app only. So `api:acme` and `mcp:acme` both read "acme". The approval screen shows the kind beside the name (CONN-3b).

## Two follow-ups of PR 5559 in the same pull request

The review of CONN-1 (PR 5559) left two repairs, and CONN-3 carries them.

1. **The order of the queue.** A row that an admin can approve comes first. The rows with no connection follow, so they never fill the page. Each part has the oldest publish first.
2. **The sentence of a 503.** A code screen shows the sentence of the gateway for a 503 of a connection. Before, it said that the app is busy.

## FILES

- `packages/acb_common/acb_common/studio_manifest.py`, `studio_flags.py`, `studio_connection_rules.py`, `flag_registry.py`
- `packages/acb_playbook/acb_playbook/loader.py`, `kit_zip.py`, and `packages/acb_skills/acb_skills/studio_tools.py`
- `apps/services/gateway/gateway/routes/api_connections.py`, `connections/api_egress.py`, `connections/shared_token.py`, `connections/store.py`, `connections/labels.py`
- `apps/services/gateway/gateway/routes/studio/actions.py`, `invoke.py`, `connection_read.py`
- `apps/services/gateway/gateway/studio/account_queue.py`, `studio/packages_store.py`, `package_host/viewer.py`, `routes/agent_kit.py`, and `agent_edge/playbook_gate.py`
- `workbench/control_plane/src/lib/studio/doorVet.ts`, `realDoor.ts`
- `workbench/control_plane/src/app/build/apps/lib/ccBridge.ts`, `src/app/studio/package-preview/AppFrame.tsx`

## VERIFY

- `uv run pytest tests/unit/test_studio_api_reads.py tests/unit/test_studio_connection_reads.py tests/unit/test_api_call_egress.py`
- `uv run pytest tests/unit/test_studio_api_reads_r8.py tests/unit/test_studio_connection_reads_r8.py` on a real Postgres, with 0 skips
- `npx vitest run src/lib/studio src/app/studio src/app/build/apps` in `workbench/control_plane`

## Done when

An installed app shows the rows of one read operation of an API that the company added. Each attack case of CONN-1 has a twin. With a flag off, each answer is the answer of before.
