# BRAIN-12

**12a is 📋 SPEC'D (2026-12-29, task 6846).** 12b and 12c are 📋 SPEC'D and have no task yet.

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6846

## What

**A merge of two CRM records takes the links of the Studio apps with it.** Today `routes/crm/merge.py` moves the rows of the CRM tables and deletes the other record. It names no Studio table. So a claim that links to the other customer names a deleted record. It shows no customer name, and a count for each customer misses it.

## The design

**The links move inside the merge.** The other choice was to find the kept record each time that a link is read. That fails for two reasons. A list, a count and a filter group on the stored id, in SQL. And the Recycle bin forgets a merge after 30 days, so nothing could answer after that.

- **The store owns the write.** `objects_store.move_core_links` is new, and `merge._move` is its one caller. No CRM module writes a Studio table.
- **Which links:** each relation field whose target is `crm.lead`, `crm.contact` or `crm.company`, or an alias of one (`CORE_TARGET_ALIASES`). A sensitive field moves too, because the merge shows no value of it. A lines relation holds no value.
- **Which records:** each record of the organization whose object is not append-only. The trigger of migration 568 refuses an update of the others, and one refusal would stop the merge.
- **What changes:** the id in `data`, the hot row of the field, `updated_at` and `updated_by`. The history gets one row for each record (`op` is `update`, and the actor is the admin). It names the old id and the new one, as each edit does.
- **What does not run:** the rules, the formulas and the access rules of the app. No event starts a workflow. A merge is silent, as `merge.py` says.
- **A list field that holds both records** holds the kept one twice after the merge. So an Undo loses nothing, in any order of two merges.
- **The lock order:** the turn lock of the imports, the two CRM records, the CRM rows, then the org lock of the store. A busy store and a deadlock give 409 `merge_conflict`, and nothing changes.
- **The bound:** the links count under `MAX_MOVES` (20,000).

**The Undo.** The bin row holds `{"t": "studio_records", "c": <field key>, "ids": [...]}`. A link goes back only while it still names the kept record. A record that is gone, that changed since, or whose object is append-only now, counts as "stayed". The Undo reads no flag, so it works after the flag is off.

**The screen.** The compare read counts "3 app records" in the list of what moves. It says when posted records of an app keep the old link. The words come from the server, so no component changes.

## Done when (12a)

1. A test on a real database shows the fault with the flag off: two companies, one claim for each, one merge.
2. With the flag on, each link to the other record names the kept record. This holds for a lead, a person and a company, for the alias `crm.account`, for a list field, and for a hot field in a filter.
3. The Undo gives each link back, in each order of two merges into one record. It overwrites no link that a member changed since.
4. No link of another organization moves.
5. The history of each record names the change and the admin.
6. An append-only record keeps its data, the merge passes, and the compare read says it.
7. With the flag off, the merge runs no statement on a Studio table.
8. A merge while a Studio write holds the org lock gives 409, and nothing changes.
9. The read of 200,000 records of one object stays under 5 seconds.

There is no merge of two deals (`crm_complete.md` §12 6b), so `crm.deal` is out of scope.

## Flag

`CRM_MERGE_APP_LINKS_ORGS`, default empty. It works only for an organization on `CRM_MERGE_ORGS`.

## Known limits

- Two records can hold one value of a unique rule after a merge. The app then refuses the next edit of one of them, and its message names the rule.
- A backup of an app holds the ids of its day. A restore brings an old link back.

## Later slices

- **12b.** The name of the kept record shows on an append-only record that still names the other one.
- **12c.** A one-time repair of the links of merges before the flip, from the bin rows of the last 30 days. It writes customer data, so the owner runs it.

## Files

`gateway/studio/objects_store.py`, `gateway/routes/crm/merge.py`, `gateway/routes/crm/flags.py`, the flag lists. Fence: `tests/unit/test_crm_merge_studio_links_r8.py`.
