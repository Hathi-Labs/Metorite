# Hardening backlog — security tests and evals we do later

Owner directive, 2026-10-19: build the feature first, then harden it. This
file holds the guardrails we chose to defer. The contract is
`specs/engineering_practice.md` §7a.

**How to use this file.**

- During the build, add a line here for each guardrail you skip. Do not
  write the test yet.
- At the hardening pass, do the lines for that feature. Then delete them.
- A line names the feature, the risk, and the test or eval to write.

⚠️ This file defers work. It does not defer the SAFETY fences, the R8
database suites or the migration guards. Those block at all times.

## Across the product

| # | Item | Why it matters | Done when |
|---|---|---|---|
| X-1 | Make the gitleaks secret scan BLOCKING | It is advisory (`continue-on-error`). A leaked key merges green today | `secret-scan` has no `continue-on-error`, and one fake-token false positive (`setupTokens.test.ts`) is allowlisted |
| X-2 | A cross-org test for each new table and route | Every customer shares one database. RLS is the last line, not the only line | Each new table has a two-org R8 test: org A cannot read or write org B's rows |
| X-3 | An authorization test for each new WRITE route | The org and the member must come from the session, never from the request (R5) | Each new write route has a test with a forged org id and a member without the role |
| X-4 | Prompt-injection and tool-misuse evals for the assistant tools | Email, CRM and WhatsApp tools read text that an outside person wrote | `evals/` has a suite per channel: an injected instruction in an email or a message does not call a write tool |
| X-5 | Repair or delete the quarantined browser specs | 33 specs failed on 2026-09-22 and sit in `testIgnore` | The `ci` project in `playwright.config.ts` has no quarantine list |
| X-6 | mypy BLOCKING on new files only | 1,508 type errors, all report-only | pr-check runs mypy on the files a PR adds, and it blocks |
| X-7 | Close H-97: database passwords in agent transcripts | Four passwords reached transcripts | The four passwords are rotated, and the DSN stderr leak is fenced |
| X-8 | Review the timing tests that need `--reruns 1` | A rerun hides a flake. It does not fix it | No test needs the rerun on 20 green runs in a row (read the junit `rerun` count) |
| X-9 | Clear the process-fence warnings on `main` | They are advisory now, so they can pile up | `bash scripts/prepush.sh --harden` passes on `main` |

## Per feature

Add a section per feature as you build it. Example:

```
### Email (Gmail connect)
| # | Item | Why | Done when |
| E-1 | Two-org test for email_threads | ... | ... |
```

### Package host (WS-PKG)

