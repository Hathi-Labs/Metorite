# Team chats: the messages of a company's groups, kept, searched and acted on (TC)

**Status: ACTIVE, 2026-12-10 (D271, task 6030). D286 (2026-12-29, task 7171) adds §7.12.8: the company number also writes to its own team. Its part 1 is built dark, fence `direct_test.go` of the service. Its part 2 is built dark, fences `tests/unit/test_wa_direct_r8.py` and `tests/unit/test_wa_direct.py`. D272 (2026-12-12, task 6218) adds §7.12: Connect WhatsApp from the app, for every org. TC-1 is on `main` (PR 4306). TC-2a (task 6036) is built dark: migration 693, fences `tests/unit/test_team_chats_r8.py` and `tests/unit/test_team_chats_structure.py`. TC-2b (task 6043) is built dark: the seven routes, the sweep and the browser proxy, fence `tests/unit/test_team_chats_routes_r8.py`. TC-3a (task 6044) is built: its holds of a run follow the flag, and its share and save doors do not (§6.1). TC-4 (task 6038) is built dark: the page `/team-chats` and the dialog, as a `preview` pane. Its fences are the tests in `src/app/team-chats/lib/`. TC-3b (task 6037) is built dark: the pack `team-chats` with its three read tools (§6, §7.4). TC-5a (task 6077) is built dark: migration 709 and the job, fences `tests/unit/test_team_chats_insights_r8.py` and `tests/unit/test_team_chats_insights.py`. It ran no real model. TC-7 (task 6079) is built dark: the rows of a group in the chat tool `search_company` (§6.4), fence `tests/unit/test_team_chats_search_company_r8.py`. TC-L3 (task 6163) is built: the remove of the messages of one person (§5.1), migration 732, fence `tests/unit/test_team_chats_forget_r8.py`. It has no page button yet. TC-WA-2 (task 6218) is built: the service holds one device for each org, with the wire v2, the control address and `adopt` (§7.12.5). Its fences are the `go test` of the service and `tests/unit/test_wa_trial_isolation.py`. The unit runs only after the owner enables it. AROH-WA (task 6398) is built: Aroh runs the service while `aroh-wa-link` is `on` (§7.12.5 item 10, `deploy/gcp/README.md` §5e). On Aroh, a conf key holds `TEAM_CHATS_OFF_ORGS` (task 6472), and a digest pins the Go image (task 6404). The cap of numbers stays 20 (task 6406, §7.12). TC-WA-1 (task 4485) is built dark behind `TEAM_CHATS_CONNECT_ORGS`: migration 780, the door `/internal/team-chats/*`, the writers `wa_link.py`, `store.link_whatsapp_group` and `store.bind_provider`, the holes and the control client. Its fences are `tests/unit/test_wa_trial_ingest_r8.py`, `tests/unit/test_wa_connect_r8.py` and `tests/unit/test_wa_wire.py`. TC-WA-3 (task 6218) is built dark behind the same flag: the seven routes of §7.12.6 and Connect WhatsApp on the page. Its fences are `tests/unit/test_wa_connect_routes_r8.py` and `src/app/team-chats/lib/connect.test.ts`. The owner approves the captures before the merge (§7.12.6 item 10). The same slice makes the insight job skip a message that a live edit or delete changed during the call. TC-8a (task 6167) is built with no flag of its own: a hole shows on the page of its group (§7.11 items 6 and 7). Its fences are `tests/unit/test_team_chats_holes_r8.py` and `src/app/team-chats/lib/thread.test.ts`. TC-8b (task 6464) is built dark behind `TEAM_CHATS_VOICE_ORGS`: migration 802, the door of the audio, the confined decoder, the claim and the write (§7.11). Its fences are `tests/unit/test_team_chats_voice_r8.py` and `tests/unit/test_voice_note.py`. TC-8c (task 6465) is built: the service fetches a note only when the gateway asks for it. Its fence is `apps/services/wa_group_trial/voice_test.go`. TC-8d (task 6466) is built: the page and Mira say why a note has no text. TC-L8 (task 6174) is built: `TEAM_CHATS_OFF_ORGS` closes Team chats for one company (§10). Its fence is `tests/unit/test_team_chats_off_orgs.py`. TC-L6 (task 6169) is built: when the person who added the newest file leaves, the newest file of an active member pays for the insights (D-TCH-11). TC-9 (task 6319, 2026-12-14) adds §7.13, the day of the groups. TC-9a (task 6320) is built: a live group with no import gets insights, and the linker pays. Its fences are `tests/unit/test_team_chats_insights_r8.py` and `tests/unit/test_team_chats_structure.py`. TC-9b (task 6321) is built dark: the route `GET /team-chats/day` and the fourth chat tool `team_chats_day`. Its fences are `tests/unit/test_team_chats_day_r8.py` and `tests/unit/test_team_chats_pack.py`. TC-9c (task 6322, PR 4601) is built: the Daily brief on the page. The owner answered Q-TC9-1 on 2026-12-14 with B, a morning push with counts only (D-TCH-13). TC-9d (task 6328) is built dark behind `TEAM_CHATS_DAY_PUSH_ORGS`, with migration 803. Its fence is `tests/unit/test_team_chats_day_push_r8.py`. TC-WA-3b (task 6231) is built dark: three chat tools for the groups of the number (§7.12.7). Its fences are `tests/unit/test_whatsapp_group_tools.py` and `tests/unit/test_whatsapp_group_tools_r8.py`. TC-L7 (task 6170) is built dark: an Android phone shares the export to the app (§7.14). Its fence is `src/lib/sharedFile.test.ts`.**

**FILES-1a (task 6748) is built dark: the photos and the files of a group (§7.15), migration 860, fences `tests/unit/test_team_chats_files_r8.py` and `tests/unit/test_team_chats_file_types.py`. FILES-1b is built: the service fetches the file that the gateway asks for, fence `files_test.go`. FILES-2 is built dark: a named reader lists the files and opens one (§7.15.6), migration 861, fence `tests/unit/test_team_chats_files_read_r8.py`. FILES-3a is built dark: `search_team_chats` finds the files (§7.15.7), fences `tests/unit/test_team_chats_files_read_r8.py` and `tests/unit/test_team_chats_pack.py`. FILES-3b (task 6784) is built dark: `open_team_chat_file` reads one file, fence `tests/unit/test_team_chats_file_tool.py`. FILES-3c (task 6785) is built dark: `save_team_chat_files` saves files to the chat (§7.15.7), fences `tests/unit/test_team_chats_save_tool.py` and `tests/unit/test_team_chats_files_read_r8.py`. Its two locks have no flag, so they are live at the merge: a chat that read a team chat saves no file to a shared folder, and Promote answers 409 there. FILES-4a and FILES-4b (task 6807) are built: the page shows the files and has the tab "Files" (§7.15.8), fences `files.test.ts`, `teamChats.test.tsx` and `e2e/team-chats.spec.ts`. FILES-6a (task 6839) is built dark: the gateway takes the files of an export (§7.15.9), fence `tests/unit/test_team_chats_files_export_r8.py`. An unlink and a Disconnect leave its files (D275 point 2). FILES-6b (task 6840) is built dark: the words of the flag, and the page that opens the zip and sends its files (§7.15.9). Its fences are `zipReadBlob.test.ts`, `exportFiles.test.ts`, `route.test.ts`, `words.test.ts`, `connect.test.ts`, `thread.test.ts`, `teamChats.test.tsx`, `e2e/team-chats.spec.ts` and `test_whatsapp_group_tools.py`. FILES-6c is not built. Task 7317 is built: an Unlink that deletes files asks first (§7.12.9). Tasks 7405 and 7439 add its items 13 and 14: a group that the number left, and Mira's answers. Its fences are `test_wa_connect_routes_r8.py`, `test_whatsapp_group_tools.py`, `connect.test.ts` and `e2e/team-chats.spec.ts`.**

Each slice ships dark behind `TEAM_CHATS_ORGS`, default empty. Connect WhatsApp, the voice notes and the files each have a flag of their own (§7.12.1, §7.11 item 10, §7.15). Verified against code on 2026-12-10 at `origin/main` `fc308bf703`, with an Opus audit of the same day.

**What it is.** A company keeps the messages of its work groups in Metorite. A named person asks the AI chat about a group, and gets the few things that need a person. WhatsApp groups come first. Slack and Teams use the same store later.

**The plan page.** `project-docs/research/whatsapp_groups_2026-12/index.html` holds the screens, the user stories, the risks and what other products do.

**Board.** WS-WA. D271 lifts the freeze D115 for the rows of §7. Each flag flip stays an owner act.

**Tier: STRICT.**

---

## 0. The answer in one screen

- **One store.** A new table, `team_channel_messages`, keyed on `team_channels` (§3).
- **One read.** A member reads a group only when an admin named that member for it (§4). No role widens it.
- **One door in.** Each source gives its messages to one function, `ingest_messages` (§5).
- **The first source is a file.** A person exports a group from the phone. No SIM and no Meta step is needed.
- **The chat reads it in the member's own run** (§6). Memory, Knowledge, the graph and a profile keep no group message.
- **Nothing here posts to a group.** `whatsapp_assistant_channel.md` §19 owns each post. The company number can also send to its own team (D286, §7.12.8), and `gateway/reach/` decides each nudge.

---

## 1. Scope and non-goals

### 1.1 In scope

1. The store of a group message, its retention and its erase.
2. The import of a WhatsApp export file.
3. The read in the AI chat, and the page Team chats.
4. The suggestions from a group: a promise, an unanswered question, a problem, a decision.

### 1.2 Non-goals

- **No private chat.** Only a group that an admin adds (D241.14). D286 makes one narrow exception: what a linked member writes to the assistant on the company number (§7.12.8). It enters the chat of that member, and never the store of §3.
- **No inbox.** A person reads in Metorite and writes in WhatsApp (D205.3).
- **No post to a group, and no tag.** CH-TEAM and the FO rows own those.
- **No score of a person,** and no reading of a mood.

### 1.3 Single owner

| Topic | Owner |
|---|---|
| The store, the readers, the import, the read in the member's own run, the page, the suggestions | This spec |
| The team channel record, its participants, its posts and the tag run | `whatsapp_assistant_channel.md` §19 |
| The channel policy, the tag and the answer, FO-70 to FO-77 | `front_office_apps.md` §2.7 |
| The link service of each org, its wire and the page Connect WhatsApp (D272) | This spec, §7.12 |
| The org's own customer number | `whatsapp_bots.md` |

---

## 2. Decisions

**D271 (owner, 2026-12-10, chat).** Three answers:

```text
"The AI chat should be able to have a backup over all the chats or the WhatsApp group and use that also as another source of information about what is happening inside the company."
"only people I name can read"
"go ahead and start planning and building the rest"
```

| Id | Decision | Why |
|---|---|---|
| **D-TCH-1** | The store is a new table. FO-46 (task 4449) merges into TC-2a, and FO-75 (task 5108) merges into TC-9b | No table fits. `whatsapp_bot_messages` (238) holds no text. A `wa_chats` row needs a `wa_accounts` row, and an org account must be `cloud_api` (562). TR3 and TR9 also ban the trial from each `wa_*` table |
| **D-TCH-2** | D271 widens D251. A member may search and ask, and not only get a summary | The owner's words above. The rest of D251 stays: memory, Knowledge, the graph and a profile keep no group message |
| **D-TCH-3** | **The bound group decides a post. The reader list decides a read.** The reader list names people, and it is not a group. An owner or an admin who is not named reads nothing | The owner's words. A group shows its name and its members in the share picker, the People chart and the project grants. So a group would tell the company who reads which chat |
| **D-TCH-4** | The pause for an unknown participant (`front_office_apps.md` §2.7 rule 7) binds a POST. It does not bind a read in Metorite | The rule exists so that company facts never reach a stranger. A read in Metorite goes to a named member only |
| **D-TCH-5** | A group that comes from a file gets `provider_id` `import:<uuid>`. The live source replaces it later | Migration 647 asks for a provider id, and an export holds none |
| **D-TCH-6** | The default period is 365 days. The admin picks 30, 90 or 365 days, or "until I remove the group" | D241.11 gives the period to the admin. The owner asked for a backup |
| **D-TCH-7** | No full-text index at first. The search reads the newest 20,000 rows of each group through the index of §3 | A text index does not work under row level security here (task 5827). A local test took 65 ms for each 20,000 rows |
| **D-TCH-8** | A chat that read a group message cannot be shared with another person | A shared chat shows every answer to each person in it, also one who may not read the group |
| **D-TCH-9** | An insight is a row of its own table, with a foreign key to its message. It holds no quote and no sender. The label is the words of the model, so it can name what the message names | The delete of a message deletes the insight in the same statement. So the sweep, the remove of a group and the purge need no new code |
| **D-TCH-10** | The My Day block reads its own route. It is no provider of the Shell feed | A feed card also reaches the WhatsApp reach loop, the stored morning brief, a second model and a Redis copy that lives 600 seconds. Each one leaves the named person |
| **D-TCH-11** | The job that reads a group bills the member of the newest import whose member is active (TC-L6). No member, no call | A job needs a member for its usage row. That member is an admin who sees the group already. A reader must not show on the Usage page |
| **D-TCH-11a** | A group with no import bills the active member who linked it from Connect WhatsApp (`team_chat_wa_links.linked_by`, open link). The newest import whose member is active still pays first. No such member, no call | A live group has no import (D272), so D-TCH-11 alone reads no live group. The linker is an admin who chose the group and its readers. The linker need not be a reader: the job reads the text in the linker's name, as it does for an importer. The usage row names no group (task 6320) |
| **D-TCH-12** | `search_company` gives group rows from the chat tool, and never from the registry of sources | The registry also feeds the command palette, the outside agents, the Studio apps and the names of the sources that did not answer. Each one would tell a person who is not named that the groups exist |
| **D-TCH-14** | A voice note bills the member of D-TCH-11 and D-TCH-11a, under the agent name `team_chats.voice`. No such member, no call | The same reasons as the insights. A second rule for the payer of one group would confuse the Usage page (task 6167) |
| **D-TCH-13** | A member who reads a group gets one morning push with counts only: the messages, the groups and the open points of yesterday. The push holds no text of a message, no name and no group title. It amends "no push" of §6.3 for this push only (§7.13.4, §7.13.5) | The owner's answer to Q-TC9-1, 2026-12-14 (answer `06b3627f` on task 6319): "A morning phone notification with counts only". Counts put no words of a group outside the reader list of D271 |

---

## 3. The store

Three new tables. Each has FORCE ROW LEVEL SECURITY, on the pattern of migration 647.

**`team_channel_messages`**, one row for each message.

| Column | Type | Rule |
|---|---|---|
| `id` | `uuid` | The primary key |
| `organization_id` | `uuid NOT NULL`, default the bound tenant | `ON DELETE CASCADE` |
| `channel_id` | `uuid NOT NULL` | `(organization_id, channel_id)` references `team_channels (organization_id, id)` `ON DELETE CASCADE` |
| `source` | `text NOT NULL` | `export` or `trial`. A later slice adds a value |
| `source_key` | `text NOT NULL` | The key of the parser, or the id of the provider. Unique for `(organization_id, channel_id, source, source_key)` |
| `sent_at` | `timestamptz NOT NULL` | UTC |
| `kind` | `text NOT NULL` | `text`, `media`, `voice`, `system` or `deleted` |
| `sender_label` | `text` | The name that the source shows. At most 200 characters |
| `sender_address` | `text` | The digits of the phone, when the source gives them. The member is found at read time and never stored |
| `sender_id` | `text` | The id of the sender at the provider, such as a WhatsApp LID or a Slack user id. At most 255 characters. A LID is never a phone, so it never goes in `sender_address` |
| `body` | `text NOT NULL`, default `''` | At most 65,536 characters |
| `media_name` | `text` | The name only. This table holds no bytes. `team_channel_files` holds the file (§7.15) |
| `edited` | `boolean NOT NULL`, default false | |
| `from_bot` | `boolean NOT NULL`, default false | For FO-74, later |
| `reply_to_key` | `text` | For FO-74, later |
| `import_id` | `uuid` | The import that brought the row |
| `seq` | `bigint`, identity | The order in which the messages came in |
| `created_at` | `timestamptz NOT NULL` | |

The index is `(organization_id, channel_id, sent_at DESC, seq DESC)`.

**The order.** An Android export has no seconds, so the messages of one minute hold one `sent_at`. A source gives its messages in order, and `seq` keeps that order. Each read orders by `sent_at DESC, seq DESC` (`chat_read.NEWEST_FIRST`).

**`team_channel_readers`**, one row for each named person: the org, the channel, `user_id` (references `app_user` `ON DELETE CASCADE`), `added_by` and `added_at`. The key is `(organization_id, channel_id, user_id)`. A member purge removes the row. `_PURGE_DELETES` of `members.py` lists it.

**`team_channel_imports`**, one row for each file: `id`, the org, the channel, `imported_by`, `tz`, the counts `read`, `added`, `skipped` and `too_old`, the first and last `sent_at`, and `created_at`. The page shows what the history covers from it.

**`team_channel_insights`** (TC-5a), one row for each insight. §6.2 owns the rules.

| Column | Rule |
|---|---|
| `id`, `organization_id` | As above |
| `channel_id`, `message_id` | `(organization_id, channel_id, message_id)` references the same three columns of `team_channel_messages`, `ON DELETE CASCADE`. TC-5a adds the unique index there |
| `kind` | `promise`, `question`, `problem` or `decision` |
| `label` | One line of 120 characters at most, which the model writes. It is data and never an instruction |
| `due_on` | A date, or null |
| `sure` | False when the model says that it is not sure |
| `state` | `open` or `closed` |
| `created_at` | |

One message gives one row of each kind at most. The table holds no quote, no sender and no time of the message. Each read joins the message.

**`team_channel_forgotten_senders`** (TC-L3), one row for each person whose messages an admin removed from a group: the org, the channel, `sender_hash` and `forgotten_at`. The key is `(organization_id, channel_id, sender_hash)`. `(organization_id, channel_id)` references `team_channels` `ON DELETE CASCADE`. The remove of a group archives the channel, so `store.archive_channel` deletes the rows.

`sender_hash` is the hex sha256 of `l:` and the label, or of `a:` and the digits of the phone. So the table holds no name and no phone. It names no member, and the audit row says who removed the messages. `team_channels/chat_admin.py` is its one writer. §5.1 owns the rules.

**`team_channel_insight_marks`** (TC-6), what one member did with one insight: the org, the insight (`ON DELETE CASCADE`), `user_id` (`ON DELETE CASCADE`), `state` (`not_needed` or `task`) and the id of the task. "Not needed" hides the item for that member only. TC-5a makes the table. `team_channels/my_day.py` (TC-6) is its one writer. The id of the task has no foreign key, so a task that the member deletes keeps its mark, and the item does not come back. A member purge takes the marks with the `app_user` row. `_PURGE_DELETES` does not list them, because the purge shows a count of each table there (§6.2).

**`team_channels.insight_seq`** and **`team_channels.insight_tries`** (TC-5a): the `seq` up to which the job read the group, and the failed tries at the next batch. `store.py` writes both.

**`team_channels.keep_days`**, a nullable `int`. NULL means "until I remove the group". A new row of this spec sets 365.

**`team_channel_files`** (FILES-1a, §7.15), at most one row for each message: the file that a person shared, or the reason why there is none. §7.15 owns the rules.

**The writer.** `team_channels/store.py` stays the one writer of `team_channels`. It gains `create_channel`, `rename_channel`, `set_keep_days`, `set_readers`, `add_readers`, `remove_readers` and `archive_channel`. `ingest.record_import` writes the row of an import.

- **No policy row.** This spec writes no `team_channel_policies` row. A policy rebinds a group for posts, and it must never open the history.
- **Remove a group.** One transaction deletes its messages, its imports, its readers and its forgotten senders, and archives the channel. The `provider_id` becomes `removed:<channel id>`, so an admin can add the same group again.
- **The copy for a developer.** The nightly reduced copy of production (`infra/staging/minimise.sql`) deletes each row of the three tables, and of the tables of TC-5a and TC-L3.
- **A member purge** keeps the messages, because a group's history belongs to the org. An UPDATE in the purge clears `imported_by` of that member.

---

## 4. Who may read

`readable_channels(db, email)` in `gateway/team_channels/chat_read.py` is the ONE read rule of this spec. A member reads a channel only when all three are true:

1. The member is active in the bound org.
2. The channel is `active`.
3. A `team_channel_readers` row names the member for the channel.

No role, no `data:org:read` and no admin right widens it. The function reads the row at each call. A person whom the admin takes off the list loses the read at once.

**A change names who comes and who goes, and never the whole list.** A page that is out of date would give a removed person the read again. A removal takes no lock on the group, so it waits for no import. The last reader may go.

**A member who comes back must be named again.** A removal or a suspension deletes each reader row of the member, in its transaction. A suspension that ends gives none back. `members.drop_team_chat_reads` does it for each door.

**An admin** holds `admin:access:manage`. An admin sees the title, the readers, the period and the count of each group. An admin who is not a reader sees no message. An admin may add themselves, and that leaves an audit row.

---

## 5. How messages come in

`ingest_messages(db, channel_id, source, messages)` in `gateway/team_channels/ingest.py` is the ONE writer of `team_channel_messages`.

- A repeat of a `source_key` changes nothing and counts as `skipped`.
- A message of a person whom an admin removed (§5.1) goes nowhere and counts as `skipped`.
- A message older than `keep_days` goes nowhere and counts as `too_old`. Else each import after a sweep adds it again.
- An export message with `repeat_edge` counts as `skipped` when the group held an equal message before the call: the same minute, kind and text. It is better to miss a second "ok" than to double it.
- It writes in batches of 1,000, in the caller's session, in one transaction.
- It logs counts and ids only, never a text, a name or a phone.

**The export file.** The parser is TC-1 (`whatsapp_export.py`).

