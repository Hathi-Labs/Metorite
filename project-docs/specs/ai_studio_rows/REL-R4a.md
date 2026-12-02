# REL-R4a

Tier: HIGH

Gate: AGENT-SAFE. After REL-R1. The owner answer of REL-R4 (2026-11-15, task 3385) clears it. The owner turns on `STUDIO_CORE_NAMES_ORGS`. **Status: Built dark 2026-12-01 (task 3385).** No migration

## What

🔨 **BUILT, dark (2026-12-01, task 3385).** **The CRM names of a core relation, and the closed list of core targets** (task 3385). Backend only. Part of the split of [REL-R4](REL-R4.md).

**Scope.**

1. **The closed list.** `studio_fields.CORE_RELATION_TARGETS` holds the seven core targets of §3.1: `crm.lead`, `crm.contact`, `crm.company`, `crm.deal`, `task`, `project` and `person`. `CORE_TARGET_ALIASES` maps `crm.account` to `crm.company`. `core_kind_of(to)` gives the core target of a `to`, or `None`. A test holds the four CRM entries equal to the CRM kinds of `studio_manifest.HOST_RECORD_KINDS`.
2. **A2 refuses each other dotted target.** `_check_to` takes a declared object, a core target and the alias. It refuses `crm.widget` and `projects.foo`. It also takes an object of a system package, `crm.product` of OPM-1 (`studio_fields.SYSTEM_OBJECT_TARGETS`), with no name. The refusal names each target that A2 takes. The spelling rule of §3.1 binds the bare names `task`, `project` and `person`. `stored_field` reads and writes a stored field as before, so an object stored before this row still works.

   **A held target (repair round 1).** Before this row, A2 took each `<app>.<object>`. A stored app can hold one, such as `crm.organization`, and a publish cannot change or drop its field. So A2 takes a dotted target outside the list at a field where the stored app holds the same `to` (`studio_manifest.held_targets`, `studio_fields.off_list_target`).
    - A save (`packages_store.update_manifest`) reads the stored draft, and the live version when the draft does not hold the target.
    - A publish and a rollback read the stored manifest itself. Each write of a draft runs A2, so a stored manifest holds such a target only from before this row.
    - The sync of the objects (`objects_store._plan_sync`) takes the `to` that the stored field holds at the same key.
    - Each check of A2 reads the held targets: the field check, the rules, the roll-up sources, the lines and the access. A2 parses each field once (`studio_manifest._object_fields`), and the other checks read that result (repair round 2).
    - The chat tools read the held targets of the stored app, the draft and then the live version, from server reads (`studio_tools._stored_held`). `studio_validate`, `studio_patch`, `studio_outline` and `studio_plan` use them, so the chat plans and publishes such an app. The manifest under check never decides that a target is held.
    - A new field with such a target, and a changed `to`, get the refusal. No migration runs, and no second validator exists.
    - The door collects no id of a held target, with the flag on or off, and gives it no name.
3. **The template.** `studio_templates/field_visits.json` names `crm.company`. An old draft that holds `crm.account` saves and publishes through the alias.
4. **The flag.** `STUDIO_CORE_NAMES_ORGS` is a `*_orgs` field of `flag_registry.py`, empty by default. Its one reader is `routes/studio/flags.core_names_allowed`, and it also needs `studio_allowed`.
5. **The door.** With the flag on, `invoke._relation_names` collects the ids of each relation field to a CRM kind. For a viewer of an install, `to` comes from the installed fields. The core ids and the ids of the same app count together under `RELATION_NAMES_CAP` (200). The order is the order of the page.
    - With the flag on, a bare `task`, `project` or `person` that is no declared object is a core target of REL-R4c. REL-R4c-1 names a task and a person ([row](REL-R4c.md)). A project has no key of `names` until REL-R4c-2.
    - With the flag off, the cells equal main. Each bare `to` gives its ids, and a bare name that is no declared object answers `null`, as before this row.