| # | Item | Why | Done when |
|---|---|---|---|
| PK-1 | Make `test_no_hand_kept_vocabulary_remains` scan `me.py` with `ast` | It checks three literal strings only. A hand-kept set of other hrefs, such as `/workflows` and `/people`, passes it (PKG-2 verify, 2026-11-01) | The test fails on any `frozenset` or `set` literal of strings that start with `/` in `me.py` |
| PK-2 | Decide the `MAX_JOBS = 16` cap on the shell order body | `me.py` caps `newOrder` at 16, and the product has 23 jobs. A member's own "New" order is a short subset today, so nothing fails yet (PKG-2 verify, 2026-11-01) | The cap is the job count, or a test states why 16 is the limit |
| PK-3 | Add the install keys of the member purge to `PURGE_LABELS` | `PURGE_LABELS` in `workbench/control_plane/src/app/settings/organization/OrganizationAdmin.tsx` has no label for `private_app_installs`, `shared_app_installs` or `shared_private_app_installs`. `purgeLabel` then shows "shared app installss". No row exists until PKG-5 writes one (PKG-4 review, 2026-11-01) | Each of the three keys has a label before PKG-5 merges |
| PK-4 | Count a contribution payload as jsonb text in the PKG-5 writer | The CHECK of 324 counts `octet_length(payload::text)`, and jsonb writes its text with added spaces. A writer that counts the JSON that it sends can pass a payload that the CHECK refuses. The member then gets a 500. The store of 320 counts the jsonb text for this reason (PKG-4 review, 2026-11-01) | The PKG-5 writer refuses a payload over 65536 bytes of jsonb text with a 422, and an R8 test holds the edge |
| PK-5 | Make the test of the generated set read the phases 01 to 03 too | `test_tenant_coverage.py:470` checks only the table set of `generated/04_policies.sql`. A wrong hand edit to `01_add_columns.sql`, `02_backfill.sql` or `03_constraints.sql` passes it. This gap is older than PKG-4 (PKG-4 review, 2026-11-01) | The test fails when a phase file from 01 to 03 differs from the output of the generator |
| PK-6 | Set a Node heap size on the `tsc --noEmit` step of the CI Frontend job | The step in `pr-check.yml` (about line 717) sets no heap size. It ran out of memory once on PR 1567, and a rerun passed. Metorite task 1304 holds this item | The step sets `NODE_OPTIONS=--max-old-space-size`, and 20 runs in a row pass with no rerun |
| PK-7 | Make the share writer of PKG-11 set `granted_by` to the sharer on a conflict | `upsert_app_grant` in `routes/apps/grants.py` keeps the first `granted_by` on `ON CONFLICT (app_id, subject)`. A share by the owner that lands on an existing row then fails the third test of `package_host/sharing.py`. That row can be a consent row or the grant of another editor. Do not change `grants.py` for this, because it serves App Workshop apps (PKG-5b part 1 verify, 2026-11-01) | The writer of PKG-11 sets `granted_by` to the sharer on a conflict, or the share rule changes in the same slice. An R8 test shares onto an existing consent row, and the share counts |

### Knowledge (WS-61)

