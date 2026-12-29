# BRAIN-9c

Tier: HIGH

Gate: AGENT-SAFE to build dark. After BRAIN-9a. The flip is the one of BRAIN-9a

Task: 6672

Status: BUILT, dark behind `STUDIO_APP_EXPORTS_ORGS`, 2026-12-26. Audited at `ec82a7d3ee`. No migration. No new flag.

## What

**The owner of an app allows other apps to keep a copy of what it exports.** The owner decided on 2026-12-23 (task 6542): "Yes, when the owner of app A allows it". Today a member who does not own app B saves nothing in B when any version of B reads another app.

In this row, app A gives the records and app B reads them.

- **The mark.** An entry of `exports` takes `copy: true`. With no key, the answer is no. Any other value is a refused publish.
- **The rule.** A member who does not own B saves in B when each read of another app is open for a copy. Each version of B counts, as today.
- **Open for a copy.** Two things must be true of the object that B reads:
  - The live version of A exports it with the mark.
  - The marked entry holds each field that any version of A ever exported of this object. A prepared version counts from the press on. An old tab can hold a field that a newer version of A no longer gives. The fields of the old versions are the raw names in `exports`, and not the answer of `exported_fields`.
- **Two versions of A must agree.**
  - The live version closes. So a removed mark stops the next save of B.
  - The version of A that the member reads now opens. It must hold the mark too, with the same field rule. So a mark waits for the approval of the install.
  - For a member who sees no install of A, the live version alone decides.
- **Strict in doubt.** When A is paused, archived, deleted or of another organization, or has no live version, the save is refused. `resolve.LIVE_SQL` checks neither the pause nor the archive, so the new read checks both.
- **The CRM and tasks stay strict.** An app with one core read in any version saves nothing for a member who does not own it. A mark never changes that.
- **One seam.** `package_host.viewer.core_app` gives the answer to the door, the upload and `package.can`. No second check is added.
- **The words.** The install card of A says that other apps can keep a copy of the fields. A new mark, or a wider marked entry, asks for a new approval.
- **What it sends.** An app with exports that sends nothing itself says "Nothing, except what other apps can read". The old words "Nothing leaves this app" were false for it.
- **The publish dialog.** A new mark or a wider marked entry gives "lets other apps keep a copy of «Name» in «Customers»". The cut of the list never hides it. A mark that goes gives "stops new copies of". The answer of an outside publish has `copied`, beside `exported` of BRAIN-9d. So has the card of a prepared version (STU-MCP S3d).
- **The flag.** `STUDIO_APP_EXPORTS_ORGS`, as BRAIN-9a. With the flag off, the strict rule holds.

## Limits

- A copy follows the rules of B from then on. The owner of B can read it, and B can export it. The card of A says this. B can export the copy to a third app with its own mark, and A cannot stop that. The owner decides on this before the flip.
- A field with a level never goes out (BRAIN-9a), so no copy holds one. A level that comes later does not reach a copy that B holds.
- A removed mark deletes no copy.
- A field that A exported once keeps the saves of B closed, until the marked entry holds it too. A field with a level can never join the entry. Then B stays closed for good, and its owner makes a new app.
- A deleted A closes the saves of B for good, because an old version of B still names it.
- The owner of A can stop all saves of B with one publish, a pause or an archive. A member of B then sees the sentence of a read-only app.

- The dialog "Who can use this app" of B names roles and no person. So it says what a member with no install of A gets. A member with an older install of A can still get a refusal.

## Traps

- `studio_manifest.outside_reads` keeps an `app:` read apart from a core read. It is the one list of the two, so never write a second one.
- A write of a viewer that is no object write gets the strict rule in `invoke._check` (`viewer.reads_outside`). A mark opens no such write. Today no such write reaches that line.
- The card of a share asks for each person apart (`share_check._roles`), because the install of A of each person decides.
- The save path must not read the versions of A for a viewer whose roles write nothing. `door_saves` asks the roles first.
- The mark enters the consent only when it is set. So the hash of each stored consent stays the same.
- The key `copy` hides a method of the pydantic model. Use an alias, as `ConnectionNeed.as_` does. A strict `Literal[True]` can take `1`, so a validator refuses it.
- `core_app` gets no organization. The flag reader is `acb_common.studio_flags.app_exports_on`, and `routes/studio/flags.py` calls it.
- The package read asks `core_app` for each viewer. Skip it when the roles of the viewer write no object.
- All apps A of one check are one statement, and not one for each app.
- `app_exports.py` imports `viewer.py`. So the new read lives in `packages_store.py`.
- The versions of A are read as the system, with no viewer. The read gives a yes or a no and never a name or a field of A.

## Done when

1. With the mark, a member who does not own B saves a record in B. The upload and `can` agree.
2. With no mark, the save gets the refusal of today.
3. When A publishes a version with no mark, the next save is refused. The member did not upgrade.
4. B reads one marked and one unmarked export, and the save is refused.
5. An old version of B read an unmarked export, and the save is refused.
6. An old version of A exported a field that the marked entry leaves out, and the save is refused.
7. An app reads the CRM or tasks, and each export has the mark. A member who does not own it saves nothing.
8. A is paused, archived or deleted, or has no live version, and the save is refused.
9. With the flag off, the save is refused.
10. A new mark and a wider marked entry ask for consent again. The hash of a consent with no mark does not change.
11. The captures show the install card of A in light and dark, at 1440 and 390. They also show the publish card of A with a new mark, a compact view and a changed accent.
12. The live version of A has the mark, and the install of the member does not. The save is refused. After the upgrade of the install, it runs.
13. A member who sees no install of A saves in B when the live version has the mark.
14. A exported a field that now holds a level, and the save is refused.
15. A publish refuses `copy` with `false`, `1`, `1.0`, `"true"` and `null`.
16. A check of B that reads three apps runs one statement for their versions.

Points 1 to 9, 12 to 14 and 16 have R8 tests in `test_studio_exports_r8.py`.

The same PR changes `BRAIN-9.md`: the bullet "No save for other members", point 10 and point 16 name the copy that A allowed.

## Files

- `packages/acb_common/acb_common/`: `studio_manifest.py`, `studio_manifest.schema.json`, `studio_consent.py`, `studio_flags.py`, `flag_registry.py`.
- `packages/acb_skills/acb_skills/studio_tools.py`: the words of the install card in the chat.
- `apps/services/gateway/gateway/`: `package_host/viewer.py`, `package_host/share_check.py`, `package_host/role_facts.py`, `studio/packages_store.py`, `routes/studio/flags.py`, `routes/studio/packages.py`, `routes/studio/invoke.py`.
- `workbench/control_plane/src/lib/studio/`: `manifest.ts`, `draftProblems.ts`, `installWords.ts`, `installConsent.ts`.
- `tests/unit/golden/studio_manifest.schema.json`.

## Verify with

```
uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_exports_r8.py
uv run pytest tests/unit/test_studio_core_reads.py tests/unit/test_studio_core_reads_r8.py
uv run pytest tests/unit/test_studio_package_viewer.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_file_upload_r8.py
uv run pytest tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_consent.py
uv run pytest tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_studio_sensitivity_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
```
