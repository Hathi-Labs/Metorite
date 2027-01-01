# BRAIN-12

**12a is 🔨 BUILT, dark behind `CRM_MERGE_APP_LINKS_ORGS` (2026-12-29, task 6846).** It has no migration. 12d (task 7258) is 🔨 BUILT, behind the same flag. 12b (task 7256) is 🔨 BUILT, behind the same flag, with migration 914. 12c (task 7257) is 🔨 BUILT: a command with no migration, and only the owner runs it on a live company.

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
- Before 12d, a screen or an approval card that was open before the merge writes the old id again, with no message.
- Before 12d, a member changes a link after a merge, and the new record then merges into the same kept record. The Undo of the first merge gives that link its first record. The columns of the CRM keep this limit.
- The count on the compare screen covers each app of the organization, also a private one and a sensitive field. It names no app and no field.
- Past the time limit, two records cannot merge. The compare screen still shows them, and it says why. 100,000 records of 2 KB took 2.3 seconds on a busy box, so the limit is near 200,000 such records. Only the records of objects with a CRM link count.
- One merge moved items of a list, and a member then removed one of two equal items. The Undo changes the item that is left. When two merges moved the items, the item stays for the Undo of the later merge.
- A merge or an Undo that makes a record larger than 64 KiB leaves that link. The Undo counts it as "stayed".
- A backup of an app holds the ids of its day. A restore brings an old link back.

## Later slices

- **12b (task 7256).** The name of the kept record shows on an append-only record that still names the other one.
- **12c (task 7257).** A command that repairs the links of the merges before the flip. It writes customer data, so the owner runs it. The design is below.
- **12d (task 7258).** A save from a screen that was open before the merge, and the Undo of a link that a member changed between two merges. Decide it before the flip.

## 12b, the design

**The name of the record that stayed.** A record of an append-only object keeps the id of a CRM record that a merge took away. The app then shows the name of the record that stayed, in the place of the missing name.

- **Where.** In `invoke._core_read`, for the CRM source only, and with no test of append-only. The `get`, the `list`, the groups of an aggregate, the chat tools and the late cards of My Day get the name there. A PDF, an approval card, a search and the graph show no CRM name today, and that stays. A workflow that copies a link reads the CRM by itself (`record_links.py`), and it stays as it is.
- **How.** The CRM reader answers first, as today. The door goes on only when that read had no error, `source.reaches(user)` is true, and `flags.app_links_allowed(org)` is true. It tests all three before it opens a session. For each lead, contact and company with no answer, it asks the registered read of 12d (`objects_store.CoreFollow`), so there is one map of the kinds. It then asks the same CRM reader, as the same member, once for each kept record. Each hit goes back with the id that the app record holds. Two old ids can get one name.
- **The sessions.** Each of the three reads opens and closes its own session, one after the other. The org is the org of the member.
- **The rights.** The reader decides both times. So a member who cannot open the kept record sees no name, and the answer is the same as for a missing id. A record that the member may not open is live, so `kept_records` gives nothing for it.
- **The budget.** The three reads share the names budget of the page. The two new ones get at most half of the time that is left, so the names of the other apps keep the rest. A timeout, a refusal or a database error in a later read keeps the names of the first one. The page still draws. A `ProgrammingError` and a cancel are not swallowed, as today.
- **The stored value** never changes.
- **The Undo** puts the record back, so it is live and gives its own name.
- **The flag** is `CRM_MERGE_APP_LINKS_ORGS`. For an organization off the list, the door opens no session and runs no new statement. The names need `STUDIO_CORE_NAMES_ORGS` too, as today.

**The trace that lasts.** The bin holds a merge for 30 days, and an app record can live for years.

Migration 914 adds `crm_merged_ids`. The columns are `organization_id`, `entity`, `gone_id`, `kept_id` and `merged_at`, the time of the merge. The primary key is `(organization_id, entity, gone_id)`. `entity` is `leads`, `contacts` or `organizations`. A second index is on `(organization_id, entity, kept_id)`.

`organization_id` has ON DELETE CASCADE. The ids have no foreign key.

The table has FORCE row security, and it holds no name and no other value. The migration only expands (R6).

