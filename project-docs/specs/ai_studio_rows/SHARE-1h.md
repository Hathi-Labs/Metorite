# SHARE-1h

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1f-2 (PR 5001). It must be on production before `STUDIO_APP_ROLES_ORGS` goes on

## What

🔨 **BUILT, no flag (2026-12-25, task 6780).** Only a member whose role hides a field sees a change, and `STUDIO_APP_ROLES_ORGS` is off.

**A hidden long text no longer stops a member.** `objects_store._record_text` counted each hidden value at its largest size. So a member whose role hides a long text could not make a visible text one byte longer. Six hidden text fields did the same.

- `studio_fields._max_value_bytes` has a real bound for `richText`, `rating`, `duration`, `percent`, `quantity` and `barcode`. The bound is the widest value of the type. It does not follow `min`, `max`, `units` or `format`, because an old value can come from an older version.
- In `_record_text`, the hidden values that a change keeps take at most half of the record (32,768 bytes). This holds while their stored size is at most that. When it is more, the rule of before holds.
- So the room is never less than the stored size, and the real cap never decides on hidden data.
- A roll-up target that the write computes again counts at its largest, outside that half.
- A hidden formula target that reads only visible data counts as it is, before and after the change. Before, it stopped an equal text.
- The text of the refusal says what helps: "Keep the text that you can read shorter." It names no size of a hidden value.
- The create path, `check_move_size`, the storage meter and the CHECK of 65,536 bytes stay. There is no migration.

⚠️ What a member can still learn: one fact, that the hidden values take more than 32,768 bytes. No answer shows the size.

⚠️ A member who has a hidden field can grow the visible data to 32,768 bytes, and no further. A small hidden field, such as a number, leaves more room. An equal or a shorter text always saves.

⚠️ Over 32,768 hidden bytes, the visible data cannot grow. This holds for a parent too. So a child save that gives such a parent a longer number is refused.

⚠️ **A known gap, not repaired.** The bounds of `select` and `multiSelect` follow the options of today. A dropped option can pass the bound by 238 bytes, and a full old `multiSelect` by 23,758 bytes. No save reaches the gap, because the value check refuses the old value first. That refusal names the hidden field. This is older than this slice, and it holds for each type.

Verify: `uv run pytest tests/unit/test_studio_hidden_size_r8.py tests/unit/test_studio_fields.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_move_guard.py -q` on a database, then `ruff` and `mypy`.

## Done when

R8, two orgs, through the real door (`test_studio_hidden_size_r8.py`):

- A member whose role hides one field makes a visible text longer. A case covers each type, a `many` text and six text fields.
- With hidden sizes of 20, 20,000 and 32,768 bytes, and the same visible data before, each new visible length gets the same answer. The size is the one of the JSON entry with its key, and 20 is near the least.
- With hidden sizes of 32,769 and 60,000 bytes, each visible length gets the same answer. An equal and a shorter text save.
- A child write that moves a parent with a hidden long text saves.
- A hidden value of an old, wider spec never lets the real cap decide.
- No stored record is over 65,536 bytes, and the CHECK never fires.
- The owner still has the full cap.
- `test_the_largest_value_of_a_field_fits_its_bound` covers every name of `FIELD_TYPES`, and goes red for a new type with no bound.
- `test_r8_the_record_cap_never_follows_a_hidden_value` stays green with no edit.