6. **The read.** After the door session closes, the door calls `REGISTRY["crm"].open_refs(user, refs)` of `gateway.retrieval.sources`. Each ref has the form `<kind>:<id>`. The CRM reader gives at most 100 rows of each kind in one call (`routes/crm/core.MAX_PAGE_SIZE`). So the door asks in chunks of at most `invoke.CORE_NAMES_CHUNK` (100) refs of each kind, one call after the other. Each call opens and closes its own session, so the door holds at most one pool connection at a time. The read is the open reader of the CRM. It checks `feature:crm`, the kill switch, the access rule and the scope of an outside agent. It runs as the caller, never as the author of the app. `Hit.title` goes into `names`, and an id with no hit gives `null`.
7. **The budget.** The calls share `RELATION_NAMES_BUDGET_S` with the same-app read, through `asyncio.wait_for`. A timeout gives `null` to the ids that are left. An `HTTPException` and a database error give `null` to the ids of that one chunk. The next chunk still runs. The page answers 200. A `ProgrammingError` and a cancel are not swallowed.

**Non-goals.**

- No UI (REL-R4b). No name of a task, a project or a person (REL-R4c). With the flag on, such a target gets no entry. With the flag off, the answer equals main (item 5).
- No new CRM read, and no edit of `retrieval/sources.py`.
- No migration (R6). `crm.account` stays a read-time alias.
- No existence check of a core id on a write. A write of a core id that the writer cannot read behaves as a write of a missing id.
- No core read for a run with no viewer (`run_as_read`), for a sandbox caller, or with the flag off.

**Files.**

- `packages/acb_common/acb_common/studio_fields.py`, `studio_manifest.py` and `flag_registry.py`
- `apps/services/gateway/gateway/studio/packages_store.py` and `objects_store.py`, and `packages/acb_skills/acb_skills/studio_tools.py` (the held target)
- `workbench/control_plane/src/lib/studio/draftProblems.ts` and `src/app/studio/build/page.tsx` (the browser twin), with `tests/fixtures/studio_relation_target_cases.json`
- `apps/services/gateway/gateway/routes/studio/flags.py` and `apps/services/gateway/gateway/routes/studio/invoke.py`
- `packages/acb_common/acb_common/studio_templates/field_visits.json`
- `docs/flag_reload.md` and `tests/unit/test_flag_reload.py`
- `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r8.py`

**Rung and demo.** It rides the rung of REL-R4b, because a rung never ships only plumbing (`orchestration_playbook.md` §6d rule 5). The demo of this slice is through the API, with the flag on for one pilot org. A member with `feature:crm` reads a Studio app with a relation to `crm.company`. The get answers the company name in `names`. A member without `feature:crm` gets `null` for the same id.

## Done when

- A2 refuses `crm.widget` and `projects.foo`. It takes the seven targets and `crm.account`. An old draft that holds `crm.account` saves and publishes.
- An app with a stored `to: crm.organization` saves, publishes and reads, in the Studio and from the chat. A roll-up that reads such an object passes too. The same `to` on a new field is refused, and so is a changed `to`. One limit: a target that only the draft holds, and that no publish ever synced, passes A2 at publish. The sync then refuses it with `out_of_sync`. A save that changes the target to a core target repairs it.
- The browser check of a target gives the answer of A2 for each case of the shared table.
- Each id of one CRM kind past 100 gets its name. A chunk that fails gives `null` to its own ids only.
- With the flag on, a member with `feature:crm` gets the CRM title of a company, a contact, a lead and a deal. The `names` of a get and of a list hold it.
- Four callers get the same `null` and run no CRM record read. They are a member without `feature:crm`, a member that the CRM rule `groups` refuses, an org off the CRM kill switch, and a sandbox caller.
- A missing id, an id of another org and an id that is no UUID give the same `null`.
- A viewer of an installed app gets names by the CRM rights of the viewer, never of the author.
- An outside MCP agent without the CRM scope gets no name.
- A `crm.account` field resolves as a company.
- With the flag off, the door answer equals the answer before this row. `run_as_read` carries no names.
- A CRM read error or a timeout gives `null`, and the page answers 200.
- The door holds no second pool connection while its session is open.

Verify, against a real database (the `_r8` files must report 0 skipped):

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    cd workbench/control_plane && npx vitest run src/lib/studio/draftProblems.test.ts && cd ../..
    uv run pytest -rs tests/unit/test_studio_core_names.py tests/unit/test_studio_core_names_r8.py tests/unit/test_studio_relation_names.py tests/unit/test_studio_relation_names_r8.py tests/unit/test_studio_fields.py tests/unit/test_studio_manifest.py tests/unit/test_studio_templates.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py

Fence: `tests/unit/test_studio_core_names_r8.py`, listed in `tests/fences.json`.