- **One writer.** `recycle.clean_up` deletes the old rows of the bin and writes the pairs in ONE statement. It does so for each organization, also one off the flag, so a later flip finds the trace. A `kept` that is no UUID gives no pair and no error. For two rows of one id, the newest merge wins, by `DISTINCT ON` and by `merged_at` in the conflict. A pair never stops the delete of personal data.
- **One sweep.** After that commit, `clean_up` opens a second session. It removes each pair whose kept record is not live, is not in the bin, and has no pair of its own. So an erase for good, a delete with no bin and the Undo of an import leave no pair after the next cleanups. A failure of the sweep does not undo the cleanup. A chain goes in one day for each merge.
- **One reader.** `recycle.kept_records` reads the bin and then this table, in its one statement, with an explicit order. It no longer asks whether the row of the bin is fresh, because a day can pass between day 30 and the cleanup. So a save (12d) follows a merge of any age too. The Undo, the list and the restore keep their 30 days.
- **A merge that an admin erased** leaves no pair.
- **A start over of the CRM** and the purge of an organization remove the pairs. In `core.RESET_TABLES` the table comes after `crm_deleted_records`, the lock order of the cleanup.

**Done when (12b)**

1. An append-only record of the merged one shows the name of the kept one. This holds in a `get`, a `list`, the groups of an aggregate and a late card. A test on a real database is red before the change.
2. The stored record and its history do not change.
3. After the Undo, the link shows its own name.
4. A member with no right to the kept record gets the same empty answer as for a missing id. The same holds for a member of another organization. An agent with no CRM scope runs no read of the bin. A member with no CRM feature and a sandbox run none too.
5. A chain of two merges shows the name of the last record. Two old ids that end at one kept record both show its name.
6. The cleanup removes a merge that is 31 days old. The name still shows, and a save still follows the merge. Before the cleanup on that day, both hold too. An Undo of that merge still gives 409.
7. An erase of the merge leaves no pair. An erase for good of the kept record removes the pair at the next cleanup. The same holds for its delete with no bin. A kept record that waits in the bin keeps the pair, and its restore gives the name again. In a chain, the pair stays while the next merge is there.
8. Off the flag, the door runs the same statements as before. This holds for an organization off the list while another one is on it. No new session opens.
9. The table has forced row security, and `generated/04_policies.sql` carries it. The start over and the purge remove its rows, and their tests hold the table.
10. A cleanup that runs twice gives one pair, and a second merge of the same id keeps the newest one.
11. A timeout or an error in the second or the third read keeps the names of the first read. A slow one leaves half of the time to the other sources.
12. A `kept` that is no UUID does not stop the cleanup. Two rows with one id do not stop it. A sweep that fails does not bring a row of the bin back.
13. The door holds no pool connection of its own during the three reads.

**Limits that stay (12b)**

- The screens that Metorite draws show a CRM link as a name and not as a way to open the record. So the member opens the kept record from the CRM. A code screen can build its own link from the stored id, and that link opens nothing after a merge.
- A sum by customer keeps the old id and the kept id as two groups with one name.
- A workflow that copies the old link stops with "not found", as today.
- The graph shows no edge from the old id.
- The cleanup removed some merges before this release. Their links show no name.
- A merged id takes one read more than a missing one, so its time can tell that a merge took it.
- The page of the kept record lists no app record that still holds the old id.
- A filter by the kept record does not find it.

## 12d, the design

**A save follows a merge.** A create or an update of an app record can name a CRM record that a merge took away. The store then saves the record that stayed.

