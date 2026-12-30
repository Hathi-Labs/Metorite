# BRAIN-12

**12a is 🔨 BUILT, dark behind `CRM_MERGE_APP_LINKS_ORGS` (2026-12-29, task 6846).** It has no migration. 12b (task 7256), 12c (task 7257) and 12d (task 7258) are 📋 SPEC'D.

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6846

## What

**A merge of two CRM records takes the links of the Studio apps with it.** Today `routes/crm/merge.py` moves the rows of the CRM tables and deletes the other record. It names no Studio table. So a claim that links to the other customer names a deleted record. It shows no customer name, and a count for each customer misses it.

## The design

**The links move inside the merge.** The other choice was to find the kept record each time that a link is read. That fails for two reasons. A list, a count and a filter group on the stored id, in SQL. And the Recycle bin forgets a merge after 30 days, so nothing could answer after that.

- **The store owns the write.** `objects_store.move_core_links` is new, and `merge._move` is its one caller. No CRM module writes a Studio table.
- **Which links:** each relation field whose target is `crm.lead`, `crm.contact` or `crm.company`, or an alias of one (`CORE_TARGET_ALIASES`). A sensitive field moves too, because the merge shows no value of it. A lines relation holds no value. The match folds an id as `relation_links_sql` does, so capitals and an id with no dashes match.
- **Which records:** each record of the organization whose object is not append-only. The trigger of migration 568 refuses an update of the others, and one refusal would stop the merge. A record of an object with a `writer` moves too.
- **What changes:** the id in `data`, the hot row of the field, `updated_at` and `updated_by`. The history gets one row for each record (`op` is `update`, and the actor is the admin). It names the old id and the new one, as each edit does.
- **What does not run:** the rules, the formulas and the access rules of the app. No event starts a workflow. A merge is silent, as `merge.py` says.
- **A list field that holds both records** holds the kept one twice after the merge. `ids` names a record once for each item that moved, so the Undo gives back that number of items. The order of the items can change.
- **The lock order:** the turn lock of the imports, the two CRM records, the CRM rows, then the org lock of the store. The org lock stays until the commit. No later step waits for a lock that a Studio writer holds. A busy store, a deadlock and a slow store give 409 in the merge and in the Undo, and nothing changes.
- **The bound:** the records count under `MAX_MOVES` (20,000). The count and the move each have 5 seconds, over all apps of the organization. The Undo has 10, so a merge that fits can go back.

**The Undo.** The bin row holds `{"t": "studio_records", "o": <object id>, "c": <field key>, "ids": [...]}`. Each reader tests `t` before `c`, so a field with the key `is_primary` works. A link goes back only while it still names the kept record. A record that is gone, that changed since, or whose object is append-only now, counts as "stayed". The Undo reads no flag, so it works after the flag is off.

**The screen.** The compare read counts "3 app records" in the list of what moves. It says when posted records of an app keep the old link. The words come from the server, so no component changes.

## Done when (12a)

1. A test on a real database shows the fault with the flag off: two companies, one claim for each, one merge.
2. With the flag on, each link to the other record names the kept record. This holds for a lead, a person and a company, for the alias `crm.account`, for a list field, and for a hot field in a filter.
3. The Undo gives each link back, in each order of two merges into one record. It leaves a link that names another record now. The tests cover a list that holds the record that goes twice, and one that holds both records. They cover a field with the key `is_primary`.
4. No link of another organization moves.
5. The history of each record names the change and the admin.
6. An append-only record keeps its data, the merge passes, and the compare read says it.
7. With the flag off, the merge runs no statement on a Studio table.
8. A merge while a Studio write holds the org lock gives 409, and nothing changes. The Undo gives 409 too.
9. With 200,000 records in 5 objects and 2,500 links, the count and the move each stay under 5 seconds. This holds with old table statistics too, for example after a large import. Measured on a busy box: 0.4 to 0.6 seconds, and 1.1 to 1.2. With 20,000 links, the move took 3.3 to 3.4 seconds and the Undo 3.3. Other objects of the organization add almost no time.

There is no merge of two deals (`crm_complete.md` §12 6b), so `crm.deal` is out of scope.

## Flag

