# REL-R4c

Tier: HIGH for R4c-1 and R4c-2, STD with the UI gate for R4c-3

Gate: AGENT-SAFE. After REL-R4a (PR 3392). R4c-3 comes after REL-R4b. The owner turns on `STUDIO_CORE_NAMES_ORGS`. **Status: R4c-1 (task 4777) and R4c-2 (task 4874) built dark, on main since 2026-12-02. R4c-3 (task 4875) is built, and its PR 3439 waits for merge.** No migration

## What

**The names of a task, a project and a person.** Part of the split of [REL-R4](REL-R4.md). REL-R4c is split into three rows.

### R4c-1 (task 4777, HIGH): the names of a task and a person

🔨 **BUILT, dark (2026-12-02, task 4777).**

1. With the flag on, the door collects the ids of a relation to a bare `task` or `person`. `studio_fields.core_kind_of` says that it is no declared object. The ids count under `RELATION_NAMES_CAP` with the other ids of the page.
2. `invoke.CORE_NAME_SOURCES` is the one map of a core target to its source key and its ref kind. A CRM kind goes to `crm`, `task` to `tasks` and `person` to `people`. The pair of a core target carries the mark `core:`. So a declared object named `task` keeps the read of the same app, and the two never share a target. The ref kind comes from the map, never from `to`.
3. After the door session closes, the door reads the titles as the caller. It uses `REGISTRY["tasks"].open_refs` and `REGISTRY["people"].open_refs`, beside the CRM read of REL-R4a. The caller is a viewer of an install too, never the author of the app.
4. The chunks keep at most `CORE_NAMES_CHUNK` (100) refs of each kind. The task reader takes at most `search.MAX_OPEN` (150) ids, and the person reader has no cap. In each chunk the door calls one source after the other, so it holds at most one pool connection.
5. The calls share `RELATION_NAMES_BUDGET_S`. A timeout stops the calls that are left. A refusal or a database error gives `null` to the ids of that one source in that one chunk. The page answers 200.
6. A project got no key until R4c-2. R4c-2 adds it (below).

**The stored id.** A relation to `task` stores `{ "id": <pm_tasks.id> }`. A relation to `person` stores `{ "id": <people.id> }`, never an email or an `app_user.id`. A Studio `person` field is another thing: it stores a member email (§3.1).

**The task reader.** It checks `feature:projects` and the agent scope `projects:read`. It applies `task_visibility_clause` (D12, the groups, the assignee path) and leaves out a triage and an archived task. It gives no personal task of another member, also to `data:org:read`, and no task of a sealed tree (D63). One exception: a task with the reader among its assignees keeps its title, because the assignee path of the Projects rule shows that task to that member anyway (the D63 hand-over). This adds nothing to what Projects shows.

**The person reader.** It checks `feature:people` only. No agent scope opens `people`, so an outside agent never gets a person name. It reads active people only. The name is `preferred_name` or `name` (`sources._title`). The door takes `Hit.title` only, so no email, pay or HR field reaches `names`.

**Known gaps (no fix in this row).**

- An archived or a triage task that the member can open from its panel reads "Restricted" in a Studio cell.
- `get_person` opens a person of any status, but the open reader keeps active people only. So an alumni person reads "Restricted".
- `names` is one flat map keyed by id. A person id stored in a task field shows the person name. That is a wrong label, not a leak, because the caller can open the person.

**UI.** No client change. The render already reads `names[id]` for a bare name. The picker of R4c-3 (task 4875) replaces the id box of the form for these targets.

### R4c-2 (task 4874, HIGH): the names of a project

🔨 **BUILT, dark (2026-12-02, task 4874).**

1. With the flag on, the door collects the ids of a relation to a bare `project`. The app must declare no object `project`. `_relation_ids` gives it the pair `core:project`. The ids count under `RELATION_NAMES_CAP` with the other ids of the page. With the flag off, the cells equal main.
2. `CORE_NAME_SOURCES` gets `project`, with the door key `projects` and the ref kind `project`. `_core_source` gives the reader of each door key. `projects` is `sources.PROJECTS_OPEN`, and each other key is `REGISTRY[key]`.
3. `_sources_of_kinds` builds the map of each ref kind to its door key. The import fails when two core targets share one ref kind, so no target overwrites another one.
4. The door keeps the rules of R4c-1. It calls one source after the other in each chunk, with one shared budget. A chunk holds at most 100 refs of each kind, and each source has its own catch. A cancel and a `ProgrammingError` are not swallowed. A sandbox caller, a run with no viewer and the flag off read nothing.

**The stored id.** A relation to `project` stores `{ "id": <pm_projects.id> }`. It is any node that the viewer sees: a space, a project, a subproject, a folder, or a personal node of the viewer.

**The project reader.** `open_projects(user, ids)` in `routes/projects/search.py`, under the read by id of CI-R1b, beside `open_tasks`. It runs one statement in one session at the seam:

    SELECT id, name FROM pm_projects
     WHERE {vis.project_clause()} AND id = ANY(CAST(:ids AS uuid[]))

