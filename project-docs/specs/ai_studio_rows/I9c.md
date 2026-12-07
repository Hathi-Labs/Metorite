# I9c

Tier: HIGH

🔨 **I9c-1 and I9c-2 BUILT, dark (2026-12-06, tasks 5476 and 5477).** Fences: `tests/unit/test_studio_preview_owner.py` and `tests/unit/test_studio_preview_owner_r8.py` (R8).

Gate: AGENT-SAFE. After I9b-2 and I1d. Dark behind `STUDIO_LIVE_PREVIEW_ORGS`. A flip is the `enforcement-flip` act, after the owner preview (D218).

## What

**The preview of the owner counts the org MCP row (tasks 5476 and 5477).** The owner decided on 2026-12-06 (answer 746ea231 on task 3171, option 1 of the I11a question). The owner's preview of the owner's own draft counts a connected org row of `mcp:<server>` as met. That applies only in a preview, only for the owner of the draft, and only with the grant `integrations:use:mcp-<server>`. The I9b-1 privacy line stays for every other member. Rung 7 (D220.2). Demo: in an org on both flags, the owner previews a class A tool of a draft that names `mcp:<server>`. The answer is 200 with `live_from`.

An Opus spec audit (2026-12-06) returned GO-NARROWED and wrote these decisions from the code at f38b693c7b.

| Slice | Task | Scope | Tier | Status |
|---|---|---|---|---|
| I9c-1 | 5476 | The rule in `package_host/resolve.py`, and the door preview and the live read in `routes/studio/invoke.py`. No migration, route, UI or new flag | HIGH | 🔨 BUILT, dark (2026-12-06) |
| I9c-2 | 5477 | The I8a read and the ask in `routes/studio/connections.py` read the same rule. After I9c-1 | HIGH | 🔨 BUILT, dark (2026-12-06) |

## Decisions

- D1. **The owner of the draft** is the session member for whom `packages_store.get_package` returns the row: `owner_email = :m` (packages_store.py:417-421, 1273-1283). The creator is the owner, and no editor role exists. In `invoke._check` this is the case `installed is None` (invoke.py:2133). Add no second owner test.
- D2. **The seam.** Add a keyword `preview_owner: frozenset[str] = frozenset()` to `resolve.need_reason`, `first_unmet_need` and `first_unmet_connection` (resolve.py:329-394). In the `org` branch, a need whose name is in `preview_owner`, starts with `mcp:`, and has `org_approved is False` counts each `met.org[name]` row that has an `id`. No row gives `missing`. Otherwise `_scope_reason` decides. Every other case keeps the I9b-2 pin rule. The member branch never reads `preview_owner`.
- D3. **One builder:** `resolve.preview_owner_names(org, manifest, may_use)`. It gives each `mcp:<server>` need with `as` = `org` that `mcp_tools.member_may_use(may_use, server)` allows (mcp_tools.py:1543-1555, the one grant seam). It gives the empty set when `studio_flags.live_preview_on(org)` is False (studio_flags.py:58-66), or when `may_use` is not callable.
- D4. **The callers.** `_needs_connection` (invoke.py:2033-2068) takes a keyword `may_use`. It builds the set only when `preview` is True and `install` is None. `_check` (2083-2169) takes `may_use` and passes it on. The three preview calls pass `user.has_permission`: invoke.py:3618, 3669 and 4565. `_live_unmet` (3519-3534) takes `org` and `may_use` from `_held_live_read` (3490-3516). `_run_live` (3596-3623) passes `user.has_permission`. No other caller passes `preview_owner`.
- D5. **The I11a review notes.** `_live_unmet` refuses an `mcp:` need with `as: member` as `(name, "member", "missing")`, whatever `met.member` holds. A test case gives `member_met={"mcp:<s>"}`.
- D6. **The privacy line.** The owner with the grant learns three things: a connected org row exists, whether the row is proven (I1d), and whether the row holds the scopes of the need. The catalog and `/auth/me/integrations` already show the first. The decision accepts all three for the owner only. Each other member keeps `org_approval` first. D6-alt, if the owner wants the scopes hidden: the branch applies only to a need with no `scopes`.
- D7. **The flag** is `STUDIO_LIVE_PREVIEW_ORGS`. No new flag. With it off, every reader keeps I9a and I9b-2. Do not reuse `STUDIO_CONNECTION_GATE_ORGS`.
- D8. **Readers that do not change:** `resolve_for` and `resolve()` (resolve.py:491-492, 961-986), `needs_met`, `install_org_approval`, `_run_as_session` (invoke.py:3243-3262), the delegated and direct `_check` calls (3031, 3131, 4200, 4218), the workflow publish, rollback, enable and trigger pause (publish.py:213, 292-315, 462-483), the skill load (_tool_injection.py:6044), the I9b-2 approval and `_ORG_ACCOUNT_SQL`. The sidebar keeps `needs_setup` for the owner. That is a known limit.
- D9. **I9c-2.** `connections._need_reason` (connections.py:227-239) takes `preview_owner` from `resolve.preview_owner_names(user.organization_id, manifest, user.has_permission)`. So a met line reads "connected", and an ask of a met line answers `already_met`. `connect.ts` keeps its lines (136, 146-170).
- D10. **The owner set never opens Connect.** An unmet `org` line whose name is in the owner set reads `can_connect` False (`connections._owner_line_connect`). So `connect.ts` draws the ask line, as before. The ask reads the same rule. A Connect on a draft's `org` need belongs to I8f, which the owner parked (answer 80c86f47).

