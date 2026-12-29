# BRAIN-9

Tier: HIGH

Gate: AGENT-SAFE to build dark. The flip of `STUDIO_APP_EXPORTS_ORGS` is OWNER-GATE

Task: 6542

## What

**A Studio app reads what another Studio app exports, as the viewer.** This slice is BRAIN-9a. It builds C12. It holds the server half and the consent, and it only reads. BRAIN-9b opens the reads to a code screen.

In this row, app A gives the records and app B reads them.

- **The export.** The manifest of A has the key `exports: [{object, fields}]`. Each entry names one object of A and one or more of its fields. An object appears once. An app with no `exports` key gives nothing.
- **Refused fields.** An export takes no relation, no lines and no file. A relation gives an id or a title of a second object, and a file needs its own read.
- **Sensitive fields.** No export gives a field whose level is `personal` or `restricted` (SHARE-2). A formula, a roll-up or a lookup over such a field takes its level, so no export gives its target.
  - The publish refuses it with one sentence that names the object and the field. The level comes from `studio_sensitivity.package_levels`. The store adds the stored levels, so a level that the manifest leaves out still binds.
  - The read drops the same fields, from the levels that the store holds now. So a member on an older install loses a field at the next call after its level rises. A filter or a sort on it is refused. When no field is left, the answer is the one 404.
  - The rule holds for the owner of A too, because app B is the reader. No role and no `reveal` opens it.
  - The install card of A names only the fields that other apps can read.
- **The read.** The manifest of B names the read as `app:<package id of A>.<object>.list` or `.get`. The id is the package id, because a name is not unique. An app cannot name itself.
- **The person.** Each read runs as the member who calls B. The door first does each check of B. Then it finds A for the same member. The owner of A reads the live published version and never the draft. Each other member reads through an install of A. A role in B gives no right in A.
- **The version.** The export of the version of A that the member sees decides. So a withdrawn export does not reach each member at once ("Before the flip").
- **The answer.** A record holds its id and the exported fields that the member may read. The answer holds no author, no change time and no sensitivity. The total counts only the rows that the member may read.
- **The filter.** A filter and a sort take the exported fields that the member may read. Each other field gives the same refusal, also when the field does not exist. The read has no free-text search.
- **One 404.** Each miss gives `not_found` with the same words. The app has no install, or it is paused, archived or a draft. It is of another organization, or the object has no export.
- **The catalog.** A read of A is a row of the catalog of a member only when three things are true. The flag holds the organization, the member can read A now, and the version that the member sees exports the object. So the author of B cannot publish a read of an app that the author cannot open.
- **No save for other members.** A member who does not own B saves nothing in B when any version of B reads another app. A saved copy would reach the owner of B, who may not open A. One exception: the owner of A can allow the copy with `copy: true` (BRAIN-9c). `viewer.core_app` holds the rule.
- **The words.** The install card of A says what other apps can read. The install card of B says which app it reads and names the owner of that app. An app that the person cannot open shows as "another app". A new or wider export asks for a new approval, and so does a new read of another app.
- **The audit.** Each call writes one row. It names the two apps and the version of A, and it holds no record data.
- **The flag.** `STUDIO_APP_EXPORTS_ORGS`, default empty. The door asks it at each call.

## Limits

- A code screen reads an export with BRAIN-9b (built dark, 2026-12-24).
- A manifest `table` view needs an object of its own app, so it shows no export.
- An export gives no count, tree, history, run or file, and it gives no name for a relation.
- A chat, a search, a workflow, a skill, a form and an outside agent read no export.
- A member with no access to A gets no row of A in B. The card of B does not name A to this member.
- The approval card in the chat shows the package id of A and not its name.
- **Old values of a dropped rule can stay open.** Version 1 computes `total` from `salary`. Version 2 drops the formula and exports `total`. Version 3 marks `salary` as `personal`. The store then holds no link between the two fields.
  - The owner of A, and each member on version 2 or later, still gets the old totals. SHARE-2a has the same limit (`objects_store._plan_levels`). A member on version 1 does not get them.
  - The way out is to mark `total` itself.
- A row cap and a reader slot limit the speed of a bulk read, and not its volume. The audit shows each read.

## Traps

- With the viewer of B, a read of A gives the role in B to the member. `gateway/studio/app_exports.py` builds the viewer from the install of A only.
- `query_not_indexed` tells that a field exists. The door checks each field against the export before the store sees it.
- `exports` and `app_reads` enter the consent only when they are not empty. So the hash of each stored consent stays the same.
- Only the catalog route and the publish check ask `catalog_rows` for exports. A new caller that sends `exports_for` opens a new reader, and a test refuses it.

## Done when

1. With no `exports` key, B reads nothing of A.
2. With an export, B gets the exported fields only.
3. A filter or a sort on a field that is not exported gives one refusal and no hint.
4. The row rules and the hidden keys of A bind. Two members get different rows from one app B.
5. A role in B gives no right in A.
6. No install, a paused app, an archived app, a draft and another organization each give the one 404.
7. An installed older version of A with no export gives nothing.
8. A publish refuses an export of an unknown object, an unknown field, a relation, lines or a file.
9. The install cards say what A gives and what B reads.
10. A member who does not own B saves nothing in B when any version of B reads another app. The exception is a copy that A allowed (BRAIN-9c).
11. A workflow, a skill, a run with no viewer and an outside agent get no such read.
12. With the flag off, the catalog has no such row and the door refuses the read.
13. Each call writes one audit row that names the two apps and holds no record data.
14. A publish refuses an export of a field with a level. The level can come from the store or from a formula.
15. A level that comes after an install closes the field for that install. It closes each computed value too.
16. A member who leaves the group of A reads nothing at the next call. An app that reads B gets nothing of A through B. The exception is a copy that A allowed (BRAIN-9c).

The fences of points 14 and 15 are `test_studio_exports_r8.py`, `test_studio_sensitivity_r8.py` and `test_studio_exports.py`. The browser twin is `checkExports` in `draftProblems.ts`, and both twins read `tests/fixtures/studio_sensitivity_cases.json`.

## Before the flip

The owner approves the flip. First show the owner the two install cards. BRAIN-9b adds its own condition.

The owner must know these points before the flip:

- **A level is at once.** A publish that marks a field closes it for all members at the next call.
- **A withdrawal is not at once.** The owner of A publishes a version with no export. The read then closes at the next call for the owner of A only. Each member on an older install reads on until that install is upgraded.
- **A pause is at once.** A pause of A closes the read for all members at the next call. Use it to stop a read now.
- **The card of B names the object and not the fields.** So when A exports more fields of that object, B gets them with no new consent of B. The new consent is that of A.

## Verify with

```
uv run pytest tests/unit/test_studio_exports.py tests/unit/test_studio_exports_r8.py
uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py
uv run pytest tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_consent.py
uv run pytest tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_core_reads.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
```
