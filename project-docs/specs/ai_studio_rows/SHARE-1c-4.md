# SHARE-1c-4

Tier: HIGH

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE to build dark. The flip of `STUDIO_APP_ROLES_ORGS` is OWNER-GATE (`enforcement-flip`). After SHARE-1c-1 (PR 5430). It lands before the flip

## What

🔨 **BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-30, task 7267).**

**The ask judges the record that the store makes (task 7267).** A member can hold three roles in one app. One matches by owner and hides a field. One matches by manager and hides nothing. One only reads.

The fault was in `objects_store._check_step_access`. The member asked for an update with an empty manager and the hidden field. The store reads an empty person field as no change, so the direct write saved. The ask put the empty manager into the record, lost the role of the manager, and refused. It refused too much, and it opened nothing.

The repair is one line. The record after the write comes from `drop_unsaveable_blanks`, as in `_apply_write`.

- ⚠️ Only the record after the write drops a blank. The named keys and the test of the closed keys keep each key that the write names.
- The same line repairs a parent with lines, and each changed line.
- A manager that the write clears with None, or gives to another person, still refuses the hidden field on each way.
- No new flag, no migration and no new refusal.

**Where the ask is still stricter than a direct write.** Each case refuses a write that saves in the app. None opens a right.

- On a create, an empty text for a key that the role closes. A direct create drops the blank first, for a text field too. It keeps the blank of a required field and of a sensitive field.
- On an update, an empty text that the field cannot hold, such as a number or a person. The key is closed, and the member can read it on each record. For a closed key that the member cannot read, the direct update refuses too.
- On an update, an empty text that the field cannot hold, for a key that only the role of this record hides. A role that reads each record shows the key, so the direct update drops the blank.
- ⚠️ A text field holds an empty text, so an update keeps it. Then the direct update refuses a text field that only the role of this record hides, unless the stored value is the same. A key that the member cannot read on each record is refused also with the same value. The rule is `drop_unsaveable_blanks`.
- On a create, None for a hidden key. A direct create counts it as not sent.
- The stored value of a key that the role of this record hides. The ask compares no sent value with a stored value, so it cannot say that the key does not change.

**Where the ask opens a card and the store refuses at the spend.** SHARE-1c-1 decided this. The ask is no dry run. One example is a change that gives the record to another person. The approved card then writes nothing, and the request closes.

**Two tests that PR 5430 did not have.**

- A member who does not own the app asks, approves and spends a change of a file field.
- A preview with no proof and no ask stays `read_only` for a member with a write role.

## Paths

- `apps/services/gateway/gateway/studio/objects_store.py`: `_check_step_access` only
- `tests/unit/test_studio_package_viewer_r8.py` and `tests/unit/test_studio_action_door.py`

Verify: `uv run pytest tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_objects_batch_r8.py tests/unit/test_studio_update_blank_r8.py -q` on a database, then `ruff` and `mypy` on the changed files.

## Done when

R8. A member with the three roles asks for an update with an empty manager and the hidden field. The card opens. The approved card writes the field and ignores the empty manager, as the direct write does.

A create with an empty person field gets one answer on each way. A save of a parent with lines does too. An ask with a key that the role of the record hides still opens no card