- The route checks the flag and the right first. Then it reads at most 30 MiB by hand, as `chat_transcribe.py` does. FastAPI parses a declared file before any dependency runs.
- The parse runs in `asyncio.to_thread`. One import runs for each org at a time, and a second one gets a 409 with `busy`. The session holds `mark_background()`.
- Two imports run at once over all the orgs, because one takes about 380 MB. The next one gets a 503 with `db_busy` before its body is read.
- The title and the readers of a new group are checked before the parse, with no lock. The readers are named after its messages, in the same transaction. A naming locks the row of each member, and a suspension must not wait for an import.
- A message is cut at 131,072 characters before any work on it. One C call on a long text stops the event loop, and any person of the group can write that text.
- The gateway stops an import after 170 seconds, with a 503 and `import_timeout`. The browser route waits 180 seconds, so nothing runs on after it gave up.
- A second active group with the same title gets a 409. Else a retry after a timeout makes two groups.
- `tz` is a field of each import. With no field, the zone of the group's last import counts. The phone of a second person may be in another zone. A wrong zone changes each key and doubles the history. So the page asks for the zone of the first file only. A newer file sends no zone, and it uses the one of the last import.
- A file with no WhatsApp message gets a 422 with `no_messages`.
- A file that does not say the date order gets a 409 with `date_order_unknown`. The page then asks "Is 4/5 the 4th of May or the 5th of April?".

**An edited message.** It has a new key in a later export, so it adds one row.

**The same message from two sources.** An export and the trial give the same message two keys. The read shows one row when the minute, the kind and the text are equal. A media message is the exception, and each one shows (§7.15.6). The store keeps both.

### 5.1 Remove the messages of one person (TC-L3)

A person in a group can ask that their messages be deleted (right of erasure). That person is often not a member of Metorite. An admin removes the messages of that one person, and the group stays.

- **Who.** A member who holds `admin:access:manage` and who reads the group (§4). An admin who is not a reader gets the bytes of an unknown id. Such an admin must not learn who writes in the group. An admin may name themselves first, and that leaves an audit row.
- **The list.** `POST /team-chats/{id}/senders` gives each person who wrote in the group, with a count, most messages first, 500 at most. A notice of the group is not a person. It is a POST, so no name stands in a URL. It is a read.
- **The remove.** `POST /team-chats/{id}/forget-sender` deletes each message whose label is the label, without case and outer spaces. One rule in Python (`ingest.label_key`) decides this for the delete, the insights and the hash. When the request gives a phone, it also deletes each message of that phone.
- **The insights.** An insight goes with its message (D-TCH-9). An insight of the group whose label holds the label also goes. The model can name a person in an item of another person's message. A label of fewer than 3 characters removes no insight by its words.
- **It stays out.** The store keeps the hash of the label and of the phone (§3). `ingest_messages` skips each later message of that label or that phone, and counts it as `skipped`. So a later file and the live source of rung 3 do not bring the messages back.
- **The order.** The remove locks the row of the group, as an import does. So an import that runs ends first, and the next one reads the new hashes. The insight job writes a batch under the same lock. A batch that it read before a remove writes nothing, and a later run reads the group again.
- **No name in a record.** The answer gives the count only. The audit row holds the id of the group and the count, and never the name or the phone. An admin who does not read the group reads the audit log. No log line and no refusal holds a name or a phone.
- **The page.** This slice adds no button. A later slice adds it, with its row in `acb_skills/chat_parity.py`.

---

## 6. The chat

A pack, `team-chats`, gives three tools in the member's own run. Each tool calls a route of §7.2 as the member.

| Tool | What it gives |
|---|---|
| `list_team_chats` | The groups that the member reads: the title, the dates that the history covers, the count |
| `search_team_chats` | The messages that hold the words, newest first, 50 at most, with a person, a group, a date and a file filter (§7.15.7). It says the date that it read back to |
| `read_team_chat` | The messages of one group around a date or a message, 100 for each page |
| `open_team_chat_file` | The words of one file, or the answer to a question about a picture (§7.15.7) |
| `save_team_chat_files` | A copy of 1 to 20 files in the files of the chat (§7.15.7). The one tool of the pack that writes |

The code is `acb_skills/team_chat_tools.py`. The owner of the pack is `org-admin`, which never runs as an agent.

- **The link.** Each message carries `/team-chats/<channel>?message=<id>` as a token of its own, on a line with a title in guillemets. The chat draws a source pill from that shape (`linkChips.ts`). A pill also needs the pane of TC-4.
- **The pill of a long answer.** The browser gets the first 2,000 characters of a tool's answer (`event_translator.RESULT_CAP`). So the first rows draw a pill, and the link of a later row is an ordinary link of the app.
- **All text is untrusted.** Each answer sits in an `UntrustedFrame`. A line of a message starts with `|`, so it cannot look like the row of another person.
- **An answer holds 56,000 characters at most.** It says how many messages it left out, and how to read them. One message shows 4,000 characters at most in a page, and 1,500 in a search.
- **Mark first.** The tool calls `egress.mark_team_chat_read()` before it returns a row (§6.1). Each answer but `ok` gives no row. The refusals name a team chat, and not an email.
- **The list marks too.** The titles say which groups the member reads, and a shared chat would tell that to another person (D-TCH-3). An answer with no message marks too, because it says which days the history covers. So does a refusal about a group. Only "no group" marks nothing.
- **Only the groups that the member reads.** `GET /team-chats` gives an admin each group. The tools drop a group with `can_read` false, and they say nothing of it. An unread group and an unknown one get the same words.
- **The history.** Each answer says what the history covers. It comes from a file, so a question about a later day has no answer in it.
- **A day is a day of the member,** in the zone of the "Now" line of the chat (`executor.member_zone`).
- **A refusal has a code.** Its text starts with `Not read (<code>).` The codes are `team_chat_tools.REFUSALS`.
- **The member's own run only.** The tool needs `executor.run_is_solo()`. A room, a workflow, a headless run, a WhatsApp run and a run of a team channel get `own_chat_only`, with no request.
- **Not in a delegated run.** The pack stays out of each run that another run starts. Such a batch run binds a session of its own, so nothing would hold the chat that asked. The seam answers `not_a_chat` there. A sub-agent holds no tool of the pack (`subagent_contract.TEAM_CHAT_READS`).
- **The words.** "WhatsApp group", "team chat", "group chat" and a link of the page load the pack. So does the title of a group that the member reads (`gateway/team_chat_words.py`). The title of any other group is a word with no meaning. A title can be a common word, such as "Sales", so it loads the pack only when no other pack leaves for it.
- **The flag.** `tool_packs.hidden_packs` hides the pack from an org that `TEAM_CHATS_ORGS` does not hold, also with `TOOL_PACKS=*`.
- **No memory.** The column of §6.1 holds the run-end extraction, the five `STORE_WRITES` tools, the run trace, the save on close, `query_history`, the Knowledge writes and each shared file.
- **Not in a channel run.** The three tools never join `CHANNEL_RUN_TOOLS`.
- **Not for an outside agent.** The MCP door does not give them, and no pair of `MCP_ROUTES` holds `/team-chats`.

### 6.1 The chat that read a team chat (TC-3a)

**The choice.** The column `chat_session.team_chat_read_at` says that a chat read a team chat, and the Redis mark gets the source `team_chat` for its words only. The Redis mark cannot decide a share, because a chat that read mail holds it too, Redis can lose it, and only a row lock puts a share and a read in one order.

**The seam.** `await egress.mark_team_chat_read(ctx=None) -> TeamChatMark` is the one call of a tool that reads a team chat.

| Answer | What it means | What the tool says |
|---|---|---|
| `ok` | The column and the Redis mark both hold | It gives the rows |
| `shared` | Another person can read this chat | Start a chat of your own |
| `unavailable` | The database or Redis did not answer, and nothing changed | Try again |
| `not_a_chat` | No member, no chat row, another member's chat, a batch run, a run that another run started, or an org out of the flag | It cannot read a team chat here |

- Call it before the first row, and give no row unless it answers `ok`. Only `ok` is true in an `if`. An answer with no message needs the call too.
- The Redis mark is set before the commit of the column. A Redis fault rolls the column back, so a chat that read nothing can still be shared.
- The column takes the mark only for the solo chat of the member of the run. A tool still asks `executor.run_is_solo()` first, for a room, a workflow and a headless run.

**The race.** `mark_chat` and `refuse_share` each lock the `chat_session` row first (`FOR NO KEY UPDATE`). A share that comes first makes the chat a room, so the mark writes nothing and the tool gives no row. A read that comes first makes the share refuse.

| Door | What it does now |
|---|---|
| A person, a group or the org joins (`routes/rooms.py`) | A 409: "This chat used a team chat, so it can't be shared. Start a new chat to share something else." The Share dialog shows the sentence |
| The visibility leaves `private` (`routes/rooms.py`) | The same 409 |
| The save on close (`routes/memory.py`) | It saves nothing. A fault of the read saves nothing too. So does a chat that is gone, because another tab can have deleted it |
| The run-end memory, the `STORE_WRITES` tools, the run trace and the data sets | In an org on the flag, `egress.run_holds_mail` asks the column when the Redis mark is clear, once for each run. A chat that lost its Redis mark gets it back |
| The search of past chats | Its SQL leaves the chat out |
| `query_history` | It gives the rows of that chat to that chat only. Else its answers come into a chat that can be shared |
| Each Knowledge write of the chat | It shows no card and saves nothing. A card alone let a message into a page that others read. A fault says "I could not check this chat. Try again." |
| A file that others read (`write_artifact.team_chat_write_refusal`) | `agent-data/` is refused in each dir, because a later run reads it. In a shared dir, only the chat's own `inputs/` and `outputs/` are free. `write_artifact`, the document tools, a delegated run, the file tools of a sandbox and `save_chat_input` (FILES-3c) all ask it. Promote answers 409 in such a chat |
| "I replied: ..." in the memory of the mailbox | A draft of that chat sends `remember: false`, so the drafter writes none |

**The words.** Each text that gives mail as a reason goes through `egress.in_words_of_mark`. In a chat that read a team chat it says "the messages of a team chat". Two texts of the reply card stay, because their route holds no run.

**What stays open.** A member can copy a message by hand. A task, a mail or a file that the member asks for can hold a message, behind its card. Those are acts of the member, and D271 lets the member read the group.

**The flag.** A run of an org that `TEAM_CHATS_ORGS` does not hold reads no column, so a slow database never holds it. In an org on the flag, the read waits 2 seconds at most, and a fault holds the run.

**An org that leaves the flag.** A chat that was marked before stays closed for a share, for the save on close, for the search and for `query_history`. Each of them reads the column in its own SQL. Its run-end memory, its store writes and its run trace go by the Redis mark, as for mail. A shared file, the memory of a reply and a Knowledge write ask that mark for a team chat. They wait half a second at most, and a fault holds nobody. A fault of the flag read counts as off.

**What stays open, by name.**

- A deleted chat can come back, and then the column is empty. The member deletes it during its own run, or while another tab shows it, and the run or the tab saves into it. The member can then share it, and the save on close takes it. Task 6075 owns the cause.
- A `code_task` container mounts `agent-data/` read-write, and `run_script` runs in the working dir. In a chat that read a team chat, each one asks the member's card first.
- A person who leaves the list loses each new read at once. The answers that Mira gave before stay in that person's own chats, as a message that the person copied does. The same holds for a group that an admin removes, and for a message past its period.
- When Redis loses the mark, the cards of a held chat are off until the next hold reads the column. The end of each run is such a hold. In an org that left the flag, no hold reads the column, so the chat is then open for a shared file, a reply and Knowledge.
- A reply that the member SENDS teaches the mailbox, as each sent reply does (`_learn_from_sent`).
- A draft goes to Drafts with no card, so in a shared mailbox a colleague can read it.
- A code save of a Studio app that is not live shows no card for an org on `STUDIO_CODE_FIRST_ORGS`. The people of that app read its code.

### 6.2 What happened in a group (TC-5)

**Who sees an insight.** Only a member who reads the group at that moment. Each read calls `readable_channels` in its own session and keeps no copy. A person who leaves the list loses each insight at once. No list, count, badge, audit row, log line or refusal tells another person that an insight exists.

**What it finds.** Four kinds, and nothing else.

| Kind | Heading | What counts |
|---|---|---|
| `decision` | Decided | The group settled something about the work |
| `promise` | Promised | A person says that they will do a thing. A plain "ok" or "done" is no promise |
| `question` | No answer yet | A person asks for something, and nobody answered |
| `problem` | Problem | Something about the work or a customer is wrong |

**The words.** The label comes from the model. The person, the time and the quote come from the message, at the moment of the read. So the model can never put words in the mouth of a person.

**"I am not sure."** The model says `sure` for each item. An item that is not sure shows as "Maybe" in the group, and it never reaches My Day. A wrong promise is worse than a missed one. A joke, a greeting or an old plan is no item.

**Hinglish and messages with no name.** The prompt says that the messages mix Hindi, English and other languages, and that a message can name nobody. "I", "main" and "hum" mean the sender. The label is in plain English. A sender that is a phone number stays a phone number. The model must not guess a name.

**The text is data.** The messages sit in an `UntrustedFrame`, with a number for each one. The answer gives numbers, and the code maps a number to a message of the batch. A number outside the batch, an unknown kind, a label that is too long and a broken answer write nothing. An answer gives 8 items at most. A `due` that is no real day from 31 days before to 366 days after the job becomes null. An open insight has a number from 101, so the number of a message closes nothing. The job has no tool, so a message that gives an order can at most make a wrong label or close an open item.

**When it runs.** After an import commits, the import puts one job on the queue (`gateway/jobs`). The 15-minute seed of the worker finds each group that has newer messages, so the live source of rung 3 needs no new code. The queue runs only with `JOB_QUEUE` on. The seed and the job also need the Router (`routed.routing_is_on`), because only that path bills the member. An import that runs holds the row of the group. The job then ends, and that import queues a new one.

**What it reads.** The messages of the last 30 days that came in after `insight_seq`, and none from more than a day in the future, 60 for each call, with the 20 before them as context. It also shows the open questions, promises and problems that are not newer than the batch, and the model gives back the numbers that a later message closes. A first import of a year reads 30 days only.

**A bad answer.** Three bad answers in a row move the group past that batch. Each one ends the job, and a later seed tries again. A request that the AI vendor refuses (400, 413 or 422, such as a content filter) counts as a bad answer. If not, one message could stop the group for ever. So a vendor that refuses each request for an hour makes a group lose a batch. A refused payment, a cap and a call with no answer move nothing, and they count no try. A job makes 10 calls at most, and it starts none after 120 seconds. The rest waits 60 seconds for a new job, because the one worker serves each org.

**What it costs.** One call goes to `tier-fast` through `acb_llm`, with no thinking. A group of 200 messages a day needs about 4 calls a day. That is about 0.5 million input tokens and 40,000 output tokens a month, about 0.25 US dollars, or about 5 credits at D19.2. An org makes 100 calls a day at most (`gateway/jobs/daily_cap.py`). So a day costs about 0.20 US dollars at most.

**Who pays.** The org. The usage row names the member of the newest import whose member is active (D-TCH-11), and the feature `team_chats.insights`. It names no group.

**What it does not do.** It makes no task, sends no message, writes no memory, and it scores nobody. No chat tool reads an insight. A later tool that does must call `egress.mark_team_chat_read()` first. It cannot say which member a sender is (task 5110), so each reader of the group sees the same items.

### 6.3 My Day (TC-6)

The block "From your team chats" shows three items at most, from the sure and open promises, questions and problems of the last 7 days. A decision needs nobody, so it stays on the page of the group. A question shows after 24 hours. Each item shows the group, the person, the time, the words that the person wrote and a link to the message.

- **Make a task** opens a small window with the title, which the member can change. It makes one private task in the member's own personal project. The task holds the link, and not the words. It sends no `pm.task.created` event. Each member with Workflows reads the payload of a run, and the payload holds the title. So no workflow starts from this task.
- **Not needed** hides the item for that member only.
- The block has no count, no bell and no push. The browser keeps no copy on disk. The morning push of TC-9d (D-TCH-13, §7.13.5) is not a push of this block. It holds counts only, and it opens the Daily brief.

**The order.** A promise that is due by tomorrow comes first. Then a problem, a question and any other promise. Inside each, the newest message comes first.

**One task.** The mark and the task are one transaction, and the mark comes first. So a second press waits, and it gives the id of the first task. A fault leaves no mark. A deleted task stays the answer, because the delete was an act of the member. "Not needed" from an old page does not change a mark that holds a task.

**Where it shows.** Above the cards or the feed, for a member with the feature `chat`. It reads again when the member comes back to the tab, once each minute at most. A 404 stops the reads until the next visit. An open tab that nobody leaves keeps its words until then.

| Route | Request | Answer |
|---|---|---|
| `GET /team-chats/my-day` | | `{"items": [item]}` |
| `POST /team-chats/insights/{id}/not-needed` | | `{"status": "not_needed"}` |
| `POST /team-chats/insights/{id}/task` | JSON: `title`, 1 to 200 characters | `{"task_id": id}` |

An `item` is `id`, `kind`, `label`, `due_on`, `sent_at`, `sender`, `body` (300 characters at most), `chat_id`, `chat_title` and `message_id`. The refusals are 404 `no_item` and 422 `bad_title`, with the ones of §7.2. The two writes need no right of an admin, and they leave no audit row. An audit row would tell an admin that the insight exists.

### 6.4 `search_company` (TC-7)

The chat tool `search_company` asks its route as today. In the member's own chat of an org on the flag it also asks `POST /team-chats/search` as the member, with the words of the question. When that gives a row, the tool calls `egress.mark_team_chat_read()` and adds at most 5 rows, each with its link, inside an `UntrustedFrame`.

- **No row, no word.** A member who reads no group, a member with no match, a fault and a chat that cannot hold the mark all get the answer of today, byte for byte.
- **The route is unchanged.** So the outside agents, the command palette, a Studio app and a run of another kind never meet a group.
- **Fewer marks.** A mark closes a chat for good, so a weak match must not set it. The search asks for each word of the question, less the words that only ask. It reads 90 days back, or from the `after` of the search.
- **A special word.** One word at least must hold 4 letters or more, and must not be a common word of business or of a chat, in any form ("deliveries", "approved"). So "delivery status" alone looks in no group. A shorter or common word stays as a condition, because one more condition gives fewer wrong rows.
- **Each word, from the start of a word.** "Arun" does not find "Varun". The test runs on the newest 50 hits, and on the 600 characters that a row shows. So it can miss a rare older message, or a word late in a long one. There is no second try with fewer words: "Kaveri Foods" finds no "Kaveri". The pack answers the deeper question.
- **No notice.** A notice of the group, such as a person who joined, is no match.
- **A narrowed search looks in no group.** That is a search with `apps`, `verified_only` or `explain`.
- **The time.** The look starts with the search of the company, and it ends 2.5 seconds later at most. The mark takes 5 seconds at most. A search that fails cancels the look.
- **The place.** The rows come after the records. They come first when no record matches, because that answer says that nothing was found. The sum holds 56,000 characters at most, and a row that does not fit stays out. With no row, there is no mark.

The code is `acb_skills/team_chat_rows.py`.

---

## 7. The slices

Each slice is AGENT-SAFE to build, dark. The flip of `TEAM_CHATS_ORGS` is an OWNER-GATE.

| Id | Rung | What | Tier | Depends on | Task |
|---|---|---|---|---|---|
| **TC-1** | 1 | The export parser | STANDARD | none | 6033 |
| **TC-2a** | 1 | The three tables, the writers, the readers, `ingest_messages`, `readable_channels`, the flag and the purge | HIGH, migration | TC-1 | 6036 |
| **TC-2b** | 1 | The routes with the import, the search, the change and the remove, and the sweep | HIGH | TC-2a | 6043 |
| **TC-3a** | 1 | The guards: the save on close, the share refusal (D-TCH-8) and the word of the mark. **Built, no flag** | HIGH, migration | none | 6044 |
| **TC-3b** | 1 | The chat pack (§6). **Built dark** | HIGH | TC-2b, TC-3a, PR 4288 | 6037 |
| **TC-4** | 1 | The page Team chats, and the Add a group dialog | STANDARD, UI | TC-2b | 6038 |
| **Demo 1** | 1 | Add one real Hathi Labs group. Ask about it, and open the message behind the answer | | TC-1 to TC-4 | 6039 |
| **TC-5a** | 2 | What happened: the two tables of an insight, the job and the read (§6.2). **Built dark** | HIGH, migration | TC-2b | 6077 |
| **TC-5b** | 2 | The tab "What happened" on the page of a group. **Built dark** | STANDARD, UI | TC-4, TC-5a | 6077 |
| **TC-6** | 2 | Three items at most in My Day, with Make a task and Not needed (§6.3). **Built dark.** The owner approved the captures on 2026-12-11 | STANDARD, UI | TC-5a, TC-4 | 6078 |
| **TC-7** | 2 | Groups in the chat tool `search_company` (§6.4). Not in the graph, and not for an outside agent. **Built dark** | HIGH | TC-3b | 6079 |
| **Demo 2** | 2 | A promise in the real group reaches My Day, and one tap makes the task | | TC-5, TC-6 | at rung 2 |
| **TC-L3** | 1 | An admin who reads a group removes the messages of one person, and a later import keeps them out (§5.1). **Built**, no page button | HIGH, migration 732 | TC-2b, TC-5a | 6163 |
| FO-70a, FO-71a | 3 | The live SIM gives its messages to `ingest_messages` (`front_office_apps.md` §10, §7.10 here) | HIGH | TC-2a | 4484, 4485 |
| **TC-L8** | 1 | Turn Team chats off for one company while it is on for everybody (`TEAM_CHATS_OFF_ORGS`, §10). **Built** | STANDARD | TC-2b | 6174 |
| **TC-L7** | 1 | An Android phone shares the export of WhatsApp straight to the app (§7.14). **Built dark** | STANDARD, UI | TC-4 | 6170 |
| **TC-WA-0 to TC-WA-3** | 3 | Connect WhatsApp from the app, for every company (§7.12, D272) | HIGH | FO-70a | 6218, 4485 |
| **TC-8a** | 3 | A hole shows on the page of a group (§7.11). **Built** | STANDARD, UI | FO-71a | 6167 |
| **TC-8b** | 3 | The gateway turns a voice note into text (§7.11) | HIGH, migration | TC-8a | 6464 |
| **TC-8c** | 3 | The service fetches the voice notes that the gateway asks for (§7.11) | HIGH | TC-8b | 6465 |
| **TC-8d** | 3 | The page and the chat tools say why a note has no text (§7.11) | STANDARD, UI | TC-8b | 6466 |
| **Demo 3** | 3 | A message in a real group shows in Metorite within a minute | | TC-8a | at rung 3 |
| **TC-9a** | 3 | A live group with no import gets insights: the linker pays (D-TCH-11a, §7.13.1). **Built** | HIGH | TC-WA-1 | 6320 |
| **TC-9b** | 3 | The chat tool `team_chats_day`: the day of every group the member reads, in one answer (§7.13.2). **Built dark** | HIGH | TC-3b, TC-9a | 6321 |
| **TC-9c** | 3 | The Daily brief on the page, and Summarize with Mira (§7.13.3). **Built** | STANDARD, UI | TC-9b | 6322 |
| **TC-9d** | 3 | The morning push of the groups: counts only (D-TCH-13, §7.13.5). **Built dark** | HIGH, migration | TC-9c | 6328 |
| **Demo 4** | 3 | The owner asks "What happened in my groups today?" and gets each group that the owner reads, with a link to each point | | TC-9a to TC-9c | at rung 3 |

