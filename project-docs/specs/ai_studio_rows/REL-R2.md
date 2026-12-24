# REL-R2

Tier: STD

Gate: AGENT-SAFE. After REL-R1. **Status: Built 2026-12-01 (STU-REL-R2, task 3383). The captures wait.** No flag of its own and no migration

## What

🔨 **BUILT (2026-12-01, task 3383).** **The render of a relation name.** A relation cell, the record title and the form show the title from `names` (REL-R1) and not the raw id.

**The words.** `blocks.relationText` is the one rule, and `displayValue` takes the `names` of a read.

| The cell holds | The member reads |
|---|---|
| An id with a title in `names` | The title |
| An id with `null` in `names` | "Restricted" |
| A core target (`<app>.<object>`) | "Linked record". REL-R4b shows the CRM name for `crm.lead`, `crm.contact`, `crm.company`, `crm.deal` and `crm.account` |
| An id with no entry, or a read with no `names` | "Linked record" |
| An id that the door named by itself (a record with no title text) | "Linked record" |

A door with no `names` restricts nothing. The sample door of a preview, the history feed and a tree read give no `names`, so each relation there reads "Linked record".

**The surfaces.** The Table (with inline edit too), the sheet of line items, the chat records card, the Board, the Gallery, the Tree and the Detail. A calendar whose card title names a relation field shows the names too.

**The record title.** `recordTitle` takes `names`. When a relation is the title field, the title is the name, "Restricted" or "Linked record". A record whose title field holds nothing is still named by its own id. The shared table `studio_title_rule.json` states the client words in a `client` key.

**The form.** A stored link of an edit shows as a read-only name, with "Change". A field of many links shows a list with a remove button on each line, and a box for new ids. "Keep the current link" puts the stored link back. A save with no change sends the stored ids. A new link is still typed as an id, until the picker (REL-R3).

**Names across reads.** `joinPages` merges the `names` of every page of the workflow record picker. A title wins over a `null` of another page. The chat records card keeps the `names` when it cuts the rows.

**The draft check.** The Problems panel now accepts an `<app>.<object>` target, as `_check_to` of the gateway does. A test holds the two patterns equal.

**Known gaps.**

- A chart or a stat that groups by a relation field shows the raw id as the group key. An aggregate answers no `names`.
- The data form of a workflow write step shows the id that the owner typed. The summary of another member shows the stored value. No read names those ids.
- The Activity tab and the Tree show "Linked record", because their reads answer no `names`.
- The door names at most 200 ids for each page. An id past that cap reads "Restricted", although the member may read the record.
- The chat tool `studio_record_list` still returns relation ids as ids (REL-R1).

## Done when

A table, a Detail and a Form show a name for each relation id that the door names. A `null` shows "Restricted". The raw id shows nowhere for a target of the same app.

Verify with `npx vitest run src/components/studio src/lib/studio src/app/workflows src/app/studio` in `workbench/control_plane`. Then run `uv run pytest tests/unit/test_studio_relation_names.py`. Fence: `src/components/studio/relationNames.test.ts`. The row needs captures from lane-ui.
