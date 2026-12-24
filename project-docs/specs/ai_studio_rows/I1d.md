# I1d

Tier: HIGH

Gate: AGENT-SAFE. Rung 7 (D220), task 5386

## What

🔨 **BUILT, dark (2026-12-06), task 5386.** Backend only: no UI, no migration, no table, no route and no new flag.

**An MCP server with no sign-in is not met until a sign-in or a passing Test proves it** (task 5386).

**The fault.** `mcp.mark_needs_signin` already sets `status = 'needs_reconnect'` through `store.mark_needs_reconnect`. `store._MET_SQL` counts `status = 'connected'` only, so a marked row is already unmet. The real gap is the add. `mcp.save` calls `store.save_headers`, and that writes a row with no header as `connected`. The row stays met until an agent run sees the challenge.

With `MCP_OAUTH_ENABLED` off, `mark_needs_signin` returns `MARK_UNCHANGED`, so such a server reads met for ever.

The console already needs a consent or a passing Test before it says Connected (`catalog.ts`). The met rule is the only reader that trusts the status alone. MCP rows are ORG rows only. An `mcp:<server>` need is always an `org` need, and `need_reason` returns `org_approval` first when the row is not in `org_met`.

**The decisions (spec audit, 2026-12-06).**

D1. **The fact.** `mcp.save` adds `"keyless": true` to `provider_meta` when it writes a header row whose header map is empty. It adds nothing when the map holds a header. Write the key in `save`, after `_meta(...)` and before `store.save_headers`. `_HEADERS_REPLACE` replaces `provider_meta`, so a later save with a header drops the key. Do not write the key in `migrate_legacy`, `save_link` or `update_oauth_public`.

D2. **The met rule.** An `mcp:` row is NOT met when all four hold: `provider LIKE 'mcp:%'`, `COALESCE(provider_meta->>'auth','') <> 'oauth'`, `provider_meta->'keyless' = 'true'::jsonb`, and `provider_meta->'last_test'->'ok'` is not `'true'::jsonb`. Every other row keeps today's rule. Put the predicate in ONE module constant in store.py (for example `_MCP_PROVEN_SQL`). Append it to `_MET_SQL` and `_ORG_ACCOUNT_SQL` as `AND NOT (...)`. Add no other SQL and no Python filter. Mind the column alias each SQL uses, and NULL handling: `IS DISTINCT FROM` where a missing key must not turn the whole predicate NULL.

D3. **What makes the row met.** The real callback writer `attach_oauth_credential` sets `auth = 'oauth'`, or a console Test that passes writes `last_test.ok = true` through `mcp.record_test`. A failed Test (`unauthorized`) keeps the row unmet. `mark_needs_signin` keeps working as today.

D4. **Legacy rows.** A row with no `keyless` key reads as today: rows saved before the slice, link rows, moved legacy rows and header rows. No backfill.

D5. **Reason.** No new reason constant. An unmet `mcp:` need reads `org_approval` through `need_reason` (I9b-1). Do not touch resolve.py.

D6. **The approval.** `approve_account` on an unproven row raises `AccountNotConnected` (422), through D2 on `_ORG_ACCOUNT_SQL`. No change to account_approvals.py.

D7. **Flag.** No new flag. The slice stays dark under the existing gates: every caller of `met_providers` checks `connection_gate_on`, `_live_unmet` never meets an org need, `attention.on_break` runs only from the gated `store._on_break`, and the approval route checks `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`. With `MCP_OAUTH_ENABLED` off, D2 still applies.

D8. **R8 test.** A new file `tests/unit/test_studio_mcp_signin_met_r8.py`, with the fixtures of `test_mcp_oauth_refresh_r8.py` (`_url_row`, `f.start_and_consent`, `f.finish`) on a real DB. Cases:

- (a) `mcp.save(headers={})` → the `met_providers` org map has no `mcp:<name>`.
- (b) `record_test(ok=False, code="unauthorized")` → still absent.
- (c) the real callback (`f.start_and_consent` + `f.finish`, which runs `mcp_oauth_callback` → `attach_oauth_credential`) → present, with the new `consent_id`.
- (d) `record_test(ok=True)` on a keyless row → present.
- (e) `mcp.save` with a header → present at once.
- (f) a row with no `keyless` key, written through `store.save_headers` directly → present, as today.
- (g) a keyless row of org B never appears for org A, and the reverse.
- (h) `resolve.first_unmet_need` with a pin on the row before the consent gives `org_approval`. After the consent it gives None.
- (i) `approve_account` on an unproven row raises `AccountNotConnected`.
- (j) `mark_needs_signin` with the flag on still gives `needs_reconnect` and unmet.