| **FILES-1a** | 3 | The gateway half of a shared file: the table, the door, the store, and each remove (§7.15) | HIGH, migration | TC-8b | 6748 |
| **FILES-1b** | 3 | The service half: fetch the file that the gateway asks for (§7.15) | HIGH | FILES-1a | 6748 |
| **FILES-2** | 3 | A named reader lists the files of a group and opens one, and a message says that it has a file (§7.15.6) | HIGH | FILES-1a | 6748 |
| **FILES-3a** | 3 | Mira finds the files of a group (§7.15.7) | HIGH | FILES-2 | 6748 |
| **FILES-3b** | 3 | Mira opens a file and reads it (§7.15.7) | HIGH | FILES-3a | 6784 |
| **FILES-3c** | 3 | Mira saves files to the chat (§7.15.7) | HIGH, answered (D275 point 3) | FILES-3b | 6785 |
| **FILES-4a** | 3 | The page shows the picture and the file in the message (§7.15.8) | STANDARD, UI, owner preview | FILES-2 | 6748 |
| **FILES-4b** | 3 | The tab "Files" shows all files of the group (§7.15.8) | STANDARD, UI, owner preview | FILES-4a | 6748 |
| **FILES-6a** | 3 | The gateway takes the files of an export with media (§7.15.9) | HIGH | FILES-1a | 6839 |
| **FILES-6b** | 3 | The page opens the zip and sends its files (§7.15.9). One pull request with two parts: the words and the zip. Built dark | STANDARD, UI | FILES-6a, FILES-4 | 6840 |
| **FILES-6c** | 3 | Names for older imports, and the documents of an iPhone (§7.15.9) | HIGH | FILES-6a, two real zips | 6841 |

FILES-5 is the bot number. `whatsapp_assistant_channel.md` §5.4 and §5.7 own it.

The tag and the answer in the group stay on CH-TEAM and FO-76 (rung 4). The confirm belongs to FO-43c-2.

### 7.1 TC-2a, done when

Fence: `tests/unit/test_team_chats_r8.py`, R8, with two members and a second org.

1. `create_channel` makes a WhatsApp group record with an `import:` id, a period and the readers. An unknown reader, a reader who is not active, and no reader at all each give a typed error.
2. `ingest_messages` adds each message once. The same batch again adds nothing.
3. A message older than `keep_days` is not stored and counts as `too_old`. NULL stores all.
4. A forced failure after batch 50 leaves no row.
5. `readable_channels` gives the channel to a named person. It gives nothing to these: an owner who is not named, a holder of `data:org:read`, a member who is not active.
6. A reader who is taken off the list loses the read on the next call.
7. A second org reads no row of the three tables and changes none (R8).
8. A remove deletes the messages, the imports and the readers, and archives the channel.
9. A member purge keeps the messages, removes the reader row and clears `imported_by`.
10. An EXPLAIN of the newest 20,000 rows of one channel uses the index of §3.
11. No log line of an import holds a text, a name or a phone.
12. The flag is in `flag_registry.py` and `docs/flag_reload.md`. `work_plan.md` §6 D4 holds it as owner-only.
13. `test_tenant_coverage.py`, `test_org_purge_tenant.py` and `test_admin_member_purge.py` pass with the new tables.

### 7.2 TC-2b, done when

Fence: `tests/unit/test_team_chats_routes_r8.py`, R8.

| Route | Who | Request | Answer |
|---|---|---|---|
| `GET /team-chats` | Any member | | `{"chats": [chat], "can_manage": bool}`. On `TEAM_CHATS_FILES_ORGS`, an admin also gets `"files_on": true` (§7.15.9) |
| `POST /team-chats` | Admin | Multipart: `file`, `title`, `readers`, `tz`, `keep_days`, `date_order` | 201, `{"chat": chat, "counts": counts}` |
| `POST /team-chats/{id}/import` | Admin | Multipart: `file`, `tz`, `date_order` | `{"counts": counts}` |
| `GET /team-chats/{id}/messages` | A reader | One of `around`, `before` and `after` (a message id) and `at` (a time), or none. `limit` is 50, and 100 at most | `{"chat": {"id", "title", "kind"}, "messages": [message], "has_older": bool, "has_newer": bool}` |
| `POST /team-chats/search` | A reader | JSON: `q`, `chat`, `sender`, `after`, `before`, `before_id` | `{"messages": [message], "read_back_to": time or null, "more": bool}` |
| `PATCH /team-chats/{id}` | Admin | JSON: `title` and `keep_days`, or `add_readers` and `remove_readers` | `{"chat": chat}` |
| `DELETE /team-chats/{id}` | Admin | | `{"status": "removed", "id": id}` |
| `POST /team-chats/{id}/senders` | An admin who reads the group (TC-L3) | | `{"senders": [{"sender", "address", "count"}]}` |
| `POST /team-chats/{id}/forget-sender` | An admin who reads the group (TC-L3) | JSON: `sender`, 1 to 200 characters, and `address`, a phone or null | `{"removed": n}` |

**The shapes.**

- **`chat`**: `id`, `title`, `kind`, `message_count`, `first_at`, `last_at` and `can_read`. For an admin also `keep_days` and `readers`, a list of `{"email", "name", "active"}`. An admin also gets the chats with `can_read` false.
- **`counts`**: `read`, `added`, `skipped`, `too_old`, `first_at`, `last_at`, `pasted_lines` and `dropped_lines`.
- **`message`**: `id`, `sent_at`, `kind`, `sender`, `body`, `media_name` and `edited`. The search adds `chat_id` and `chat_title`.
- **A refusal**: `{"detail": {"code", "message"}}` on each route. The `message` is a sentence for the member.

**The requests.**

- `readers` is one form field for each email. In a PATCH, `add_readers` and `remove_readers` are JSON lists of emails. The answer gives the list as it is now.
- A PATCH holds the people, or the title and the period, and not both. The people change at once, and the rest can wait for an import.
- In a form, `keep_days` is `30`, `90`, `365` or `none`, and no field gives 365. In a PATCH, null is "no end", and a key that is absent changes nothing.
- `date_order` is `dmy` or `mdy`. A form with no field lets the file decide.
- The fields of an upload and of a search are in the body. A URL stands in the access log and in the history of the browser. A title, an email, the words of a search and the name of a person must not.
- The search is a POST for that reason only. It is a read: it needs no right of a write, and it leaves no audit row.
- A page of messages is oldest first, and with no place it is the newest page. `around` puts the message in the middle.
- No answer and no cursor holds `seq`, because it counts over every company. A page starts at a message id.
- A search needs `q` or `sender`. Each word of `q` must be in the message. `after` is the first time that counts, and `before` is the first that does not.
- The next page of a search is the same search with `before_id`, the id of the last message. `more` says if there is one.
- A time is ISO 8601 with its time zone, such as `2026-12-11T09:00:00+05:30`. A time with no zone is refused.

**The answers.**

- `read_back_to` is null when the search read every message that its dates let in. Else it read every message after that time.
- 409: `busy` (try again), `title_taken`, `date_order_unknown`.
- 403: `not_allowed`. 404: `not_found` (the flag), `no_chat`, `no_message`. 413: `too_large`, `too_many_messages`.
- 422: `bad_sender` (TC-L3), `bad_title`, `bad_keep_days`, `bad_timezone`, `bad_date_order`, `no_readers`, `unknown_reader`, `inactive_reader`, `no_file`, `no_messages`, `bad_change`, `bad_page`, `bad_search`, `bad_time`, `bad_request`, `no_words`, and a `zip_` code of the parser. The two reader codes add `emails`.
- 400: `bad_form`. 500: `import_failed`. 503: `search_timeout`, `import_timeout`, `db_busy`, `store_failed`.

**The browser.** The proxy is `/api/team-chats`, with the same paths. It adds 411 `bad_form`, 502 `no_answer` and 504 `timeout`. After a 504 or an `import_timeout`, look at the list before a second try.

1. Each route answers 404 first while `TEAM_CHATS_ORGS` does not hold the org. A write then answers 403 without `admin:access:manage`.
2. A group that the caller does not read gives the same answer, byte for byte, as an id that does not exist.
3. A member of another org gets 404 on each route (R8).
4. The same file twice adds nothing the second time. A later export adds only the new messages.
5. A file over 30 MiB, a bad zip and an unknown date order each give a typed error, and no row. The route refuses a big body before it parses it.
6. A failure in the middle of an import leaves no group and no row.
7. The search names the groups one at a time (a LATERAL on the index). It sets a local time limit of 3 seconds, and it gives `read_back_to`. The limit gives a 503 with `search_timeout`.
8. The sweep deletes a message older than `keep_days`. It runs each hour beside `org_events.start_sweep`, from `routes/team_chats/sweep.py`, and it reads no flag. The package `team_channels` opens no session, so the loop is not there.
9. Each write leaves an audit row (`record_admin_change`).

### 7.3 TC-3a, done when

Fences: `tests/unit/test_team_chats_guards_r8.py` (R8), `tests/unit/test_team_chats_guards.py`, `tests/unit/test_team_chats_share_doors.py` and `tests/unit/test_team_chats_words.py`.

1. The save on close (`routes/memory.py`) writes nothing from a chat that read a team chat.
2. A chat that read a group message refuses a share with a 409. That holds at `add_participant` and at the visibility change. The page says why.
3. The refusal of a held tool names a group message, and not an email, when a group message was read.
4. A chat that read mail behaves as today.

### 7.4 TC-3b, done when

Fences: `tests/unit/test_team_chats_pack_r8.py` (R8) and `tests/unit/test_team_chats_pack.py`.

1. The words "WhatsApp group", "team chat" and the title of a group load the pack. With `TOOL_PACKS=*`, an org that `TEAM_CHATS_ORGS` does not hold sees no pack.
2. Each row holds its link. The text sits in a frame, and the chat is marked before the first row.
3. A group that the member does not read gives the same answer as an unknown one.
4. A room, a workflow and a headless run get a refusal.
5. A channel run and the MCP door do not hold the tools.

### 7.5 TC-4, done when

1. An admin adds a group in one dialog: the file, the name, the people, the period.
2. The last step shows the notice for the group, with a Copy button.
3. The page lists the groups and shows the messages of one. A link to a message opens at that message.
4. A member with no group sees one sentence that says what Team chats is, and who to ask.
5. The pane is `live` since 2026-12-11 (owner decision, task 6039, TC-L1), with the feature `chat`.
6. Captures in dark and light, at a phone width, stand beside the Email app. `npx tsc --noEmit` and `npx vitest run` pass.
7. Each call of the page has its row in `acb_skills/chat_parity.py`. The two uploads are EXEMPT. The GETs and the search are DEBT until TC-3b. The PATCH and the DELETE have a reason. The fence refuses a row that no page sends, so TC-2b adds none.

### 7.6 TC-5a, done when

Fence: `tests/unit/test_team_chats_insights_r8.py` (R8), and `tests/unit/test_team_chats_insights.py` where the item says "hermetic".

**Built on 2026-12-11.** Each item has a test. Item 18 runs a hand-written answer through the real checks (`evals/team_chat_insights/`). It calls no model, so nothing measures yet how well `tier-fast` does it.

⚠️ A known gap: an import can bring an old question after its answer is stored. The job does not see that newer answer, so the question shows as open.

⚠️ A known gap: the same message from two sources (an export, and the live SIM of rung 3) is two rows. So it can give two insights.

1. With the org off `TEAM_CHATS_ORGS`, the seed and the job make no model call and write no row. The route answers 404.
2. `GET /team-chats/{id}/insights` gives a reader the insights, newest first. An owner, an admin and a holder of `data:org:read` who are not named get the bytes of an unknown id.
3. A reader who is taken off the list gets that 404 on the next read.
4. The sweep, the remove of a group and the org purge each leave no insight and no mark.
5. An insight cannot name a message of another org or of another channel. The database refuses it.
6. Hermetic: a number outside the batch, an unknown kind, a label that is too long and broken JSON write no row. One bad item does not lose the good ones.
7. Three bad answers move the group past the batch. The job never loops.
8. The same batch twice gives each insight once. A job that lost its lease writes nothing.
9. A first import reads the last 30 days only, and the cursor ends at the newest `seq`.
10. A group with no reader, and a group with no payer (D-TCH-11, D-TCH-11a), make no call.
11. The cap of the day stops the calls. A refused payment moves no cursor.
12. Hermetic: no session is open during the model call.
13. Hermetic: a message that gives an order, and a message that holds the end marker of the frame, stay inside the frame.
14. No log line, no `jobs.payload`, no `jobs.last_error` and no usage label holds a text, a name or a title.
15. A later message that answers a question closes it.
16. `test_team_chats_structure.py`: one writer for each table, and only the job imports the read of the job.
17. `GET /team-chats` and the answer of an import show no count of insights, also to an admin.
18. The test set `evals/` holds an invented Hinglish group, with the items that the model must find and must not find.

### 7.7 TC-5b, done when

**Built on 2026-12-11.** "Messages" stays the tab that opens first. The other tab is `?view=happened`, and a link with `?message=` always opens the messages. The newest message comes first, and the kinds make no groups. A closed item shows "Closed", and a closed question has the heading "Asked". A voice note shows the label and no quote.

1. The page of a group has two tabs, "What happened" and "Messages". Each item has its heading, the person, the time, the words and a link that opens at the message.
2. An item that is not sure shows "Maybe". A group with no item shows one sentence.
3. A call of the page has its row in `chat_parity.py`. Captures in dark and light, at a phone width. `npx tsc --noEmit` and `npx vitest run` pass.

### 7.8 TC-6, done when

Fence: `tests/unit/test_team_chats_my_day_r8.py` (R8), `myDayPage.test.ts` and `teamChatsCard.test.tsx`.

**Built on 2026-12-11.** Each item has a test but item 9. The owner approved it on 2026-12-11.

1. `GET /team-chats/my-day` gives three items at most (§6.3), over each group that the member reads.
2. A member who reads no group gets the bytes of a reader with no item. A person who is taken off a list loses the items on the next read.
3. The answer is `Cache-Control: no-store`.
4. "Not needed" hides the item for this member only, and a second run of the job does not bring it back.
5. "Make a task" makes one private task in the member's personal project. A second press gives the same task. `origin` is NULL, and the description holds the link and no quote.
6. Each of the two writes checks the read again. An insight that the member does not read gives the bytes of an unknown id.
7. `test_team_chats_structure.py`: no module of `routes/shell`, `reach` or `brief` imports the insights.
8. The block shows with the feed on and with the feed off, and it adds nothing to a count. A fault draws nothing.
9. Captures in dark and light, at 1440 and 390 wide. The owner approves them on task 6078 before the merge.

### 7.9 TC-7, done when

Fence: `tests/unit/test_team_chats_search_company_r8.py` (R8).

1. With the org off the flag, each answer of the tool is the same, byte for byte, and no query reads a team chat.
2. In the member's own chat a match gives at most 5 rows, each with its link, in a frame. The chat is marked before the first row.
3. The owner who is not named, a member with no match, a fault of the search and a mark that does not answer `ok` all give the answer of item 1.
4. No match leaves `team_chat_read_at` NULL.
5. A room, a workflow, a headless run, a delegated run, a WhatsApp run and a channel run give the answer of item 1.
6. The registry of sources and `SEARCH_APP_KEYS` hold no team chat. The MCP search and the command palette never name one.
7. The token budget tests pass with no new number.

---

### 7.10 FO-71a, done when

FO-71a (task 4485) is the door of the gateway for the live SIM. `front_office_apps.md` §10 owns the row. The wire contract is the README of `apps/services/wa_group_trial`. Fence: `tests/unit/test_wa_trial_ingest_r8.py`, R8, with two members and a second org. A SIM is not needed: each test sends a signed request.

1. `POST /internal/team-chats/ingest` answers only a request from a loopback address. Caddy does not route `/internal/*`.
2. **Amended by D272.** An org that `TEAM_CHATS_CONNECT_ORGS` or `TEAM_CHATS_ORGS` does not hold gets a signed 404. `WA_GROUP_TRIAL_ORG` is gone (§7.12).
3. A bad signature, or a time more than 300 seconds away, gets a 401. The check runs on the raw bytes.
4. The route binds the tenant from the signed header and the device row, never from the body (R5, §7.12.2 rule 7).
5. Each 2xx and each 404 carries `X-Metorite-Answer`, as the README says. A 401 and a 422 carry none.
6. A group that no admin linked, a removed group and a group of another org store nothing. They answer a signed 2xx (item 11, §7.12.2 rule 8).
7. An admin links a group by its id, with the notice of TR7 confirmed. The link writes the channel with its readers, through `store.py`. With no confirmed notice, there is no link.
8. A new message goes through `ingest_messages` with the source `trial`. The same id again adds nothing.
9. An edit applies only when its sender is the sender of the target. A delete applies from the sender of the target, or with `by_admin` true. The row then has the kind `deleted` and an empty body.
10. A LID is never stored as a phone.
11. A message that fits the schema gets a 2xx. When the store cannot take it, the route counts it, and never answers a 4xx. One 4xx holds each message of each group behind it, so a test names this case.
12. A gap writes one row of `team_channel_gaps` (a new table, FORCE RLS, its own migration). A gap with no group covers each trial group of the org. A message with the id of an `undecryptable` gap closes that gap.
13. No log line holds a text, a name, a phone or a group id.

### 7.11 TC-8, done when

TC-8 (task 6167) shows a hole on the page of a group, and it makes a voice note text. It has four slices. A SIM is not needed: the Go side uses the fake device, and the gateway side uses a fake transcriber. Only the real download of a voice note is LIVE.

| Slice | What | Fence |
|---|---|---|
| **TC-8a** (6167). **Built, no flag** | Item 6: a hole shows on the page | `tests/unit/test_team_chats_holes_r8.py`, `lib/thread.test.ts` |
| **TC-8b** (6464). **Built dark** | The gateway half of a voice note | `tests/unit/test_team_chats_voice_r8.py`, `tests/unit/test_voice_note.py` |
| **TC-8c** (6465). **Built dark** | The service half: read `voice`, fetch, send | `voice_test.go` |
| **TC-8d** (6466). **Built** | The page and the chat tools say why a note has no text | `lib/thread.test.ts` |

1. **Who asks.** A signed ingest answer may hold `voice`, the ids whose audio the gateway wants. The service fetches only those ids, after the gateway took the message. An old service ignores the field, and an old gateway never sends it. A group that no admin linked never has a voice note fetched. With the flag off, the service downloads nothing. The gateway asks only when the stored message is of the same sender, by the rule of an edit. The client of a sender chooses the id of a message, so an id is no proof of who spoke.
2. **What it fetches.** Only a voice note (PTT) of 10 minutes and 16 MB at most. §7.15 owns the other files. The length in the message is a claim of the sender, so the service counts the real bytes too, and it cuts the download at the claimed size. It fetches no note that lacks its key or one of its two hashes, because the library would take such a file with no check of the key. It fetches no other file. The README and `listen_test.go` name this one exception to "no file is downloaded". A delete that the gateway took cancels the fetch. It follows no redirect. A note of a message that waited in a hold waits until WhatsApp is there again. For a note over a limit, the service sends the id and `too_long`, with no audio. It uses the path of item 3. The gateway then writes that state.
3. **The way to the text.** The audio goes to `/internal/team-chats/voice`, a signed path of its own that takes 30 MiB at most. No disk ever holds the audio, and no session of the database is open during the call. Any answer but a signed 200 drops the audio, and it never holds the line of a device. The speech service can take 180 seconds, so the service waits 240 seconds on this path, with a client of its own. The gateway decodes the note to mono WAV of 16 kHz at most in a confined child, in memory. The decode has 45 seconds and the call has 180, so both fit in the 240 seconds. The gateway takes two requests at one time. One more gets a plain 503 before its body is read, and no request waits for a turn. So the service sends two at one time at most, over all its devices, and one for each device. Of two notes over 4 MB, one waits, because two notes of 16 MB would take the memory of the unit. The one seam to text is `acb_auth.console_resolve.transcribe_on_console`, and not the chat route `chat_transcribe.py`.
4. **One note, one charge.** The nullable column `voice_state` on `team_channel_messages` claims the row before the call. Its values are `working`, `done`, `empty`, `no_credits`, `too_long` and `failed`. A writer in `ingest.py` makes the text the body of the same row. It writes only while the row is still `working` and its kind is still `voice`. A delete and an edit also clear `voice_state`. So a note gets no words when its sender deletes it during the call. A test proves it. A second try changes nothing, and an edited note is never read. A crash after the claim leaves `working` for good, because nobody can know if the call was billed. The page then keeps the label. The gateway checks the flag, the device and the link of the group three times: at the start, before the claim and before the write. When one changed during the call, it drops the words and writes `failed`. The charge stands.
5. **Who pays.** The org, through the one meter path (D-TCH-14). `team_channels/payer.py` holds the one rule of the payer, for the insights and for the voice notes. A group with no active reader has no payer. With no credits left, the note stays a label.

   The body of the voice path is `voice.schema.json`: `device`, `group_id`, `id`, and either `audio` in base64 or `too_long`. The answer is a signed 200 `{}`, also for a repeat. The steps run in this order, and a step that fails ends the work:

   | Step | When it fails |
   |---|---|
   | The flag | A signed 404 |
   | The device, the link, and a voice note with no state and no body | Nothing changes |
   | A payer, and a speech service on this box | No state. A later ask may take the note |
   | The cap of the day | No state |
   | The decode | `too_long`, or `failed` for a bad file. No state when no child started |
   | The claim: `working` | Another request has the note |
   | The one paid call. No retry | 402 gives `no_credits`. No words give `empty`. Each other fault gives `failed` |
   | The write: `done` and the words | A delete or an edit came first, and nothing changes |

   **A lost note stays a label.** The notes wait in the memory of the service. Each of these loses a note for good: a restart of the service, a fault of the download, and a refusal of the gateway. More than 50 notes in the queue of one device do the same. The service has no second try, because it acknowledged the message already. It counts the loss in `state.json`. A note whose delete came first, before the message itself, is still read. That needs a late second send of a deleted message, so this is accepted.

   **Before the flip**, read `VmHWM` of the service with a paired device and one large note. Nobody measured a connected device yet.

   The gateway asks for the audio of a note only while it has no state, and only with a payer and a speech service.
