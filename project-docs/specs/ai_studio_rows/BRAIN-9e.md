# BRAIN-9e

Tier: STANDARD

Gate: AGENT-SAFE. After BRAIN-9f, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6872

## What

**The owner reads why a copy mark gives no copy.** A save of a copy needs a marked entry that holds each field that any version of app A ever gave (BRAIN-9c). So a mark can be there while the door refuses each copy. Before this slice, nothing said so.

`CopyTerms.blocks` names each field that stops a copy, with the cause. `CopyTerms.allows` is "no such field", so the words and the door follow one rule. `app_exports.newly_open` gives the answer as `copy_blocked`, with rows of `[object, field, cause, effect]`.

| Cause and effect | The words |
|---|---|
| `older`, `waits` | Other apps cannot keep a copy of the records in «item» yet, because an older version also gave «cost». |
| `level`, `waits` | Other apps cannot keep a copy of the records in «item», because this app now protects «cost». |
| `stops`: the live version allowed the copy until now | New copies of the records in «item» stop, because an older version also gave «cost». |

- **Where.** The publish box after the publish, the box of a prepared version, the restore box, and both install screens. `copyBlocked.ts` holds the words.
- **The chat.** The Backups tool of Mira says the same line on the restore card, after a restore and for a prepared version.
- **The install.** The answer of the install consent holds `copy_blocked`. The consent hash does not bind it, because the installer agrees to no copy with it.
- **An older install.** The press on a prepared version moves the installs of the org and of the groups. So `exported` and `copied` now compare with each version that they have, as a restore does.

**The cost of a save.** `viewer.core_app` took 1.7 ms with one version of each app, and 2.7 ms with 200 versions of each app (2026-12-26, slot 25, median of 25). The limit was 20 ms, so the reads stay as they are.

## Limits

- The install card of the chat (`studio_install`) and the answer of an outside publish do not say `copy_blocked`. The publish of the chat says it since BRAIN-9g. An outside publish names no field in `copied` while the door refuses it (BRAIN-9f).
- The publish says the line each time while the mark gives no copy, not only the first time.
- A field keeps the name that the server wrote, so no label can hide it.

## Done when

1. After a publish, the owner reads which field stops the copy. When that field has a level now, the line does not say "yet".
2. When a marked entry loses a field, the line says that new copies stop.
3. The install screens and the box of a prepared version say the same line.
4. The words and the door agree in a test with a real database.

## Verify with

`uv run pytest tests/unit/test_studio_exports_r8.py tests/unit/test_studio_data_prepared_r8.py tests/unit/test_studio_data_restore_r8.py tests/unit/test_mcp_edge_studio_publish.py`, `npx vitest run src/lib/studio/copyBlocked.test.ts`.
