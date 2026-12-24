# BRAIN-9c

Tier: HIGH

Gate: AGENT-SAFE to build dark. After BRAIN-9a. The flip is the one of BRAIN-9a

Task: 6672

## What

**The owner of an app allows other apps to keep a copy of what it exports.** The owner decided on 2026-12-23 (task 6542): "Yes, when the owner of app A allows it". Today a member who does not own app B saves nothing in B when any version of B reads another app.

In this row, app A gives the records and app B reads them.

- **The mark.** An entry of `exports` takes `copy: true`. With no key, the answer is no. Any other value is a refused publish.
- **The rule.** A member who does not own B saves in B when each read of another app is open for a copy. Each version of B counts, as today.
- **Open for a copy.** Two things must be true of the object that B reads:
  - The live version of A exports it with the mark.
  - The marked entry holds each field that any version of A ever exported of this object. An old tab can hold a field that a newer version of A no longer gives.
- **The live version of A decides**, and not the install of the member. So a removed mark stops the next save of B.
- **Strict in doubt.** When A is archived, deleted or of another organization, or has no live version, the save is refused.
- **The CRM and tasks stay strict.** An app with one core read in any version saves nothing for a member who does not own it. A mark never changes that.
- **One seam.** `package_host.viewer.core_app` gives the answer to the door, the upload and `package.can`. No second check is added.
- **The words.** The install card of A says that other apps can keep a copy of the fields. A new mark, or a wider marked entry, asks for a new approval.
- **The flag.** `STUDIO_APP_EXPORTS_ORGS`, as BRAIN-9a. With the flag off, the strict rule holds.

## Limits

- A copy follows the rules of B from then on. The owner of B can read it, and B can export it. The card of A says this.
- A field with a level never goes out (BRAIN-9a), so no copy holds one. A level that comes later does not reach a copy that B holds.
- A removed mark deletes no copy.
- A field that A exported once by mistake keeps the saves of B closed, until the marked entry holds it too.

## Traps

- `studio_manifest.reads_core` counts an `app:` read as a core read. Split the two there, and keep one caller. A second list of core sources would drift.
- The save path must not read the versions of A for a viewer whose roles write nothing. `door_saves` asks the roles first.
- The mark enters the consent only when it is set. So the hash of each stored consent stays the same.
- The versions of A are read as the system, with no viewer. The read gives a yes or a no and never a name or a field of A.

## Done when

1. With the mark, a member who does not own B saves a record in B. The upload and `can` agree.
2. With no mark, the save gets the refusal of today.
3. When A publishes a version with no mark, the next save is refused. The member did not upgrade.
4. B reads one marked and one unmarked export, and the save is refused.
5. An old version of B read an unmarked export, and the save is refused.
6. An old version of A exported a field that the marked entry leaves out, and the save is refused.
7. An app that reads the CRM or tasks saves nothing for a member who does not own it, with each export marked.
8. A is archived or deleted, or has no live version, and the save is refused.
9. With the flag off, the save is refused.
10. A new mark and a wider marked entry ask for consent again. The hash of a consent with no mark does not change.
11. The captures show the install card of A in light and dark, at 1440 and 390.

Points 1 to 9 have R8 tests in `test_studio_exports_r8.py`.

## Verify with

```
uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_exports_r8.py
uv run pytest tests/unit/test_studio_core_reads.py tests/unit/test_studio_core_reads_r8.py
uv run pytest tests/unit/test_studio_package_viewer.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_file_upload_r8.py
uv run pytest tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_consent.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
```
