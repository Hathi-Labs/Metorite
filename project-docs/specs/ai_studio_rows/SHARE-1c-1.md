# SHARE-1c-1

Tier: HIGH

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE to build dark. The flip of `STUDIO_APP_ROLES_ORGS` is OWNER-GATE (`enforcement-flip`). SHARE-1f-1 (PR 4905), BRAIN-9a (PR 4935) and BRAIN-8c (PR 4938) are on main

## What

🔨 **BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-29, task 6696).**

**The ask and the spend of a member with a role (task 6696).** Verified against code on 2026-12-26 at `534cf6318e`. The door refuses each ask of a member who does not own the app. This slice opens a create, an update and a delete of an object.

**The door.**

- An ask opens a card for a write that the role allows. The door resolves the roles again at the spend.
- `refusal_for` opens a delegated call only when `viewer.door_saves` says yes. A writer call with no proof and no `ask=1` gets `approval_required`.
- ⚠️ Pass `org` in `_run_spend`, `_record_unmoved` and `_record_before`. Without it, the viewer has no installed grants. An open object then takes a write with no `+editor`.
- Catch `AccessChanged` in each of these places. The answer is 409 `app_changed`. It is no `ObjectStoreError`.
- The ask of a viewer takes a reader slot. The spend of a viewer calls `objects_store.lock_package` before the second check.

**The access test.**

- The ask calls `_installed_save`, so a key of a newer version opens no card.
- One new read-only function in `objects_store.py` tests access. The ask and the spend both call it. It writes nothing and takes no lock.
- It tests the row rule, the closed keys, the blocked keys, the child object of each line and each line parent. A move and a delete test the old parent too.
- ⚠️ Test the row rule on the raw record. The chat hides a sensitive person field that the rule can read.
- ⚠️ Take the blocked keys from `_View.no_right()`. The surface decides no write.
- ⚠️ The ask never runs the write as a dry run. It runs no formula, no `unique` and no `range`. It compares no sent value with a stored value.
- The store finds each other refusal at the spend, and the request then closes.

**The close.**

- The first resend that finds the role gone closes the approved request with `app_requests.close_unrun`. This works at both checks.
- ⚠️ Match the binding and the digest first, with a spend in a SAVEPOINT that rolls back. Share that step with `_approved_render`.
- A 404, a run with no person present and an org off the flag close nothing.

**The words.**

- Each access refusal of a delegated viewer has one code and one text. The text has at most 160 characters.
- The answer and the audit row name no role, person, key or parent object.
- Test the closed keys before `_ask_mark`, because that check names a key.
- The card of a viewer names no rendered file.
- `WRITE_REFUSALS` gains `read_only` and `app_changed`. The PDF answer of BRAIN-3 keeps its own words for `app_changed`.

**What stays closed for a viewer.** A render, a logic module, a preview, a workflow write and an outside agent. An app that reads the core or another app saves nothing for a viewer.

Not in this slice: the notes and the pack (SHARE-1c-2), and each screen.

## Paths

- `apps/services/gateway/gateway/routes/studio/invoke.py`
- `apps/services/gateway/gateway/studio/objects_store.py`
- `packages/acb_skills/acb_skills/studio_tools.py`: `WRITE_REFUSALS` and `_rendered` only
- `apps/services/gateway/AGENTS.md`, `docs/flag_reload.md` and the BRAIN-3 row: the words that say an ask stays closed
- No migration, and no new flag

It uses the flag `STUDIO_APP_ROLES_ORGS`. A card also needs `APP_REQUESTS_ORGS`.

Verify: `uv run pytest tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_package_viewer.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_record_writes.py tests/unit/test_studio_direct_proof.py tests/unit/test_studio_core_writes.py tests/unit/test_studio_core_writes_r8.py tests/unit/test_studio_workflow_write_r8.py tests/unit/test_studio_code_screen_r8.py tests/unit/test_studio_file_upload_r8.py tests/unit/test_studio_surfaces_r8.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_chat_render.py tests/unit/test_studio_chat_render_r8.py tests/unit/test_no_person_present.py tests/unit/test_app_requests_r8.py -q` on a database, then `ruff` and `mypy` on the changed files.

## Done when

R8, two orgs. A member with a write role asks, approves and spends a create, an update and a delete. Each one commits. The history names the member, the agent and the request.

When the role, the group, the install or the member goes before the spend, nothing is written. When the member still sees the app, the first resend with no role closes the request. When the member does not see the app, the answer is 404 and the request stays approved until it expires.

A request id of another app, of another action or of a core write stays approved. A member of org B gets 404 and changes nothing in org A.

A rule over a sensitive value gives the same ask answer for each value. An ask with a closed key, a blocked key or a newer key opens no card. The same is true for a line parent that the member cannot change. No answer names the key or the parent.

A role on one object writes no line in an open object. That case goes red when `_run_spend` drops `org`. Changed access gives 409 `app_changed` at the ask and at the spend, also for a file field.

A workflow, a render, a preview, an outside agent and a run with no person write nothing for a viewer. With the flag off, each answer is as before, and an approved request stays approved