- **Which paths.** Each write of `_apply_write`: the screens, lines, forms, imports, chat, workflows and logic modules. A restore of a backup and a data migration do not follow.
- **Which ids.** An id of a field that `move_core_links` moves, and that the same field of the record did not hold before this write. The two ids compare by `relation_key`. An id that the field holds already stays as it is, so an old link blocks no edit. An id that is no UUID stays as sent.
- **The seam.** The store imports no route, and it names no table of the CRM. It holds one hook, and `routes/crm/merge.py` registers the reader when Python imports it. The SQL is a new function of `recycle.py` that only reads. `flags.app_links_allowed` stays the one check of the flag.
- **The org** comes from the bound database session, never from `current_tenant()`. When the flag list is empty, the store stops before any statement.
- **How.** The batch holds the org lock and its record locks. It then runs one recursive statement for all the new ids of the batch, under `_time_limit`. The statement follows at most 20 merges, through the merges of the bin and of `crm_merged_ids`. It stops at the first record that is live, so a sent id that is live stays.
- **No lock.** The statement takes no row lock. `_merged_into` is not used, because it locks and writes bin rows. An Undo holds those rows while it waits for the org lock. A merge that moves links holds the org lock until its commit, so a save that waited sees it.
- **When no kept record is live,** the id stays as the member sent it.
- **Where in the write.** After `validate_record` and before `_check_write`. So the access rules, lookups, formulas and rules see the kept record. A key that is hidden from the member is refused before that.
- **A list** keeps the number of its items, so it can hold the kept record twice, as after a merge.
- **A stale screen** then changes nothing in that field, and it writes no history for it.
- **The flag** is `CRM_MERGE_APP_LINKS_ORGS`. With an empty list, a save runs no new statement.

**The Undo counts the later merges.** For each record and field, the Undo moves at most the smaller of two numbers. The first is the number of items that its own merge moved. The second is the number of items that name the kept record now, less the items that later merges into the same kept record moved. One value counts as one item. The rest counts as "stayed".

The later merges come from `_merges_into`, under the turn lock, before the restore deletes the bin row. The Undo reads no flag.

**Done when (12d)**

1. A real-database test shows the stale save and the Undo of two merges. Each one is red before the change.
2. A stale save of another field leaves the kept record in the claim. The history has no change of the link. This also holds for a member whose role may not set the link.
3. A create that names the merged record saves the kept one. A chain of two merges ends at the last record. A line, an import row and an append-only create follow too.
4. After a stale save, the Undo gives the claim its first record.
5. B merges into K, a member sets A, and A merges into K. In each order of the two Undos, the claim names A at the end. This holds for one value and for a list of one item. It also holds for a field that changed to many values between the merges. The list test of 12a stays green.
6. An id of another organization, an id with no merge, and an id that is live stay as sent. An id that is no UUID gives no fault.
7. With an empty flag list, a save runs the same statements as before. With the flag on, a batch runs at most one statement on `crm_deleted_records`, also with 50 writes.
8. A save and a merge at the same moment give no deadlock, in each order. The same holds for a save and an Undo. After a save and a merge, the claim names the kept record.
9. In a session that `tenant_session(org)` opened, with no bound tenant in the context, the save follows.
10. A sensitive field and a record of an object with a `writer` follow. In an Undo, a record whose object became append-only counts as "stayed".
11. A test proves that an import of the CRM routes registers the hook. The store still names no route.
12. The pull request states the time of a batch of 50 creates with 500 links each. The follow stays under 2 seconds.

**Limits that stay (12d)**

- A member sets a link to another record, and later back to the kept one on purpose. The Undo still gives it the first record.
- A new link that a save sent to the kept record stays there after the Undo. The history does not name the record that the member chose.
- A screen that opened after the merge holds the kept id. After the Undo, a save of it writes that id again.
- An approval card can show the name of the record that went, and the store saves the kept one.
- An admin erases a merged record for good. The Undo of an earlier merge then no longer counts it, so it can give a link its first record.
- A member who knows the id of a merged record can learn the id of the kept one. The name still needs the CRM right of the member.
- A CRM module that the company made tests its contact first. A stale contact gives 422 there, and nothing is saved.
- A data migration writes the ids that the agent sent.

## 12c, the design

**One command repairs the old merges of one company.** A merge before the flip of `CRM_MERGE_APP_LINKS_ORGS` left the links of the Studio apps on the record that went. The command does for that merge what 12a does today. It writes the same trace, so the Undo needs no new code.

