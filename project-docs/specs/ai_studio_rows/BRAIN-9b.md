# BRAIN-9b

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-9a. The flip is the one of BRAIN-9a

Task: 6660

Status: BUILT, dark behind `STUDIO_APP_EXPORTS_ORGS`, 2026-12-24. It merges after PR 4935 and PR 4938. No migration. No new flag.

## What

**A code screen reads an export of another app.** BRAIN-9a opened the read on the action door. The page still refuses each `app:` action, in `lib/studio/doorVet.ts` and `realDoor.ts`. This slice opens the list and the get there, as BRAIN-8b did for the core reads.

- **The id.** `isExportRead` in `doorVet.ts` takes `app:<package uuid>.<object>.list` and `.get`, and no other verb. It equals the grammar of `studio_manifest.py`. The action must be in the manifest of the app.
- **A list** sends only `filter`, `sort`, `limit` and `offset`. Any other key sends nothing, and the screen gets a sentence. A page has 25 rows by default and 100 at most. A list that asks for more than 100 sends nothing, and the screen gets a sentence. The door lowers such a page with no word, and the screen then misses rows. The rows are flat, with `total` and `total_at_least`. The screen names its own columns.
- **A get** sends exactly `{id, read: true}`. Any other key in its arguments sends nothing. The marker stops an old tab whose action id now names a delete.
- **A miss** is the one 404 of the door. The screen gets: "You cannot open these records. They are gone, or you do not have access to them."
- **A busy door** gives 503. The screen gets the busy sentence with the wait, and the page does not try again by itself.
- **A preview** sends no call for an export and shows no row. The server runs a real read for `preview=1`. A sample row must not look like a record of the other app.
- **A second guard on the server.** `app_exports._normal` drops a field whose stored type is in `EXPORT_REFUSED_TYPES`, or that holds `lines`.

## Limits

A screen can send what it read to an outside address (`L1.md`, "Accepted limit"). The control is the approval of the version. So an organization needs `STUDIO_CODE_APPROVAL_ORGS` before it gets `STUDIO_APP_EXPORTS_ORGS` together with `STUDIO_CODE_SCREENS_ORGS`.

- Each export read takes one of the 3 read slots of the organization, for the owner of the app too. The process has 6. One frame runs 2 reads at once. The person who flips the flag must know this.
- The count of all rows does not reach a code screen, because the bridge drops it. This is so for each list of a code screen today (`BRAIN-8b.md`). A page with fewer rows than its `limit` is the last one.
- A screen gets the sentence of a refusal only when `STUDIO_CODE_FIRST_ORGS` holds the organization. With that flag off it gets the general sentence, as for each other refused read.
- A `table` view of the manifest shows no export. A relation gives no name.
- The instructions of Mira do not name this read yet.

## Not in scope

- An aggregate, a tree, a history, a write, or a file of another app.
- A link to a record of another app, and a `table` view of an export.
- A copy of an export (BRAIN-9c), the words for Mira, and a change of the slots.

## Done when

1. A list and a get of an export reach the network from a screen. Any other `app:` id sends nothing.
2. A get sends exactly `{id, read: true}`. A list that names `id` or `data` sends nothing. A get that names `data` sends nothing. Fence: `realDoor.exportReads.test.ts`. It goes red without the marker.
3. A 404 gives the sentence above, and `isMemberReason` accepts it. Another cell of the screen still reads.
4. A preview shows no sample row for an export.
5. The captures show a code screen in light and dark, at 1440 and 390. They also show compact density. A changed accent does not reach the frame of any Studio app today, because `appTokens` takes no accent (task 6755). So the accent capture shows that nothing changes. One capture shows the sentence of a miss.
6. A list keeps `limit` and `offset`, and gives `total`. A 503 gives the busy sentence and sends one call only.
7. The page pattern and the server grammar take and refuse the same ids. Fence: `test_studio_exports.py`. It goes red when one side gets a new verb.
8. A stored field of a refused type, or with `lines`, leaves the answer, the filter and the sort. Fence: `test_studio_exports.py`. It goes red without the check in `_normal`.
9. R8: an app that reads an export takes no upload of a member who is not its owner. Its `can` gives only `list` and `get`. It goes red when `outside_reads` does not count an export. A copy that the other app allows opens both (BRAIN-9c).
10. A run that an agent started for the member, and a sandbox call, read no export. Fence: `test_an_agent_and_a_run_with_no_person_read_no_export`.

## Paths

- `workbench/control_plane/src/lib/studio/doorVet.ts`, `realDoor.ts`, `sampleDoor.ts`, and a new `realDoor.exportReads.test.ts`.
- `apps/services/gateway/gateway/studio/app_exports.py`, `apps/services/gateway/gateway/routes/studio/invoke.py`.
- `tests/unit/test_studio_exports.py`, `test_studio_file_upload_r8.py`, `test_studio_package_viewer_r8.py`.

## Verify with

```
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio src/app/build/apps/lib src/app/workflows
uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_exports_r8.py tests/unit/test_studio_file_upload_r8.py tests/unit/test_studio_package_viewer_r8.py
```

The R8 files need `scripts/dev_db.sh`. A skipped R8 test is no pass.
