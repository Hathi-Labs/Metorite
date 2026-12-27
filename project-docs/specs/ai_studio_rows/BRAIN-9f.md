# BRAIN-9f

Tier: STANDARD

Gate: AGENT-SAFE. After BRAIN-9c, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6885

## What

**A restore says what other apps can read and copy again.** A restore of a backup (STU-MCP S3c) puts an old version of the app back. When a later version dropped an export or a copy mark, the restore opens it again. Before this slice, nothing said so.

- **Before the press.** The restore box says "Other apps can read «pay» in «Case»", with the words of BRAIN-9d. A copy mark gives "Other apps can keep a copy of".
- **After it.** The line under "Backups" says the same words.
- **An outside agent.** The answer of `studio_restore_data` holds `exported` and `copied`, as the one of `studio_publish` does. Both show only for an organization of `STUDIO_APP_EXPORTS_ORGS`.

`app_exports.newly_open` is the one rule, for a publish, a prepared version and a restore. `_opens` of `routes/studio/backups.py` gives it the manifest that the restore writes, with the stored levels. So a field that is sensitive now is never named.

- **A copy follows the door.** `copied` asks `CopyTerms.allows` with the history of the app (`packages_store.copy_history`). So it names no field while an older version still blocks each copy. It names each field of an entry that opens again. This closes point 3 of BRAIN-9e (task 6872) for a publish too.
- **An older install.** A restore moves the installs of the org and of the groups. So `exported` and `copied` also compare with each version that they have now (`_installed`), by the rule of the door. An install whose table has another `access` than the live one gives other apps nothing of it now (task 6927).

## Limits

- The restore card of the chat (STU-MCP S5) reads the same answer. It has one line for each table (task 6900).
- `revealed` and `more_roles` of a restore compare with the installed versions too (task 6901). `lowered`, `chat_readers` and `closed_objects` need only the live version, because a member of an older install never reads more than one of the live version.
- The words name an export also while the flag is off, as BRAIN-9d does.
- The audit row of a restore and of a publish names `exported` and `copied` (task 6900). A publish that changes only its exports has a row too.

## Done when

1. The box names each field that comes back, before the press, and each one that other apps can copy again.
2. The answer of the restore holds the same two lists. An undo of the restore names nothing.
3. A rollback of app A follows the rule of BRAIN-9c: the mark of the version that is live now counts, and each field that A ever exported still counts.
4. With the flag off, no answer and no schema of the edge names an export.

## Verify with

`uv run pytest tests/unit/test_studio_data_restore_r8.py tests/unit/test_studio_exports_r8.py tests/unit/test_mcp_edge_studio_restore.py`, `npx vitest run src/lib/studio/dataBackups.test.ts`.
