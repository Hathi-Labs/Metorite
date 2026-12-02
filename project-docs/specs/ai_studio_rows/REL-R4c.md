# REL-R4c

Tier: HIGH for R4c-1 and R4c-2, STD with the UI gate for R4c-3

Gate: AGENT-SAFE. After REL-R4a and REL-R4b. **Status: R4c-3 (task 4875) built 2026-12-02. The captures and the owner preview wait.** R4c-1 (task 4777) and R4c-2 (task 4874) are on their own branches. No migration

## What

**The names of a task, a project and a person** (task 4777). Part of the split of [REL-R4](REL-R4.md). With `STUDIO_CORE_NAMES_ORGS` on, REL-R4a gives no entry to a relation to `task`, `project` or `person` that is no declared object. With the flag off, the answer equals main. This row names them, in the same way as the CRM names of REL-R4a.

**Scope.**

1. With `STUDIO_CORE_NAMES_ORGS` on, the door collects the ids of each relation field to `task`, `project` or `person`. The spelling rule of §3.1 decides a bare name. The ids count under `RELATION_NAMES_CAP` with the other ids of the page.
2. After the door session closes, the door reads the names as the caller, through the reader of the owning app. A task uses `REGISTRY["tasks"]`, and a person uses `REGISTRY["people"]`. The open reader of a project does not exist yet. The build adds it in Projects, through the Projects visibility seam. Or the build leaves a project `null` and says so in the row.
3. The read shares `RELATION_NAMES_BUDGET_S`. A timeout, a refusal and a database error give `null`, and the page answers 200.

**Non-goals.** No UI past the render of REL-R4b. No existence check of a core id on a write. No new visibility rule: each owning app keeps its own.

**Files.** `apps/services/gateway/gateway/routes/studio/invoke.py`, and the open reader of the owning app, read on the day of the build: `apps/services/gateway/gateway/retrieval/sources.py` and `apps/services/gateway/gateway/routes/projects/`.

### R4c-3 (task 4875, STD, UI gate): the picker of a task, a person and a project

🔨 **BUILT (2026-12-02, task 4875).** Client only: no server route, no backend change and no client flag.

1. `coreKindOf` in `src/lib/studio/coreTargets.ts` is the twin of `studio_fields.core_kind_of`. A bare `task`, `project` or `person` is the core target only when the app declares no object of that name.
2. The twin reads the names of ALL the objects that the manifest declares, and not `targets`. `targets` holds only the objects with a list verb. `getPackage` gives the names as `PackageDetail.objectNames`, from the objects of the manifest. That is the rule of `_declared_objects` in `invoke.py`: the draft for the owner, the installed version for a viewer.
3. The package preview page, the app frame, the record page and the New button pass `declared` to `StudioForm`. `pickTarget(f, targets, declared)` then gives a related pick target, and `PickedControl` opens the one `SearchPicker`. The create form and Change both open it. No control asks for an id, and the id hint does not show.
4. A pick writes `{ id }`, or a list of `{ id }` for a field of many links. `exclude` drops the ids that the field holds.

**The searches** (`src/lib/studio/relatedPick.ts`, as the signed-in member):

- A task calls `GET /projects/search?q=` through `projectsApi.search`. The hit is the task title and the `pm_tasks.id`. The search sends only a query that `isSearchableQuery` passes: 3 characters, or a task number. A shorter query sends nothing and shows "Type 3 or more characters to search tasks."
- A person calls `GET /people?q=&status=active` through `peopleApi.directory`. The name is the preferred name, else the name. The client keeps 10 rows. The hit is the `people.id`, never an email and never an `app_user` id.
- A project calls `GET /projects/tree` through `projectsApi.tree`, once for the life of the picker. The client flattens `rows` and `personal`, skips a folder, filters the names and keeps 10. The hit is the `pm_projects.id`.
- A 403 and a 404 give fixed words: "You cannot search tasks.", "You cannot search people." or "You cannot search projects." Each other failure gives "The search failed. Try again." The message of the server never shows.
- An empty name and a name that only repeats the id read "(untitled)". The search drops a hit with no id.

**Known gaps (R4c-3).**

- The directory matches `q` against the name and not the preferred name. So a search by the preferred name alone can miss a person.
- A task query needs 3 characters, or a task number.
- A member without the rights of Projects or People sees the refusal words and cannot pick. So a required field of such a target blocks the save of that member.
- The search leaves out an archived and a triage task. A stored archived or triage task reads "Restricted".
- The workflow write form and the step player pass no `targets` and no declared names. So they keep the REL-R2 control and its id box. A form with no declared names keeps the id box too.
- With `STUDIO_CORE_NAMES_ORGS` off, the door gives no name to these targets. A picked task then reads "Restricted" or "Linked record". Ship R4c-3 with the flag on for the pilot org.
- The picker shows the stored name of the personal root of the member, and not the word "Personal" of the Projects tree.

**Files (R4c-3).** `workbench/control_plane/src/lib/studio/relatedPick.ts` (new), `coreTargets.ts`, `corePick.ts` (`hitNameOf`), `relationPick.ts`, `realDoor.ts` (`objectNames`), `src/components/studio/StudioForm.tsx`, `StudioRecord.tsx` and `StudioNewButton.tsx`, and `src/app/studio/package-preview/page.tsx` and `AppFrame.tsx`.

**Fences (R4c-3).** `src/lib/studio/relatedPick.test.ts`, `src/components/studio/relationPick.test.ts`, and the `core_kind_cases` of `tests/fixtures/studio_relation_target_cases.json`. `tests/unit/test_studio_core_names.py` and `src/lib/studio/draftProblems.test.ts` run those cases.

**Rung and demo.** One rung after REL-R4b. The demo: a Studio app with a relation to `task` shows the task title to a member who can open the task. A member who cannot open the task sees "Restricted".

## Done when

With the flag on, a member who can open a task, a project or a person gets its title in `names`. A member who cannot open it gets `null`, the same as for a missing id. An outside agent without the scope of the app gets no name. A read error or a timeout gives `null`, and the page answers 200. The door holds no second pool connection while its session is open.

R4c-3: for a bare `task`, `person` and `project` that the app does not declare, the create form and Change open the search picker. No control asks for an id. A pick saves `{ id }`. The owner approves the look. Captures: light, dark, compact density, a changed accent, at 1440 px and at 390 px.

Verify R4c-3: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio src/components/ui/SearchPicker.test.ts`, and `uv run pytest tests/unit/test_studio_core_names.py`.

Verify R4c-1 and R4c-2 against a real database, with 0 skipped: a new `tests/unit/test_studio_core_names_r4c_r8.py`, and `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r8.py` stay green.
