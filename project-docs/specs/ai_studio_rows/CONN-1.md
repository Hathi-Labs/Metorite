# CONN-1

Tier: HIGH

Gate: AGENT-SAFE. After I9b-2, B1b-3 and I11a. Dark behind `STUDIO_CONNECTION_READS_ORGS`. A flip is the `enforcement-flip` act. No migration.

🔨 **BUILT, dark (2026-12-31, task 7421).** Demo: an installed app shows the rows of an MCP server that the company added.

## What

**A published app reads from an MCP server of the company.** The app names the connection and the action. The gateway calls the tool with the credential of the company. The credential never reaches the app.

    "connections": [{"name": "mcp:erp", "as": "org"}],
    "actions": [{"id": "read_molds", "uses": "mcp:erp.list_molds"}]

A screen reads with `door.read({action: "mcp:erp.list_molds", args})`. The answer is one row, `{result, truncated}`, the shape of the live preview (I11b).

## The rules

1. **Class A only.** The class comes from a fresh `tools/list`, never from the catalog. A tool that writes, a tool with changed text and a server that always asks are refused.
2. **A person at a screen only.** The call needs the direct proof of the BFF. Mira, an outside agent, an agent run, a sandbox call, a `run_as` run and a workflow are refused.
3. **An approved org install only.** The version that runs must be the version of an org install, with review status `approved`. The owner reads through the same install, and its version must be the live version.
4. **The account is pinned.** The admin approved one connection and one consent (I9b-2). The door passes both ids to `mcp_tools.call_read_tool`. The call compares them with the metadata row, and again with the row that holds the credential. So a server that took an old name gets no call. This holds with `STUDIO_CONNECTION_GATE_ORGS` off too.
5. **Two rights.** The admin approved the account, and the viewer holds `integrations:use:mcp-<server>` (I11a fix 5).
6. **The limits, the cap of 1 MiB, the pinned client and the cache** are those of I11a. The two reads share one counter: 10 calls a minute for a member, and 60 for an org.
7. **The no-save rule.** An app with a connection read saves no record for a member who does not own it. This is the rule of BRAIN-8a. A copy would reach the owner of the app, who may not hold the grant.
8. **A refusal is never an empty list.** A 409 `needs_connection`, a 403 `connection_not_open`, a 429, a 502 and a 503 each carry one plain sentence. The page shows it.
   Only a changed account says that an admin must approve. A server that does not answer gives 503 `mcp_server_not_found`, and the sentence says to try again later. One example is a link connector whose PC is off.
9. **The read mark.** The page sends `?connection=1`. While the flag holds the org, the door then runs nothing but an `mcp:` action. So an old tab, whose action id now names a write, writes nothing.
10. **The switch reaches the page and the guide.** `GET /studio/packages/{id}` answers `connection_reads: true` for a listed org only. The page sends the read only with it. The guide for an outside agent holds its part on a connected server for a listed org only. The guide has three doors: the kit download, `read_playbook` and the resource.

## Non-goals

A write, a member account for an MCP server, an "Add API" connection (CONN-3), and a Reconnect in the app (CONN-4).

## Known limits

- The MCP edge reads its own env file. A flip with `scripts/flag_flip.py` writes that file too, and it restarts the edge.
- The sidebar shows "needs setup" to the owner while `STUDIO_CONNECTION_GATE_ORGS` holds the org (the limit of I9c).
- The sentences for a member who cannot save give one reason: the app reads, or has read, records from outside the app. They do not say that it is a connection, because the answer of the server does not say so.

## Done when

Each attack case of task 7421 has a test: `tests/unit/test_studio_connection_reads.py` and `tests/unit/test_studio_connection_reads_r8.py` (R8, 0 skips). With the flag off, each answer is the answer of before, and the page sends nothing for an `mcp:` source.
