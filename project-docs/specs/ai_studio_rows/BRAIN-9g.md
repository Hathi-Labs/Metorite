# BRAIN-9g

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-9e, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6942

## What

**The box of a prepared version names each field that the press opens to other apps, also for an older install.** The org has an older version of an app. That version gives a field to other apps, but its table has another `access` than the live version. So the door refuses the table, and other apps read nothing there. The press on the prepared version moves the org, and then other apps can read the field. Before this slice, no line said so.

- **One rule.** `app_exports.newly_open` takes the live manifest and the raw manifest of each install that moves. `_install_gives` reads each one as the door does. It takes the exports, the fields and the levels of the installed version, and only the tables that `as_installed` keeps. So a publish, a prepared version and a restore cannot differ, and no caller can forget the cut.
- **The chat.** The answer of `studio_publish` says why a copy mark gives no copy, with the words of the Backups tool (`_bkp_blocked`).

## Limits

- A plain publish moves no install. It can give a table the `access` of an older install again. Then the door opens that table to the install, and no line says so.
- The install card of the chat and the answer of an outside publish do not say `copy_blocked` (BRAIN-9e).

## Done when

1. The box of a prepared version names the field in this case. With the same `access`, it names nothing.
2. A test goes red without the cut, and another one goes red without the installed version.
3. A restore gives the same answer as before.
4. The answer of a publish in the chat says why a copy mark gives no copy.

## Verify with

`uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_backup_tool.py tests/unit/test_studio_data_prepared_r8.py tests/unit/test_studio_data_restore_r8.py tests/unit/test_studio_exports_r8.py`.