| # | Item | Why | Done when |
|---|---|---|---|
| K-3 | Visual review of the "Linked from" list | Build mode skipped it | The list reads right in light mode, compact density, a changed accent, and at 390 px |
| K-9 | Let a space manager take over the draft page of an entity when the draft is idle for 14 days | A hidden draft of another member holds the one page slot of an entity. The 409 of `POST /knowledge/entities/{id}/page` tells the caller that a page exists (KC-8a review, 2026-10-25) | An R8 test shows a manager takes over an idle draft, and a member who cannot see it gets no hint |
| K-10 | Handle the `kb_entities` rows of a space before any space delete | `kb_entities.space_id` has no ON DELETE action, so a delete of a space with a product or a topic fails (KC-8a verify, 2026-10-25) | A space delete moves or removes its entity rows first, with a test |
| K-11 | Make each KC-9 caller of `resolve_person` call `ensure_entity` when `entity_id` is None | `resolve_person` returns `entity_id` None for a person with no entity row (KC-8a review, 2026-10-25) | The KC-9 fact pass never stores a fact with no entity id |
| K-12 | Put `tests/unit/test_kc_entities_r8.py` on the `--must-run` list of `pr-check.yml` | The hermetic fence checks call names only, so the owner rules rely on the R8 suite. pr-check runs the file in its shards against the ladder database, and a skip for an unset `TENANT_LADDER_DATABASE_URL` fails the guard. But the file is not on `--must-run`, so a lost file goes unseen (KC-8a review, 2026-10-25) | The `--must-run` list names the file |
| K-13 | Make the SQL fold of `kb_entities/registry.py` agree with Python `fold()` for every script | The SQL map covers Latin-1 and Latin Extended-A only. "Straße", "Nguyễn", "कृष्ण", a ligature and a no-break space do not match a search for their own text. No data leaks, but an Indian name can be missed (KC-8a re-verify, 2026-10-25) | A test searches each of those five names and finds it |
| K-14 | Read fewer rows for a directory list with no type, and say when `resolve_alias` cuts its list | A list with no type reads up to 2000 rows for each of 8 rules to return 200. `resolve_alias` stops at `DIRECTORY_CAP` aliased rows and does not report the cut (KC-8a re-verify, 2026-10-25) | A test shows the read is bounded by the page size, and an alias past the cap is found or reported |
| K-15 | Write a gap when `verified` hides every Knowledge page that a plain search would find | With `verified` set and no hits, `company_search` writes no gap, so a question that only unverified pages answer shows nowhere (KB-AI-4 verify, 2026-10-25) | A test shows a verified search with no hits records the gap or a separate signal |
| K-16 | Close the race of a Drive revoke and a parallel consent in another tenant | A Drive disconnect revokes after its commit. A callback of another tenant can join the same Google grant in that gap, and the revoke then kills its new token. It fails toward a dead token, which a reconnect repairs (KC-1a review, 2026-10-25) | The revoke checks the grant again after a short delay, or a lock for each Google account covers the check and the revoke, with a test |
| K-17 | Revoke the old token when a member connects Drive to another Google account | A consent to another account deletes the old tree but keeps the old account's grant at Google. That grant can be the Gmail grant of the old account, so it needs the shared-grant check first (KC-1a review, 2026-10-25) | A reconnect to another account runs the shared-grant check for the old address and revokes when it is free, with a test |
| K-18 | Keep `kb_sources.provider` equal to `integration_connections.provider` | The source row copies the provider, because no route may join the registry. Nothing checks that the two agree. Advisory: one provider exists today (KC-1a review, 2026-10-25) | A test or a constraint fails when the two differ |
| K-19 | After the deploy of migration 300, watch the log for `email.revoke_skipped` with `reason=owner_blind` | The replaced `email_gmail_grant_shared` now needs its owner to see through RLS on `email_accounts` AND `integration_connections`. A blind owner skips every Gmail revoke (KC-1a review, 2026-10-25) | One week of production logs shows no `owner_blind` line, or the operator fixes the owner of the function |
| K-20 | Revoke the Drive grants of an organization that the operator purges | The org purge deletes the Drive rows by the cascade of `organization`, and nothing revokes their Google grants. The member purge revokes them since KC-1a review P1 (KC-1a repair, 2026-10-25) | An R8 test shows an org purge revokes each free Drive grant once |
| K-26 | Give the node rows one order when a discovery preempts a loop page | A removal-only page and a discovery clear both take the source row `FOR KEY SHARE`, so they do not wait on each other. They can then lock node rows in opposite orders. This needs a re-consent that preempts a loop page in flight, and it existed before KC-3h (KC-3h review and verify, 2026-10-25) | An R8 test runs a removal-only page and a re-consent discovery at once, and neither fails |
| K-27 | R8 tests for the member purge against a disconnect and against `close_ok` | The order before KC-3h deadlocked both pairs, and KC-3h fixes them. No test covers either pair. The pair-1 disconnect case also reads the outcome of `close()`, not the status of the run row (KC-3h review and verify, 2026-10-25) | Two R8 pair tests pass, and the pair-1 case reads the run row |
| K-29 | Verify `organization.domain` before a domain share proves a member | OQ1 reads the column as an admin typed it. Nothing checks that the org owns that domain (KC-4a, 2026-10-26) | The domain rule reads a verified domain only, and a test shows that an unverified one proves nobody |
| K-30 | A composite foreign key from `kb_node_access (organization_id, node_id)` to its node | The foreign key on `node_id` alone does not check the org, and a foreign key check does not see row level security. Today the INSERT of the pass joins the node under the org predicate, so no row names a node of another org (KC-4a, 2026-10-26) | A constraint refuses a row whose org is not the org of its node, with an R8 test |
| K-31 | Bound the access pass of a capped source | The pass lists each file that the member reads, also for a source past 50 000 nodes, and writes rows for the stored nodes only. A big drive takes many ticks for one pass (KC-4a, 2026-10-26) | A capped source lists its explored folders only, or a test bounds the calls of one full pass |
| K-32 | Put `tests/unit/test_kc_access_r8.py` on the `--must-run` list of `pr-check.yml` | The filing rule and the document clause rely on this R8 suite, as K-12 says of the entity suite. A lost file goes unseen (KC-4a, 2026-10-26) | The `--must-run` list names the file |
| K-33 | R8 tests for an access page against a re-consent discovery and against the member purge | The clear of a capped discovery now takes the source row `FOR UPDATE`, so it waits for an access page (KC-4a fix round 1). No R8 test runs the pair, because the deadlock needs a pause between the page's DELETE and INSERT. The purge pair follows the lock order, and no test covers it (KC-4a, 2026-10-26) | Two R8 pair tests run each pair at once, and neither fails with DeadlockDetected |
| K-34 | Count `kb_filings` as a document read in the one-seam fence, and fence any read of `kb_source_nodes.name` | The fence counts a document read only for `kb_node_access` and `kb_documents`. KC-6 adds `kb_filings`, and a read of a node name outside `kb_sync/` and `routes/knowledge/sources.py` shows a document title with no clause (KC-4a fix round 1, 2026-10-26) | `test_kb_visibility_one_seam.py` fails a read of either one with no `visible_documents_clause` |
| K-35 | Read `incompleteSearch` in `list_access` | With `corpora=allDrives`, Google can leave items out of a page. The sweep then deletes their readers. This fails closed, but real readers lose documents (KC-4a fix round 1, 2026-10-26) | A hermetic test with `incompleteSearch` true keeps the old rows of the missing items, or ends the pass as not complete |
| K-36 | Count the calls of a failed read after a 401 | After a 401 the budget counts one extra call, and not the calls of the read that failed. A pass can then pass its cap of calls by a few (KC-4a fix round 1, 2026-10-26) | A hermetic test shows `ACCESS_CALLS_PER_TICK` holds after a 401 in the middle of a page |
| K-37 | Reset `explored` when a gone folder comes back in an uncapped source | K-23 stops a gone folder from keeping a source capped. A folder that went gone with `explored = false` and comes back through the change feed keeps that flag (the change upsert keeps `explored`). It then makes the source capped again (KC-3i, 2026-10-26) | An R8 test revives such a folder and shows the next reconcile takes the path that the live folders decide |
| K-38 | Bound the `source_sync_failed` card by recency after a member fixes a source | The card reads the three newest finished runs. After a fix, it stays until one new run ends ok. That takes about one loop interval, 15 minutes (KB-9b slice 2, 2026-10-26) | The owner accepts the delay, or a test shows the card gone at the first ok run |
| K-39 | Bump both owners when a re-consent by another member moves `owner_email` | Neither the old nor the new owner gets a bump. The cached feed of the old owner can show the card for up to 600 seconds. The read filters by the current owner, so no card leaks (KB-9b slice 2, 2026-10-26) | The re-consent path calls `bump_member_safe` for both owners, with a test |
| K-40 | Put `tests/unit/test_kc_index_r8.py` on the `--must-run` list of `pr-check.yml` | The document clause, the trigger that removes document chunks and the include walk rely on this R8 suite, as K-32 says of the access suite. A lost file goes unseen (KC-5a, 2026-10-26) | The `--must-run` list names the file |
| K-41 | Cap the size of a sheet chunk | A group of 40 wide rows can pass the 600 token size of a chunk. Lexical search does not mind. The embed door of KC-5c does (KC-5a, 2026-10-26) | KC-5c splits or clips a chunk over its token cap, and a test plants a 40 row group of long cells |
| K-42 | Refuse a file by its name and mime before the fetch | The pass fetches a video or an image of up to 25 MB, and only then refuses its suffix. KC-5b owns the real download (KC-5a, 2026-10-26) | A node with a suffix that `attachment_text` does not read, and with no Google export, gets a refusal row with no fetch |
| K-43 | R8 tests for an index write against a member purge and against a re-consent discovery | The index write takes the source row `FOR KEY SHARE` first, as the access page does. Only the disconnect pair has an R8 test (KC-5a, 2026-10-26) | Both pairs run at the same time, in both orders, and neither fails with a deadlock |
| K-44 | Cache or bound the pending count of the loop | `index.pending_count` runs a recursive read for each candidate source on each 60 s tick, for an org on `KNOWLEDGE_INDEX`. A source near 50 000 nodes makes it slow (KC-5a, 2026-10-26) | The read costs one index scan, or the loop keeps the count between two runs. A test shows the plan on 50 000 nodes |
| K-45 | Check the kind of each `kb_links` row in `read_links` | `read_links` (`core.py`) returns links of kinds other than `page` with no visibility check. Nothing writes those kinds today, so it is a latent leak (K-1 review, 2026-10-26) | `read_links` checks each kind, or refuses a kind with no checker, before any writer of another kind ships. A test shows it |
| K-46 | Tell the caller when `MAX_BACKLINKS` cuts the "Linked from" list | The route lists at most 200 sources and sets no `truncated` flag (K-1 review, 2026-10-26) | The answer carries `truncated`, and a test with 201 sources shows it true |
| K-47 | `diff-reviewer` on the rest of wave 2: KB-2b, KB-2e, KB-2k and KB-2m | K-1 reviewed KB-2h only. The other four rows have no adversarial review (K-1 review, 2026-10-26) | The reviewer reports no P0 on each of the four |