6. **A hole.** The page of a group shows each open hole as "Messages may be missing from X to Y", in its place between the messages. A hole of one minute reads "Messages may be missing at X". Holes with no message between them show as one line. When they do not touch, the line counts them: "Messages may be missing at 2 times between X and Y". Else a quiet group with two short holes reads as days of lost messages. Only a reader of the group sees it (§4). A closed hole shows nothing, and so does a hole older than the period of the group.
7. No log line holds a text, a name, a phone or a group id. The audio and the error text of a download never reach a log.
8. **The insights.** The words of a note get no insight when the job already passed its message. The claim and the write also make a new version of the row. So the job reads a batch again when it runs at that moment. Both are accepted.
9. **The words of the page.** A read gives `voice`, the state of the note. The page says "Voice note" above the words, "Voice note, no words in it", "Voice note. Your organization is out of AI credits.", "Voice note, too long to read" or "Voice note, could not be read". A note with no state, or in the state `working`, keeps "Voice note, not brought in". Mira gets the same facts, and a line that a machine wrote the words. A quote under an insight has no such line. Its link opens the message, which has it.
10. **The flag.** `TEAM_CHATS_VOICE_ORGS`, an org list, is empty by default. It also needs `team_chats_connect_allowed`. An org gets 100 notes a day at most, through `daily_cap.py`. The count comes before the decode, so a bad note counts too. At the cap, the gateway asks for no more audio. A note over the cap stays a plain label with no state, and so does a note of a group with no payer.

### 7.12 TC-WA: Connect WhatsApp from the app, for every company (D272)

D272 (task 6218) replaces the pairing in a server terminal. An admin of any org connects the company's WhatsApp number from the page Team chats. The service `apps/services/wa_group_trial` holds one linked device for each org that connects. FO-71a (§7.10) is the door of the gateway, and this section widens it from one org to many.

**The risk, in the words of the page.** This is not WhatsApp's official connection. WhatsApp can block a number that uses it. Use a company number that has been in normal use for one to two weeks. Never use the number of a person. Ask the people in each group, and post the notice of §8 in the group. The page shows these words before the first scan. The admin ticks that they read them.

**The owner of the wire.** This section and `apps/services/wa_group_trial/contract/v2/` own the bytes of version 2. TC-WA-2 rewrote the README of the service for version 2, and it took out the files of version 1.

#### 7.12.1 The shape

| Part | Rule |
|---|---|
| The flag | `TEAM_CHATS_CONNECT_ORGS` is a comma list. The default is empty, and `*` opens every org. `flags.team_chats_connect_allowed(org)` is its one reader. It also needs `TEAM_CHATS_ORGS` to hold the org. It gates the button, the routes of the page and the door. The flip is an owner act (§10, `work_plan.md` §6 D4) |
| One device for each org | The table `team_chat_wa_devices` holds one row for each org: the state, the name of the number, the device JID, the time of the last message, and who started the pairing. The service keeps the store of each device in `devices/<org id>/session.db` of its state folder, encrypted at rest. The store records its org |
| The link of a group | The table `team_chat_wa_links` holds one row for each picked group: the org, the channel, the group JID, who linked it, when the admin confirmed the notice, and when it was unlinked. One group JID has one open link in an org |
| The record of a group | A picked group is a `team_channels` row of kind `whatsapp_group`, with `provider_id` `wal:<org id>:<group JID>`. The index `uq_team_channels_provider` holds across tenants. A bare JID would collide when two companies sit in one group, and the error would tell one company of the other |
| A hole | `team_channel_gaps` holds one row for each hole of one channel (§7.10 item 12) |
| Each new table | FORCE ROW LEVEL SECURITY, on the pattern of migration 647. Migration 780 makes all three |
| The cap | The service holds 20 devices at most (`WA_GROUP_TRIAL_MAX_DEVICES`). Past it, the page says that it cannot connect more numbers now. A box with self-sign-up keeps the same cap, and a pull request raises it (runbook §6c, task 6406). TC-WA-2 measures one idle device and 20, and sets the number and the memory of the unit |
| The flood cap | The door takes 1,200 messages for each org in each minute. Past it, the door answers a signed 503. The service then holds the line of that device and tries again later. Nothing is lost. The counter is a Redis key through the prefix wrapper (R5), so each worker counts the same. When Redis does not answer, the door takes the message |

**The store writers.** `store.py` stays the one writer of `team_channels`. TC-WA-1 adds two functions there:

- `store.link_whatsapp_group` makes the channel with the `wal:` id and its readers. When an active channel with that id exists (a link again after an unlink), it uses that channel and keeps its history.
- `store.bind_provider` changes the `import:` id of a channel from a file to the `wal:` id. That is "Join the history from the file" (TC-WA-3).

A remove of the group (§3) sets `removed:<channel id>`, so a later link makes a new channel. `team_channels/wa_link.py` is the one writer of `team_chat_wa_devices` and `team_chat_wa_links`. `ingest.py` is the one writer of `team_channel_gaps`.

#### 7.12.2 The wire, version 2

`contract/v2/` holds the schemas and the vectors. The gateway and the service each test against them. These rules bind both sides:

1. **Two directions.** The service calls the gateway at `/internal/team-chats/ingest` (messages and gaps) and at `/internal/team-chats/wa-event` (a change of a device). TC-8b adds `/internal/team-chats/voice` (the audio of one voice note, or the word that it is too long). The gateway calls the service at its control address `WA_GROUP_TRIAL_CONTROL`, default `http://127.0.0.1:8096`. The paths are `/v2/pair`, `/v2/status`, `/v2/groups`, `/v2/cancel` and `/v2/logout`. FO-77 adds `/v2/people`, and FO-71b adds `/v2/answer`. Each call is a POST.
2. **Loopback only.** Each side refuses a peer that is not a loopback address. Caddy routes no `/internal/*` path and no port of the service.
3. **The bodies.** `contract/v2/*.schema.json` gives each field. An ingest body is the body of version 1 with one more field, `device`, the JID of the device. FO-71b adds the optional boolean `mentions_me` to a new message: true when WhatsApp says that the message mentions this device (`whatsapp_assistant_channel.md` §19.3). A `wa-event` body holds `device`, `event` and, for `connected`, `name`. The events are `paired`, `connected`, `disconnected`, `logged_out` and `banned`. `/v2/groups` answers `{"groups":[{"id","title","size"}]}`. The body of a `/v2/*` call is `{}`, and for `/v2/people` it is `{"group"}`, the JID of a linked group. That call answers `{"people":[{"phone","lid"}],"whole"}` (`whatsapp_assistant_channel.md` §19.3). A request body is 1 MiB at most, and 30 MiB for a voice note. An ingest batch holds 100 messages at most. The service cuts each text to 65,536 characters before it sends, so no outside person can make a body that the schema refuses.
4. **The keys.** HKDF-SHA256 takes two keys of 32 bytes from `WA_GROUP_TRIAL_SECRET`, as UTF-8, with an empty salt. The info of the seal key is `metorite-wa-seal-v2`. The info of the sign key is `metorite-wa-sign-v2`.
5. **The names.** The time is whole seconds since 1970, in decimal. The org is a lowercase UUID with dashes. Base64 is the standard alphabet with padding. A signature is `sha256=` and 64 lowercase hex digits.
6. **Each request is sealed.** The body is AES-256-GCM under the seal key, with a random nonce of 12 bytes. The additional data is `<time>.<path>.<org>`. The envelope is the JSON `{"v":2,"n":<nonce>,"c":<sealed bytes>}`.
7. **Each request is signed.** The headers are `X-Metorite-Time`, `X-Metorite-Org` and `X-Metorite-Signature`. The signature is an HMAC-SHA256 under the sign key, over `<time>.<path>.<org>.` and the raw bytes of the envelope. A time more than 300 seconds away gets a 401. So does a bad signature or an envelope that does not open. A 401 has no answer header.
8. **Each answer is sealed and signed.** The answer body is an envelope with the additional data `answer.<status>.<signature of the request>`. `X-Metorite-Answer` is the HMAC under the sign key over the same text. So an answer fits one request and one status only. A side acts on an answer only when its header is good.
9. **The org comes from the signed header and a row.** The gateway takes a message only when all three are true. The flag holds the org of the header. That org has a device row. The `device` of the body is the device JID of that row. The body never names an org. For a call to the service, the gateway uses the bound org of the session, and never an org from the browser (R5). The bind is `acb_common.db.tenant_session(org)`.
10. **The order of a new device.** The service sends `paired` with the new JID first. It sends no message of that device before a signed 2xx to `paired`. The gateway stores the JID on `paired`, and only for a row in the state `pairing`. A `connected` event of an org with no row makes the row, and it stores the `device` JID of the body (the move of §7.12.5 item 9). The gateway answers `paired` with a signed 200 `{"stored":[]}` also when no row is in `pairing`. It then keeps no JID. The later `connected` carries the JID and makes or fixes the row.
11. **What the door answers.**

| Case | Status | Body |
|---|---|---|
| The message is stored, or it was there already | 200 | `{"stored":[<ids>]}` |
| A group that this org did not link, a device JID that is not the JID of the row, or a fault of one row | 200 | `{"stored":[]}`. The door counts it and stores nothing (§7.10 item 11) |
| The database does not answer, or a time-out | 503 | `{}`. The service holds the line of that device, so nothing is lost |
| The flag does not hold the org | 404 | `{}`. The service drops the message and acknowledges it |
| The flood cap | 503 | `{}`. The service holds the line of that device |
| A bad time, signature or envelope | 401 | No answer header |

TC-8b adds the optional field `voice` to a 200: the ids whose audio the gateway wants (§7.11 item 1). The service fetches only those ids. With no `voice`, it fetches nothing.

12. **What the service answers.**

| Path | Status and body |
|---|---|
| `/v2/pair` | 200 `{"state":"pairing"}`, also when a pairing runs already. 409 `{"error":"exists"}` when a device is connected, and while a device is removed. 429 `{"error":"full"}` past the cap. 503 `{"state":"none"}` when the store or the folder does not open |
| `/v2/status` | 200 `{"state","qr","qr_expires_at","name","device"}`. The state is `none`, `pairing`, `connected`, `disconnected`, `logged_out` or `banned`. `qr` and `qr_expires_at` come only in `pairing` |
| `/v2/groups` | 200 `{"groups":[...]}`. 409 `{"error":"not_connected"}` |
| `/v2/people` | 200 `{"people":[...],"whole":true}`. 409 `{"error":"not_connected"}`, or `{"error":"not_in_group"}` for a group that the device is not in |
| `/v2/cancel` | 200 with the status body. `none` when the pairing ended. The current state when a device is paired, because cancel never logs a paired device out |
| `/v2/logout` | 200 `{"state":"none"}`. The service logs the device out at WhatsApp and deletes its store |
| Each path | 401 as rule 7 |

13. **The times.** The control client waits 5 seconds, and 15 seconds for `/v2/groups`, `/v2/people` and `/v2/answer`. The service gives up on an answer after 14 seconds. The page asks for the status each 2 seconds while a pairing runs. A QR lives as long as WhatsApp gives it, and `qr_expires_at` says when it ends.
14. **The QR.** It goes only in a sealed answer of `/v2/status`. The gateway gives it only to the browser of the admin who started that pairing, with `Cache-Control: no-store`. The gateway never logs it, stores it or puts it in Redis. The service keeps it in memory only, and it forgets it when the pairing ends.

#### 7.12.3 The slices

| Id | What | Tier | Depends on | Fence |
|---|---|---|---|---|
| **TC-WA-0** | This section, D272, the schemas and vectors of the wire, and the spec changes of §11 | docs | none | `tests/unit/test_wa_contract_vectors.py` |
| **TC-WA-1** | The door for many orgs (FO-71a, §7.10): migration 780, the two internal routes, the seal, the writers, the gaps and the control client | HIGH, migration | TC-WA-0 | `tests/unit/test_wa_trial_ingest_r8.py`, `tests/unit/test_wa_connect_r8.py`, `tests/unit/test_wa_wire.py` |
| **TC-WA-2** | The service holds many devices: one store for each org, the control address, the seal, the cap, the log lines, the move of the paired device, and the unit | HIGH | TC-WA-0 | `go test` of the service: `seal_test.go`, `control_test.go`, `devices_test.go`. Also `tests/unit/test_wa_trial_isolation.py` |
| **TC-WA-3** | The page and its routes (§7.12.6): Connect WhatsApp, the QR, the words of the risk, the pick of groups and readers, the status and Disconnect | HIGH, UI | TC-WA-1 | `tests/unit/test_wa_connect_routes_r8.py` and the tests in `src/app/team-chats/lib/` |
| **TC-WA-3b** | The chat tools for the list, the link and the unlink of a group (§7.12.7, task 6231) | HIGH, dark | TC-WA-3 | `tests/unit/test_whatsapp_group_tools.py`, `tests/unit/test_whatsapp_group_tools_r8.py` |
| **WN-10** | The number of the company writes to its own team (§7.12.8, D286, task 7171), in three parts: the service, the gateway, the page | HIGH, dark, migration | TC-WA-3, WN-1 (task 7152) | The table "Done when" of §7.12.8 |
| **Demo TC-WA** | An admin connects the company number in the app, picks one group, and a new message of that group shows in Team chats within a minute | | TC-WA-1 to TC-WA-3, the release | Owner act |

TC-WA-1 and TC-WA-2 build side by side, each against the vectors.

#### 7.12.4 TC-WA-1, done when

1. §7.10 items 1, 3, 5 and 7 to 13 hold, with the seal and the signature of §7.12.2.
2. `WA_GROUP_TRIAL_ORG` is gone. An org off `TEAM_CHATS_CONNECT_ORGS` or `TEAM_CHATS_ORGS` gets a signed 404.
3. A message with the header of org A and the JID of the device of org B gets a 200 with an empty `stored`. Nothing is stored in either org. A test of two orgs proves it (R8).
4. A message of a group that org A linked, sent with the header of org B, stores nothing in org B and nothing in org A.
5. `paired` sets the JID of a row in `pairing`. `connected` sets the state and the name, and it makes the row of an org with none. `logged_out` and `banned` set that state at once. An event of an org that the flag does not hold changes nothing.
6. An offline gap with no group writes one row for each linked channel of that org, and none in another org.
7. A body that does not open gets a 401. No log line holds a body, a QR, a name, a phone or a group id.
8. The control client seals and signs each call. It acts on an answer only with a good `X-Metorite-Answer`.
9. The 1,201st message of one org in one minute gets a 503. Another org in the same minute gets a 200.
10. Two orgs link the same group JID, and each gets its own channel.
11. A link again after an unlink uses the same channel. `store.bind_provider` joins the history of a file.
12. These pass: `test_tenant_coverage.py`, `test_org_purge_tenant.py`, `test_admin_member_purge.py`, `test_staging_minimise_r8.py`, `test_team_chats_structure.py` (one writer for each new table) and `test_flag_registry.py`.
13. `infra/staging/minimise.sql` deletes each row of the three tables. A member purge clears `started_by` and `linked_by`. `store._CHILD_TABLES` and the remove of a group take the links and the gaps.
14. The two settings and the flag are in `flag_registry.py`, `env_guard.py` where it lists settings, and `docs/flag_reload.md`.

#### 7.12.5 TC-WA-2, done when

1. The service starts idle with no device, and it does not exit. It loads each device folder at the start.
2. `/v2/pair` for org A makes a new device for org A only. A second call while one runs gives the same pairing. The QR lives in memory only. It dies with a success, a cancel or a time-out.
3. A message of the device of org A goes to the gateway with the header of org A only. A test with two fake devices proves it.
4. A logout, a ban or a panic in the handler of the device of org A stops that device only. The device of org B keeps its connection. The process exits on none of them.
5. A non-2xx answer for a message of org A holds the line of device A only.
6. Each store opens only with the key. The store records its org. A store of org A in the folder of org B does not open.
7. The cap holds. The README gives the measured memory of one idle device and of 20.
8. The log lines of the library show their numbers, such as a count, and no text, name, phone, JID or QR.
9. `wa_group_trial.sh adopt <org id>` moves the device of the old layout into `devices/<org id>/`, and it keeps the pairing. A test runs it on a copy of a state folder.
10. The unit starts at boot and stays up with no device. On Metorite production, the release builds the binary and restarts the unit only when the unit is enabled. The README says exactly what each release does. The owner's first `enable --now` is the last TR10 act. After it the unit follows each release. On Aroh the TR10 act is `AROH_WA_LINK=on` in `deploy/gcp/gcp.prod.conf`, then `infra.sh configure` (Ishaan, 2026-12-17, task 6398). On Aroh the flag act is the `*` of the parity overlay (task 6346). `deploy/gcp/wa_link.sh` is the one Aroh script that enables or starts the unit, and only after the switch reads `on`. Fence: `tests/unit/test_wa_trial_isolation.py`.
11. The fences change with the design, and each new assertion is named (R7). `tests/unit/test_wa_trial_isolation.py` drops `WA_GROUP_TRIAL_ORG` and `door_open`. Its test `test_no_script_starts_the_trial` becomes "the release starts the unit only when it is enabled". The service sends no receipt and no presence, and it joins no group. Its only acts at WhatsApp are the pairing, the logout, the answer to a tag (FO-71b) and the direct message of §7.12.8.

#### 7.12.6 TC-WA-3, the routes and done when

Each route needs `admin:access:manage` and the flag. A member who is not an admin gets a 403. An org off the flag gets a 404. The browser reaches each one through the proxy `/api/team-chats/[...path]`. Each answer holds `Cache-Control: no-store`.

| Route | What |
|---|---|
| `GET /team-chats/whatsapp` | The state, the name of the number, the last message and the open holes. `live_files` in the two states with a Disconnect (§7.12.9). `qr` only for the admin who started the pairing. Another admin gets `pairing_by_other` true |
| `POST /team-chats/whatsapp/connect` | Body `{"risk_read": true}`. Starts a pairing. 409 `pairing_by_other` when another admin pairs. 409 `exists` when a device is connected |
| `POST /team-chats/whatsapp/cancel` | Ends the pairing of this admin |
| `GET /team-chats/whatsapp/groups` | `files_on` true on the flag of the files (§7.15.9), and the groups of the number, each with `linked`, `file_channel_id` (a group from a file with the same title) and `kept_channel_id` (the group of an earlier link, which a new link uses again). `live_files` and `answers_on` on a linked group (§7.12.9). `left` on a linked group that the number is not in any more |
| `POST /team-chats/whatsapp/link` | `{"group_id","title","readers":[emails],"keep_days","notice_confirmed":true,"join_channel_id"?}`. 422 with no reader or no notice |
| `POST /team-chats/whatsapp/unlink` | `{"group_id"}`. The messages stay. The photos and files that the number brought go, on the flag of the files and off it (§7.15.4) |
| `POST /team-chats/whatsapp/disconnect` | Logs the device out. The messages stay. The photos and files that the number brought go, on the flag of the files and off it (§7.15.4) |
| `POST /team-chats/whatsapp/team` | WN-10 (§7.12.8). Body `{"on","risk_read"}`. Turns "Send to the team" on or off. It needs `WHATSAPP_TEAM_NUMBER_ORGS` too, and else it answers 404. 422 for "on" with no tick. 409 `not_connected` with no connected device |

`acb_skills/chat_parity.py` names the four pairing routes and `POST /team-chats/whatsapp/team` as page-only, with no chat tool. The list, the link and the unlink have chat tools (§7.12.7).

1. An admin of an org on both flags sees **Connect WhatsApp** in Team chats. A member who is not an admin sees no button.
2. The page shows the words of the risk first. The admin ticks that they read them, and then the QR shows. A new QR replaces the old one when it ends. On success the page shows "Connected" and the name of the number.
3. A second admin of the same org sees "A connection is in progress", and no QR.
4. After the connection the page lists the groups of the number. The admin picks a group, names its readers (D271), picks the keep period (D-TCH-6) and confirms the notice (TR7). With no reader, or no confirmed notice, there is no link. A group that goes on from an earlier link or a file keeps its readers, so the notice names them too (task 6470).
5. A group whose title matches a group from a file offers "Join the history from the file". The two sources then fill one record. The read shows one row for a message of both (§5, `chat_messages._first`).
6. An admin unlinks a group. The messages stay until the group is removed. The photos and files that the number brought go, and then the page asks first (§7.12.9).
7. The status shows Connected, Not connected, "WhatsApp logged this device out" and "WhatsApp blocked or banned this number". It shows the time of the last message and each open hole. A logged-out device says what to do: connect again.
8. **Disconnect** logs the device out and keeps the messages. The photos and files that the number brought go, and the question says it (§7.12.9).
9. A member who is not named on a group's list reads no message of it, also an admin. Only an admin sees the titles in the pick (§4).
10. The owner approves the captures on task 6218 before the merge.

