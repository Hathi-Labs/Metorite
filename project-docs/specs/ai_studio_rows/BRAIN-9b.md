# BRAIN-9b

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-9a. The flip is the one of BRAIN-9a

Task: 6660

## What

**A code screen reads an export of another app.** BRAIN-9a opened the read on the action door. The page still refuses each `app:` action, in `lib/studio/doorVet.ts` and `realDoor.ts`. This slice opens the list and the get there, as BRAIN-8b did for the core reads.

- **The rows.** A list gives the flat rows of the export, and a get gives one row. The screen names its own columns.
- **No write key.** A read with the key `data` sends nothing.
- **A miss** gives one sentence that does not name the other app.
- **A preview** shows no sample row for an export, because a sample row must not look like a record of the other app.

## Limits

A screen can send what it read to an outside address (`L1.md`, "Accepted limit"). The control is the approval of the version. So an organization needs `STUDIO_CODE_APPROVAL_ORGS` before it gets `STUDIO_APP_EXPORTS_ORGS` together with `STUDIO_CODE_SCREENS_ORGS`.

## Done when

1. A list and a get of an export reach the network from a screen. Any other `app:` id sends nothing.
2. A read that names `data` sends nothing.
3. A member with no access to the other app sees the sentence, and another cell of the screen still reads.
4. A preview shows no sample row for an export.
5. The captures show a code screen in light and dark, at 1440 and 390.

## Verify with

```
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_exports_r8.py
```
