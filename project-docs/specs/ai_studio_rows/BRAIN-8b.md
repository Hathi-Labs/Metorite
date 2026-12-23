# BRAIN-8b

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-8a. The flip is the one of BRAIN-8a

Task: 6611

## What

**A code screen reads CRM records and project tasks.** The page opens the ten core reads of BRAIN-8a to a screen of an app. Each read runs with the access of the member who opens the app. It is dark behind `STUDIO_CORE_READS_ORGS`, because the door refuses the read while the flag is off.

- **One list.** `CORE_READS` of `lib/studio/doorVet.ts` holds the ten ids. `realDoor.ts`, the vet and the sample door read it. A test holds it equal to the `studio_op` rows of the app manifests.
- **The rows.** A list gives the flat rows of the CRM or of Projects. A get gives one row, with the key `truncated` when the door cut the record. The screen names its own columns. A page has at most 50 rows, and a larger `page_size` is refused.
- **A cut page.** When the byte cap cuts a page, the door reads the same page again in smaller parts. The part size divides the page size, so the paging of the screen does not move. When more than 5 reads are necessary, or when one record alone is over the cap, the read fails with one sentence. A page never comes with rows missing. A record that moves to an earlier page between two reads can be absent, as in each read by page number.
- **No write key.** A core read with the key `id` or `data` in its arguments sends nothing. So an action id that a later version points at a write cannot change a record.
- **No access.** A 403 of the CRM or of Projects gives one sentence: "You do not have access to these records. Ask an admin of your workspace for access."
- **A preview** gives no row for a core read. The sample rows are visits, and they must not look like CRM records.

**The no-save rule counts each version.** A tab can stay open on an old version. So a member who is not the owner saves nothing when ANY version of the app declares a core read (`packages_store.ever_reads_core`). The door, the upload and `package.can` take the one answer of `viewer.core_app`. This is stricter than the words of the owner on task 6541, and the owner can change it.

**The tool-gap hint** of the chat offers no skill of a core read, because the skill route refuses one.

## Limits

- A manifest `table` view needs an object of the app, so it cannot show CRM records. That is BRAIN-8b-2.
- The count of all rows does not reach a code screen, because the bridge drops it. This is so for each list of a code screen today. A page with fewer rows than its size is the last one.
- `projects.list_tasks` gives `status_id` and no name of the status.
- A screen gets the sentence of a refusal only when `STUDIO_CODE_FIRST_ORGS` holds the organization. With that flag off it gets the general sentence for the author, as each other refused read does today.
- A screen can still send what it read to an outside address (`L1.md`, "Accepted limit"). The control is the approval of the version. So an organization needs `STUDIO_CODE_APPROVAL_ORGS` before it gets this flag together with `STUDIO_CODE_SCREENS_ORGS`.
- The instructions of Mira do not name the core reads for a screen yet.

## Done when

1. Each of the ten reads reaches the network from a screen, and the vet knows it. Any other CRM or Projects action sends nothing.
2. The list of the page equals the rows of the manifests.
3. A core read with `id` or `data` sends nothing.
4. A page that the byte cap cuts comes back whole, or the read fails with a sentence for the member.
5. A member with no CRM access sees the sentence, and another cell of the screen still reads.
6. A viewer has the core reads and no write of the app store. BRAIN-8c adds two core writes, each after a card. A preview shows no sample row for a core read.
7. On a real database, a member with the `+editor` role saves nothing in an app that reads the core. The rule still holds after an upgrade that takes the read out. The same app with no core read in any version saves.
8. The compose check of a tool gap offers no core read.
9. The captures show a code screen in light and dark, at 1440 and 390.

## Verify with

```
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
uv run pytest tests/unit/test_studio_core_reads.py tests/unit/test_tool_gap_detection.py
uv run pytest tests/unit/test_studio_core_reads_r8.py tests/unit/test_studio_package_viewer_r8.py
```
