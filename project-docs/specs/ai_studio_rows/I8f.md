# I8f

Tier: STD

Gate: AGENT-SAFE. After I8a, IN-8 and I1d. Dark behind `MCP_OAUTH_ENABLED`, read through `mcpOAuthOn`. Rung 7 (D220), task 3219.

## What

**The MCP OAuth return** (task 3219). A member builds in Studio, and the draft names an MCP server that asks for an OAuth consent (IN-8). The member adds the server, signs in, and returns to the same Studio build.

**The audit (2026-12-06).** An Opus spec audit returned NO-GO on the old row. The old "Done when" could not fail, because an added server read met before any consent. I1d (task 5386) fixes that met rule. The audit also found that nothing in Studio started the consent. Only the console row had the Connect button (`ConnectionsView.tsx:408`).

**The owner decision (2026-12-06, answer c5db133e on task 3219).** Option (a). After the add, a server that needs a sign-in opens its Connect step at once. After the consent, the member returns to the Studio build. A refused or failed sign-in also returns to the Studio build, with one error sentence.

**⏸ PARKED (owner, 2026-12-06, answer 80c86f47 on task 3219).** A second Opus audit of this row returned NO-GO. Studio has no way in to this flow today. Since I9b-1, every `org` need of a draft reads `org_approval` with `met` False (`routes/studio/connections.py:227-239`). Every `mcp:` need is an `org` need (`studio_manifest.py:2243-2252`). So `connect.ts:147-148` draws an ask line with no Connect, and Done-when check 2 cannot pass. I1d does not change the line of a draft.

**Since I9c-2 (2026-12-06, task 5477).** I9c-2 gives the owner of a draft a met line. With `STUDIO_LIVE_PREVIEW_ORGS` on and the grant `integrations:use:mcp-<server>`, a connected org row of `mcp:<server>` reads `met` True. An unmet line still offers no Connect, so this row is not unparked. I8f still needs its own audit.

The row waits until Studio has a way in. That needs its own HIGH row: a draft's `org` need offers Connect to a member who may connect, which changes the I9b-1 rule. The owner did not choose that row now.

**The fixes of the second audit, for the day the row starts.** They replace D1, D3 and D4 below.

- **D1' (the store).** ONE `sessionStorage` key, `metorite.mcpConsentReturn`, holds `{name, return}`. `onAdded` (`page.tsx:293-308`) writes it before it opens Connect, only when `safeStudioReturn` passes. `startConnect` (`ConnectionsView.tsx:410`) deletes a key of another name. A Cancel deletes the key.
- **D1' (the read).** The return effect (`ConnectionsView.tsx:152-170`) reads and deletes the key. On `mcp_connected=<name>` with a matching name, it goes to the return. On `mcp_connect_error=<code>` with a key, it goes to the return with the D10 signal. The failure path of the gateway and the BFF carries no server name (`integrations_mcp_oauth.py:155-159`), so the name match covers success only.
- **D3' (the signal).** The add answers only `added` or `taken`, and only an agent run writes `needs_signin`. With no new probe, the console opens Connect when `mcpOAuthOn(rows)`, `mcpConnect(row, canManage) !== null` and `waitsForSignin(row, new Set(), mcpCatalog())` (`catalog.ts:270-283`) all hold. So it covers catalog OAuth cards only. A custom server needs a Test right after the add, which is a new probe.
- **D10 (the IDE error).** A second key, `metorite.studioConnectError = <pkg id>`, that the build page reads once. Never a query parameter.
- **No open redirect.** The guard runs on write and on read, and only same-origin script can write the key.
- **Status drift.** `I8a.md` says "An unmet name has Connect". That is not true for an `org` need of a draft since I9b-1.

## The decisions

D1. **The return lives in the browser.** When the console starts a consent for a server, and the add came from Studio with a `return`, the console writes that return to `sessionStorage`, keyed by the server name. After the consent ends for that name, the console reads the key and deletes it. Then it sends the browser to the return.

