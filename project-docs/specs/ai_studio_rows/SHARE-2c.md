# SHARE-2c

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-2b. The flag goes on only after this part

## What

This row has three parts. **The flag goes on only when all three are on each box.**

- 🔨 **SHARE-2c-1 BUILT, dark (2026-12-23, PR 4904): the server.** The door, the chat, search, logic, the PDF, the graph, saved views and the fences.
- 🔨 **SHARE-2c-2a BUILT, dark (2026-12-23, PR 4921): the screens.** Titles, pickers, forms, the sheet and the page address. A save sends no value that the member did not see and did not type.
- **SHARE-2c-2b, open.** It refuses a saved view that filters on a sensitive field, and a chart that filters on a `restricted` one. A publish names each new `reveal` and each lowered level. The guide of Mira follows. It also repairs a cleared sheet cell that two fresh reads drop, and a prefilled create form.

**Two rules of 2c-1 have no flag.** A preview of an object write or a logic run needs the proof of a direct call. Without it, a caller finds a restricted value with many previews. A saved view drops a condition on a key that is no field.

**The surfaces.** `Viewer.surface`, the door, chat, search, logic, the PDF and the mark `[restricted]`.

The decisions are in [SHARE-2](SHARE-2.md). Verify: `uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_action_door.py tests/unit/test_flag_reload.py -q` on a database.

## Done when

R8: a test greps each chat path for the restricted value, also for the owner. A call with no direct proof gets no restricted value. A `Viewer` with no surface shows no sensitive value. Search, the PDF and a logic run hold none. Fence (R7): an AST test fails a `Viewer` that gets `app` outside the door and the CSV import
