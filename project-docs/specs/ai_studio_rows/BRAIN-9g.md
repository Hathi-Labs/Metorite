# BRAIN-9g

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-9e, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6942

## What

**The box of a prepared version names each field that the press opens to other apps, also for an older install.** The org has an older version of an app. That version gives a field to other apps, but its table has another `access` than the live version. So the door refuses the table, and other apps read nothing there. The press on the prepared version moves the org, and then other apps can read the field. Before this slice, no line said so.

- **One rule.** `app_exports.newly_open` takes the live manifest and the raw manifest of each install that moves. `_install_gives` reads each one as the door does. So a publish, a prepared version and a restore cannot differ, and no caller can forget a step.
- **What the door asks.** First, the installed version must give the field. Then `studio_sensitivity.install_levels` asks the facts of now:
  - The table must have the `access` of the installed version (`as_installed`).
  - A roll-up or a lookup of a refused table is closed, with each formula that reads it.
  - The level of the store counts, and so does a rule that only the installed version still holds.
- **The chat.** The answer of `studio_publish` says why a copy mark gives no copy, with the words of the Backups tool (`_bkp_blocked`).

## Limits

- A plain publish moves no install. It can give a table the `access` of an older install again, or lower a level. Then the door opens an export of that install again, and no line of `exported` says so. `lowered` names a level that goes down.
- With `STUDIO_APP_ROLES_ORGS` off for the organization, the door does not compare the `access`. Then the box can name a field that other apps read already. It says too much, and never too little.
- The install card of the chat and the answer of an outside publish do not say `copy_blocked` (BRAIN-9e).

## Done when

1. The box of a prepared version names the field in this case. With the same `access`, it names nothing.
2. A test compares the answer with the helpers of the door. It covers a changed table, a roll-up, a dropped rule and a level of the store. It goes red without each step.
3. A restore keeps its answer, and it names a roll-up and a dropped rule in the same cases.
4. The answer of a publish in the chat says why a copy mark gives no copy.

## Verify with

`uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_backup_tool.py tests/unit/test_studio_data_prepared_r8.py tests/unit/test_studio_data_restore_r8.py tests/unit/test_studio_exports_r8.py`.
