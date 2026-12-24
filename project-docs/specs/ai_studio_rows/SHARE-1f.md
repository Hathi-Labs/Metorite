# SHARE-1f

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a. The UI gate of D145 comes with SHARE-1g

## What

🔨 **SHARE-1f-1 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-23, PR 4905): the server half.** The package read gains `can`, and the upload opens. SHARE-1f-2, the screens, is open.

- `can` is `{"<object>": {"verbs": [...], "closed": [...]}}`. `closed` names each key that no write of the member sets.
- An object that only a logic module writes keeps its read verbs.
- `create` goes when a save can never work, such as a required field that is closed.
- A member who does not own the app stores at most 10 percent of the file limit of the org.

**Also in SHARE-1f-2.** `can` gains the names of the fields that the member may not read, because `closed` cannot say it. Then an empty sensitive field reads as empty for a member who may read it.

The answer of `changesLeft` counts no card for a member who can use none. A save whose click ended says "Press Save again", and not "Only its owner can change it". A `personal` key of an open object goes out only when the member typed in it.

**The app draws what the member may do (task 6600, from SHARE-1b).** `_viewer_out` (`routes/studio/packages.py`) gives `can`. It is an answer only. No route takes it, and no table stores it, so D12 holds.

- The server computes it from `viewer.row_viewer`, `viewer.may_write` and the verbs that the manifest declares.
- It holds the reads too. `railModel.objectReadable` hides each object with `access` from every viewer today.
- It names each key that every write grant of the member hides, so a form leaves that key out.
- With the flag off, the answer has no `can`, and the renderer behaves as today.

**The renderer.** `can` replaces `ctx.owner` for create, update and delete. Render and logic stay for the owner. The files are `realDoor.ts`, `packagePreview.ts`, `viewBlocks.ts`, `rowAction.ts`, `bulkAction.ts`, `recordPageModel.ts` and `railModel.ts` in `src/lib/studio/`. The others are `StudioRecord.tsx`, and `AppFrame.tsx` and `page.tsx` of `app/studio/package-preview/`.

**The help text.** `TriggerPanel.tsx` says that the record arrives as `{{trigger.*}}`. It must also say what a member who does not own the app gets: no record id, no writer and no changed keys (SHARE-1e).

**The upload (built in 1f-1).** With the flag on, `routes/studio/files.py` opens for a member with the write role. It checks the installed field, the write grant and the closed keys. A member can open a file that they attached.

**Not here:** the dialog (SHARE-1g) and the chat (SHARE-1c). A generated screen gets no new right, because the door decides.

Verify: `uv run pytest tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_file_upload_r8.py tests/unit/test_studio_package_routes.py -q` on a database, and `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`.

## Done when

R8: `can` equals what the door allows, for each verb and each role. A writer uploads a file. A reader, a hidden key and a field of a newer version are refused. A vitest covers `can` for each block that writes, and one goes red when a block reads `ctx.owner` again. A member with no role sees the read-only sentence and no write control