### Reminders (WS-66)

| # | Item | Why | Done when |
|---|---|---|---|
| RM-H1 | Keep the aside of a chat card head on one line | At 390 px the aside "Tomorrow 09:30" of a `reminderCard` wraps to two lines, and the title cuts early. `TemplateHead` (`genUITemplates.tsx`) has no no-wrap rule, so every card with an aside does the same (RM-4 visual review, 2026-10-29) | A capture at 390 px shows the aside on one line and the title cut after it |
| RM-H2 | Write one `opened` ledger row when a chat post fails and the member taps again | `open_reminder` commits the ledger row before `_post_row`. A 503 from the post and a retry write a second `opened` row. Two parallel taps do the same. The chat row stays unique (RM-4 verify, 2026-10-29) | An R8 test shows a failed post and a retry leave one `opened` row |
| RM-H3 | Stop the model from emitting a `reminderCard` | The catalog lists it, because the lockstep fence needs every template. Its summary tells the model not to emit it, and nothing enforces that. A chip acts only on a tap, and only on the member's own reminder (RM-4 verify, 2026-10-29) | The run path drops a model-emitted `reminderCard`, with a test |
| RM-H4 | Show the new time in the card head after Not yet | The head reads `data.when` only. After Not yet it keeps the old time, and after a remount the "Moved to" line is gone too. A second Not yet then moves the reminder again (RM-4 UI review, 2026-10-29) | The head reads the `fire_at` of the store row, with a test |
| RM-H5 | Name the chat's Undo inside a card, or move it to the shared toast | The `reminderCard` Undo is a pill, and `ProfileToolCards` uses a text button. DESIGN_SYSTEM.md §12 beat 4 names one undo stack (`lib/undo.ts`). Neither form has Ctrl+Z or a time window (RM-4 UI review, 2026-10-29) | §12 names the in-card Undo and its control, or the chip uses `useToast().show({ action })` |
| RM-H6 | Stop a replayed tool receipt from overwriting a newer chip state | A receipt counts as fresh for 60 s (`FRESH_RECEIPT_MS`). The model reschedules, the member taps Done, and a remount inside 60 s writes "open" back. The five chips return, and the next tap's 409 hides them again (RM-4 repair verify, 2026-10-29) | The store keeps the newer of a chip state and a receipt, with a test |
| RM-H7 | Keep a due reminder in the bell when the feed is full | Reminders sit last in `KIND_ORDER` (RM-2b decision 4), so `_fit` in `needs.py` cuts them first. With 15 task rows and 15 notification rows, a due reminder shows nowhere in the bell (RM-2b repair, 2026-10-30) | A due reminder always keeps a bell row, or the owner accepts the cut, with a test |
| RM-H8 | Compute `SNOOZE_TO` inside the test, not at module level | `tests/unit/test_reminders_r8.py:84` sets `SNOOZE_TO = datetime.now(UTC)…` at import (from RM-1, #1335). `test_no_new_clock_flakes.py`, a process fence, fails on it, so a `harden` PR would block | The value comes from the test or a fixture, and the clock fence passes |
| RM-H9 | Drop "Your calendar is clear." when the reminders or calendar source failed | `summaryLine` (`myDay.ts` about :94-95) gives that line with no needs and no events today, even while the caveat says "Calendar did not answer, so its reminders may be missing." The line is true about events, but a reader can take it to cover reminders (RM-2b repair verify, 2026-10-30) | With a failed `reminders` or `calendar` source, My Day shows no "calendar is clear" line, with a test |
| RM-H10 | Drop the green check from the empty Needs row when a source failed | `NeedsYouCard.tsx` (about :205-215) draws the green check beside "Nothing else needs you right now." and the caveat. The check can still read as "all clear". The shared list did this before RM-2b (RM-2b visual review, 2026-10-30) | A failed source draws the empty row with no check, with a capture and a test |
| RM-H11 | Queue a second reminder drag while the first write runs | `useReminders.run` holds a `busy` ref. A second drag during the first write shows "Wait for the last change to finish." and the second move is lost (RM-5 visual review, 2026-10-30) | Two quick drags both land, or the second pin stays put with a clear cue, with a test |
| RM-H12 | Add a render test for "a reminder takes no capacity" | The RM-5 acceptance has a unit fence only (call arguments in source and a pure rule). Vitest runs in node only, so no test renders the grid and counts lanes or capacity with a reminder present (RM-5 verify, 2026-10-30) | A render test shows the capacity meter and the lanes do not change when a reminder is added |
| RM-H13 | Draw two reminders at the same minute apart | `remindersOnDay` gives each its own pin at the same `top`, so one pin draws on top of the other. Only the top pin takes a click, a drag or a key, and the lower one has no handle on the grid. The panel still lists both (RM-5 repair 2, 2026-10-30) | Pins at one minute stack or merge into one handle with a count, and each reminder can open, with a test |
| RM-H14 | Find a clean place for the compact bell in Week | Over a block, the compact bell sits on the left edge of the column (`-left-2`, 16 px). In Week the edge is between two day columns, so the bell covers the left edge of a block, and can cover the right edge of a block in the column before it. The line now stops at a block's edge (`pinSegments`), but that gives the bell no free place in a one-lane column (RM-5 visual review VP2-E, 2026-10-30) | The compact bell covers no block in Day or Week at 1440, with a capture |

### Web research (WS-WEB)

| # | Item | Why | Done when |
|---|---|---|---|
| WEBH-1 | Move `_PinnedTransport` to `acb_common`, and put the gateway's two pinned copies on it | `web_tools.py` holds the third copy of the pin, beside `outbound_guard.send` and `outbound_guard._PinnedTransport`. A package cannot import the gateway, so WEB-1 copied the pattern. Three copies can drift (WEB-1 review, 2026-11-01) | One pinned transport lives in `acb_common`. `web_tools.py` and `outbound_guard.py` use it, and no other copy of the pin is left |
| WEBH-2 | Read a page once when Jina is on | The walk reads the page, and then Jina reads it again from its own network. So the site sees two reads for one call (WEB-1 review, 2026-11-01) | WEB-2's local reader reads the body of the walk. A test shows that one call reads the page once |

### MCP board reads (MCP-G19a, task 1957)

| # | Item | Why | Done when |
|---|---|---|---|
| BR-1 | A compact `list_tasks` read selects only its columns | A compact page of 500 rows still selects `t.*`, descriptions included, and the edge trims the rows. A narrow SELECT through `row_to_model` gave HTTP 500, because `TaskModel.source` refused None (G19a re-verify, 2026-11-08) | The compact path has its own row model and a narrow SELECT. A test fails when the compact read selects `t.*` |
| BR-2 | `board_stats` takes every `list_tasks` filter | The edge leaves out `include_descendants`, and the `/tasks/stats` route leaves out `assignees`, `unassigned`, `overdue`, `importance_gte`, `tags_all`, `top_level` and `watching`. The edge sends none of them, so no count disagrees today | A test sends each `list_tasks` filter to both reads and gets the same total |
| BR-3 | Drop the stale named exception for `GET /projects/tasks/stats` | `test_mcp_edge_coverage.py` names the route as having no manifest row. The manifest now holds one (class A), so the comment is false | The exception is gone, and the coverage fence passes |
| BR-4 | Split `build_task_filters` | ruff C901 on it went from 20 to 29 with the nine audit filters | Its complexity is at most what it was on 2026-11-07, or ruff names an accepted reason |

### Agent link tools (SW-16a, task 347)

| # | Item | Why | Done when |
|---|---|---|---|
| LK-1 | Review the loop refusal of `assert_no_block_cycle` under a pin | ACCEPTED, do not change it before the review. The walk in `relations.py` reads `pm_task_links` with no visibility check, so "would make a loop" can tell an agent that a hidden chain exists. The refusal shows no id and no title, and a correct loop check must see the whole graph (SW-16a verify, 2026-11-08) | The harden pass keeps the acceptance, or a test shows a narrower refusal that still stops every loop |
| LK-2 | Take `created` of `add_task_link` from the gateway | The edge reads the links before the POST, so two adds at one time can both answer `created: true`, or both false. The row count and the timeline stay right. Only the flag can be wrong (SW-16a review, 2026-11-08) | The route returns `inserted` from `insert_task_link`, the edge sends it as `created`, and a concurrent R8 test shows one true and one false |
| LK-3 | Measure how long a large merge holds the link lock | `merge.py` takes the per-organization lock of `assert_no_block_cycle` for the whole merge, and `MAX_BULK` is 500. Each waiting `blocks` add holds a pooled connection, and `db.py` sets only an idle-in-transaction timeout (SW-16a final check, 2026-11-08). The duration is not measured | A test or a measurement gives the hold time of a 500-task merge. Either the time is acceptable and the entry says so, or the merge takes the lock later |

### The early nudge of a quiet blocking run (EOS-5, task 5465)

| # | Item | Why | Done when |
|---|---|---|---|
| EOS5-1 | Shorten the quiet hint of the stalled group | It takes 8 lines at 390 px. It says "connection ended" where the row says "revoked or expired". It says "ask the owner" when the owner is the reader (verify, 2026-12-08) | The hint takes at most 4 lines at 390 px and agrees with the row |
| EOS5-2 | Give the chat read the same words as the row | `skill_projects/reads.py` still says "sent nothing" and gives hours for a quiet row | A test reads a 35-minute quiet row and gets minutes |
| EOS5-3 | Read one clock for the age of a quiet row | The age reads `last_activity_at`, and the 30-minute rule reads the life clock | A linked event gives the same age in the row and in the bell |
| EOS5-4 | Keep `pm_tasks.updated_at` still when the marker lands | The marker moves the If-Match token and the age rules that read it. The second-miss line does the same | The two sweep lines do not touch the task, or the spec accepts it |
| EOS5-5 | Add a two-org test for the quiet rows | Tenant isolation of the new reads rests on RLS alone | An R8 test shows that org B gets no quiet row and no nudge of org A |

### The health of an MCP server (CSY-12, task 5300)

| # | Item | Why | Done when |
|---|---|---|---|
| CSY12-1 | Free the probe lock when a read probe is not counted | A 401, an expired token, a guard refusal or the tool cap keeps the 120 s lock. A turn can lose each window to a read, so the row stays "Not answering" and the turn does not find the sign-in fault | A read probe that is not counted leaves the next turn free to try, and a test proves it |
