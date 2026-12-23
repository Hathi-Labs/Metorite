# BRAIN-2

Tier: HIGH

Gate: AGENT-SAFE. After BRAIN-1

Task: 6534

## What

**Mira counts, sums and opens one record.** Two modes of `studio_record_list`, and no new tool. A Studio turn is at its tool cap, and E4b and C4b chose a mode for the same reason.

1. **The aggregate mode.** Two new arguments: `measures` and `group_by`. Each is JSON, in the grammar of `acb_common.studio_query` (C2b, C2d-b). With one of them, the tool posts the filter, the group and the measures to the declared action `object:<name>.aggregate`, as the member. The sort and the offset do nothing.
2. **The door is the only reader.** The tool checks the shape of the JSON only. The row rules (C8a) and the hidden keys bind in `aggregate_records`. The tool adds up nothing.
3. **An app with no aggregate action.** Few apps declare one, and `with_record_actions` adds none. For a plain count with no group, the tool asks the list action with `limit` 1 and gives its `total`. When the list gives only `total_at_least`, the answer says "at least". For a sum or a group, the answer says that the app needs the action, and what to add. It never adds up a page of records.
4. **New apps get the action.** `with_record_actions` adds a plain `object:<name>.aggregate` where it adds the plain `list`. It is a class A read, and it shows nothing that the list does not show. This part changes each new save, so it sits behind the flag `STUDIO_AGGREGATE_DEFAULT_ORGS`. The gateway serves that answer, because a chat tool reads no flag of its own.
5. **Money.** The store holds money in minor units. The filter of a money field takes minor units, so ₹10,000 is 1000000. The description of the tool says so. The answer gives each money sum in major units as text, with its currency code, for example `INR 12,500.00`. It uses the exponent of the currency, so JPY gets no decimals. Record rows keep the stored shape, and the note names it.
6. **The one-record mode.** A new argument `record_id`. With it, the tool posts `{id}` to the declared `object:<name>.get` and gives one record in the frame.
7. **One mode in one call.** A call with two of `record_id`, `history_of`, `runs_of` and an aggregate gets a refusal and reads nothing.
8. **The text.** Group keys are record data, so the groups sit in the frame of the records.
9. **Live with no flag.** The two modes read only what the member reads already through the same tool. The new arguments move the golden of the tool schema and its token count.

## Done when

1. As the member, on a real database: the count of open claims over ₹10,000 is right, and so is the sum by customer.
2. A member under a row rule gets the count of their own rows. A hidden field in a filter, a group or a measure is refused.
3. A viewer of an install gets the groups of the installed version.
4. A count works on an app with no aggregate action. A sum there says what is missing.
5. `INR 12,500.00` for 1250000 minor units, and no decimals for JPY.
6. The tool count of a Studio turn does not change.

Fences: `tests/unit/test_studio_record_aggregate_tool.py` and `tests/unit/test_studio_record_aggregate_tool_r8.py` (R8)
