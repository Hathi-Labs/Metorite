# REL-R4c

Tier: HIGH

Gate: AGENT-SAFE. After REL-R4a and REL-R4b

## What

**The names of a task, a project and a person** (task 4777). Part of the split of [REL-R4](REL-R4.md). With `STUDIO_CORE_NAMES_ORGS` on, REL-R4a gives no entry to a relation to `task`, `project` or `person` that is no declared object. With the flag off, the answer equals main. This row names them, in the same way as the CRM names of REL-R4a.

**Scope.**

1. With `STUDIO_CORE_NAMES_ORGS` on, the door collects the ids of each relation field to `task`, `project` or `person`. The spelling rule of §3.1 decides a bare name. The ids count under `RELATION_NAMES_CAP` with the other ids of the page.
2. After the door session closes, the door reads the names as the caller, through the reader of the owning app. A task uses `REGISTRY["tasks"]`, and a person uses `REGISTRY["people"]`. The open reader of a project does not exist yet. The build adds it in Projects, through the Projects visibility seam. Or the build leaves a project `null` and says so in the row.
3. The read shares `RELATION_NAMES_BUDGET_S`. A timeout, a refusal and a database error give `null`, and the page answers 200.

**Non-goals.** No UI past the render of REL-R4b. No existence check of a core id on a write. No new visibility rule: each owning app keeps its own.

**Files.** `apps/services/gateway/gateway/routes/studio/invoke.py`, and the open reader of the owning app, read on the day of the build: `apps/services/gateway/gateway/retrieval/sources.py` and `apps/services/gateway/gateway/routes/projects/`.

**Rung and demo.** One rung after REL-R4b. The demo: a Studio app with a relation to `task` shows the task title to a member who can open the task. A member who cannot open the task sees "Restricted".

## Done when

With the flag on, a member who can open a task, a project or a person gets its title in `names`. A member who cannot open it gets `null`, the same as for a missing id. An outside agent without the scope of the app gets no name. A read error or a timeout gives `null`, and the page answers 200. The door holds no second pool connection while its session is open.

Verify against a real database, with 0 skipped: a new `tests/unit/test_studio_core_names_r4c_r8.py`, and `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r8.py` stay green.