The gateway `RETURN_OK` and `RETURN_FAILED` (`integrations_mcp_oauth.py:94-95`) do not change. The BFF `allowedLocation` (`app/api/integrations/mcp/oauth/callback/route.ts:51-72`) does not change. The signed OAuth state does not change, so it stays bound to the org, the member and the nonce.

D2. **One validator.** `safeStudioReturn` (`lib/studio/returnPath.ts:24-35`) checks the return when the console writes the key, and again when it reads the key. No other code checks a `/studio/` path. A return that the guard refuses is dropped, and the browser stays on `/integrations`.

D3. **The trigger (owner option a).** After the add of a server from Studio, the console does not return at once when the server needs a sign-in. It opens the Connect step of that row, with the return carried in D1. A server that needs no sign-in returns to Studio at once, as I8a does today.

The builder reads how the console knows that a server needs a sign-in: the Test code `unauthorized`, the OAuth discovery, or `last_error`. The builder uses the signal that the console already reads, and adds no new probe.

D4. **Errors (owner option a).** A consent that ends with `mcp_connect_error` for a name with a stored return goes back to the Studio build. The IDE shows one sentence that says the sign-in did not finish and that the member can try again. The 400 refusals of the BFF carry no server name. So they stay on `/integrations`, and the stored key ends with the tab.

D5. **The met rule.** I1d (task 5386) owns it. This row changes no gateway code.

D6. **The package id.** The return never grants access. `GET /studio/packages/{id}/connections` already answers 404 to a member who may not read the package (I8a). A test shows that a return that names a package of another org shows nothing.

D7. **The flag.** `MCP_OAUTH_ENABLED` alone, through `mcpOAuthOn` (`connections.ts:591-596`). No new flag. With the flag off, the console starts no consent, and Studio behaves as I8a does today.

D8. **No migration.** No gateway and no BFF change.

D9. **The fences (R7).**
- `src/app/integrations/lib/connections.test.ts` or `mcpConnect.test.ts`: the store, the read, the delete and the guard of the return. A return outside `/studio/` is dropped.
- `app/api/integrations/mcp/oauth/callback/route.test.ts` stays as it is. It proves that the BFF did not widen.
- A test that no second `/studio/` path check exists outside `returnPath.ts`.

## Done when

The org has `STUDIO_ORGS`, `STUDIO_CONNECTION_GATE_ORGS` and `MCP_OAUTH_ENABLED`. A draft names `mcp:<s>` for a server that answers with an OAuth challenge.

1. After the add, the Connect step of the row opens, and the Studio line is NOT met (I1d).
2. After the consent, the browser is at `/studio/build?pkg=<id>`, and the line reads connected.
3. A refused consent returns to `/studio/build?pkg=<id>`. The line is still not met, and the IDE shows one error sentence.
4. A `return` outside `/studio/` stays on `/integrations`.
5. With `MCP_OAUTH_ENABLED` off, nothing changes from I8a.

## Files

- `workbench/control_plane/src/lib/studio/returnPath.ts` (the guard, no change)
- `workbench/control_plane/src/app/integrations/page.tsx` (`onAdded`, near lines 281-308)
- `workbench/control_plane/src/app/integrations/lib/connections.ts` (`addMcpAsk` near 973, `consentReturn` near 610-630, `mcpOAuthOn` near 591-596)
- `workbench/control_plane/src/app/integrations/components/ConnectionsView.tsx` (the Connect step, near 408)
- The Studio IDE line that shows the error sentence (`lib/studio/connect.ts` and the Connect sheet)

## Verify with

```
cd workbench/control_plane
npx tsc --noEmit
npx vitest run src/app/integrations src/lib/studio src/components/studio src/app/api/integrations/mcp
```

This is a UI slice. The owner preview comes before the `MCP_OAUTH_ENABLED` flip (D145, D218), with captures in light mode, at compact density, under a changed accent and at 390 px.
