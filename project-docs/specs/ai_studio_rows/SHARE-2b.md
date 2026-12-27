# SHARE-2b

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-2a

## What

🔨 **BUILT, dark behind `STUDIO_FIELD_SENSITIVITY_ORGS` (2026-12-23, PR 4883).** No reader has a check of its own.

**The right.** `scope_for` adds each sensitive key that a grant does not reveal to the hidden keys. It covers roll-up sources, writes, filters, history and refusal texts.

The decisions are in [SHARE-2](SHARE-2.md). Verify: `uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_action_door.py tests/unit/test_flag_reload.py -q` on a database.

## Done when

R8, two orgs, with the owner, a viewer with `reveal`, a viewer without it and an open object. Get, list, history, tree, aggregate, roll-up, lookup and formula hide the value without the right. A bisection by write gets one text for each value
