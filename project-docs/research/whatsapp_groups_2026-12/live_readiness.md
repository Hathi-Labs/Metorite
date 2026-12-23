# Team chats: live readiness (2026-12-11)

Team chats went live for every company on 2026-12-11 at 19:52 UTC (owner answer 8ecb1056 on task 6039). This list holds each use case, edge case and process, with its state on `main`. Task 6160 owns the list. The spec is `project-docs/specs/team_chats.md`.

Each row was checked against the code on `origin/main` (`f9facba532`) and not against a document. A row that names PR 4469 has its test in that pull request. The parser read those shapes before it, except the rows marked "gap, fixed". **covered** means that a test or the code proves it. **gap** means that a task builds it. **owner** means that only the owner can do it.

## 1. Finding it and adding a group

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 1.1 | An admin finds Team chats in the menu | gap, fixed | The pane moves from `preview` to `live`, in Apps after Knowledge. Fence `nav.test.ts` | 6161, PR 4472 |
| 1.2 | A member who reads no group opens the page | covered | The page shows one sentence: what Team chats is, and who to ask. It shows no title and no count. So the pane shows to each member with `feature:chat` | 6161 |
| 1.3 | The admin exports with "Include media", and the zip is over 30 MiB | covered | The browser refuses the file before the upload (`lib/fileName.ts` `refuseFile`, called by `FileDialog.pick`). The words say "Export the chat again, and choose Without media" (`lib/words.ts`). The gateway refusal says the same (`routes/team_chats/upload.py` `too_large`). Both export steps say "Choose Without media" | |
| 1.4 | A zip with media under 30 MiB | covered | The parser reads the one `.txt` in the zip and keeps no file (`whatsapp_export._chat_bytes_from_zip`) | |
| 1.5 | The admin learns that "What happened" uses AI credits | gap, fixed | One line in the Add a group dialog | 6165, PR 4473 |
| 1.6 | An admin uploads from a phone browser | covered | The file input takes `.txt` and `.zip` (`FileDialog.tsx`). Captures at 390 wide are on task 6161. Not tried on a real phone yet | |
| 1.7 | Share the export straight from WhatsApp to Metorite (Android) | gap, later | Needs a service worker for each member and a fetch handler. Not small, so it is its own slice | 6170 |

## 2. The export file

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 2.1 | Android 12-hour and 24-hour, two-digit and four-digit years | covered | `test_whatsapp_export.py` | 6162 |
| 2.2 | Android in German, Spanish, Portuguese, Indonesian | covered, test in PR 4469 | `test_one_header_in_each_phone_language_reads_as_16_12_ist` | 6162, PR 4469 |
| 2.3 | Android in French (`à` between the date and the time) | gap, fixed in PR 4469 | A closed set of connector words | 6162, PR 4469 |
| 2.4 | Spanish "p. m." with a space | gap, fixed in PR 4469 | `_DATE_TIME` | 6162, PR 4469 |
| 2.5 | iPhone brackets, seconds and the invisible marks | covered | `test_whatsapp_export.py` | |
| 2.6 | A message over several lines, polls, locations, contacts | covered, test in PR 4469 | `test_a_poll_is_one_text_message`, `test_location_and_live_location_are_one_message_each` | 6162, PR 4469 |
| 2.7 | System lines: encryption notice, added, left, created, icon, admin | covered, test in PR 4469 | `test_android_system_lines_have_no_sender` | 6162, PR 4469 |
| 2.8 | An iPhone system line whose group name holds a colon | gap, fixed in PR 4469 | `test_ios_system_lines_with_the_mark_have_no_name_as_sender` | 6162, PR 4469 |
| 2.9 | "This message was deleted." and "deleted by admin Name" | gap, fixed in PR 4469 | `test_every_deleted_wording_is_kind_deleted_with_one_key` | 6162, PR 4469 |
| 2.10 | `null`, view once, image, sticker, GIF, contact card omitted | gap, fixed in PR 4469 | `test_placeholder_bodies_are_media` | 6162, PR 4469 |
| 2.11 | "<This message was edited>" | covered | `test_edited_mark_and_hidden_marks_are_not_in_the_key`. PR 4469 adds `test_edited_mark_with_and_without_the_hidden_mark_is_removed` | PR 4469 |
| 2.12 | The file does not say if 4/5 is the 4th of May | covered | 409 `date_order_unknown`, and the page asks. `test_dw5_a_later_file_of_unknown_order_adds_nothing` | |

## 3. Size and time

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 3.1 | An export of 40,000 messages (the most WhatsApp gives without media) | covered | A run on aroh-dev-1 (32 cores, local Postgres): 21.6 s through the real route. The limit is 170 s. A box five times slower still fits | |
| 3.2 | The import takes longer than 170 s | covered | 503 `import_timeout`, and the words say "Look at the list before you try again" (`imports._one_import`). The transaction rolls back. A failed import now writes a log line too | 6164, PR 4477 |
| 3.3 | A newer export that overlaps the old one | covered | Same key, so it is skipped. The run above: 42,000 read, 2,000 added, 40,000 skipped, in 3.8 s. `test_dw4_the_same_file_adds_nothing_and_a_later_one_adds_what_is_new` | |
| 3.4 | Two admins add the same group with the same title | covered | 409 `title_taken`. `test_a_second_group_with_the_title_is_refused` | |
| 3.5 | Two admins add the same group with two titles | covered, known | Two groups hold the same messages. The admin removes one. "Add a newer file" on the first group is the right way | |
| 3.6 | The group is renamed in WhatsApp, so the file name changes | covered | A newer file goes to the group that the admin picks, whatever its name. The admin can rename the group (`PATCH`) | |
| 3.7 | The phone's time zone is not the browser's | covered | The page asks the zone of the first file. A later file uses the zone of the last import. `test_dw4_each_import_gives_its_time_zone_and_the_last_one_is_the_default` | |
| 3.8 | Two imports at once in one company, or three in all | covered | 409 `busy` and 503 `db_busy`. `test_a_second_import_of_the_org_is_busy_and_reads_no_file` | |

