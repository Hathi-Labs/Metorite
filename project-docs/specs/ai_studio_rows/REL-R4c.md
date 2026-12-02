# REL-R4c

Tier: HIGH for R4c-1 and R4c-2, STD with the UI gate for R4c-3

Gate: AGENT-SAFE. After REL-R4a (PR 3392). The owner turns on `STUDIO_CORE_NAMES_ORGS`. **Status: R4c-1 built dark 2026-12-02 (task 4777). R4c-2 and R4c-3 open.** No migration

## What

**The names of a task, a project and a person.** Part of the split of [REL-R4](REL-R4.md). REL-R4c is split into three rows.

### R4c-1 (task 4777, HIGH): the names of a task and a person

🔨 **BUILT, dark (2026-12-02, task 4777).**

1. With the flag on, the door collects the ids of a relation to a bare `task` or `person`. `studio_fields.core_kind_of` says that it is no declared object. The ids count under `RELATION_NAMES_CAP` with the other ids of the page.
2. `invoke.CORE_NAME_SOURCES` is the one map of a core target to its source key and its ref kind. A CRM kind goes to `crm`, `task` to `tasks` and `person` to `people`. The pair of a core target carries the mark `core:`. So a declared object named `task` keeps the read of the same app, and the two never share a target. The ref kind comes from the map, never from `to`.
3. After the door session closes, the door reads the titles as the caller. It uses `REGISTRY["tasks"].open_refs` and `REGISTRY["people"].open_refs`, beside the CRM read of REL-R4a. The caller is a viewer of an install too, never the author of the app.
4. The chunks keep at most `CORE_NAMES_CHUNK` (100) refs of each kind. The task reader takes at most `search.MAX_OPEN` (150) ids, and the person reader has no cap. In each chunk the door calls one source after the other, so it holds at most one pool connection.
5. The calls share `RELATION_NAMES_BUDGET_S`. A timeout stops the calls that are left. A refusal or a database error gives `null` to the ids of that one source in that one chunk. The page answers 200.
6. A project gets no key until R4c-2.

**The stored id.** A relation to `task` stores `{ "id": <pm_tasks.id> }`. A relation to `person` stores `{ "id": <people.id> }`, never an email or an `app_user.id`. A Studio `person` field is another thing: it stores a member email (§3.1).

**The task reader.** It checks `feature:projects` and the agent scope `projects:read`. It applies `task_visibility_clause` (D12, the groups, the assignee path) and leaves out a triage and an archived task. It gives no personal task of another member, also to `data:org:read`, and no task of a sealed tree (D63). One exception: a task with the reader among its assignees keeps its title, because the assignee path of the Projects rule shows that task to that member anyway (the D63 hand-over). This adds nothing to what Projects shows.

**The person reader.** It checks `feature:people` only. No agent scope opens `people`, so an outside agent never gets a person name. It reads active people only. The name is `preferred_name` or `name` (`sources._title`). The door takes `Hit.title` only, so no email, pay or HR field reaches `names`.

**Known gaps (no fix in this row).**

- An archived or a triage task that the member can open from its panel reads "Restricted" in a Studio cell.
- `get_person` opens a person of any status, but the open reader keeps active people only. So an alumni person reads "Restricted".
- `names` is one flat map keyed by id. A person id stored in a task field shows the person name. That is a wrong label, not a leak, because the caller can open the person.

**UI.** No client change. The render already reads `names[id]` for a bare name. The form still opens an id box for these targets until R4c-3 (task 4875).

### R4c-2 (task 4874, HIGH): the names of a project

Projects gets `open_projects(user, ids)` in `routes/projects/search.py`, on `Visibility.project_clause`, with the cap `MAX_OPEN`. `retrieval/sources.py` gets `PROJECTS_OPEN`, held out of `REGISTRY`, with the key `tasks` and the feature `projects`. A project kind in `REGISTRY` would widen the knowledge graph and the company search (WS-61). `CORE_NAME_SOURCES` gets `project`.

### R4c-3 (task 4875, STD, UI gate): the picker of a task, a person and a project

The form gets a picker in place of the id box. It uses `GET /projects/search`, `GET /people/?status=active` and `GET /projects/tree` as the member, and it adds no server route. The stored id: a task is a `pm_tasks.id`, a project is a `pm_projects.id`, and a person is a `people.id`, never an email.

**Non-goals.** No existence check of a core id on a write. No new visibility rule: each owning app keeps its own.

**Files.** `apps/services/gateway/gateway/routes/studio/invoke.py` (R4c-1). `routes/projects/search.py` and `retrieval/sources.py` (R4c-2). The Studio form in `workbench/control_plane` (R4c-3).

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

R4c-3: the picker stores the id of each target, and the owner approves the look.

Verify R4c-1 against a real database, with 0 skipped in each `_r8` file:

    export METORITE_SCRATCH_SLOT=16 && bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest -rs tests/unit/test_studio_core_names.py tests/unit/test_studio_core_names_r8.py tests/unit/test_studio_core_names_r4c_r8.py tests/unit/test_studio_relation_names.py tests/unit/test_studio_relation_names_r8.py tests/unit/test_studio_action_door_r8.py tests/unit/test_flag_reload.py tests/unit/test_ci_unit_guard.py tests/unit/test_doc_names_resolve.py

Fence: `tests/unit/test_studio_core_names_r4c_r8.py`, in `tests/fences.json` `r8.must_run`.