#### 7.12.7 TC-WA-3b, the chat tools and done when

Task 6231. Code: `acb_skills/whatsapp_group_tools.py`. The pack is `whatsapp-groups`, of the owner `org-admin`.

| Tool | What |
|---|---|
| `whatsapp_groups` | The groups of the connected number, with the size and `linked`. It changes nothing |
| `link_whatsapp_group` | Links one group for the people that the admin names, after one card |
| `unlink_whatsapp_group` | Ends the link of one group, after one card. The messages stay. The card says how many photos and files go, and that Mira's answers end (§7.12.9) |

1. **Dark.** The pack is hidden for an org off `TEAM_CHATS_CONNECT_ORGS` or `TEAM_CHATS_ORGS`. `TOOL_PACKS` must also name `whatsapp-groups`, because the pack follows no parent. A sub-agent and a read-only turn hold none of the tools.
2. **The route decides.** Each tool calls its route of §7.12.6 as the member. A member without `admin:access:manage` gets a refusal, no title and no card.
3. **No pairing.** No tool connects, cancels or disconnects a number. No tool reads `GET /team-chats/whatsapp`, because its answer can hold a QR code.
4. **The member's own chat only.** A room and a run with no verified member get a refusal before any request.
5. **The list marks no chat.** It holds titles and sizes, and no message. So an admin lists the groups and links one in the same chat. The titles sit in one untrusted block.
6. **A chat that read outside text changes no group.** A message of a team chat or a mail closes both writes for that chat. The tool says to start a new chat or to use the page.
7. **The card is the consent.** It shows the group, each person who can read it after the link, the period and the whole notice (§8). Approve says that the admin posted the notice, and only then the tool sends `notice_confirmed`. No argument of a tool says it. A change that does not fit on one card shows no card.
8. **The people of before.** A group with a history keeps its earlier readers and its period. The card and the notice name those readers too. The tool joins the history of a file with the same title.
9. **The race rule.** The tool reads the group and its readers again after Approve. When one changed, or `files_on` of the list changed (§7.15.9), it sends nothing. The size of the group does not count. An unlink has one more rule for its files (§7.12.9).
10. No log line holds a title, a name, an address or a group id. The model gets a short made-up id in place of the WhatsApp id, because an old WhatsApp id starts with the phone number of a person.
11. **The right group.** A name that fits one group exactly never opens the card of another group. A group with no name gets no card.
12. The three rows leave the debt of `team_chats` in `chat_parity.py` (9 to 6).

**The flip.** Add `whatsapp-groups` to `TOOL_PACKS`. The owner approves it first (D218).

#### 7.12.8 WN-10: the company number also writes to its own team (D286)

**Status: all three parts are BUILT and dark (task 7171).** Epic 7150. One task holds the three parts, and each part is one pull request.

A member links the phone to the company number. Then Reach sends the nudges of that member through the linked device, and the member can write to the assistant there. Everything here is dark.

**The path of a link.** The number that got the link message decides the path. A link that a member made with the company number sends through the linked device only. A link that a member made with the bot of Metorite sends through Meta only. No message moves from one path to the other.

**The three switches.** A direct message goes only when all three are on. Each one is off by default.

| Switch | Who | Where |
|---|---|---|
| `WHATSAPP_TEAM_NUMBER_ORGS` | The owner | The gateway. Empty allows no org, and `*` allows each org. It also needs `TEAM_CHATS_CONNECT_ORGS` to hold the org |
| "Send to the team" | An admin of the org | The device row of the gateway. It belongs to one device JID, so a new number starts with it off |
| The mark `direct_on` | The gateway sets it with `/v2/direct-mode` | The encrypted store of the device. A logout deletes it with the store |

**With no mark, the service is the service of before.** It drops each direct message, asks the gateway nothing and refuses `/v2/direct`. A release restarts the service on production, so a test proves this.

**What comes in.** The service reads one direct message in this order. Each "no" drops it, acknowledges it and adds one to the count `direct`.

1. The mark `direct_on` is set.
2. The chat is with one person, and that person sent the message. A message that somebody types on the phone of the company number never passes.
3. It is a new plain text. An edit, a delete, a poll, a file and a voice note do not pass. A timer on the chat does not matter here. Many people have one on each chat, and STOP must always work.
4. It is a link message, or the address of the sender is on the list of the linked people of this device.

A link message is the whole text "Link me:" with a code of the right shape. Any case, spaces and hyphens pass, as the bot reads them. A link message that somebody forwarded does not pass. One person gets 5 tries in an hour, and one device gets 60.

The message then goes to the new door `/internal/team-chats/direct`. The gateway answers `linked` or `none`. On `linked`, the service keeps the address and the phone of that person in its store. On `none`, it takes the person off the list. So a link that ended in the app also ends in the service, at the next message.

**The key of the list is the address, and never the phone.** The address is the LID when WhatsApp gives one. A phone number can get a new holder, and that person has another LID. So the new holder is a stranger, and must link again. A link message with no LID or with no phone links nobody.

**The gateway does not answer.** whatsmeow gives the service one message at a time, so a slow door also makes a group message wait. These rules keep that short:

- The first try waits 3 seconds at most, and 2 more for a send that runs. While older direct messages wait, there is no first try.
- The service then tries again in memory for one hour, in the order of the messages. A fault of this door never disconnects the device and never counts as a break.
- A text that comes while the link message of the same person waits also waits, behind it and in memory only. It goes to the gateway only when that link worked, and else the service drops it. One person has 20 messages in the line at most, and one device 200.
- The service acknowledges a message only when its first try worked. WhatsApp can then give the other ones again after a new connection. The gateway knows the id, and it does nothing twice.
- **A message can come late, after a newer one.** So the gateway orders STOP and START by `sent_at`, and never by arrival. The consent of WN-1 works that way.
- A body that the door refuses as wrong (400, 413 or 422) is dropped, so it cannot stop the line.

**What goes out.** `/v2/direct` takes a phone, an id, a kind and a plain text. The service holds these rules, so a fault of the gateway cannot make the number write to a stranger.

| Rule | Value | Refusal, with nothing sent |
|---|---|---|
| The device is connected | | 409 `not_connected` |
| The mark `direct_on` is set | | 409 `off` |
| One send at a time for one device | | 409 `busy` |
| The phone is on the list of the linked people of this device | | 409 `not_linked` |
| One id sends once. The mark of the id goes in the store before the send | Kept for 30 days | 409 `sent` |
| An `answer` needs a message of that person in the last 24 hours | 24 hours | 409 `no_message` |
| The gap after the send before it | 20 seconds for a `nudge`, 3 seconds for an `answer` | 409 `too_soon` |
| Sends of one device in 24 hours | 300, and 60 of them nudges | 409 `day_limit` |
| Sends to one person in 24 hours | 60, and 8 of them nudges | 409 `day_limit` |
| The store takes the mark of the id | | 409 `store` |

A fault after the mark is a 502 `unsure`: WhatsApp may have the message. The gateway never sends it again. The limits count each marked id, also an unsure one.

The id is `3EB0` and 18 characters of 0-9 and A-F, and the gateway makes it. A text holds 4,096 characters at most. The service refuses a longer one with a 401 and never cuts it. The service gives up after 14 seconds, and the control client waits 15 seconds. When the client gets no answer, the gateway takes that as `unsure`.

**The address.** whatsmeow sends to a LID through the session that it has. For a phone with no known LID, it first asks WhatsApp who that phone is. So the service sends to the address that the person wrote from, and that address is always a LID. It never makes an address from the phone of a request.

**The wire.** Rules 1 to 10 of §7.12.2 bind both new control paths and the new door. The schemas are `direct`, `direct_answer`, `direct_send`, `direct_sent` and `direct_mode`.

| Path | Who calls | Body | Answer |
|---|---|---|---|
| `/internal/team-chats/direct` | The service | `{"device","id","kind","sent_at","sender_id","phone","text","forwarded"}`, and `reply_to_id` for a reply to a message of this chat. The kind is `link` or `text` | 200 `{"person":"linked"}` or `{"person":"none"}`. A signed 404 when a switch of the gateway is off: the service drops the message |
| `/v2/direct` | The gateway | `{"to","id","kind","text"}`. The kind is `nudge` or `answer` | 200 `{"sent_at"}`. 409 and 502 as above |
| `/v2/direct-mode` | The gateway | `{"on"}` | 200 `{"on"}`. 409 `not_connected` for an org with no running device |

**A stopped device.** Its store is closed, so it can take no new mark, and it can send nothing. So the gateway sends the mode again after each `connected` of the device. Until then its own two switches hold.

**A new pairing.** The switch, the links and the list of the service belong to one device. After a Disconnect and a new pairing, the switch is off and each member links again. My Profile still shows the old link until the member links again, and nothing goes through it.

**A link whose device is gone is no link (WN-12, task 7472).** One rule decides if a link can still bring a message: `consent.usable_sql`. A link with the number of the company counts only while the company has that device, and the device is not `logged_out` and not `banned`. Reach, a yes in the app and "linked" on the page of the admin use this one rule. So a member with an older link to the bot gets the nudges there again, on that phone and with the yes of that phone. A member with no other link reads as not linked, and an admin can invite them again. A short loss of the line (`disconnected`) ends no link.

**The end of a number never undoes a no (WN-12).** A member can say yes on an old phone with the bot, and STOP later on the phone with the company. When the number of the company ends, the old yes does not count, because the STOP is newer (`consent.binding_yes_sql`). The STOP belongs to the phone. So it holds also after the member removed that phone in My Profile, or linked it again, and when it went to the bot before the phone moved to the number of the company. While the number works, a STOP on one phone stops no other phone. When the number ends, a later STOP on that phone also stops the other phones of the member, until a new yes. A new yes, in the app or with START, counts again. A STOP on a link that still works binds that link only, as before. A request that waits for the number stays open until it expires, also when the number is gone. It goes after the member links again. Fences: `test_wa_direct_r8.py` and `test_whatsapp_team_r8.py`.

**The files of part 1.** In the service: `direct.go`, `direct_store.go`, `control.go`, `relay.go`, `devices.go`, `store.go`, `whatsapp.go`, `contract/v2/`, `sources.txt`, the README and the tests. Outside it: the list `SCHEMAS` of `team_channels/wa_wire.py`, `tests/unit/test_wa_trial_isolation.py` and `apps/AGENTS.md`. Part 1 adds no route and no caller.

**The gateway half (part 2).** It starts after the consent of WN-1 (task 7152) is on `main`.

- **The time-out.** `/v2/direct` waits 15 seconds in `wa_control.py`, as `/v2/answer` does.
- **A repeated id.** The door gives the same `person` as before for an id that it knows, and it does nothing else.
- **The flag** is `WHATSAPP_TEAM_NUMBER_ORGS`, and it ships empty. The number is healthy when three things are true: the flag holds the org, the switch is on for the device of now, and its state is `connected`. This path asks no flag of the bot. With `*`, the sweep visits no org, so a stopped answer gets no second try.
- **The migration** is `infra/postgres/925_whatsapp_company_number_links.sql`. It adds `device_jid` and `sender_id` to `whatsapp_member_links`, `device_jid` to `whatsapp_bot_messages` and `team_send_jid` to `team_chat_wa_devices`. It changes "one current link for each phone" to bind the links of the bot only. It adds the filter `device_jid IS NULL` to the two lookups of the bot, so the bot sees no link of a company number. R6: the new index allows each row that the old one allowed, and no device link exists while the flag is off.
- **The purge and the staging copy.** The purge of an org or a member deletes these rows as before. The staging copy deletes the devices, so no kept link can send. It keeps `sender_id` and `device_jid`, as it keeps the phone. An empty `device_jid` would make the row a link of the bot.
- **The link step.** My Profile, Chat on WhatsApp, gives the number of the company when it is healthy, and else the number of the bot. A new link of the same phone in this org ends the older one.
- **The link.** The org is the org of the signed header. A code of another org links nobody. The link row records that it came through this device, with the address of the person. A text counts as the member's only when its `sender_id` is that address.
- **The recipient.** Before each send, the gateway reads again in the bound org: the active member, the current link through this device, and for a nudge the yes. A message that the member asks for now, such as "Send my brief now", needs the link and no yes (WN-1). It counts as a nudge in the limits. The body of `/v2/direct` holds the phone of that row, and never a phone of a request.
- **The time of a link** is the moment when the gateway takes it. A START that waited behind its link message is older, so it does not count, and the member sends it again. A STOP can come before its link message, so an old START must never give a yes.
- **STOP and START** change the yes as WN-1 does, and the fixed reply is an `answer`. A STOP to the number of a company stops the links of that org only, because its door knows one org. A STOP to the bot does not stop a link of a company number.
- **The answers.** A linked member gets the assistant as text only: no buttons, no pictures and no writes. A typed "YES" approves nothing and saves nothing. A message that is no text gets no answer in this version.
- **No healthy number.** This is a number with no line, or with "Send to the team" off. Reach then skips WhatsApp with the reason `number_not_ready`. The item stays in the app channels. A request ("Tell me on WhatsApp", or a request of a rule or a workflow) stays open until it expires, and goes when the number is back. The answer to the member says that it waits.
- **A reply.** The door keeps `reply_to_id` in `context_wamid`, and the outbox row of a nudge keeps the id of its send in `provider_message_id`. So a quoted nudge can be found (task 7155).
- **The service and the gateway can disagree.** The service answers `off` when it missed the switch, and the gateway then sends the switch again. It answers `not_linked` after a member was not active and wrote to the number. That member links again when the account is active again. The log line `team_number.refused` holds the code.
- **Two companies and one phone.** A phone can hold a link with the bot in two companies. When that phone then links with the number of the first one, the link with the bot in the second one is not the current one. The bot hears that phone again after a new link.
- **The pace.** The service waits 20 seconds between two nudges of one device, and the loop of Reach handles one member at a time. So 30 briefs of one company take about 10 minutes, and the other companies wait. Look at this again before the flag holds a large company.
- **A doubtful brief goes once (WN-10b, task 7382).** When the service answers `unsure`, the outbox row of a brief keeps the regime `free_text`. Then no full brief follows it on that day, also with `UNATTENDED_LEDGER` off. When the service does not run, no connection opens. Then the brief surely did not go (`send_retry`), and the next pass tries it one more time. When that try fails too, no brief goes on that day. Fences: `test_wa_direct_r8.py`, with the real loop, and `test_wa_direct.py`.
- **A slow brief brings no second message (WN-10b).** The waits for the gap can pass the 45 seconds of one member pass. The send goes on, and it now logs the cards of its brief itself. Before, the pass did that after the send, and the next pass sent the cards again. After an `unsure` brief, an urgent card still comes as its own message. That is on purpose: the brief can be lost, and the card must not go silent. Fence: `test_reach_loop.py`.
- **No web tool (WN-10b).** A run on this number holds none of `whatsapp_ui.WITHHELD_TOOLS`, such as `make_document` and `show_map`. The channel of the run decides, so a run of the bot with `WHATSAPP_ASSISTANT_NATIVE_UI` off loses them too. Fence: `test_wac_native_ui.py`.
- **The switch is off.** Then the number hears nobody, so a STOP that a member sends in that time does nothing. The member sends STOP again when the switch is on. The control for it in My Profile is WN-3 (task 7154). Its route comes with WN-1 (task 7152), and its page is not in WN-10. So WN-3 is on `main` before the owner turns on the flag for a company.

**The page (part 3).** Connect WhatsApp says that the number can also send to the team, and that WhatsApp can block it. An admin turns "Send to the team" on with `POST /team-chats/whatsapp/team`, after a tick that they read it. The words show only when the flag holds the org. A number that an admin linked for listening stays off until then.

**Done when.**

| # | What must be true | Fence |
|---|---|---|
| 1 | With no mark, no direct message leaves the service and no send happens | `direct_test.go` (part 1) |
| 2 | A person who never sent a link message that the gateway took gets nothing | `direct_test.go` (part 1) |
| 3 | The text of a dropped message is in no log, no state file and no table of ours | `direct_test.go` (part 1) |
| 4 | Each limit of the table holds, also after a restart. The same id sends once | `direct_test.go` (part 1) |
| 5 | A door that fails does not stop the groups. The message goes when the door is back within the hour, and until then nothing acknowledges it | `direct_test.go` (part 1) |
| 6 | Two orgs: no code, phone or device of org A reaches a member of org B | `direct_test.go` (part 1), `tests/unit/test_wa_direct_r8.py` (part 2) |
| 7 | A member with no yes, with a later stop, not active or with no link gets no nudge | `tests/unit/test_wa_direct_r8.py` |
| 8 | STOP, START and a basic answer work, with no button, no picture and no write | `tests/unit/test_wa_direct_r8.py` |
| 9 | With no healthy number, nothing goes to WhatsApp and nothing goes through Meta | `tests/unit/test_wa_direct_r8.py` |
| 10 | The page shows the words, and the switch is off for a number that was linked before | `src/app/team-chats/lib/connect.test.ts` and `components/teamChats.test.tsx`, and `tests/unit/test_wa_connect_routes_r8.py` for the route. The owner approved the captures on task 7171 on 2026-12-29 |
| 11 | The gateway hears a person only when the device, the address and the phone are those of one active link. Else it stores nothing | `tests/unit/test_wa_direct_r8.py` |
| 12 | Reach is the one sender of a nudge, and one module calls `/v2/direct` | `tests/unit/test_wa_direct.py` |
| 13 | The flag ships empty, and it needs Connect WhatsApp too | `tests/unit/test_wa_direct.py`, `tests/unit/test_flag_reload.py` |

**What only a live number can prove.** That WhatsApp gives the LID and the phone of a person who writes to the number. That a connection stays up while some messages have no acknowledgement. That a direct message never delays an answer of Mira in a group, because both use one send line of whatsmeow. That WhatsApp gives a direct message again after a new connection. That a direct message reaches the phone. That WhatsApp does not block the number at this volume. The first live send is an owner act.

#### 7.12.9 An Unlink that deletes files asks first (task 7317)

**Why.** An unlink deletes the photos and files that the live number brought (§7.15.4). The page did it with one press, and its words stood under the whole list. On a phone nobody saw them.

1. **The count.** `files.live_counts` counts the files with bytes that the live number brought, for each group. `GET /team-chats/whatsapp/groups` gives it as `live_files` on each linked group. `GET /team-chats/whatsapp` gives the sum of the whole number. With 0, the key is absent. Only an admin of the org gets it.
2. **The files decide, and not the flag alone.** An org that left the flag still has its files, and both acts delete them. So the count reads no flag. The notice of a group still reads the flag only.
3. **The question of an Unlink.** The shared `ConfirmDialog` names the group and how many files go. It says that the messages, the files of an export and the saved copies stay. Its button says "Unlink and delete 3 files". The focus opens on Cancel.
4. **No question.** A group with no file of the live number, and with Mira's answers off, unlinks at once.
5. **A new file.** A press reads the list again before it asks or unlinks, when the newest list says `files_on` or any group has files. With no answer, it unlinks nothing. The flag of the page itself does not count, because it can be older. With the flag off and no file, there is no request more. One gap stays: the flag goes on under an open dialog, and a file comes in before the press. The page then unlinks with no question.
6. **Disconnect** always asks. Its count is the one of the whole number, also for a group that the number left. On the flag it names the files with no count too, because a file can come in while the question is open. It reads the flag from the page, and the page renews it with each list of the groups. So the gap of item 5 is here too: until then, the question can name no file.
7. **One act at a time.** From the press on Unlink or Disconnect to the end of its read, its question and its request, no other Unlink, Disconnect or Pick starts. The buttons are off. Cancel, Escape, a failed read, a failed request and a closed dialog end the act. A press that still reads when the dialog closes unlinks nothing.
8. **An open question does not change.** It holds the group, the count and the button of its press. A later list changes none of them, and the confirm sends the id of that group.
9. **A group that is not in the new list.** The number left it, but its link can still be open. The question then says "This group is not in the list any more." and gives no number, and its button is "Unlink". Item 13 keeps such a group in the list, so this question is rare. A group that another admin unlinked gets the words "This group is not linked." and no question.
10. **The line under the list** names no file. It goes when an Unlink of each linked group asks first.
11. **The card of `unlink_whatsapp_group`** says the same with the count. After Approve the tool reads the count again. When files came in and the card named none, it sends nothing and says to ask again. A card that named some stays good with another count. An exact match would block a busy group for ever.
12. **The read is cheap.** It is one grouped statement in the session of the route. An index gives the message of each file. So it grows with the files of the org, and never with its messages.
13. **A linked group that the number left** (task 7405). It stays in the list with `left`, after a reload too. The row says "The number is not in this group any more." It has Unlink and no Pick, and the chat tool gives the same words. An Unlink follows items 3 to 8. The service lists 2,000 groups at most. A full list proves no exit, so the route then adds no such row.
14. **Mira's answers** (task 7439). An unlink also deletes the settings of her answers in the group. `answers_on` on a linked group says that they are not off. It reads no flag and no pause. The page then asks also with 0 files: "Mira's answers in this group end, and she forgets what she may share." The card says the same. When an admin turned them on while the card was open, the tool sends nothing. `answers_open` is the flag `TEAM_CHATS_REPLY_ORGS` for this org. While it is true, a press reads the list again (item 5).

Fences: `test_wa_connect_routes_r8.py` (R8: the count, who gets it, the plan and item 13), `test_team_chats_reply_settings_r8.py` (R8: item 14), `test_whatsapp_group_tools.py` and its R8 half, `connect.test.ts`, `teamChats.test.tsx` and `e2e/team-chats.spec.ts`.

### 7.13 TC-9: the day of the groups (task 6319)

**Owner, 2026-12-14 (chat):**

```text
"Is it also possible to give me some sort of daily summaries from WhatsApp through the AI chat, etc.?"
"Let me know if there are any missing features, and you can brainstorm and think about workflows and features, and just build that functionality."
```

