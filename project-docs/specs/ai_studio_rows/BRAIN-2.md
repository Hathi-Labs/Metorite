# BRAIN-2

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6534

Rung: 1 of the group. After BRAIN-1.

## What

**Mira counts, sums and opens one record.** Two modes of `studio_record_list`, and no new tool. A Studio turn is at its tool cap, and E4b and C4b chose a mode for the same reason.

1. **The aggregate mode.** Two new arguments, `measures` and `group_by`. Each is JSON in the grammar of `acb_common.studio_query`. The tool posts them with the filter to the declared action `object:<name>.aggregate`, as the member. The sort and the offset do nothing.
2. **The door is the only reader.** The row rules (C8a) and the hidden keys bind in `aggregate_records`. The tool adds up nothing.
3. **A refusal of the door goes to Mira as it is.** It covers a field that is not hot, too many groups and a sum of two currencies.
4. **An app with no aggregate action.** For a plain count with no group, the tool asks the list action with `limit` 1 and gives its `total`. When the list gives only `total_at_least`, the answer says "at least". A sum or a group gets a refusal that says what is missing. BRAIN-2b closes this gap at the door.
5. **The action lookup.** The two modes find the action in the whole list of the manifest, as `_named_action` does. `_declared_actions` stops at 60.
6. **Money.** The store holds money in minor units, and so does a filter. So ₹10,000 is 1000000 in a filter, and the description of the tool says so.
   - A sum shows in major units as text with its currency code, for example `INR 12,500.00`.
   - The digits come from `MINOR_DIGITS`. It moves from `csv_import.py` to `acb_common`, and `csv_import` re-exports it.
   - The filter checks no currency, and the note says so.
   - A sum with no currency shows the plain number 0.
7. **The one-record mode.** A new argument `open_record`. The name is not `record_id`, because no read tool takes that argument of a write. The tool posts `{id}` to the declared `object:<name>.get` and gives one record in the frame.
8. **One mode in one call.** Two of `open_record`, `history_of`, `runs_of` and the aggregate give a refusal, and nothing is read. Today `history_of` wins with no word. That stays for `history_of` with `runs_of` while the flag is off.
9. **Relation groups.** The key of a relation group is the bare record id, and the note says so. Names of groups are BRAIN-2b. The list mode and the one-record mode show the `names` that the door gives for the linked records.
10. **The text.** Group keys are record data, so the groups sit in the frame of the records. A group answer and an opened record hold the chat, as a list does (BRAIN-1 point 11).
11. **The flag.** `STUDIO_RECORD_SUMS_ORGS`, empty by default, with one reader in `acb_common/studio_flags.py`. Off, a call with a new argument gets a refusal and reads nothing.
12. **The fields.** With the flag on, `studio_package_get` also shows `hot`, `to` and the options of a select. Without the options, Mira cannot filter on "open".

## Not in scope

A new tool, and a sum over a page of records. A new default action in each manifest is out too, because it would change the consent of an update.

## Done when

1. On a real database, the member gets the right count of open claims over ₹10,000. The sum by customer is right too. The test app has a hot `amount` and a hot `customer`.
2. A member under a row rule gets the count of their own rows. A hidden field in a filter, a group or a measure is refused.
3. A viewer of an install gets the groups of the installed version.
4. A count works on an app with no aggregate action. A sum there says what is missing.
5. 1250000 minor units show as `INR 12,500.00`, and JPY shows no decimals.
6. The tool count of a Studio turn does not change.

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_record_aggregate_tool.py tests/unit/test_studio_record_aggregate_tool_r8.py tests/unit/test_studio_record_tools.py tests/unit/test_studio_record_history_tool.py tests/unit/test_studio_record_runs_tool.py
timeout 900 uv run pytest -q tests/unit/test_pack_tokens.py tests/unit/test_seamless_tools.py tests/unit/test_studio_split_matrix.py tests/unit/test_tool_search_off.py
```

Fences (R7): `tests/unit/test_studio_record_aggregate_tool.py` and `tests/unit/test_studio_record_aggregate_tool_r8.py` (R8).