Each case must fail when D2 is removed (red first). Show that by a mutation run, and report it.

D9. **Hermetic fence (R7).** In `tests/unit/test_package_host_resolve.py`, or beside it, assert that `_MET_SQL` and `_ORG_ACCOUNT_SQL` both contain `_MCP_PROVEN_SQL`. Also assert that store.py has no other `status = 'connected'` reader of the met set.

D10. **Existing suites stay green.** The `_off` tests in each suite must hold: with the gate off, no registry read.

D11. **Non-goals:** a refresh failure that keeps the row `connected`, and a blob that does not open. A challenge probe in the console Test, or a `mark_needs_signin` call from it. `_clear_asks` still clears org asks when a keyless row is added (a known limit).

Also out of scope: header rows with no Test. Any UI text. Any flag flip.

**The choices of the build (2026-12-06).** The code made these choices.

1. `_MCP_PROVEN_SQL` is the positive form: `NOT (...)` of the four terms, so the two reads append `AND {_MCP_PROVEN_SQL}`. That is the same SQL as `AND NOT (...)`, and the constant name says what it keeps.
2. Each term of the predicate is NOT NULL. `keyless` uses `IS NOT DISTINCT FROM` and `last_test.ok` uses `IS DISTINCT FROM`. So a row with no such key keeps today's rule. A NULL `provider_meta` keeps it too.
3. The SQL uses `CAST('true' AS jsonb)` in place of `'true'::jsonb`, as the other SQL of store.py does.
4. Neither read has a column alias, so the predicate names the columns bare.
5. Case (i) runs in the approval world of `test_studio_connections_whose_r8.py`, because `approve_account` needs a real version in review. The row comes from the real `mcp.save`.

**Known limit.** `_clear_asks` still clears the org asks of a provider when an admin adds a keyless row. The ask returns at the next need.

**Known limit (verify and review, 2026-12-06).** An admin Replace of a keyless row that a Test proved writes `keyless` again and drops `last_test`. So the row is unmet until the next Test. This adds no new pause or block: the same statement already rotates `consent_id`, and that breaks every approval pin of the row.

The Replace adds one step: the admin's next approval needs a passing Test first (D6). A label, description or switch edit goes through `set_switches`, a merge, so it keeps the proof. An OAuth row keeps `auth` on a re-save.

## Done when

**The acceptance of I1d.** An R8 test shows that a header-less `mcp:` row reads unmet after the add and after a failed Test. It reads met after the real callback writer or a passing Test. A row with no `keyless` key reads as before (cases a to j of D8).

**The tests of I1d.**

- `tests/unit/test_studio_mcp_signin_met_r8.py` is the R8 half, in `tests/fences.json` `r8.must_run`. It covers cases a to j of D8.
- `tests/unit/test_package_host_resolve.py` holds the hermetic fence of D9.

**The verify commands of I1d.**

```
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest -rs tests/unit/test_studio_mcp_signin_met_r8.py tests/unit/test_mcp_oauth_refresh_r8.py tests/unit/test_mcp_oauth_org_scope_r8.py tests/unit/test_mcp_registry_r8.py tests/unit/test_package_host_resolve.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_studio_connect_in_place.py tests/unit/test_studio_connect_in_place_r8.py tests/unit/test_studio_connections_whose_r8.py tests/unit/test_integrations_mcp_tenant_r8.py tests/unit/test_flag_reload.py
timeout 900 uv run pytest -q tests/unit/test_chat_parity.py tests/unit/test_doc_names_resolve.py tests/unit/test_fence_lists.py tests/unit/test_import_no_network.py tests/unit/test_index_completeness.py
uv run ruff check apps/services/gateway/gateway/connections/store.py apps/services/gateway/gateway/connections/mcp.py tests/unit/test_studio_mcp_signin_met_r8.py
```

The R8 suites must not skip.