`CRM_MERGE_APP_LINKS_ORGS`, default empty. It works only for an organization on `CRM_MERGE_ORGS`.

## Known limits

- Two records can hold one value of a unique rule after a merge. The app then refuses the next edit of one of them, and its message names the rule. The same holds for a sum rule with a floor, and for a lookup that matches on the customer.
- A saved view keeps the old id in its filter.
- A screen, or an approval card, that was open before the merge still holds the old id. A later save of it writes that id again, with no message (12d).
- A member changes a link after a merge, and the new record then merges into the same kept record. The Undo of the first merge gives that link its first record (12d). The columns of the CRM have the same limit.
- The count on the compare screen covers each app of the organization, also a private one and a sensitive field. It names no app and no field.
- Past the time limit, two records cannot merge. The compare screen still shows them, and it says why. 100,000 records of 2 KB took 2.3 seconds on a busy box, so the limit is near 200,000 such records. Only the records of objects with a CRM link count.
- When a member removed one of two equal items, the Undo changes the item that is left.
- An Undo that makes a record larger than 64 KiB leaves that link, and counts it as "stayed".
- A backup of an app holds the ids of its day. A restore brings an old link back.

## Later slices

- **12b (task 7256).** The name of the kept record shows on an append-only record that still names the other one.
- **12c (task 7257).** A one-time repair of the links of merges before the flip, from the bin rows of the last 30 days. It writes customer data, so the owner runs it.
- **12d (task 7258).** A save from a screen that was open before the merge, and the Undo of a link that a member changed between two merges. Decide it before the flip.

## 12d, the design

**A save follows a merge.** A create or an update of an app record can name a CRM record that a merge took away. The store then saves the record that stayed.

- **Which ids.** An id of a field that `move_core_links` moves, and that the record did not hold before the write. An id that the record holds already stays as it is, so an old link blocks no edit.
- **How.** The batch holds the org lock. It reads `crm_deleted_records` for a fresh row with `merged`, one read for all the ids of a step, and at most 20 merges one after the other. It takes no lock on a CRM row, because a merge takes those before the org lock. The merge holds the org lock until its commit, so a save that waited sees it.
- **When the kept record is gone too,** the id stays as the member sent it.
- **Where in the write.** Before the checks of the fields, so each rule, formula and access rule sees the kept record. A stale screen then changes nothing, and it writes no history for that field.
- **The Undo.** A link that a save sent to the kept record stays there, because the bin row does not name it. A link that the merge moved goes back, also after a stale save.
- **The flag** is `CRM_MERGE_APP_LINKS_ORGS`. With it off, a save runs no new statement.

**The Undo knows a later merge.** When a later merge into the same kept record moved the same link, a field with one value stays, and it counts as "stayed". The Undo of the later merge gives it back. A list keeps its rule, because it can hold both records.

**Done when (12d)**

1. A real-database test shows the stale save and the Undo of two merges, and each one is red before the change.
2. A stale save of another field leaves the kept record in the claim, and the history has no change of the link.
3. A create that names the merged record saves the kept one. A chain of two merges ends at the last record.
4. After a stale save, the Undo gives the claim its first record.
5. B merges into K, a member sets A, and A merges into K. In each order of the two Undos, the claim names A at the end.
6. An id of another organization, and an id with no merge, stay as sent.
7. With the flag off, a save runs no statement on `crm_deleted_records`.
8. A save and a merge at the same moment give no deadlock.
9. A sensitive field and a record of an object with a `writer` move. A record whose object became append-only counts as "stayed".

**Limit that stays.** A member sets a link to another record, and later back to the kept one on purpose. The Undo still gives it the first record.

## Files

`gateway/studio/objects_store.py`, `gateway/routes/crm/merge.py`, `gateway/routes/crm/flags.py`, the flag lists. Fence: `tests/unit/test_crm_merge_studio_links_r8.py`.

## Verify with

`eval "$(bash scripts/dev_db.sh --export)"`, then `timeout 900 uv run pytest -q -rs tests/unit/test_crm_merge_studio_links_r8.py tests/unit/test_crm_merge_r8.py tests/unit/test_crm_recycle_r8.py tests/unit/test_studio_append_only_r8.py tests/unit/test_flag_reload.py tests/unit/test_crm_kill_switch_scan.py`.