It binds `vis.params` from `resolve_visibility(db, user)`. It drops each id that is no UUID before the SQL, and it reads at most `MAX_OPEN` (150) ids. It has no archived filter, so the rule equals `load_visible_project`. `visible_project_paths` already names projects by id through the same clause. `Visibility.project_clause` brings the tenant, the grants, the groups, the seal (D63), the personal space of each member and the narrowing of an outside agent.

**The source.** `retrieval/sources.py` gets `PROJECTS_OPEN = Source("tasks", "projects", "Projects", _no_search, open=_projects_opened, kinds=("project",), searched=False)`. The key `tasks` is the search app that `projects:read` opens (`agent_oauth.SEARCH_TASKS_APP`). So an outside agent gets a project name only with `projects:read`. `_projects_opened` checks `feature:projects` itself, then calls `open_projects`. The title is the project name (`_title`).

**Held out of `REGISTRY`.** The knowledge graph (`kb_entities/visibility.open_refs`) and company retrieval walk each source of `REGISTRY`. `kb_links` already holds `project` ends (migration 521). A `project` kind in `REGISTRY` would start to show those links in the graph and in the company search. That is a WS-61 change, out of scope here. Fence: `test_studio_core_names.py::test_no_registry_source_opens_a_project`.

**No assignee arm.** The task rule has a second arm: a task with the reader among its assignees is visible to that reader (the D63 hand-over). A project has no such arm. Take a member who holds a task of a sealed tree as its assignee. That member reads the task title, but the name of its project is `null`. `visible_project_paths` gives that task an empty path for the same reason.

**What the tests prove: the same `null`.** These give the same `null`: a hidden project, a project of another org, and a personal project of another member (also for `data:org:read`). A sealed tree, a missing id and an id that is no UUID give it too.

**What the tests prove: the names.** The viewer's own personal project gives its name. A project with an `org` or a `group:` grant gives its name to a member who has the grant. A member who has not the grant gets `null`. A child project follows its parent. An archived project that the member can open keeps its name.

**What the tests prove: the viewer.** An installed viewer gets names by the rights of the viewer, never of the author.

**What the tests prove: agents and failures.** An outside agent without `projects:read` gets no project name. With `include_personal` off, it gets no personal project. The door holds no pool connection during the reads. An error or a timeout of the project reader gives `null` to its own ids only, and the page answers 200.

**Known gap (no fix in this row).** `names` is one flat map keyed by id. A project id stored in a task field shows the project name. That is a wrong label, not a leak, because the caller can open the project.

### R4c-3 (task 4875, STD, UI gate): the picker of a task, a person and a project

The form gets a picker in place of the id box. It uses `GET /projects/search`, `GET /people/?status=active` and `GET /projects/tree` as the member, and it adds no server route. The stored id: a task is a `pm_tasks.id`, a project is a `pm_projects.id`, and a person is a `people.id`, never an email.

**Non-goals.** No existence check of a core id on a write. No new visibility rule: each owning app keeps its own.

**Files.** `apps/services/gateway/gateway/routes/studio/invoke.py` (R4c-1 and R4c-2). `routes/projects/search.py` and `retrieval/sources.py` (R4c-2). The Studio form in `workbench/control_plane` (R4c-3).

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

R4c-1 and R4c-2:

- A member who can open the task, the person or the project gets its title in `names`.
- These give the same `null`: no feature, a hidden record, and a personal record of another member (also for `data:org:read`).
- These give the same `null` too: a sealed tree, an archived or a triage task, and an inactive person. A task of a sealed tree or of another member's personal tree gives `null` unless the reader is one of its assignees.
- An id of another org, a missing id and an id that is no UUID give the same `null`.
- An outside agent without `projects:read` gets no task or project name. No outside agent gets a person name.
- An installed viewer gets names by the rights of the viewer.
- With the flag off, the answer equals main.
- A failure of one source gives `null` to its own ids only. A timeout gives `null`, and the page answers 200.
- The door holds one pool connection at a time. No `REGISTRY` source has the kind `project`.

R4c-3: for a bare `task`, `person` and `project` that the app does not declare, the create form and Change open the search picker. No control asks for an id. A pick saves `{ id }`. The owner approves the look. Captures: light, dark, compact density, a changed accent, at 1440 px and at 390 px.

Verify R4c-1 and R4c-2 against a real database, with 0 skipped in each `_r8` file:

    export METORITE_SCRATCH_SLOT=16 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest -rs tests/unit/test_studio_core_names.py tests/unit/test_studio_core_names_r8.py tests/unit/test_studio_core_names_r4c_r8.py tests/unit/test_studio_relation_names.py tests/unit/test_studio_relation_names_r8.py tests/unit/test_studio_action_door_r8.py tests/unit/test_flag_reload.py tests/unit/test_ci_unit_guard.py tests/unit/test_doc_names_resolve.py

Verify R4c-3: `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components/studio src/components/ui/SearchPicker.test.ts`, and `uv run pytest tests/unit/test_studio_core_names.py`.

Fence: `tests/unit/test_studio_core_names_r4c_r8.py`, in `tests/fences.json` `r8.must_run`.