**Non-goals.** A migration, a table, a route, a new flag, a change of the sidebar, an install, a publish, an enable, a trigger, a skill, a non-mcp `org` need, an `as: member` credential, and any flag flip.

## Done when

The checks of I9c-1. Each must fail when its guard is removed.

- R8, met: the owner, with the grant, with the flag on, and with a proven connected `mcp:<s>` org row, previews a class A tool. The answer is 200 with `live_from`, and the counting client sees one `tools/call`.
- R8, refused: each case below answers 409 `needs_connection`, and nothing reaches a `tools/list` or a `tools/call`.
  - Another member with the grant and no install gets 404.
  - Another member with an approved org install and no pin gets `org_approval`.
  - The owner with no grant gets `org_approval`.
  - A keyless unproven row gives `missing`.
  - A `needs_reconnect` row gives `missing`.
  - A row that only org B holds gives `missing` in org A.
  - With the flag off, the answer is `org_approval`.
  - A direct run of the owner's draft that is not a preview gives `org_approval`.
  - A `zoho` org need gives `org_approval`.
  - `as: member` on an mcp name with `member_met` set stays unmet.
  - A need with more scopes than the row gives `reconnect`.
- R8, install paths unchanged: `resolve_for` keeps `needs_setup` for the owner's org install. A `run_as` run is unchanged. A workflow publish and a skill load in the same org still refuse.
- A structural fence fails if a file other than `routes/studio/invoke.py` names `preview_owner=` or `preview_owner_names(`. I9c-2 adds `routes/studio/connections.py`, where only `_need_reason` and `_preview_owner` may name them.
- Mutations, each one turns a named test red: drop the `install is None` test, the grant test, the flag test, the `mcp:` prefix test, the `org_approved is False` test, and the preview test.
- 0 skips in the R8 files.

The checks of I9c-2: R8, the owner with the grant reads `met` true and `reason` `ok`. Each negative above reads as before. An ask of a met line answers `already_met`.

## Files

`apps/services/gateway/gateway/package_host/resolve.py`, `apps/services/gateway/gateway/routes/studio/invoke.py`, new `tests/unit/test_studio_preview_owner.py` and `tests/unit/test_studio_preview_owner_r8.py`.

Changed tests, rewritten and not deleted: `tests/unit/test_studio_live_preview.py` (`TestTheRealRule`, `test_the_rule_is_the_one_of_the_door`, the stand-in `approve_every_org_row` near 265-290), `tests/unit/test_studio_live_preview_r8.py:345`, and `tests/unit/test_studio_preview_sends_nothing.py:592`.

Docs: `ai_studio_rows/I11a.md` (mark the owner question decided), `I9.md` and `I9b-1.md` (the one exception), `ai_studio.md` (the table row), `docs/flag_reload.md` near 1368, `.env.example` near 456, and the `_live_unmet` docstring (invoke.py:3527-3530). I9c-2 adds `routes/studio/connections.py`, `docs/flag_reload.md` and `.env.example`. Its tests are in `tests/unit/test_studio_preview_owner.py` (section e) and `tests/unit/test_studio_preview_owner_r8.py` (section d).

## Verify

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    timeout 1800 uv run pytest -q -rs tests/unit/test_studio_preview_owner.py tests/unit/test_studio_preview_owner_r8.py tests/unit/test_package_host_resolve.py tests/unit/test_package_host_resolve_r8.py tests/unit/test_studio_live_preview.py tests/unit/test_studio_live_preview_r8.py tests/unit/test_studio_preview_sends_nothing.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_preview_door.py tests/unit/test_studio_preview_door_r8.py tests/unit/test_studio_connections_whose_r8.py tests/unit/test_studio_scope_match_r8.py tests/unit/test_studio_account_approval_r8.py tests/unit/test_studio_mcp_signin_met_r8.py tests/unit/test_workflows_connections_r8.py tests/unit/test_studio_connect_in_place.py tests/unit/test_studio_connection_ask_r8.py tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py
    uv run ruff check apps/services/gateway/gateway/package_host/resolve.py apps/services/gateway/gateway/routes/studio/invoke.py tests/unit/test_studio_preview_owner.py tests/unit/test_studio_preview_owner_r8.py
    uv run python scripts/affected_tests.py --run

Each R8 file must report 0 skipped.
