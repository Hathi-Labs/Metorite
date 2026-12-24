# SHARE-2c

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-2b. The flag goes on only after this part

## What

This row has four parts. **The flag goes on only when all four are on each box.**

- 🔨 **SHARE-2c-1 BUILT, dark (2026-12-23, PR 4904): the server.** The door, the chat, search, logic, the PDF, the graph, saved views and the fences.
- 🔨 **SHARE-2c-2a BUILT, dark (2026-12-23, PR 4921): the screens.** Titles, pickers, forms, the sheet and the page address. A save sends no value that the member did not see and did not type.
- 🔨 **SHARE-2c-2b BUILT, dark (2026-12-24, PR 4940): the views, the publish and the guide.** It refuses a saved view that filters on a sensitive field, and a view that filters on a `restricted` one. It repairs a cleared sheet cell that two fresh reads drop, and a prefilled create form.
- **SHARE-2c-2c, open: the words for an agent.** The build prompt of Mira in the product (`studio_describe` and its words) explains `sensitivity`, `reveal` and `access` when the flag is on for the organization. The MCP answer of a plain `studio_publish` in `agent_edge` names `sync.revealed` and `sync.lowered`. The answer of a publish that migrates names both already.

**What a publish names (2c-2b).** It compares who can read each sensitive field before and after. So it names a new `reveal`, a `hide` that goes, and an object that turns open. A first publish with a `personal` field in an open object gets the line too. The stored levels count, because a manifest can leave a level out. A computed field opens only for a role that sees each value that fills it, as at the door.

**A publish that migrates** lifts the records first. The sync gets the tables that held one (`held`), so no level goes down over them.

**What a stored view keeps.** A view from before a raise keeps its old value in the row. Each answer drops the condition. A new spec for such a view gets 409 for each value, so no guess tells the stored one.

**A rollback.** `packages_store.rollback` has no route, so no member meets it. A route that adds it must call the sync, and the sync names what the old version opens. A stored level stays.

**Two rules of 2c-1 have no flag.** A preview of an object write or a logic run needs the proof of a direct call. Without it, a caller finds a restricted value with many previews. A saved view drops a condition on a key that is no field.

**The surfaces.** `Viewer.surface`, the door, chat, search, logic, the PDF and the mark `[restricted]`.

The decisions are in [SHARE-2](SHARE-2.md). Verify: `uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_action_door.py tests/unit/test_flag_reload.py -q` on a database.

## Done when

R8: a test greps each chat path for the restricted value, also for the owner. A call with no direct proof gets no restricted value. A `Viewer` with no surface shows no sensitive value. Search, the PDF and a logic run hold none. Fence (R7): an AST test fails a `Viewer` that gets `app` outside the door and the CSV import
