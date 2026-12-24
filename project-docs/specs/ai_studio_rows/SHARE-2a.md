# SHARE-2a

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a

## What

🔨 **BUILT, dark behind `STUDIO_FIELD_SENSITIVITY_ORGS` (2026-12-23, PR 4862).** A flag gates the publish of a level.

**Declare and store the level (task 6553).** The grammar, the validators, the TypeScript twin, the sync, the derived level, the publish refusals and the flag `STUDIO_FIELD_SENSITIVITY_ORGS`.

The decisions are in [SHARE-2](SHARE-2.md). Verify: `uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_action_door.py tests/unit/test_flag_reload.py -q` on a database.

## Done when

R8, two orgs: each publish refusal of SHARE-2 has a case. A raise is stored. A lower level is refused with records, and with history only. A derived level stays after its rule goes