## 4. People

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 4.1 | An owner or admin who is not named reads nothing | covered | `test_dw5_an_owner_who_is_not_named_reads_nothing`, `test_dw2_only_a_reader_gets_the_insights` | |
| 4.2 | A reader is suspended or removed, then comes back | covered | Each naming goes, and the person must be named again. `test_dw6_a_member_who_comes_back_must_be_named_again`, `test_dw6_a_member_who_is_removed_must_be_named_again` | |
| 4.3 | A reader is taken off the list | covered | The read ends at once. `test_a_person_who_is_taken_off_the_list_loses_the_read_at_once` | |
| 4.4 | The admin who added the newest file leaves the company | covered | The messages stay. A purge clears `imported_by` (`test_dw9_a_purge_keeps_the_messages_and_forgets_the_member`). The newest file of an active member then pays (`test_tcl6_when_the_newest_importer_leaves_the_one_before_pays`). With no such member, "What happened" stops until an admin adds a file | 6169 |
| 4.5 | The company is closed (org purge) | covered | Each table has `organization_id ... ON DELETE CASCADE`. `test_org_purge_tenant.py` | |
| 4.6 | A member on no list asks Mira about a group | covered | The title of a group that the member does not read is no word. An unread group and an unknown one get the same words. `test_dw3_only_the_people_on_the_list_hear_of_a_group`, `test_dw1_only_the_title_of_a_group_that_the_member_reads_counts` | |
| 4.7 | A chat that read a group is shared | covered | 409, and the Share dialog says why. `test_team_chats_share_doors.py` | |

## 5. A person asks that their messages go

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 5.1 | Remove the whole group | covered | `DELETE /team-chats/{id}`. `test_dw8_a_remove_deletes_the_rows_and_archives_the_channel` | |
| 5.2 | Remove the messages of one person, who is often not a user | gap, fixed | An admin who reads the group removes one sender. The items of "What happened" that came from those messages, or that name the person, go too. A later import keeps them out. The audit row holds the count and no name. The page has no button yet. `docs/team_chats_runbook.md` §3 gives the two calls. `test_team_chats_forget_r8.py` | 6163, PR 4476 |
| 5.3 | The answers that Mira gave before the remove | covered, known | They stay in the reader's own chats, as a copy that a person made stays (`team_chats.md` §6.1, "What stays open") | |

## 6. AI credits

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 6.1 | "What happened" runs after each import and bills the company | covered | The active member of the newest import pays, else the active member who linked the group (D-TCH-11), feature `team_chats.insights` | |
| 6.2 | A company with no credits left | covered | The refused payment moves no cursor and counts no try. A later seed tries again. `test_dw11_a_refused_payment_moves_no_cursor` | |
| 6.3 | The daily cap | covered | 100 calls for each company each day, about 0.20 US dollars at most. `test_dw11_the_cap_of_the_day_stops_the_calls` | |
| 6.4 | A switch for each group to turn "What happened" off | decided: not now | The cap bounds the cost to about 5 credits a day for a company. A company with no credits pays nothing. An admin who does not want it can remove the group. A switch needs a migration and a new setting. Build it when a customer asks | |

## 7. Running it

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 7.1 | A runbook for support | gap, fixed | `docs/team_chats_runbook.md` | 6164, PR 4477 |
| 7.2 | A failed import shows in the log | gap, fixed | One log line with the code, and no text or name | 6164, PR 4477 |
| 7.3 | Roll back the flag for everybody | covered | `TEAM_CHATS_ORGS` reloads with no restart (`docs/flag_reload.md`). The runbook gives the steps. The data stays | 6164 |
| 7.5 | Turn Team chats off for one company while the value is `*` | gap | `team_channels/flags.py` reads `*` or a list, and nothing excludes one org. Today support must replace `*` with a list of every other org | 6174 |
| 7.4 | The hourly delete of old messages | covered | `routes/team_chats/sweep.py`, log `team_chats.swept` | |

## 8. Mira's answers

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 8.1 | The five questions find their messages through the real tools | covered | `test_the_five_questions_find_their_messages` (no model) | |
| 8.2 | A real model answers the five questions about a group | owner | This machine has no model key, and no live company's credits may pay. The owner runs the demo of task 6039 with one real group. The check is in the runbook | 6039 |

## 9. The law

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 9.1 | A lawyer reads the notice, the privacy policy and the terms | owner | It went live before the read (`team_chats.md` §10) | 6166 |

## 10. The release

| # | Case | State | Proof | Task |
|---|---|---|---|---|
| 10.1 | My Day (PR 4414) is on production after 21:30 UTC | not yet | At 00:02 UTC on 2026-12-12, `https://api.metorite.com/version` still gave 606b698590. The release run of 21:30 UTC was cancelled after a test group did not end. The run of 22:13 UTC (3caddea35c, which holds 4414) was still in its tests | 6039 |
