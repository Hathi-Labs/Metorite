# SHARE-1c-1

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1f-1 (PR 4905). Agree with PR 4935 (BRAIN-9a) first, because both change `_check` and `_run_executor`

## What

**The ask and the spend of a member with a role (task 6696).** Today `refusal_for`, `_run_viewer_write` and `out.can_ask` in `routes/studio/invoke.py` refuse each ask of a member who does not own the app.

- An ask opens a card for a write that the role allows. The door resolves the roles again at the spend.
- ⚠️ `_run_spend` calls `_do_object_write` with no `org`. Then the viewer has no installed grants, and an open object takes a write with no `+editor`. Pass `org`. `_record_unmoved` and `_record_before` have the same gap.
- An ask tests the row rule, the closed keys, the line parent and a key of a newer version before a card opens.
- ⚠️ The ask never runs the write as a dry run. It has no direct proof, so a dry run would answer a rule over a sensitive value, one try at a time. It tests access only: `object_scope`, `Scope.may_write`, `closed_keys`, `blocked_keys` and the line parents. It runs no formula, no `unique` and no `range`. `_check_line_rights` needs a read-only twin.
- `AccessChanged` answers `app_changed` at the ask and at the spend. It is no `ObjectStoreError`, so `_record_unmoved` gives a 500 today.
- **The close.** The first resend that finds the role gone closes the approved request with `app_requests.close_unrun`. The first `_check` of `invoke_action` refuses before `_run_spend`, so the close works at both checks.
- ⚠️ A close needs a match of the binding and the digest first. Else a call to app A closes a request of app B. BRAIN-3 has the pattern, a SAVEPOINT that rolls back. A 404 closes nothing, because a pause ends.
- A workflow write (`run_workflow_write`) of a viewer stays closed.
- The words for Mira gain `read_only` and `app_changed`. No refusal names a role, a person or a closed key. `objects_store._check_write` names a closed key today, so a delegated call gets one neutral text.

Not in this slice: the notes, the pack, a render, a logic module and a preview.

It uses the flag `STUDIO_APP_ROLES_ORGS`. Verify: `uv run pytest tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_record_writes.py tests/unit/test_studio_row_rules.py tests/unit/test_no_person_present.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_chat_render.py tests/unit/test_studio_chat_render_r8.py tests/unit/test_app_requests_r8.py -q` on a database.

## Done when

R8, two orgs. A member with a write role asks, approves and spends, and the record commits. The history names the member, the agent and the request.

When the role, the group, the install or the member goes before the spend, nothing is written. A resend after the role or the group went closes the request. A request id of another app stays approved. A rule over a sensitive value gives the same ask answer for each value.

A role on one object writes no line in an open object. That case goes red when `_run_spend` drops `org`. With the flag off, each answer is as today