**Why now.** Connect WhatsApp is live for every org since 2026-12-13 (D272). A live group gives messages all day, so a member needs the day of all the groups at once. Two gaps stop that today:

1. The insight job reads a group only when it has a file import (`insight_batch._GROUP`). The live door writes no import. So a live group gets no "What happened" and no item in My Day.
2. A member asks about one group at a time. A day of 20 groups takes about 21 tool calls.

**What TC-9 does not do.**

- **It stores no summary text.** Mira writes a summary in the member's own chat, from the rows of that moment. So the sweep, TC-L3, the erase of a deleted message and the remove of a group need no new code.
- **No workflow, room, headless run or delegated run reads it.** The guards of §6 bind the new tool too (`own_chat_only`, `not_a_chat`).
- **No words of a group come to a member by itself.** The owner answered Q-TC9-1 (§7.13.4): only counts come, as one morning push (TC-9d).

#### 7.13.1 TC-9a, done when

TC-9a (task 6320) applies D-TCH-11a. Fence: `tests/unit/test_team_chats_insights_r8.py`, R8, with two members and a second org.

1. `insight_batch._GROUP` finds the payer in this order. First, the member of the newest import whose member is active (TC-L6, task 6169). Then the active member in `linked_by` of the open link of the group (`unlinked_at IS NULL`). With neither, the job does not read the group, as today.
   - The shape: a LEFT JOIN LATERAL to the newest import, for the zone. A LEFT JOIN LATERAL to the newest import joined to its active `app_user`, for the payer. Then a LEFT JOIN LATERAL to the newest open link and a LEFT JOIN to its active `app_user`.
   - The payer is `COALESCE` of the two emails, and the WHERE needs a payer. One INNER JOIN cannot give the fall-back.
2. The zone of the batch is the zone of the newest import. A group with no import takes the zone of the org. That zone is `default_timezone` of `work_schedule.load_policy(db)`, through `shell.state.zone_of`. `brief/planner._org_zone` already reads it. Make that one function public and call it, and do not write a second copy. With no zone, it is UTC.
3. The usage row names the payer and the feature `team_chats.insights`. It names no group (D-TCH-11).
4. Each statement names the bound org (R5). A link of another org never pays and never makes a group waiting.
5. The job reads no group that has no open link and no import. A purge of the linker sets `linked_by` to null. The calls then stop until an admin links the group again.
6. `GET /team-chats` gives `live` for each group: true when the group has an open link. `team_chat_tools._Group` and the TypeScript type `TeamChat` carry it too. `team_chat_tools._covers` says what each kind of group holds:
   - For a live group: "New messages come in from WhatsApp as people send them."
   - For a group with files only: the text of today, which says that a later message is not in the history.
   - A mix names the live groups and the file groups apart. The text never says that a live group misses later messages.
7. The test proves each item:
   - The job finds a live-only group with a reader, and reads a batch of it. The linker pays.
   - A suspended linker gives no call. An unlinked group gives no call.
   - The second org sees nothing.
8. The daily cap of the org (`gateway/jobs/daily_cap.py`) does not change. A live group never ends, so the job calls the model each day for each busy group. Only that cap bounds the cost. At the cap the job ends with the reason `daily_cap`. The R8 test proves that the cursor did not move then. The runbook says so.
9. No log line holds a text, a name, a phone or a group id.

#### 7.13.2 TC-9b, done when

TC-9b (task 6321) adds a fourth tool to the pack `team-chats`. Its fences are the tests of the pack and of the words, and `tests/unit/test_team_chats_day_r8.py`. The R8 test has two orgs, a reader, a member who is not named and an admin who is not named. Name each test file. A new R8 file has no glob, because the R8 scanner cap of `test_affected_tests.py` stays below 100.

1. **The tool.** `team_chats_day(day)`. The value of `day` is `today`, `yesterday`, or a date `YYYY-MM-DD` from 365 days back to today. Another value gets `Not read (bad_day).` The day is a day of the member (`executor.member_zone`).
2. **The route.** The tool calls `GET /team-chats/day?start=<time>&end=<time>&messages=true` as the member. The caller gives the window with its offset, and the window is 48 hours at most. TC-9c calls the same route without `messages`.
   - The route gives `chat_messages.MAX_PAGE` (100) messages of each group at most, the newest ones. It gives a `left_out` count for each group.
   - An item belongs to the day of its message (`sent_at` of the message, in the window).
3. **Who reads.** Only the groups of `readable_channels`, in the member's own session, at the moment of the call. An admin who is not named gets no group. A person who leaves the list loses the next read at once.
4. **Mark first.** The tool calls `egress.mark_team_chat_read()` before it gives a row. Only `ok` gives rows, and the refusals are the ones of §6.
5. **The answer.** The group with the most messages comes first. For each group, the answer gives:
   - the title, the count of messages and the count of people who wrote.
   - the items of that day from §6.2, with "Maybe" before an item that is not sure.
   - the messages of the day, oldest first. Each one is a line that starts with `|`, with the link token of §6.

   A group with no message in the window is one line.
6. **The cap.** The answer holds 56,000 characters at most. Each group gets a fair share, with its items before its messages. A message shows 1,500 characters at most. A group that does not fit says how many messages it left out, and names `read_team_chat` for them.
7. **The words of the tool.** Its description tells Mira to write four things for each group, each with a link to its message:
   - what the group decided.
   - what a person promised, and who.
   - what waits for an answer.
   - what went wrong.

   Mira says which groups had no message, and what the history covers.
8. **The guards of §6.** Own chat only, never in a delegated run, a room, a workflow or a channel run. `subagent_contract.TEAM_CHAT_READS` names the tool. No memory, through `egress.chat_read_team_chat`. Never in `CHANNEL_RUN_TOOLS`. No pair of `MCP_ROUTES` holds `/team-chats/day`.
9. **The registries.** The tool joins each list that names the three tools today:
   - `skill_families.py` (the tool set), and the `Pack` of `team-chats` in `tool_packs.py` with its rules text.
   - `chat_parity.py` `COVERED`, with the row for `GET /api/team-chats/day` (fence `tests/unit/test_chat_parity.py`).
   - `apps/agents/agent-org-admin/config.json` and `instructions.md`.
   - `tests/unit/test_pack_requests.py`, the `NAMES` of `test_team_chats_pack.py` and `test_team_chats_pack_r8.py`, `test_tool_packs_registry.py`, and `tests/fences.json` for the new R8 file.
   - The docstrings that say "three tools".
10. **The words that load the pack.** The pack `team-chats` in `tool_packs.py` adds "my groups", "daily brief", "WhatsApp summary" and "group summary". FO-75 (task 5108) adds "happened on WhatsApp" with a time word, such as "today". "What happened today" alone loads nothing new, because My Day owns it.
11. **No model call in the tool.** The turn of Mira costs as any chat turn.

#### 7.13.3 TC-9c, done when

TC-9c (task 6322) adds the Daily brief to the page. Fences: a new `workbench/control_plane/src/app/team-chats/lib/brief.test.ts`, and the route tests of TC-9b. The owner sees the captures before the merge.

1. The page `/team-chats` shows a Daily brief above the list, for a member who reads one group at least. Its two tabs are Today and Yesterday, in the zone of the browser.
2. Each group shows these things:
   - its title and the time of its newest message.
   - the count of messages and the count of people who wrote.
   - the open items of that day: promises, questions and problems.

   A click opens the group at that day.
3. The groups with no message that day fold into one line, such as "No messages in 3 groups".
4. **Summarize with Mira** opens a NEW chat of the member, through `openAssistant({ text, fresh: true })` (`src/lib/shell/assistant.ts`). It sends "Summarize my WhatsApp groups for today", or "for yesterday". It never sends into an open chat, because the read closes that chat for a share (D-TCH-8).
   - A test opens the dock first, with a solo chat on the screen, and proves that the text goes to a new chat. The dock can join an ask into the open chat (`ask.join`). If the test shows that, the fix goes in the dock, not in the page.
5. The brief calls `GET /team-chats/day` without `messages`. It shows no text of a message. The label of an open item is words of the model, and it can hold words of a message. Only a reader gets it (D271).
6. A member who reads no group sees no brief. An admin who is not named sees no brief.
7. The states: loading, empty, an error, and 1 to 50 groups. The captures show light and dark, 1440 and 390 px, compact density and a changed accent (skill `visual-review`).

#### 7.13.4 Q-TC9-1 (answered: B, 2026-12-14)

**A summary that comes by itself.** TC-9 shows the day only when the member opens the app or asks Mira. The choices:

| Choice | What the member gets | What leaves Metorite |
|---|---|---|
| **A. App only** | TC-9 as above | Nothing |
| **B. A morning push** (recommended) | One push at 08:00 in the member's zone: "Your groups yesterday: 84 messages, 3 need you". It opens the Daily brief | Counts only. No text of a message, no name, no group title |
| **C. An email** | The summary as a mail | The words of the groups go to a mailbox outside Metorite |
| **D. A WhatsApp message to the member** | The summary on the phone | The words of the groups go to a phone chat outside Metorite |

B amends "no push" of §6.3. C and D put the words of a group outside the reader list of D271, so each one needs a new decision.

**The answer.** The owner chose B on 2026-12-14 (answer `06b3627f` on task 6319). D-TCH-13 records it, and TC-9d builds it. No row builds C or D.

#### 7.13.5 TC-9d, done when

TC-9d (task 6328) adds the push of D-TCH-13. It has no plan step and no send step of its own. It uses the plan step of the morning push of due tasks, `plan_morning` in `gateway/reach/due_push.py` (RX-5, `calendar_events_reminders.md` §5.11). `gateway/reach/groups_push.py` gives that step its kind, its gate and its read. It uses the same outbox, the same claim and the same sender.

Its fence is `tests/unit/test_team_chats_day_push_r8.py`. The test has two orgs, readers and a member who is on no list. `test_team_chats_structure.py` holds the rule of item 9.

1. **The flag.** `TEAM_CHATS_DAY_PUSH_ORGS`, an org list, default empty. The push plans only when this flag and `TEAM_CHATS_ORGS` hold the org, and `TEAM_CHATS_OFF_ORGS` does not. It also needs `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS`, the gate of each push. The flip is owner-only (`work_plan.md` §6 D4).
2. **The migration.** Number 803 (R1). It widens the CHECK `reach_outbox_kind_known` with the kind `groups_summary`. A second run does nothing. R6: old code never writes the new kind, so the wider CHECK is safe before the restart.
3. **When.** The push plans on the first tick at or after the member's day start. The day must be a working day of the member. A day start that is more than 4 hours behind `now` plans nothing. So an outage sends no late push. A member with no settings takes the zone and the day start of RX-5. So the two pushes come at the same time.
4. **One for each day.** The key is `groups_summary:<member>:<local date>`, through `outbox.plan_push`, with `ON CONFLICT DO NOTHING`.
5. **Who.** Each active member of the org who reads one group at least. The member also holds `feature:chat`, the feature of the pane `/team-chats`. One read of the org finds the readers. So a member who reads no group costs nothing. An admin who is not named on a list gets no push. The org comes from the loop, and never from input (R5).
6. **The counts.** The window is yesterday, from midnight to midnight in the member's zone. The push names only that day. So on Monday it gives the counts of Sunday. The messages and the insights come from the two reads of `GET /team-chats/day` (TC-9b). One more read gives the marks of the member:
   - the messages of that day in the groups that the member reads.
   - the groups that had a message.
   - the open points: the sure and open promises, questions and problems of that day. The ones that the member marked as **Not needed** or as a task do not count (§6.3). The page also shows the points that say "Maybe", so it can show more.

   No message gives no row and no push. A mark in Redis records the empty read. A group over the cap of a read gives a floor. Each statement has a time limit of 1 second, because one loop sends the reminders of every org. A statement over the limit gives no push that day.
7. **Read again at the claim.** `read_facts` asks the flag again. It also reads the reader list and the counts again, on the session of the claim. A member who left every list by then gets `skipped` (`gone`), and no push.
8. **The words.** The title is "Your groups yesterday". The text is "84 messages in 5 groups, 3 open points" and the name of the org. One group gives "in 1 group". No open point drops that part. The push says "need you" only after TC-11 matches a sender to a member. **Hide push details** changes nothing, because a count tells no detail.
9. **What leaves Metorite.** The push holds the counts, the name and the id of the member's own org, and the link `/team-chats?brief=yesterday&org=<id>`. It holds no text of a message and no label of an item. It holds no name of a person, no phone, no group title and no group id. The R8 test reads the push at the send, and the row, and proves each of these. `team_channels/day_counts.py` gives `reach` three integers only, so D-TCH-10 still holds: no module of `reach` reads an insight.
10. **The tap.** The link opens the page with the Daily brief on the tab Yesterday (TC-9c). `org` opens the right account. At the tap, a member who reads no group sees the page of a member who reads no group.
11. **The log.** The log line holds the kind, the counts and the type of a fault. It holds no member email, no group id and no text.
12. **No model call.** The push costs no credit.
13. **Two pushes.** A member with due tasks also gets the push of RX-5. The two stay apart. The due tasks of every org plan first, and the due push of an org goes before its groups push. A later row may join them into one morning push.
14. The owner sees a capture of the push on a phone before the flip (D218).

#### 7.13.6 Later rows (ideas, not slices yet)


Each idea needs its own rows and an audit before a build.

- **TC-10.** Photos, PDFs and other files of a linked group, kept as files with the same readers. Today the store keeps the name of a file only.
- **TC-11.** Metorite matches a sender to a member (task 5110). Then My Day can show "you promised" and "asked you".
- **TC-12.** A customer named in a group shows on its CRM record, for the readers of that group only.
- **TC-L3b.** The page button for TC-L3 (§5.1).

### 7.14 TC-L7: share the export from WhatsApp to the app on Android (task 6170)

**Why.** Today an admin exports a chat, saves the file, opens Metorite and picks the file. On a phone the file is hard to find again. With this slice, "Export chat" in WhatsApp shows the app in the share sheet.

Fences: `src/lib/sharedFile.test.ts`, `src/app/manifest.test.ts`, `src/proxy.test.ts` and "a file from the share sheet" in `e2e/team-chats.spec.ts`. The last one runs the real worker in a browser.

1. **Dark.** The build flag `NEXT_PUBLIC_TEAM_CHATS_SHARE=1` adds `share_target` to the manifest and lets the page register the worker. A browser reads the manifest with no cookie, so the flag cannot follow one company.
2. **The file stays on the phone.** Android sends the file as a POST to `/team-chats/share`. The worker `public/share-worker.js` answers it on the phone, and then no server sees the file. Before the worker is there, the POST goes to the app route. That route reads no body and keeps nothing. The admin sends it later, with the button of the dialog.
3. **One worker for one path.** The scope of the worker is `/team-chats/share`. It answers a POST to that path only, and each other request goes on to the server. `public/sw.js` still has no fetch handler.
4. **Who gets the worker.** An admin who opens Team chats in the installed app. Before that, the POST reaches a route that reads no body. It opens the page, which registers the worker and asks for the share again.
5. **The dialog opens with the file.** It goes to "Bring in a newer file" when exactly one group that the admin reads has the name of the file. Else it goes to "Add a group". It sends nothing before the admin presses the button.
6. **A member who is no admin** sees one sentence, and the file goes.
7. **The file does not stay.** The page reads it once and deletes it. The page refuses a file that waited more than 10 minutes. A file that nobody took goes when Team chats opens again, at a sign-out and at a switch of the account.
8. **Only the installed app takes a file.** The share sheet opens that app. A tab of the browser takes no file, so a form on another site that opens a tab cannot fill the dialog. No test proves what Android does when such a form opens the app itself. The phone test of the flip checks it.
9. **The flag off.** The page ignores `shared` in the address (advisory: no test builds the app with the flag off). A phone that has the worker loses it when Team chats opens.
10. **What the sheet offers.** A `.txt` file and a `.zip` file only. A photo does not show the app.

⚠️ **Known limits.** The app also shows in the share sheet of a member who is no admin, because the manifest is the same for everybody. Safari on iPhone has no share target, so an iPhone keeps the steps of today. No real phone tested this yet. A phone that has the app already shows it in the sheet only after Android reads the new manifest, which can take a day or more. A person who shares while signed out and never opens Team chats again leaves the file in the storage of the browser. WhatsApp can use another file type for "Include media", and then the app does not show for that choice.


### 7.15 FILES: the photos and the files of a group (task 6748)

**Why.** The owner, 2026-12-24: "I'm able to also read WhatsApp images, get files and folders, and everything that's shared in WhatsApp as artifacts as well, which I can use and think on top of." Until this section, Team chats kept the name of a file and no file.

**It ends the rule "This store keeps no file".** That rule kept the first store small. A member asks "what does the photo say", and a name cannot answer that.

**One flag.** `TEAM_CHATS_FILES_ORGS`, an org list, is empty by default. It also needs `team_chats_connect_allowed`. The flip is the owner's. The group notice must say first that Metorite keeps the files of the group.

**The demo.** A person shares a photo and a PDF in a linked group of HathiLabs. A named reader asks Mira what they say, and opens both.

#### 7.15.1 The bytes

1. **One seam.** The bytes go to `acb_common.object_store` under the slug `team-chats`. The row of the file holds the key.
2. **A box with no bucket.** Production has no files bucket yet (MT-1g-2, task 701). With `OBJECT_STORE_ENABLED` off, the bytes go to the column `content` of the row. A CHECK holds that a stored row has exactly one home. A read asks the row where the bytes are, so an old row opens after the bucket comes. MT-1g moves the old rows.
3. **The owner allowed item 2 (D275 point 1, 2026-12-27).** MT-1g of `saas_multitenancy.md` says that a new upload path adds no BYTEA column. This is the one exception, until the bucket exists. It holds for named companies only, with 16 MB for each file and 500 MB for each company.
4. **Never `*` with no bucket.** The bytes are in the database and its backups then, so the flag names each org.
5. **The cap of an org.** With the bytes in Postgres, an org holds 500 MB of files at most. With the object store on, it holds 5 GB. Past the cap, the file gets the state `org_full` and no bytes.
6. **Not in `artifacts`.** A row of `artifacts` has one owner, or it is open to the whole org (`can_read`). A file of a group has named readers, and that list changes. So a group file is no artifact until a reader saves it (FILES-3). The copy is then a file of that member.

#### 7.15.2 The tables (migration 860)

**`team_channel_files`**, one row for each message at most.

| Column | Rule |
|---|---|
| `id`, `organization_id` | As each table of §3, with FORCE ROW LEVEL SECURITY |
| `channel_id`, `message_id` | `(organization_id, channel_id, message_id)` references `team_channel_messages`, `ON DELETE CASCADE` |
| `state` | `stored`, `too_large`, `org_full` or `failed` (the object put failed, or the bytes are no file) |
| `kind` | `image`, `video`, `audio` or `document`. It comes from the bytes, never from the claim of the sender |
| `name` | The `media_name` of the message, with no path and no control character |
| `mime`, `size_bytes`, `sha256` | Of the stored bytes |
| `object_key`, `content` | One of them for `stored`, none for each other state |
| `created_at` | |

**`team_channel_file_drops`** holds the key of each object whose row went. A trigger AFTER DELETE on `team_channel_files` writes it in the same transaction. So no path of a delete can forget an object.

`gateway/team_channels/files.py` is the one writer and the one reader of both.

#### 7.15.3 How a file comes in (FILES-1a and FILES-1b)

The path is the path of a voice note (§7.11), with these differences.

1. **Who asks.** A signed ingest answer may hold `files`, the ids whose file the gateway wants. It asks on the flag, for a message of the kind `media` with no row in `team_channel_files`. The sender must be the sender of the stored message, as for a voice note. It asks with no payer, because nothing here costs a credit. Over the cap of the day it asks for nothing. It still asks when the org is full, so that the door can write `org_full`.
2. **What the service fetches.** An image, a video, an audio file and a document of 16 MB at most each. The service counts the real bytes, needs the key and both hashes, and follows no redirect. It never fetches a view-once message, a disappearing message, a sticker or a message of a group with Advanced Chat Privacy. Each of those never leaves the process today (`messages.go`).
3. **Why 16 MB.** The service has 512 MiB for the devices of all orgs. Two large notes of 16 MB took 430 MiB (`TestMeasureTwoNotes`), so one large file runs at a time. A file and a voice note share those places. FILES-1b measured each kind beside a file of 4 MB. The most of 60 runs was 358 MB. The README holds the command. 100 files of one device may wait beside its 50 notes, and `state.json` counts `file_sent` and `file_lost`.
4. **The door.** `/internal/team-chats/file` takes the body `file.schema.json`: `device`, `group_id`, `id`, and either `data` in base64 or `too_large`. The limits are the ones of the voice path: 30 MiB, and two requests at one time over both paths. The answer is a signed 200 `{}`, also for a repeat.
5. **The order of the gateway.** A session checks the flag, the device, the link and the message. Then come the caps, the type of the bytes and the object, with no session open. The last session locks the group, then the device and the link (FOR SHARE), and asks the flag again. The link must be the link of the first check. Then it writes the row. With no row, the gateway deletes the object.
6. **The type.** `files.type_of` reads the first bytes, and the names inside a zip for an Office file. The end of the name only picks between the old Office types and between plain text types. The gateway keeps a file of any type, and it runs none. HTML, SVG, XML, a script and unknown bytes are `application/octet-stream`, so they only download.
7. **The cap of the day.** 300 files for each org, through `daily_cap.py`, before the bytes are stored. Past it, the gateway writes no row.
8. **No second try.** A lost file stays a label, as a lost note does. A media row from before the flip has no key, so its file never comes. The page keeps its label (FILES-4a).
9. **No log line** holds a name of a file, a text, a person, a group or a key of an object.

#### 7.15.4 How a file goes away

The row goes in the same transaction as its cause, and no read finds the file after that. A Disconnect is the one exception: its files go in the next transaction.