- **The files.** The command is `scripts/crm_merge_links_repair.py`, and it only reads the options and prints. The work is in `gateway/routes/crm/merge_links_repair.py`. No route and no job calls it. The pattern is `scripts/crm_journey_backfill.py`. The runbook is `docs/crm_merge_links_repair.md`.
- **Which merges.** Each lead, contact and company that a merge took away. They come from the rows of the Recycle bin, at any age, and from `crm_merged_ids` (12b). So the owner has no deadline of 30 days. For two traces of one id, the bin wins, and then the newest. That is the choice of `kept_records`.
- **Which merges it leaves.** A record that is live again. A chain that ends at no live record, because a move would only name another record that is gone. A second run takes that merge when the kept record comes back.
- **The order.** A merge of A into B runs before the merge that took B away. The chain gives that order, never the source and never `deleted_at`. Other merges run by `merged.at`, or by `merged_at` for a pair. Each bin row then holds its own part, so both Undos of a chain work, the later merge first.
- **It replays the merges after the flip too.** In a chain, the first merge can be older than the flip and the second one newer. The command counts each merge directly before its own transaction, after the earlier merges are committed. So it sees the links that the merge before it brought.
- **One merge is one transaction.** It takes the turn lock of the imports, and then the mode of the CRM `FOR SHARE`. Then it holds the bin row `FOR UPDATE`, and at last the org lock of the store. The first three wait 5 seconds at most. The org lock keeps its own bound of 1 second.
- **It looks again under the lock.** The mode, the trace and the kept record are read again. An Undo, an erase or a start over can come between the list and the transaction. Then the command changes nothing for that merge. Somebody can also merge the kept record into another one. Then that merge waits for the next run, and the exit code is 1. When the cleanup made a pair of the bin row, a second statement reads the pair.
- **The flag** is read at the start of the process. A flip to off does not stop a run.
- **The SQL on the two tables** is new functions of `recycle.py`. Each takes the org as an argument, and none reads `current_tenant()`, because a command binds no tenant in the context.
- **The trace.** The items that moved go into `merged.moved` of the bin row, as `{"t": "studio_records", ...}`. An entry of the same object and field gets the new ids, because the Undo joins one entry for each record and field. The save must change exactly one row, or the transaction rolls back. A merge that only `crm_merged_ids` holds gets no trace. It has no Undo today, and that stays.
- **The bound.** The count runs in a read-only transaction. With no link, no write transaction opens. When the links and the rows of the merge are more than `MAX_MOVES`, the command leaves the merge. A busy store, a lock wait, a deadlock and the time limit leave the merge too. The command goes on with the next one.
- **The history** of each record gets one row, with the actor `system:merge-repair`. No event starts, as in 12a. An append-only record stays, and 12b gives its name.
- **The options.** `--list` prints the ids of the companies. `--org <id>` counts, and `--org <id> --apply` repairs. `--all` counts for each company, and it refuses `--apply`.
- **The flag.** `--apply` needs `CRM_MERGE_APP_LINKS_ORGS` for that company, or the next merge breaks links again. A count needs no flag, so the owner sees the numbers before the flip. A Mirror CRM is refused for `--apply`.
- **What it prints.** Counts and the name of the company. It prints no id of a record and no value. The count and the apply both count each record one time for each merge.
- **The exit code.** 0 is done. Append-only records, records with no room and chains with no live end do not change that. 1 is a fault, a busy store, a timeout, a kept record that somebody merged on, or a merge past `MAX_MOVES`. 2 is a refusal.

⚠️ **Only the owner runs `--apply` on a live company.** It writes customer data.

**Done when (12c)**

