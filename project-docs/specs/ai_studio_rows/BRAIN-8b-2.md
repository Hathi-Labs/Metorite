# BRAIN-8b-2

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-8b. The flip is the one of BRAIN-8a, so it is OWNER-GATE

Task: 6649

## What

**A manifest table view shows CRM records or project tasks.** BRAIN-8b opens the core reads to a code screen only. This slice lets a `table` view name a core list read as its source, with its own column list. The view is read only. It stays dark behind `STUDIO_CORE_READS_ORGS`.

```json
{"id": "deals", "block": "table", "title": "Open deals",
 "source": {"action": "deals"}, "columns": ["name", "status_name", "amount"]}
```

Here `deals` is a declared action that uses `crm.list_deals`.

- **No new key.** `source.action` and `columns` exist in the schema today. So the schema file and the contract number do not change.
- **The view names a declared action.** The no-save rule and the consent read the declared actions. A bare `crm.list_deals` in a view would pass both, so the check refuses it.
- **One closed column list.** Each `studio_op` list row of `acb_common/app_manifests/{crm,projects}.py` holds its columns: a key, a label and a kind. The page has one twin, and a test holds the two equal.
- **The same door as a code screen.** The page reads through `coreRead` of `realDoor.ts`. The server needs no new read path.

## Non-goals

- No write, no row button, no bulk action and no link to the CRM record.
- No filter, no sort and no search box. Each of them would act on the loaded page only.
- No custom field of the CRM or of a project, and no raw id.
- No board, chart or stat on a core read.
- No table on an export of another app (BRAIN-9).

## Traps

- A view with `object: visit` and a core source passed the check before this slice. The page then showed visits under a CRM title.
- With no column list, the grid prints each key of a row, and that includes custom data. So no valid column gives a problem, and never all keys.
- A CRM amount is a plain number with its own currency. The money cell of the page takes minor units.
- A core table in the `worklist` of a dashboard takes the period control off the dashboard, as each view with no date field does.
- Free `source.args` can ask for archived records. So a core source takes no `args`.

## Files

- `packages/acb_common/acb_common/`: `studio_manifest.py`, `studio_folder.py`, `app_manifests/{base,crm,projects}.py`.
- `workbench/control_plane/src/lib/studio/`: the column twin, `viewBlocks.ts`, `draftProblems.ts`.
- `workbench/control_plane/src/`: the table component with its pager, `AppFrame.tsx`, `ViewsTab.tsx`.

## Done when

1. A table on each of the five core lists passes with one or more known columns. An unknown column, a repeated column, an empty list and a get are refused.
2. With a core source, the check refuses each key and each place that needs an object of the app. The keys are `object`, `source.object`, `source.args`, `fields`, `row_actions`, `actions`, `submit`, `emphasis`, `cover`, `card`, `sort` and `group_by`. The places are another block, a bulk page, a counted rail row and the `list` region of a queue. A restore of an old version with such a shape still works.
3. The column lists of the server and the page are equal. Each key is in the model that the list answers.
4. `studio_check` does not say that the view names no object.
5. The page draws a read-only table: no edit, no link, no row button and no bulk bar. A view with no valid column gives a problem.
6. An amount shows with its own currency, for INR and for a currency with no decimals. A probability of 50 shows as 50%.
7. The two pager buttons send `page` with a page size of 25. The table shows the range and the total, and the last page stops. A page over the size limit of the door says so, and Next still works.
8. A member with no access sees one plain sentence, and the other views work.
9. A preview shows no row, and it says that a preview has none.
10. On a real database, the owner and a viewer get their own tasks. A member with no CRM access gets a 403, and another organization reads nothing. An editor saves nothing, also after an upgrade that drops the view.
11. With the flag off, the table shows no row.
12. The captures show the table in light, dark and compact, at 1440 and 390.

## Verify with

```
uv run pytest tests/unit/test_studio_manifest.py tests/unit/test_studio_folder.py tests/unit/test_studio_core_reads.py tests/unit/test_studio_manifest_ts_parity.py
uv run pytest tests/unit/test_studio_core_reads_r8.py tests/unit/test_studio_package_viewer_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio
```
