# BRAIN-9f

Tier: STANDARD

Gate: AGENT-SAFE. After BRAIN-9c, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6885

## What

**A restore says what other apps can read and copy again.** A restore of a backup (STU-MCP S3c) puts an old version of the app back. When a later version dropped an export or a copy mark, the restore opens it again. Before this slice, nothing said so.

- **Before the press.** The restore box says "Other apps can read «pay» in «Case»", with the words of BRAIN-9d. A copy mark gives "Other apps can keep a copy of".
- **After it.** The page says the same with "now". So does the page of a publish, which names new exports after the press too.
- **An outside agent.** The answer of `studio_restore_data` holds `exported` and `copied`, as the one of `studio_publish` does. Both show only for an organization of `STUDIO_APP_EXPORTS_ORGS`.

`app_exports.newly_open` is the one rule. A publish, a prepared version and a restore all ask it. `_opens` of `routes/studio/backups.py` gives it the manifest that the restore writes, with the stored levels. So a field that is sensitive now is never named.

## Limits

- The restore card of the chat (STU-MCP S5, lane `stu-mcp`) reads the same answer. It needs its own line for the two keys.
- The audit row of a restore does not name an export, as the one of a publish does not. The version holds the manifest.

## Done when

1. The box names each field that comes back, before the press, and each one that other apps can copy again.
2. The answer of the restore holds the same two lists. An undo of the restore names nothing.
3. A rollback of app A follows the rule of BRAIN-9c: the mark of the version that is live now counts, and each field that A ever exported still counts.
4. With the flag off, no answer and no schema of the edge names an export.

## Verify with

`uv run pytest tests/unit/test_studio_data_restore_r8.py tests/unit/test_studio_exports_r8.py tests/unit/test_mcp_edge_studio_restore.py`, `npx vitest run src/lib/studio/dataBackups.test.ts`.