1. A test on a real database merges with the flag off. Then it turns the flag on, and it runs the command. Each link now names the kept record. It covers a lead, a contact and a company. It also covers a list, the alias and a hot field. The tests bind no tenant in the context.
2. A count writes nothing, in a READ ONLY transaction, and it works off the flag. For merges with no chain, its numbers are the numbers of the apply. This also holds for a list that names the record two times. `--all` shows each company that has such links.
3. A second run changes no row of any table, also no history and no `updated_at`.
4. The Undo of a repaired merge gives each link back. In a chain, both Undos work in their order. This also holds when the first merge is older than the flip and the second one newer. In two merges into one record, each order of the Undos works, as in 12d.
5. One record takes a merge from before the flip and one from after it. The repair adds to the trace of the first one. Both Undos give the right record. New ids of an object and a field that the trace holds already go into the same entry.
6. A merge that only `crm_merged_ids` holds gets its links moved, and no row of the bin changes. A chain can mix the two sources.
7. The command leaves a record that is live again, and a chain that ends at no live record. It also leaves an append-only record and a record with no room. The report counts them.
8. The links of another company do not change.
9. An Undo or an erase between the list and the transaction makes no fault and moves no link. A cleanup in between still moves the links. A merge of the kept record in between leaves the link whole, and the next run repairs it.
10. A busy store, a held turn lock, the time limit and too many rows each leave that merge whole. The command goes on, and it gives exit code 1. The next run repairs it, except the merge with too many rows.
11. After a stop in the middle of a chain, the reads of 12b can still follow each link. The next run ends the work.
12. Off the flag, for a Mirror CRM and for an unknown id, `--apply` gives exit code 2 and writes nothing.
13. The output holds no id of a record and no value.
14. A trace that cannot be saved rolls back the move of the links.

**Limits that stay (12c)**

- An admin erased a merge, so no trace is there. The link stays on the record that went.
- The cleanup removed some merges before 12b was live. They have no trace.
- The command has no undo of its own. The Undo of each merge gives its links back, and the history of each record holds the old value.
- The count also counts a record that has no room for the change. The apply then names it as one that stays.
- In a chain, the count counts a link one time. The apply moves it two times, so its number is higher.
- A merge with more than `MAX_MOVES` rows stays. A new run does not help.
- ⚠️ A restore of an app from a backup before the merge brings an old link back. After a repair, the Undo can then change one item too many of a list that holds both records. The runbook says it.
- Each count reads the records of all linked objects. With 200,000 records, 1,000 merges can take 10 minutes.

## Files

`gateway/studio/objects_store.py`, `gateway/routes/crm/merge.py`, `gateway/routes/crm/recycle.py`, `gateway/routes/crm/core.py`, `gateway/routes/crm/flags.py`, `gateway/routes/studio/invoke.py`, `gateway/studio/late_records.py`, the migration of `crm_merged_ids`, the flag lists. Fence: `tests/unit/test_crm_merge_studio_links_r8.py`.

12c: `scripts/crm_merge_links_repair.py`, `gateway/routes/crm/merge_links_repair.py`, `gateway/routes/crm/recycle.py`, `docs/crm_merge_links_repair.md`, `tests/fences.json`. Fence: `tests/unit/test_crm_merge_links_repair_r8.py`.

## Verify with

`eval "$(bash scripts/dev_db.sh --export)"`, then `timeout 1800 uv run pytest -q -rs tests/unit/test_crm_merge_studio_links_r8.py tests/unit/test_crm_merge_r8.py tests/unit/test_crm_recycle_r8.py tests/unit/test_crm_recycle_scan.py tests/unit/test_studio_objects_r8.py tests/unit/test_studio_hot_num_f8.py tests/unit/test_studio_lines_r8.py tests/unit/test_studio_append_only.py tests/unit/test_studio_csv_import_r8.py tests/unit/test_studio_batch_r8.py tests/unit/test_studio_append_only_r8.py tests/unit/test_flag_reload.py tests/unit/test_crm_kill_switch_scan.py`.

12c: `timeout 1800 uv run pytest -q -rs tests/unit/test_crm_merge_links_repair_r8.py tests/unit/test_crm_recycle_scan.py tests/unit/test_deploy_pipeline.py`, and `uv run ruff check` on the new files.

Then `timeout 1800 uv run pytest -q -rs tests/unit/test_studio_core_names.py tests/unit/test_studio_core_names_r8.py tests/unit/test_studio_core_names_r4c_r8.py tests/unit/test_feed_studio_late.py tests/unit/test_feed_studio_late_r8.py tests/unit/test_crm_reset_r8.py tests/unit/test_crm_tags_r8.py tests/unit/test_crm_mirror_readonly.py tests/unit/test_org_purge_tenant.py tests/unit/test_tenant_coverage.py`. No test may skip.
