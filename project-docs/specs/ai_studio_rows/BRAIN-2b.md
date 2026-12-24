# BRAIN-2b

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6558

Rung: 1 of the group. After BRAIN-2.

Audit: 2026-12-23, an independent audit gave NO-GO with ten edits. This row holds them.

## What

**Every published app can count and sum.** Few apps declare an aggregate action, so most apps refuse a sum in the chat.

1. **The door.** A call posts `measures` or `group_by` to a declared `object:<name>.list`. The door then answers with `_run_object_aggregate`. It is a call in mode `read`, signed or not, because the chat tool sends no BFF proof.
2. **The place of the branch.** Only `_run_read`, the member read of `_run_executor` in `routes/studio/invoke.py` picks the aggregate. `_run_object_list` and `RUN_AS_EXECUTORS` do not change. So a run with `run_as` gets no sum from a list.
3. **The trigger.** The key `measures` or `group_by` is in the body. With `sort`, `limit` or `offset` the answer is 422, and nothing is read. With the flag off, the answer is the 422 of the list of today.
4. **The rights are those of the list.** The door checks the pause, the install and the version first. The store applies the same row rule. It refuses a hidden key in a filter, a group or a measure. One thing differs: a list total stops at 10,001, and an aggregate total is exact.
5. **The names.** An aggregate answer gets `names: {id: title}` for each relation group key, on both axes. `_relation_names` gives them. A target that the member may not read gives the id and null. With `STUDIO_CORE_NAMES_ORGS` on, a CRM record, a task, a person and a project get their names too. `_core_names` reads them after the door session closes, as for a list. So a sum by CRM customer names the customers.
6. **The audit row.** `uses` stays the declared list, and `mode: aggregate` is added.
7. **The chat tool.** `_record_totals` in `studio_tools.py` posts to the list action when the app declares no aggregate action. It shows the names in the frame. The count through the total of the list (BRAIN-2 point 4) goes away.
8. **The flag** is `STUDIO_RECORD_SUMS_ORGS` of BRAIN-2. Flip it only after this slice is on production. The flag text says so.

This amends STU-D4b, where an aggregate needs its own declared action. The declared action stays valid.

## Not in scope

A workflow read, the catalog schema, and a new publish or a new consent of an app.

## Done when

1. An app with only a list gives a sum by group to the owner and to an install viewer.
2. The sum obeys the row rule, the hidden keys and the installed version, as the list does. The roles of an install (SHARE-1a) bind it too.
3. A member of a second org gets 404. A paused app gives 423.
4. A run with `run_as` and `measures` is refused.
5. A customer that the member may not read gives its id and null.
6. An app with only a `get` action is refused.
7. With the flag off, no answer changes, and a declared aggregate has no `names`.

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_implicit_aggregate.py tests/unit/test_studio_implicit_aggregate_r8.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_run_as_r8.py tests/unit/test_studio_relation_names_r8.py tests/unit/test_studio_record_aggregate_tool.py tests/unit/test_studio_record_aggregate_tool_r8.py
```

Fences (R7): `tests/unit/test_studio_implicit_aggregate.py` and `tests/unit/test_studio_implicit_aggregate_r8.py` (R8, two orgs).
