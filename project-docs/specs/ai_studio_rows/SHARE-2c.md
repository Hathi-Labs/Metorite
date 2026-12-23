# SHARE-2c

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-2b. The flag goes on only after this part

## What

**The surfaces.** `Viewer.surface`, the door, chat, search, logic, the PDF and the mark `[restricted]`.

The decisions are in [SHARE-2](SHARE-2.md). Verify: `uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_action_door.py tests/unit/test_flag_reload.py -q` on a database.

## Done when

R8: a test greps each chat path for the restricted value, also for the owner. A call with no direct proof gets no restricted value. A `Viewer` with no surface shows no sensitive value. Search, the PDF and a logic run hold none. Fence (R7): an AST test fails a `Viewer` that gets `app` outside the door and the CSV import
