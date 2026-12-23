# SHARE-1c-1

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1f and PR 4846

## What

**The ask and the spend of a member with a role (task 6696).** Today `refusal_for`, `_run_viewer_write` and `out.can_ask` in `routes/studio/invoke.py` refuse each ask of a member who does not own the app.

- An ask opens a card for a write that the role allows. The door resolves the roles again at the spend.
- ⚠️ `_run_spend` calls `_do_object_write` with no `org`. Then the viewer has no installed grants, and an open object takes a write with no `+editor`. Pass `org`. `_record_unmoved` and `_record_before` have the same gap.
- An ask tests the row rule, the closed keys, the line parent and a key of a newer version before a card opens.
- `AccessChanged` answers `app_changed` at the ask and at the spend.
- A role that goes between the two closes the approved request with `app_requests.close_unrun`. A role that returns later never runs it.
- The words for Mira gain `read_only` and `app_changed`. No refusal names a role, a person or a closed key.

It uses the flag `STUDIO_APP_ROLES_ORGS`. Verify: `uv run pytest tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_record_writes.py -q` on a database.

## Done when

R8, two orgs. A member with a write role asks, approves and spends, and the record commits. The history names the member, the agent and the request.

When the role, the group, the install or the member goes before the spend, nothing is written, and the request is closed. A role on one object writes no line in an open object. That case goes red when `_run_spend` drops `org`. With the flag off, each answer is as today
