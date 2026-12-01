# REL-R4a

Tier: HIGH

Gate: AGENT-SAFE. After REL-R1. The owner answer of REL-R4 (2026-11-15, task 3385) clears it. The owner turns on `STUDIO_CORE_NAMES_ORGS`. **Status: Built dark 2026-12-01 (task 3385).** No migration

## What

🔨 **BUILT, dark (2026-12-01, task 3385).** **The CRM names of a core relation, and the closed list of core targets** (task 3385). Backend only. Part of the split of [REL-R4](REL-R4.md).

**Scope.**

1. **The closed list.** `studio_fields.CORE_RELATION_TARGETS` holds the seven core targets of §3.1: `crm.lead`, `crm.contact`, `crm.company`, `crm.deal`, `task`, `project` and `person`. `CORE_TARGET_ALIASES` maps `crm.account` to `crm.company`. `core_kind_of(to)` gives the core target of a `to`, or `None`. A test holds the four CRM entries equal to the CRM kinds of `studio_manifest.HOST_RECORD_KINDS`.
2. **A2 refuses each other dotted target.** `_check_to` takes a declared object, a core target and the alias. It refuses `crm.widget` and `projects.foo`. It also takes an object of a system package, `crm.product` of OPM-1 (`studio_fields.SYSTEM_OBJECT_TARGETS`), with no name. The spelling rule of §3.1 binds the bare names `task`, `project` and `person`. `stored_field` reads and writes a stored field as before, so an object stored before this row still works.
3. **The template.** `studio_templates/field_visits.json` names `crm.company`. An old draft that holds `crm.account` saves and publishes through the alias.
4. **The flag.** `STUDIO_CORE_NAMES_ORGS` is a `*_orgs` field of `flag_registry.py`, empty by default. Its one reader is `routes/studio/flags.core_names_allowed`, and it also needs `studio_allowed`.
5. **The door.** With the flag on, `invoke._relation_names` collects the ids of each relation field to a CRM kind. For a viewer of an install, `to` comes from the installed fields. The core ids and the ids of the same app count together under `RELATION_NAMES_CAP` (200). The order is the order of the page.
6. **The read.** After the door session closes, the door calls `REGISTRY["crm"].open_refs(user, refs)` of `gateway.retrieval.sources` once. Each ref has the form `<kind>:<id>`. The door then holds no second pool connection. The read is the open reader of the CRM. It checks `feature:crm`, the kill switch, the access rule and the scope of an outside agent. It runs as the caller, never as the author of the app. `Hit.title` goes into `names`, and an id with no hit gives `null`.
7. **The budget.** The read shares `RELATION_NAMES_BUDGET_S` with the same-app read, through `asyncio.wait_for`. A timeout, an `HTTPException` and a database error give `null`, and the page answers 200. A `ProgrammingError` and a cancel are not swallowed.

**Non-goals.**

- No UI (REL-R4b). No name of a task, a project or a person (REL-R4c), so such a target gets no entry.
- No new CRM read, and no edit of `retrieval/sources.py`.
- No migration (R6). `crm.account` stays a read-time alias.
- No existence check of a core id on a write. A write of a core id that the writer cannot read behaves as a write of a missing id.
- No core read for a run with no viewer (`run_as_read`), for a sandbox caller, or with the flag off.

**Files.**

- `packages/acb_common/acb_common/studio_fields.py` and `packages/acb_common/acb_common/flag_registry.py`
- `apps/services/gateway/gateway/routes/studio/flags.py` and `apps/services/gateway/gateway/routes/studio/invoke.py`
- `packages/acb_common/acb_common/studio_templates/field_visits.json`
- `docs/flag_reload.md` and `tests/unit/test_flag_reload.py`
- `tests/unit/test_studio_core_names.py` and `tests/unit/test_studio_core_names_r8.py`

**Rung and demo.** It rides the rung of REL-R4b, because a rung never ships only plumbing (`orchestration_playbook.md` §6d rule 5). The demo of this slice is through the API, with the flag on for one pilot org. A member with `feature:crm` reads a Studio app with a relation to `crm.company`. The get answers the company name in `names`. A member without `feature:crm` gets `null` for the same id.

## Done when

- A2 refuses `crm.widget` and `projects.foo`. It takes the seven targets and `crm.account`. An old draft that holds `crm.account` saves and publishes.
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
    uv run pytest -rs tests/unit/test_studio_core_names.py tests/unit/test_studio_core_names_r8.py tests/unit/test_studio_relation_names.py tests/unit/test_studio_relation_names_r8.py tests/unit/test_studio_fields.py tests/unit/test_studio_manifest.py tests/unit/test_studio_templates.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py

Fence: `tests/unit/test_studio_core_names_r8.py`, listed in `tests/fences.json`.