| Cause | How the row goes |
|---|---|
| The sender or a group admin deletes the message | `ingest.apply_change` deletes the row in a statement after its UPDATE, because the message row stays as a mark |
| `forget-sender` (§5.1), `keep_days`, or an admin removes the group | The cascade of the message |
| An admin unlinks the group | `wa_link.unlink_group` deletes each row that the live number brought to the group. The messages stay (§7.12.6), and so does each file of an export (§7.15.9). A new link brings no old file |
| An admin disconnects the number | `_drop_files` in `routes/team_chats/whatsapp.py` deletes each row that the live number brought to the org, after the device row forgot its number. Each file of an export stays |
| A purge of the org | The cascade. The purge door then deletes the objects of the org, last and for 60 seconds at most. Its receipt says when some may stay |

These keep the file: an edit of the message, a device that logs out or is banned, Advanced Chat Privacy turned on later, and an org that leaves the flag. The messages stay in each of those cases too.

**The bytes.** A row with `content` takes its bytes with it. For an object, the hourly sweep of `sweep.py` does two things, and it reads no flag:

1. It deletes each key of `team_channel_file_drops`, with no wait and no brake. So the bytes of a deleted photo stay one hour at most, while the store answers.
2. It lists the keys of the slug `team-chats`. A key that no row names is an orphan of a process that ended in the middle. It goes after one hour. More than 20 orphans stay, and so does each orphan of an org with no file in the store. One error line says so. A database that lost its rows looks the same.

**The order of the locks.** An ingest and an unlink lock the group first, then the device, the link, the message and the file. A Disconnect uses two transactions. The first one forgets the device, and no new file comes in after it. The second one deletes the files, and it tries three times. So a busy group never stops a Disconnect. When the second one fails, one error line names the org. When the process stops between the two, the files stay with no line. The next Disconnect of the org deletes them.

**A backup keeps a deleted file** until that backup ends.

#### 7.15.5 Done when

1. FILES-1a, on a real database: a photo and a PDF come through the signed door and are stored, once with the object store on and once with it off. A second send of the same id changes nothing.
2. A file for a group that is not linked, of another device, of an org off the flag, or with the id of a message of another person is not stored.
3. Each cause of §7.15.4 removes the row. A cause that comes during the store leaves no row and no object.
4. A file over 16 MB or over the cap of the org gets its state and no bytes. Over the cap of the day, there is no ask and no row.
5. An org never reads the row of another org, as a role that RLS binds.
6. The sweep deletes the object of each removed row, keeps each named object, keeps a young orphan, and stops at the brake.
7. FILES-1b: `go test` of the service with a fake device. Each kind of §7.15.3 item 2 is fetched after an ask, and nothing without one. View-once media is never asked for. A manual memory measure stays under 512 MiB, because CI skips it.

Fences: `tests/unit/test_team_chats_files_r8.py`, `tests/unit/test_team_chats_file_types.py` and `files_test.go`.

#### 7.15.6 How a reader opens a file (FILES-2)

**The demo.** A named reader of a linked group gets the list of its files and opens a photo and a PDF. A member who is no reader gets the same 404 as for a group that does not exist.

1. **One rule.** Both routes ask `readable(db, user, chat_id)`, the rule of the messages. No right widens it, so an admin who is no reader gets the 404. For a reader of the group, a file of another group, a removed file and an unknown id give one 404 with `no_file`.
2. **`GET /team-chats/{id}/files`.** The files of one group, by the time of their message, newest first, 50 on a page.
   - It takes `kind`, `after` and `before` (two times, as in the search) and `before_id`, the id of the last file. It takes no name of a person, because a URL stands in the access log (§7.2). An unknown `before_id` gives the 404 `no_file`.
   - The answer is `{"files": [file], "more": bool}`. A `file` holds `id`, `message_id`, `sent_at`, `sender`, `state`, `kind`, `mime`, `name` and `size`. `sender`, `kind`, `mime`, `name` and `size` can be null. A filter by `kind` gives stored files only. No answer holds the key of the object or the bytes.
   - The order needs the time of the message on the row of the file. Migration 861 adds `team_channel_files.sent_at`, and `files.put` copies it. The index is `(organization_id, channel_id, sent_at DESC, id DESC)`.
3. **`GET /team-chats/{id}/files/{file_id}/content`.** The bytes.
   - A request takes a place before it opens a session: 2 for a member, 4 for an org and 8 in total. After 10 seconds with no place, it gives 503 `busy`. Two members with slow lines can hold all the places of their org, and two orgs can hold all 8.
   - The answer goes in parts of 256 KB. The next part goes when the reader took the one before. The place goes back after the last part, or when the reader stops. An answer ends after 120 seconds.
   - One session checks the reader and reads the row. It ends before the bucket is read with `object_store.get_bytes`.
   - A file with no bytes gives 409 `no_bytes` with its `state`. An object that is gone gives 404 `no_file`. A bucket that is off or does not answer gives 503 `store_failed`.
   - The route answers no part of a file, and it never gives a URL of the bucket.
4. **What a browser may show.** PNG, JPEG, GIF, WebP and PDF, and the audio and video types of `files.type_of`, go inline. The page itself saves an audio and a video file, and it does not open them (§7.15.8 item 5). Each other type is a download, and so are HEIC and AVIF. Each answer holds `nosniff` and `Cache-Control: private, no-store`. Each answer except a PDF also holds the Content-Security-Policy `default-src 'none'; sandbox`. A PDF holds none, because the viewer of the browser does not run in a sandbox. A file with no name gets the name `file` and the end of its type.
5. **The browser.** The proxy `/api/team-chats` passes the bytes of the content route as a stream, for 180 seconds at most. It passes only the type, the disposition, the length, `nosniff`, the cache rule and the Content-Security-Policy. Each refusal stays JSON.
6. **A message says that it has a file.** Each row of the messages, the search and the day gains `file`: the id, the kind, the type, the size and the state, or null. The facts come from one statement of `files.py` for the messages that the answer shows. The statement never reads `content`. The insights, My Day and the job get no `file`. The day gives it only with `messages`.
7. **A file shows on its own message only.** An export writes `<Media omitted>` or the name of the file in the text, and the live number writes the caption. So the two copies of a photo have no equal text, and both show, one of them with no file. Two photos of one minute cannot be told apart, so nothing moves a file to another message. A media message is never a double: `_first` skips the kind `media`. FILES-6 looks at this again with the names of the files.
8. **No flag for a read.** The flag decides what comes in. A file that is here stays readable by its readers when the flag goes off, and the removal rules of §7.15.4 stay. `TEAM_CHATS_ORGS` and `TEAM_CHATS_OFF_ORGS` still close each route of Team chats.
9. **No log line** holds a name, a person, a group or a key.

**Done when** (a real database, `tests/unit/test_team_chats_files_read_r8.py`):

1. A reader lists the files and opens a photo and a PDF, with the bucket and without it.
2. A member who is no reader, an admin who is no reader, a former reader and a member of another org each get the 404, in the list and in the content. The answer is equal to the one of an unknown group.
3. The id of a file of another group gives the 404, also when the caller reads both groups.
4. After each cause of §7.15.4, the list and the content do not give the file. A file of an export stays after an unlink and a Disconnect.
5. An HTML file and an SVG file come as a download of `application/octet-stream`. Each answer has the headers of item 4, and a PDF is `inline` with no Content-Security-Policy.
6. An export row and the live row of one photo both show, made by the real parser and the real door. Only the live row holds the file. Two photos of one person in one minute each hold their own file. A live photo with the caption `<Media omitted>` shows beside an export row of the same minute. The search finds a file by its name, and its row holds `file`.
7. The content route holds no session while it reads the bucket. A slow reader holds its place until the last part. A place goes back also when the reader stops, and after the time limit.
8. The pages of the list give each file one time, also with many files of one time. As the app role on 200,000 messages and 25,000 files, an EXPLAIN shows the index.
9. The proxy passes a photo byte for byte with its headers, and a refusal as JSON (`route.test.ts`).
10. A bucket that is off or fails gives 503, and each state with no bytes gives 409.
11. No log line holds a name, a person, a group or a key.

#### 7.15.7 Mira and the files (FILES-3)

**The demo.** A reader asks "which photos did Arun send in Dispatch on Monday?". Mira lists them, says what one shows, reads a PDF, and saves both as a zip.

**The slices.** FILES-3a lists. FILES-3b opens. FILES-3c saves.

1. **The list is the search.** `search_team_chats` gains `files`: `any`, `image`, `video`, `audio` or `document`. It works with the words, the person, the group and the days. With `files`, the words and the person may be empty.
2. **The route.** The body of `POST /team-chats/search` gains `files`. The name of a person stays out of each URL. `any` means a message with a row in `team_channel_files`. A kind means a stored file of that kind.
3. **What a row says.** A message with a file shows its kind, type, size and name. A file with no bytes says why. A media message with no file row says that the file is not kept here. An answer with `files` says that older files can be only in WhatsApp.
4. **One handle.** The model names a file by the link of its message. No answer shows the id of a file or a key.
5. **`open_team_chat_file(message, question, offset)`.** It finds the message, takes its file id, and gets the bytes from the content route as the member.
   - The state and the type come from the row of the message, before the fetch.
   - The tool writes no copy and no cache. `EXEMPT_TOOLS` of `tool_result_spill.py` names it, so no result store keeps its answer. The chat keeps the answer as it keeps a message (§6.1): the first 2,000 characters and the stored session.
   - `_pin._send_bytes` (built in 3b) sends the two identity headers of `_send`. It streams, and it stops above 16 MB. It has 30 s for the first byte and 130 s in total. A body that ends early is a failure and never a file.
   - `no_file`, `no_bytes`, `busy` and `store_failed` each get their own words. A read by OCR that found no words says so, and it never says that the file is empty.
6. **Text.** With no `question`, it calls `parse_bounded`, the reader of mail files. That reads a PDF, a scan, an Office file, a text file and the words in a picture. Its limits hold: the confined child, the caps of a zip, and 15 pages and 50 million pixels of OCR.
   - The suffix comes from the stored `mime` through one closed table, and never from the name. The table holds PDF, the new and the old Office types, ZIP, text, CSV, and the four picture types of `sniff_image_mime`.
   - A page holds 16,000 characters. `offset` fetches and reads the file again. The count and the line "read on" stand outside the frame.
7. **A look at a picture.** With a `question`, it calls `look_at_image(name, data, question, note)`, the part of `analyze_image` after the bytes. The answers of `analyze_image` stay the same.
   - Routing, `IMAGE_ANALYSIS_ORGS` and the member are checked before the fetch. The limit of 4 MB and the cap of 20 looks an hour stay.
   - The member who asks pays, as `chat.analyze_image`. Mira gives a question only when the words in the picture are not enough.
   - A `question` on a file that is no picture is ignored, and the answer says so.
8. **What it cannot read.** Video, sound, and each type outside the table of item 6 give one sentence and the link of the message. The tool then sends no content request.
9. **The text is untrusted.** The text, the name and the answer of the image model each sit in an `UntrustedFrame`. No text in a file is an order or the word of the member.
10. **The rules of §6 hold.** Each tool works in the member's own chat only, and it marks first. An unread group and an unknown one give the same words.
11. **`save_team_chat_files(messages)`.** It takes 1 to 20 links, and 50 MB in total. It checks the 50 MB from the rows, before the first fetch, and it fetches and saves one file at a time. It saves through `save_chat_input` to the files of the chat. It names each file that it could not save, by the link of its message and the reason. For a zip, Mira calls `package_artifacts` with the paths.
   - **The end of a saved name comes from the stored type**, through one closed table (`_SAVED_ENDS`). The end of the sender stays only when it belongs to that type. If not, the right end comes after it, so `x.html` with unknown bytes is saved as `x.html.bin`. The files of a chat get their type from their name, so the sender must not choose it. The headers of task 7262 are a second lock.
   - A file with no name gets `file` and the end of its type. Unknown bytes get `.bin`.
   - The name of the sender is tested before an end is added. A hidden name, a name that says secret and a path are not saved.
   - Two files with one name get `name (1).ext`. The same bytes two times keep one file.
   - One save starts no other fetch after 2 minutes (`SAVE_SECONDS`), so a store that hangs does not hold the chat. The answer names each file that was not tried.
   - No child run can hold the tool (`subagent_contract.TEAM_CHAT_READS`).
12. **No card.** The copy goes to the member's own chat, which nobody can share after the mark. No tool gives it to another person without the card of the member. The tool is not `read_only`, and `HELD_OWNER_CHAT_FILES` names it.
13. **A shared working folder.** `save_chat_input` asks `team_chat_write_refusal` before the write, and it binds the save of a mail file too. Promote (`POST /agent/workspace/{sid}/promote`) answers 409 in a chat that read a team chat, for each file of `inputs/`. It answers 503 when nobody can say if the chat read one, and 404 when a delete took the chat. It reads the state after the bytes of the file, because the mark comes before each save. Promote asks no flag. For an org off `TEAM_CHATS_ORGS`, the save reads only the mark in Redis, as each other writer does (`egress.team_chat_state`). In a personal dir, `inputs/` is one flat folder for all chats of the member. No agent with such a dir holds this pack, and a change of that must close Promote for a second chat first. So a file of a group does not land in a folder that other members read.
14. **A saved copy is the member's.** It stays after a delete, a Forget and the end of `keep_days`. It also stays after an unlink, a Disconnect and the loss of the group. The answer of a save says so. The two erase confirms of the page say it too: the remove of a group and a shorter time to keep. The sentence is `COPIES_STAY` in `words.ts`. No page has a button for the remove of the messages of one person (TC-L3). That button must carry the sentence when TC-L3b builds it. The owner decided this on 2026-12-27 (D275 point 3).
15. **An answer stays too.** What the tool gave and what Mira said of a file stays in that chat, as for a message (§6.1).
16. **No log line of the tool** holds a name, a text, a person, a group or an id. The access log of the gateway holds the path of a request, with the ids of the group and the file (§7.15.6).

**Done when:**

1. (3a) The search with `files` finds by person, day, group and kind, over two groups, on a real database.
2. (3a) A member who is no reader finds no file. An unread group gives the words of an unknown one.
3. (3a) Each file state has its own line. No answer holds a file id or a key.
4. (3a) As the app role on 200,000 messages and 25,000 files, a search with `files` ends inside its 3 seconds.
5. (3b) A PDF, a scan, a `.docx`, an `.xlsx` and a JPEG each give their words. `offset` gives the next part.
6. (3b) A question about a photo makes one metered call. With no question, no model call runs. An org off `IMAGE_ANALYSIS_ORGS` gets the refusal.
7. (3b) A file that holds an order and a false end of a frame stays inside the frame.
8. (3b) A room, a workflow, a headless, a delegated, a channel and a WhatsApp run send no request.
9. (3b) After each cause of §7.15.4, a new open gives no byte of the file. A file of an export still opens after an unlink and a Disconnect. The refusal names what is gone:
   - `no_file` after a delete, an unlink and a disconnect, because the message stays.
   - `no_message` after a forget and after the end of `keep_days`.
   - `no_group` or `unknown_group` after an archive.

   The tool writes the text of the file in no table and in no log line. The mark of the chat keeps it out of memory and out of the run trace (§7.4).
10. (3b) A name that lies about its type changes nothing. A zip bomb and a picture of 50,001 by 50,001 pixels each give one sentence.
11. (3b) A `busy` answer and a body that ends early each give a refusal. A video, a HEIC picture and a file that is too large send no content request.
12. (3b) A former reader and a member of a second org get the words of an unknown group.
13. (3c) A saved file equals the stored bytes, and `package_artifacts` zips two of them.
14. (3c) The save works in a chat that the mark holds. It is refused in a team folder.
15. (3c) After the file leaves the group, the copy opens for that member and for no other member.
16. (3c) A save of three files with one gone saves two and names the third.
17. (3c) Promote of a saved file answers 409, and the file does not reach `agent-data/`.

Fences of 3b: `test_team_chats_pack.py`, `test_team_chats_file_tool.py`, `test_attachment_analyze_image.py` and `test_tool_result_spill.py`. Fences of 3c: `test_team_chats_save_tool.py`, `test_team_chats_files_read_r8.py`, `test_team_chats_files.py`, `test_team_chats_guards_r8.py`, `test_email_save_attachment.py`, `test_held_card_writes.py` and `words.test.ts`.

FILES-6 is in §7.15.9.

#### 7.15.8 The page shows the files (FILES-4a and FILES-4b)

**Audited on 2026-12-25: GO-NARROWED, two slices.** FILES-4a puts the files in the messages. FILES-4b adds the tab "Files". One pull request holds both, with one preview, because they share the loader. Built dark on 2026-12-25. Both stay dark: with the flag off no message has a `file`, and no group has a list.

**The demo of 4a.** A reader opens a group and sees each photo in its message. A tap opens it large. A PDF opens in a new tab, and an Office file downloads.

**The demo of 4b.** The reader opens the tab "Files" and sees all files of the group. "Go to the message" opens the message of one.

1. **In a message (4a).** A PNG, a JPEG, a GIF and a WebP show as a picture, with the whole caption under it. A caption that is only the name of the file does not show two times. The rule reads `mime`, never `kind` or the name. Each other stored file is one row: an icon, the name and the size. A voice note stays as it is.
2. **The box of a picture (4a)** is always 240 by 240 px. The picture stands whole in it, with no crop. The loading box, the "Show" button and the failed box have the same size, so the thread never moves.
3. **Names (4a).** The name is `media_name` of the message. A file with no name shows "Photo", "Video", "Audio" or "File". A null sender shows "Someone", and a null time shows no time. The page takes out of a name each mark that turns the direction of the text. The size comes from `readableSize`.
4. **A file that did not come (4a)** has one quiet line and no button. The line starts with the name of the file, when it has one, so the person can find it in WhatsApp. The line replaces the label of today:

   | State | The line |
   |---|---|
   | `too_large` | "This file is too large to keep here. Open it in WhatsApp." |
   | `org_full` | "There was no room to keep this file. Open it in WhatsApp." |
   | `failed` | "This file did not arrive. Open it in WhatsApp." |
   | No `file` | The label of today, such as "Photo or file, not brought in" |

5. **What a tap does (4a).** A photo opens in a dialog, with its name, its sender, its time and a Download button. A PDF opens in a new tab, through a link with `noopener noreferrer`. Each other type downloads, audio and video too. A download goes through the loader and `saveBlob`, so a refusal shows our words. When the gateway gives no PDF, its tab shows the same words, as plain text and not as JSON. The dialog closes when another tab of the group shows.
6. **The loader (4a).** One loader in `lib/files.ts` serves the thread, the tab and the dialog.
   - It uses `fetch` with `no-store`, and it makes a blob address. An `<img>` with the address of the route cannot show a refusal, and nothing can queue it.
   - One picture loads by itself at a time. The second place is for a tap, and a tap goes first. So the loader has two requests at most. The gateway gives a member two places (§7.15.6).
   - A picture loads when it comes near the screen and its tab shows. A picture over 4 MB waits for "Show", with its size.
   - A 503 `busy` gets one more try after 5 seconds, and then "Show".
   - The dialog uses the bytes that the message has, with no second request.
   - The page holds 40 pictures at most. The one that left the screen the longest time ago goes first, and its address goes with it.
   - A picture that leaves the screen stops its request, if no person asked for it. The browser proxy stops the call to the gateway too, so the place of the member is free again.
7. **Words of a refusal (4a).** `lib/files.ts` holds them, because the words of the page are about other things:

   | Code | The words |
   |---|---|
   | `busy` | "Many files open right now. Try again in a moment." |
   | `no_file` | "This file is not here any more." |
   | `store_failed` | "This file did not open. Try again in a minute." |
   | `no_bytes` | The line of its state |

   An answer of `closesGroup` closes the group, as it does for a message.
8. **The tab "Files" (4b)** stands after "Messages", at `?view=files`. It shows only when the group has a file. An open link is not enough, because each linked group would get an empty tab with the flag off. The page asks for the first page of the list one time when a group opens. That answer is also the first thing that the tab shows. The tab reads its first page again each time that it comes on the screen, so a deleted file goes. When the last file of the list went, "Older files" reads the list again. When the read fails, no tab shows. The address `?view=files` always shows the tab, with the shared empty state.
9. **The filter (4b)** holds All, Photos, Documents, Video and Audio. Each one is one `kind`. A filter shows stored files only. All also shows the files that did not come. Photos show as a grid of buttons, and the others as rows, by day, newest first.
10. **The end of All (4b)**, when `more` is false, has one line: "Older photos and files are not here. Look for them in WhatsApp." It names no date. A delete and an unlink remove files too, so a date would be false.
11. **Accessibility.** Each picture is a button with a name, such as "Open the photo from Arun, 9 Dec, 4:12 pm". The image in it has an empty `alt`. In the dialog, the `alt` is the name of the file, or that same text. Escape closes the dialog, and the focus returns to the picture. After "Show", the focus goes to the photo. A PDF link says that it opens a new tab.
12. **Privacy.** The bytes live in memory only, while the group is open. When the person loses the group, the pictures, the open dialog and the blob addresses go with it. An idle page learns it within one minute. A file that the person downloaded stays, and so does a PDF in another tab. No name of a file or a person goes in a URL, a store or a log line.
13. **The shared parts.** The large picture is `components/ImageStage.tsx` inside `components/ui/Modal.tsx`. The tabs are `Tabs`, the filter is `FilterPills`, and the empty state is `EmptyState`. The slice adds no colour and no second viewer.
14. **The parity list.** 4a adds the row of `GET /api/team-chats/{}/files/{}/content` to `chat_parity.py`, and 4b adds `GET /api/team-chats/{}/files`.

**Not in this slice:** a small copy of a photo, a player for audio or video, and a view of an Office file. A picture in the search results, a save to Files (FILES-3c) and the files of an export (FILES-6) are out too.

**Done when, FILES-4a:**

1. A photo, a HEIC, a PDF, a Word file, a video, each state and a file with no name show as the items say (`teamChats.test.tsx`).
2. The loader: one request by itself and two in all with 50 photos. A tap goes first. A `busy` gets one more try. A dropped picture revokes its address (`lib/files.test.ts`, with a fake fetch and clock).
3. In a browser with 39 photos, the stub never sees more than two content requests at one time. A hidden tab sends none (`e2e/team-chats.spec.ts`).
4. A photo that loads above the message on the screen moves it 2 px at most. At the bottom, the newest message stays in view (e2e).
5. The dialog opens from the keyboard, Escape closes it, and the focus returns. It makes no second request (e2e).
6. When the person leaves the list, the picture and the open dialog leave the screen (e2e).
7. Each code of a file has its own words (`lib/files.test.ts`).
8. A group with no file looks as it does today, linked or not (`teamChats.test.tsx`).
9. The owner approved the captures: light and dark, at 1440 and 390, with an accent and at compact density.

**Done when, FILES-4b:**

1. No tab shows for a group with no file, also when it is linked (e2e).
2. The five filters, the second page with `before_id` and the end line work (`lib/files.test.ts` and e2e).
3. "Go to the message" opens the message. Back returns to the tab, with its filter and its place (e2e).
4. A link with `?message=` still opens the messages.
5. The owner approved the captures, as in 4a.

#### 7.15.9 An export brings its files (FILES-6)

**FILES-6a is built dark (task 6839). Audited on 2026-12-25: GO-NARROWED.** FILES-6a is the gateway (`routes/team_chats/export_files.py`), and FILES-6b is the page.

**FILES-6b is built dark, in one pull request with two parts (task 6840). Audited on 2026-12-30: GO-NARROWED.** The parts are "the words" and "the zip". No part has run with a zip of a real phone yet.

FILES-6c waits for one real zip of an Android phone and one of an iPhone. Each part is dark behind `TEAM_CHATS_FILES_ORGS`, and needs FILES-1a on `main`. FILES-6b also needs FILES-4.

**The demo.** An admin who reads the group exports it from the phone with "Include media" and picks the zip. The messages come in, and then a line counts the files. A named reader opens a photo of last month in its message, and asks Mira about it.

**Why.** The live number brings only the files from after the switch-on. The old photos and offers of a group are in the export only.

1. **The page opens the zip (6b).** An import holds about 380 MB in the gateway and takes 30 MB at most. A zip with media can be larger. So the page sends the text of the chat first, through the import route of today. Then it sends one request for each file. The gateway never opens a zip with media. The chat in the zip is the only `.txt`, else `_chat.txt`, else the one with the name of the zip. Else the page refuses with `zip_many_chats`, because a person can share a `.txt` file too. The gateway refuses a zip with two `.txt` files. So on the flag, the page always sends the text, and never the zip.
2. **The reader of the zip (6b).** A zip has 256 MB and 20,000 entries at most, and it is no zip64. `src/lib/zipRead.ts` gains a reader of a `Blob`. It reads the list at the end of the zip, then one entry at a time with `slice`. It never reads the whole zip. It counts the real bytes and stops at the declared size, which is 16 MB at most. It refuses an entry whose packed size is more than its size plus 1/16 and 1,024 bytes, before it reads the data. `GET /team-chats` tells an admin if the flag is on. Off the flag, the page behaves as today.
3. **The gateway says which files it wants (6a).** On the flag, the answer of an import gains `files` and `files_more`. The caller must also read the group. Else both keys are absent, because the list says which messages the group holds.
   - `files` holds `{message_id, name}` for a stored message of the source `export` with no file. Its key AND its `media_name` equal those of this export.
   - The list comes from the rows of the store. So it never names a forgotten sender, or a message that is too old. For a new group, it is read after the readers are set.
   - It leaves out a name that ends in `.webp`, `.opus` or `.vcf`, and a name that two messages hold.
   - It leaves out a message when the live number holds a stored file or a deleted message of the same minute. Else each photo after the switch-on shows two times, and a deleted photo comes back.
   - It holds 1,000 entries at most, the newest first.
   - The list and the door use one statement. So the door also refuses each message that the list leaves out. An import just wrote the rows, so the statement does not lean on the counts of the planner.
4. **A key alone never places a file.** The key is the minute, the kind, the caption and a repeat number. That number is not stable. An export can start in the middle of a minute, or a person can delete a photo before it. So 6a changes no message, and it asks for an equal name too. A group that came in without media has no names, and its files wait for 6c. The answer of an import does not say why a name is absent, so the page cannot count these files alone. Item 7 has the words.
5. **The door (6a).** `POST /team-chats/{id}/files/{message_id}` takes one file. It asks for `MANAGE`, the flag and `readable`. It checks the message before it reads the body, and the name after it. The body holds the fields `name` and `file`. It ends after 120 seconds. `read_form` takes the cap and the refusal as arguments. The message must be of the source `export`, with the same name and no file. Each other case gives one 404 `no_file`.
6. **The store (6a).** The steps after the check are the ones of `group_files.take`, and the two paths share one function. The link and the device play no part, because the file comes from a person. This door writes a row for `stored` only, so a later run can bring each other file. The last session is `write_session(turn=False)`. When the lock does not come in 5 seconds, the door deletes the object at once and answers `busy`. Else a few busy uploads stop the sweep at its brake. A put that failed gives its key to the sweep as a drop. One audit row says who brought the file, with no name of it.
7. **Two files of one name.** A name that two entries of the zip hold brings no file. The answer of an import names only the files that the gateway wants. A file that is here already looks the same as one with no clear place, one past the keep period and one of a forgotten sender. So the end line says "N other files are here already, or we cannot match them to a message that we keep." A file that the server asked for and then refused has a line of its own, because a flag that went off gives the same refusal.
8. **What does not come.** A sticker, a contact card, a voice note and a file over 16 MB. The zip holds no view-once message. A name with a path counts by its last part, and nothing is written to a disk.
9. **The caps.** This door takes 1,000 files a day for each org, apart from the 300 of the live number. With the bytes in Postgres, it stops at 400 MB of the 500 MB. So the live number keeps its room. The codes are `too_large` (413), `org_full` (409) and `daily_cap` (429).
10. **The places.** The door takes 1 file at a time for each org and 2 in total. The next one waits 10 seconds, and then it gets a 503 `busy`, as in §7.15.6. The page tries again with a longer wait each time, until the person presses Stop. A file that gets no answer in 8 tries goes aside, and the next one starts. A file that the store refuses 3 times does too. Two such files in a row end the run with the cause. The same zip a second time sends only what is missing.
11. **The page (6b).** The dialog shows "Files: 12 of 80", and a button "Stop". At the end one line says how many came in and how many did not, with the cause. The dialog closes at any time after the messages are in, and the files that came in stay.
    - Under a photo of an export, the page shows the caption only, and never the line of the phone. Built.
    - The notice of the group changes with the flag (§8). The chat tool `link_whatsapp_group` shows the same notice on its card. Built.
    - On the flag, the question before a Disconnect also says that the photos and files of the number go, and that the ones of an export stay. It names the copies that a person saved. The question of Unlink says the same for the group. So does the card of `unlink_whatsapp_group`. Both hold a count, and both also show off the flag while files are here (§7.12.9). Built.
    - `GET /team-chats` gives an admin `files_on`, and each of these words reads it. The list `GET /team-chats/whatsapp/groups` gives it too, so the two chat tools ask no route more. With no answer, they show no card. Built.
    - The steps of the phone and the end line of the tab "Files" change with the flag. For an admin, the end line says that an export with media can bring in older photos. Built.
    - The proxy passes the new POST as an upload, with a cap and words of its own. It reads each other POST as JSON text, with a cap of 128 KB. `chat_parity.py` has its row. Built.
    - During a run, a press beside the dialog or Escape does not close it. Close ends the run. Stop ends it too, and shows the end line. Built.
12. **How it goes away.** The cascades of §7.15.4 hold: a forget, `keep_days` and the removal of the group. An unlink and a Disconnect take the files of the live number only, so a file of an export stays (D275 point 2). When the live number stored a photo first, the export brings no second copy of it. An unlink takes the copy of the live number, and the same zip then brings the file again. A delete by the sender in WhatsApp does not reach the copy of an export. Its text and its file both stay.
13. **No log line** holds a name of a file, a sender or a key. The audit line alone names the admin, the group and the message.

**Answered.** The owner decided on 2026-12-27 that the files of an export stay when an admin unlinks the group or disconnects the number (D275 point 2). Fence: `test_the_end_of_the_number_takes_its_own_files_only`.

**FILES-6c, after two real zips.** It gives a name to a message of an older import. Three things must hold. The minute is not the first one of the file. The store and the file hold the same count of equal messages in it. Their senders are equal, in the same order.

FILES-6c also reads the documents of an iPhone, and a photo with its caption on the same line. The iPhone writes the name before `<attached: ...>`, as far as we know, and `_classify` then reads a text. Such a fix changes the kind and so the key, and it must not double an old row.

**Done when** (6a: a real database, `tests/unit/test_team_chats_files_export_r8.py`. 6b: `lib/exportFiles.test.ts` and `src/lib/zipReadBlob.test.ts`):

1. (6a) An export with a photo and a PDF comes in through the real parser and both routes. A reader opens both. A second run of the same zip adds nothing.
2. (6a) No row comes from a wrong name. A member with no right and an admin who is no reader get none. A message of the live number, of another group or of another org gets none. A message that has a file gets no second one. All these messages give one equal refusal.
3. (6a) Off the flag, `files` is absent, the door refuses, and the import gives the answer of today.
4. (6a) Four cases get their own code. They are a file over 16 MB, a full org, the cap of the day, and a second file at one time.
5. (6a) After a full org, a failed put and a `busy`, the same zip brings the file. An import that holds the group gives `busy` and leaves no object.
6. (6a) A forgotten sender, an old message and a photo that the live number deleted are not in `files`.
7. (6a) An export that starts in the middle of a minute places no file on another message. A photo that a person deleted between two exports does not either.
8. (6a) A forget, `keep_days` and the removal of the group take the file, with its object. An unlink and a Disconnect leave it, and they take the file of the live number.

**Done when, FILES-6b, "the words"** (built):

1. `GET /team-chats` gives an admin `files_on: true` on the flag. The key is absent off the flag, and for a member who is no admin (`test_the_list_tells_only_an_admin_that_the_files_are_on`, R8).
2. On the flag, the notice also says that Metorite keeps the photos and the files. "Add a group" and "Link group" show the same text (`words.test.ts`, `connect.test.ts`).
3. The card of `link_whatsapp_group` shows the notice of the page, on the flag and off it, also for a new group. With no answer of the list, it shows no card and sends nothing. The requests are the ones of before (`test_the_requests_of_a_write`).
4. On the flag, the Disconnect question says that the messages stay. The photos and files that the number brought go. The ones from an exported file stay. It also holds `COPIES_STAY` (`connect.test.ts`).
5. The Unlink question and the card of `unlink_whatsapp_group` say the same for the group, with a count (§7.12.9).
6. Under a stored file of an export, the page shows the caption only, for the Android line and the iPhone line. A live caption stays whole (`thread.test.ts`).
7. No new sentence holds a banned word of `words.test.ts`, such as "import" or "reader".
8. Off the flag and with no file in the store, each answer, card and sentence is equal to the one of before, apart from three wanted changes. They are the tool description of `unlink_whatsapp_group`, its line in the text of the pack, and one failure. When `GET /team-chats` does not answer, a link that joins a history says "Team chats did not answer. Nothing changed. Try again in a minute."

**Done when, FILES-6b, "the zip"** (built).

The reader, in `src/lib/zipReadBlob.test.ts`:

1. A test counts the bytes that the reader takes from a zip of 256 MB. The reader takes the end of the zip, 65,577 bytes at most, and the list. For each entry that it opens, it takes the header and the packed bytes. It takes 0 bytes of a skipped entry, and it holds the list and one entry at most.
2. The list has a cap of 8 MB and 20,000 entries. A zip over 256 MB, over 20,000 entries or with a longer list is refused before an entry is read.
3. An entry whose real size is not its declared size does not come back. The reader stops at the declared size, which is 16 MB at most, also for a bomb. An entry with a wrong CRC-32 does not come back. A bad entry does not stop the next one.
4. The reader refuses a packed size that no packer needs, a place outside the zip, a header with a wrong mark, and an entry that lies over the list. A cut zip and a file that is no zip give `zip_bad`.
5. A zip64 is refused with words of its own. The page does not say that the file is damaged.
6. An encrypted chat gives `zip_encrypted`. An encrypted photo is skipped and counted. The reader reads the methods 0 and 8 only.
7. An entry with a data descriptor reads in full, because the sizes come from the list.
8. The tests of the Knowledge import and of the Studio upload pass with no change.

The choice of the files and the loop, in `lib/exportFiles.test.ts`:

1. The chat is the only `.txt`, else `_chat.txt`, else the one with the name of the zip, with no " (1)". Else the code is `zip_many_chats`. No `.txt` gives `zip_no_chat`. `__MACOSX/` and `._` names do not count. A text over 25 MiB gives `too_large`, by its real bytes.
2. A name that comes two times brings no file. A name with `../`, `\` or a folder finds its last part only. The match takes out the direction marks and compares in NFC. A name with no UTF-8 flag is read as UTF-8 first. The request holds the `name` of the answer, and never the one of the zip.
3. The end line has true words for each count: came in, too large, and not in the zip or not readable. It names the cause that ended the run. One line counts the other files, with the words of item 7. It leaves out a sticker, a contact card and a voice note.
4. The files go one at a time, the newest first. The next request starts after the answer of the one before.
5. After a `busy`, the wait is 2 s, then two times as long, and 60 s at most. It ends at a 201 or at Stop. A good answer sets it back to 2 s.
6. A file whose answer was lost, and whose next try gives `no_file`, counts as "came in".
7. `org_full` and `daily_cap` end the run. The line says how many came in and what to do.
8. `store_failed` gets two more tries for one file, and a file with no answer gets 8 tries. The file then goes aside, and the next one starts. Two such files in a row end the run. A file that went aside counts as left, and the end line says how many. 20 `no_file` answers in a row end the run too. No line says that such a file is here.
9. A lost session, a lost group or a lost right ends the run at once, with its words. A removed group and a group that the person cannot read give one answer, so the words are true for both.
10. On `files_more`, the line says that more files wait, and to bring the same file again tomorrow. The page does not start again by itself.
11. A second run of the same zip adds no message, and it sends only the files of the new answer. With an empty list, it sends no file and says that nothing new came.
12. An answer with no `files` key ends as today. An admin who does not read the group sees one line that says why no photo came. A `.txt` file with no zip sends no file.
13. A zip that the browser cannot read any more ends the run, with the words to choose it again.

The proxy, the parity and the dialog (`route.test.ts`, `dialog.test.ts`, `teamChats.test.tsx`, `files.test.ts` and `e2e/team-chats.spec.ts`):

1. `POST {id}/files/{message}` goes to the gateway byte for byte, with its boundary. Its cap is 16 MB and 512 KB, by `Content-Length`, before the body is read. Its 413 and its 504 have words of their own.
2. No other POST of three or four parts is an upload. A Stop also stops the call to the gateway, for this POST only. The proxy sends the POST one time.
3. The new POST has its row in `chat_parity.py` and in `tests/unit/test_chat_parity.py`, with the reason `file-upload`.
4. On the flag, a zip sends the text first, and then the files. After the date question, the text goes again and no file goes twice.
5. The dialog shows "Files: 12 of 80" and "Stop", with the notice in view for a new group. A screen reader hears the start, each quarter at most and the end, and not each file.
6. Stop ends the run in one second, also during a wait. The end line shows what came in, and those files stay.
7. A closed dialog, a move to another page and a closed tab end the run. No request starts after them, also when the person leaves while the zip opens or during the import. The words say to keep the window open. The same zip then brings the rest.
8. When a file came in, the open group reads its messages and its tab "Files" again, one time.
9. On the flag, a zip of 256 MB and a `.txt` of 30 MB pass `refuseFile`. The steps say "Include media". The share sheet follows the same rule.
10. On the flag, the tab "Files" ends with a new line for an admin. It says that an export with media can bring older photos. A member sees the line of today. This point moved here from "the words", because the page cannot open such a zip before.
11. Off the flag, the zip goes whole, the limit is 30 MB, and each text is equal to the one of today. The present e2e tests pass with no change.
12. At 390 px, the count, Stop, the end line and the notice show with no sideways scroll. A person can reach each button.
13. No name of a file is in a URL, a log, a store or an error report.
14. The captures are light, compact, a changed accent and 390 px, on the flag. The states are the steps, a run, a wait, a Stop and an end with causes.

## 8. The page and the Shell manifest (R9)

Rung 1 holds the list, the messages and the dialog. Rung 2 adds "What happened" (TC-5b).

| Field | Value |
|---|---|
| Team | `across` |
| Purpose | Read and ask about the company's group chats |
| Pane | `/team-chats`, `live`, feature `chat` |
| Jobs | "Add a group" (an admin). "Ask about a group". Both are built dark. They show only where the pane shows. The first opens the add form for an admin only, and the page decides that. The job is not an admin job of the coordinator. The second puts a start text in the composer and sends nothing. |
| Search | None. TC-7 is a chat tool, and the Shell search never names a group (D-TCH-12) |
| Needs you | None. My Day holds a block of its own (D-TCH-10, §6.3) |
| Cards | None at rung 1 |
| Agent | Mira |

The app declares no palette, no bell, no rail and no key listener of its own (D89).

A web address in a message is a link (`lib/links.ts`). It must start with `http://` or `https://`, hold only plain ASCII, and have no user or password. It opens in a new tab with `noopener noreferrer nofollow`. A link shows its real address. The marks `. , ) ! ?` at its end stay outside it.

**The notice.** "Our AI, Mira, reads this group for the company. These people can look it up: (the names). Ask (the admin) if you have a question."

On `TEAM_CHATS_FILES_ORGS` (FILES-6b, §7.15.9): "Our AI, Mira, reads this group for the company. We keep the messages, the photos and the files. These people can look them up: (the names). Ask (the admin) if you have a question." A copy is in `whatsapp_group_tools.py`, and `test_the_notice_is_the_one_of_the_page` keeps the two equal.

---

## 9. Verification commands

```text
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest tests/unit/test_team_chats_*.py tests/unit/test_wa_*.py tests/unit/test_wac_*.py tests/unit/test_reach_*.py tests/unit/test_whatsapp_export.py tests/unit/test_team_channel_*.py tests/unit/test_tenant_coverage.py tests/unit/test_org_purge_tenant.py tests/unit/test_admin_member_purge.py tests/unit/test_staging_minimise_r8.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_chat_parity.py -q -rs
uv run ruff check apps/services/gateway/gateway/team_channels apps/services/gateway/gateway/reach apps/services/gateway/gateway/routes/team_chats apps/services/gateway/gateway/routes/whatsapp_channel
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
cd apps/services/wa_group_trial && docker run --rm -v "$PWD:/src" -w /src golang:1.26 sh -c 'go vet ./... && go test ./...'
```

A SKIP is not a pass.

The runbook for support is `docs/team_chats_runbook.md`: remove a group, turn the flag off, the log lines and Mira's demo check (TC-L4, task 6164).

## 10. Owner acts

- The flip of `TEAM_CHATS_ORGS` on production, with the box named.
- To take a company off `TEAM_CHATS_OFF_ORGS` (TC-L8, task 6174). That list closes Team chats for one company while `TEAM_CHATS_ORGS` is `*`. It wins, also for Connect WhatsApp. To add a company closes, so support does it (`docs/team_chats_runbook.md` §4). On Aroh, the metadata key `aroh-team-chats-off-orgs` holds the list, so a render keeps it (task 6472). To take an id out of `AROH_TEAM_CHATS_OFF_ORGS` is the same owner act.
- One exported group for Demo 1.
- The company SIM for rung 3 (task 5112).
- The flip of `TEAM_CHATS_CONNECT_ORGS` to `*`, the first start of the service unit, and the move of the device that the owner paired on 2026-12-12 (§7.12, D272).
- The flip of `WHATSAPP_TEAM_NUMBER_ORGS` (D286, §7.12.8), and the first live direct message of a company number.
- A lawyer reads the notice before a customer uses it.
- The flip of `TEAM_CHATS_VOICE_ORGS` (TC-8b, §7.11). The flip asks one question. The group notice says only that Mira reads the group, and a voice note goes to a speech service. Must the notice say so, and must a group that is linked already post it again? The recommendation is yes to both.
- The flip of `TEAM_CHATS_FILES_ORGS` (FILES, §7.15). HathiLabs first, and only when the code of FILES-2 runs, because it writes the time that the list needs. The notice in the group must say that Metorite keeps the photos and the files, and on the flag it does (§8). The flip asks one question: is this notice right, and must a linked group get it again? The recommendation is yes to both. Before the flip, read `VmHWM` of the link service with a paired device, one file of 16 MB and one answer of Mira (FO-71b) at the same time. Nobody measured a connected device yet.
- The flip of `TEAM_CHATS_DAY_PUSH_ORGS` (TC-9d, §7.13.5), after the owner sees the push on a phone.
- The build flag `NEXT_PUBLIC_TEAM_CHATS_SHARE` (TC-L7, §7.14), after one test on a real Android phone. The test is: "Export chat", "Without media", the app in the sheet, and the dialog with the file.

## 11. What this changed in other specs

Done on 2026-12-10, after PR 4288 merged:

- `whatsapp_bots.md` WB-46 decision 2: a group message is a `team_channel_messages` row.
- `front_office_apps.md` §2.7: the store, TR1, TR5 to TR7, TR9, TR10, and the rows FO-70a, FO-70d, FO-71a and FO-71b.
- `whatsapp_assistant_channel.md` §19: the people who read a group, and the store.

Done on 2026-12-12, for D272 (task 6218):

- `front_office_apps.md` §2.7: TR1, TR5 and TR10 now name every org, the flag `TEAM_CHATS_CONNECT_ORGS` and the pairing in the app. TR2 asks for a company number in the words of the page. The rows FO-70a and FO-71a point to §7.12.
- `whatsapp_assistant_channel.md` §19: the listen-only link is for every org. The tag and the answer stay for Hathi Labs only.

Done on 2026-12-29, for D286 (task 7171):

- `front_office_apps.md` §2.7: TR5 and TR8 name the direct message to a linked member.
- `whatsapp_assistant_channel.md` §19 and `proactive_reach.md` §2.2: the company number also writes to its own team.
