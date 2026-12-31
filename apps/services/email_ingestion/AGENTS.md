# Email Ingestion — Multi-Provider Email Sync Engine

History of this file is in git (git log -p).

## Purpose

Fetches emails from connected email accounts (Gmail, Microsoft 365, IMAP/SMTP)
and stores them in the Postgres `email_messages` cache for fast UI queries.
Also provides an aiosmtpd inbound SMTP server for receiving mail directly
(no vendor lock-in) and a background sync scheduler.

## Ownership

- Owner: Metorite Core team
- Path: apps/services/email_ingestion/
- DB: email_accounts, email_messages, email_attachments, email_folders, email_sync_log

## Architecture

```
providers/
├── base.py        — Abstract BaseEmailProvider, the dataclasses (EmailMessage, SyncResult and the others) and RefreshingBearer
├── gmail.py       — Gmail REST API provider (OAuth 2.0)
├── outlook.py     — Microsoft Graph provider (OAuth 2.0)
├── imap.py        — IMAP/SMTP provider for generic email servers (imaplib + smtplib)
├── factory.py     — build_provider, the one name-to-class seam
├── app_credentials.py — oauth_app, the one reader of the OAuth app credentials
inbound.py         — aiosmtpd inbound SMTP receiver (persists to email_messages)
addresses.py       — the one parse of an address header (From, To, Cc, Bcc)
mail_policy.py     — the parse policy of a stranger's mail, with a limit on each header
scheduler.py       — Background sync scheduler (per-account asyncio tasks)
persist.py         — the message upsert
reconcile.py       — the reconcile of rows that the provider deleted
post_sync.py       — the hooks after a sync, and their flag readers
hard_resync.py     — the Hard resync: its refusals, its range, its words and its delete
import_window.py   — the import floor: the ceiling, the range and the floor
window_policy.py   — the one owner of `max_days`, and the one reader of `EMAIL_SYNC_WINDOW_CHOICE` and `EMAIL_HISTORY_EXTEND`
storage.py         — the storage meter, the limit, and the removal of older mail
html_tier.py       — the HTML hot window and its two flags
llm_cap.py         — the cap and the daily budget of the email model calls
auth_failure.py    — the one classifier of a sign-in failure, and the ladder of the wait after one
```

A bare test file name below is under `tests/unit/`. Keep the contract numbers,
because specs cite them.

## Providers

All providers implement the `BaseEmailProvider` abstract interface:
- `authenticate()`, `list_folders()`, `list_messages()`, `get_message()`
- `send_message()`, `modify_message()`, `trash_message()`, `get_attachment()`
- `sync_messages(history_id)` — incremental sync. It returns `SyncResult` with a `messages` list. It takes `catch_up`, the watermark after a pause, and `delta_shadow`.
- `import_batches(since, until, size)` — the import in lists, newest first across every folder.
- `estimate_window(since, until)` — the count of the mail of an import window, for `GET /email/accounts/{id}/import/estimate`. It reads no database row. Gmail and IMAP set `ESTIMATE_EXACT = False`.
- `get_inline_images(...)` — the parts of one message with a Content-ID, for the `cid:` pictures of the reading pane. It answers `InlineRead`, and IMAP gives none.

## Key Contracts

1. **SyncResult.messages** must hold full `EmailMessage` objects. The sync endpoint and the scheduler both persist from it.
2. **ON CONFLICT (account_id, provider_message_id) DO UPDATE** makes a sync idempotent. A deleted message moves to `folder='TRASH'` locally.
   - Only a marker with `EmailMessage.deletion_marker` deletes a row in `drafts`. Never key the rule on the subject.
   - `persist.upsert_message` reclaims a re-keyed row only with `reclaim=True`. Only Outlook sets `REKEYS_MESSAGE_IDS`, and a new caller names `reclaim=`. Fence: `test_email_rekey_reclaim.py`.
   - Only Outlook sets `forwards_natively`. A 413 of Graph raises `OutlookMailTooLarge`, a `ProviderMailTooLarge`. Fence: `test_email_forward.py`.
3. **history_id format is provider-specific:**
   - Gmail: the historyId as ASCII digits, or `{"held_cycles": <n>, "history_id": <id>, "v": 1}` while a failed fetch holds it. Other text is no cursor.
   - Outlook: NULL, or the JSON cursor of the delta shadow. The sweep never reads it.
   - IMAP: `"{last_uid}:{uidvalidity}"`. A UIDVALIDITY change reads the newest mails and the mail since the catch-up point.
4. **Credentials** are AES-256-GCM encrypted JSONB in `email_accounts.credentials_encrypted`, decrypted at sync time through `acb_llm.key_store`.
   - The blob holds the member's tokens only. The OAuth app credentials come from settings through `oauth_app`, and `build_provider` passes them in.
   - Do not add a fallback to the blob, because that keeps a revoked secret alive. The Microsoft authority for mail is always `common`. Fence: `test_email_connect_backend.py`.
5. **received_at** must be a timezone-aware datetime. Never leave it `None`, because it is the main sort key of the message list.
   - Task 5248: `outlook.partial_item_reason` marks a Graph item as `EmailMessage.update_only`. That is an item with no `receivedDateTime` and no `internetMessageId`, or an id with `/` or `+`. `persist.upsert_message` inserts no such item, and it writes only `known_state` on a stored row. Do not convert an id from `/+` to `-_`. Fence: `test_email_outlook_stub_rows.py` (R8).
   - DIG-1 (task 5252): `persist.refusal_class` is the one rule of an empty shell, for every provider. `upsert_message` refuses such a message after the `update_only` branch and before the reclaim. It returns False and writes no row. A recipient or an attachment keeps a message, and the label learner gets no refused message. Do not add a provider or an id form to the rule. Fence: `test_email_persist_refuse.py` (R8).
   - Task 6635: only a message with `categories_authoritative` True feeds the label learner. `scheduler._write_kept` is the one place of that test. IMAP, and Gmail with no label list, say False, and `persist` keeps their stored labels. A test fake that stands for Outlook sets True. Fence: `test_email_mark_done_r8.py`, section 6b (R8).
   - Task 6640: a Gmail mail with a user label id that the list does not name says False too. So does an empty Gmail list, and an Outlook item with no `categories` key. The provider reads the list again once for each unknown id, never once for each mail.
   - Task 6640: `email_messages.labels` is the label set that the PROVIDER gave at the last honest read. Only `persist` writes it. Never write it from an act of Metorite. Fence: `test_only_persist_writes_the_label_set_of_the_provider`.
   - Task 6640: when the list names some ids of a mail and not all, the read adds the named labels and removes none (`EmailMessage.unnamed_labels`, `scheduler._add_named_labels`).
   - Task 6640: the INSERT writes `labels` also from a dishonest read, and an IMAP row keeps the flags of its first insert there. Only the UPDATE asks `categories_authoritative`.
   - Task 6640: a label that Metorite takes off at the provider must also leave `categories`. Call `actions.remove_label`, or `actions.mirror_removal` after the push. If not, the next sync stores a false EXCLUDE pattern.
   - Task 6640: `scheduler._judge_label_moves` compares each read with that column, and the learner stores a sender pattern only from `EmailMessage.label_moves`. A status correction does not read it, because `stale_labels` owns that case. A label that the provider took also needs a place in `labels_listed_now`, which is one provider call for the sync. Give the hook each changed mail, because the cleaner of task 3995 needs it. Fence: sections 6c and 6d of the same file (R8).
   - Task 5528: `scheduler._write_messages` writes a batch in ONE savepoint, never one for each mail. `persist.strip_nul` removes NUL and each lone surrogate before the bind, through `acb_common.pg_text.storable`. Only a batch that Postgres refuses runs again with a savepoint for each mail (`_upsert_isolated`). Fence: `test_email_batch_write.py` (R8).
6. **The bearer goes on each request.** Gmail and Outlook pass `auth=RefreshingBearer(self)` and set no `Authorization` header.
   - On a 401 it refreshes once under `_refresh_lock` and sends the request once more. A second 401 goes back to the caller.
   - When the token endpoint refuses a refresh (`_refresh_refused`), that token gets no second refresh. Fence: `test_email_provider_401_retry.py`.
7. **One cap and one daily budget for the email model calls.** `llm_cap.py` owns both, imports no `gateway` module, and reads the tenant from `acb_common.db.current_tenant`.
   - A mailbox job opens `automation_job` or `automation_scope`. A member-driven call never opens it.
   - `llm_slot` wraps the leaf model await only, never an enclosing function. The AST fence finds a model await outside it.
   - 🔴 `enforce` of the budget on a box is OWNER-GATE. A Redis fault opens a breaker, and the call runs. Fence: `test_email_llm_cap.py`.
8. **The Gmail parse.** `GmailProvider.get_message` is the one caller of `_parse_gmail_message`. Fence: `test_gmail_parse.py` (fixtures in `tests/unit/fixtures/gmail/`).
   - `_iter_gmail_parts` is the one walk of the MIME tree. Do not add a second walk.
   - `_fill_attachment_bodies` fetches a body part by `attachmentId` once, within `GMAIL_FILL_MAX_BYTES`. Do not lift that cap for one route.
   - `internet_message_id` keeps its angle brackets and its case, because `automation/identity.py` compares with `=`. Only the system labels set the folder.
9. **The Gmail client seam.** `_get_client` sets `auth=GmailBearer(self)`, which adds the Gmail rate limits to each call. Do not add a retry at a call site.
   - Only an idempotent request goes again, so a send never goes out twice. A new POST that a second try cannot change goes into `_REPEATABLE_POST_ACTIONS`.
   - A spent rate limit raises `GmailRateLimited`, so the sync fails and the cursor stays. Fence: `test_gmail_rate_limits.py`.
10. **The Gmail history cursor** lives in `email_accounts.last_history_id`.
   - `scheduler._seed_before_import` seeds BEFORE the import. A failed seed never stops new mail.
   - A finished page moves the position to the `id` of its last record, never to the `historyId` of the answer. A 404 means a stale cursor and reseeds.
   - Fence: `test_gmail_history_cursor.py` (R8 cases).
11. **Gmail send and drafts.** `_build_gmail_mail` is the one MIME builder of `send_message`, `create_draft` and `update_draft`. Do not add a second one.
   - The local row holds the MESSAGE id of a draft, and `update_draft` returns a new one. A caller moves its row to that id.
   - `update_draft` reads the draft's files and inline parts back from Gmail (`_draft_files`), and a failed read fails the update. Fence: `test_gmail_send_and_drafts.py`.
12. **The Gmail import.** `GmailProvider.import_batches` pages one `messages.list` of all mail. Do not put back a list for each label.
   - A 5xx or a transport error fails the import, and the next cycle resumes. `IMPORT_MAX_PAGES` caps it.
   - Fences: `test_gmail_import.py`, `test_email_import_batches.py` (R8).
13. **A file on an Outlook draft.** `_attach_files` adds each file or raises `ProviderAttachmentFailed`. Fence: `test_outlook_attachments.py`.
   - Upload-session PUTs go through a client with no auth, never the Graph client. No error text or log line holds the upload URL (`_UploadUrlFilter`).
14. **The Gmail move and the filter list.** Fences: `test_gmail_move_and_filters.py`, `test_move_into_sent_refused.py`.
   - No provider moves a mail into Sent or Drafts (`MOVE_REFUSED_FOLDERS`). Read the folder after a move only through `local_folder_after_move`.
15. **The Gmail reconcile.** The confirm asks Gmail by the provider id through `message_gone`, never by the Message-ID. Do not give Gmail a `message_exists`.
   - Only a 404 with the reason `notFound` is a delete. Rows in drafts stay out (`import_reconcile_skips_drafts`). Fence: `test_gmail_import.py`.
16. **The size of a Gmail mail.** `GmailProvider._write_mail` is the one write of a send or a draft. Do not send a write around it.
   - Never use `files=` for the upload, because it builds `multipart/form-data`. A mail over `GMAIL_MAIL_MAX_BYTES` raises `GmailMailTooLarge`. Fence: `test_gmail_mail_size.py`.
17. **The To of a reply draft.** `create_draft` takes a keyword-only `exact_to: bool = False`. The fence counts its callers, and a new caller fails it. Fence: `test_outlook_draft_cc.py`.
18. **The HTML hot window.** `html_tier.py` is the one owner of the window and of `EMAIL_HTML_FROM_PROVIDER` and `EMAIL_HTML_HOT_ONLY`. Fence: `test_email_html_tier.py`.
   - No other module reads the two flags or writes the number 90 next to `received_at`. Neither `html_tier.py` nor `import_window.py` imports the other.
   - A new writer of `body_html` uses the same rule and joins `ALLOWED_HTML_WRITERS`. `_html_to_text` is the one text maker, and it runs in linear time. Fence: `test_email_html_hot_only.py`.
19. **The IMAP trash.** `_trash_inbox_uid` in `providers/imap.py` runs each trash command with INBOX selected. A UID names a mail in one folder only.
   - It uses UID MOVE, or UID COPY with a STORE and a UID EXPUNGE of that one UID. It never sends a plain EXPUNGE, because that removes mail that another client flagged.
   - It raises, and removes nothing, with no Trash folder, a UID that is not in INBOX, or a copy that is not OK. Fence: `test_email_imap_trash.py`.
   - A stored UID can name another mail after a change of UIDVALIDITY. So the trash takes the stored Message-ID as `message_id=`, reads the Message-ID at the UID with `BODY.PEEK`, and compares the two.
   - A mismatch raises and moves nothing. A missing Message-ID on either side does the same. Fence: `test_email_imap_trash_uidvalidity.py`.
   - Each caller that has the row calls the trash through `base.trash_checked`. The gateway reads the stored value with `core._trash_message_id` or `core._trash_message_ids`. A call with no `message_id` fails closed on IMAP. Fence: `test_email_imap_trash_uidvalidity_r8.py` (R8).
20. **The parse of an address header.** `addresses.py` is the one parse, for IMAP, the inbound receiver and Gmail (task 4016). Never take the text inside the first `<...>` pair, because a display name can hold `"<ceo@company.test>"`.
   - It splits the RAW header and decodes a display name only after the split. IMAP and the inbound receiver read the raw value through `raw_header_values`, never `str(msg.get(...))`.
   - `parse_sender` gives an empty address for a sender that is malformed or ambiguous, never a guess. Two `From` headers with different addresses give an empty address too.
   - Each address outside quotes and comments must be the sender. So `john@x.com <john@x.com>` keeps its sender, and `ceo@company.test <mallory@evil.test>` gets none.
   - More than `SENDER_MAX_VALUES` `From` values, or more than `SENDER_MAX_CHARS` characters in all, give no sender. The policy parser is slow on some text, and the receiver runs on the event loop.
   - The parse never raises, and a name or an address holds no NUL. In `providers/imap.py`, the sync logs and skips one message that does not parse, so the rest of the batch stays. Fence for the NUL: `test_email_from_nul_r8.py` (R8).
   - Fence: `test_email_from_parser.py`. It also refuses a `split("<")` in this package.
   - The capture of an email (`gateway/routes/tasks/capture_email.py`) shows a stored sender through `_sender_label`. A name that holds `@` or `<`, and is not the address, shows the real address. Fence: `test_capture_email_sender_label.py`.
   - ⚠️ Only the capture does this. The mail list, the conversation view and the CRM timeline still show the display name alone.
   - A body charset that Python does not know reads as UTF-8 with each bad byte replaced (`imap._decode_body`), so the sync stores that mail. Fence: `test_email_imap_body_charset.py`.

21. **The IMAP import by date** (task 5225, `email_app_master_plan.md` §10.4.18). `IMAPProvider.import_batches` plans INBOX and Sent with `UID SEARCH SINCE`, orders them by `INTERNALDATE`, and reads newest first.
   - A UID order is not a date order. Do not read the newest N UIDs as an import.
   - Each UID search says `UID <set>`. A bare set names sequence numbers.
   - A change of UIDVALIDITY plans the rest again by date. A read uses `BODY.PEEK[]`.
   - The sweep cursor never passes a mail that the sweep did not read.
   - `list_messages` pages down to the ceiling. Its token holds the UIDVALIDITY and the lowest UID.
   - A Sent mail has the id `<mailbox>:<uid>`. The sweep reads INBOX only, because its cursor covers one folder.
   - Do not import IMAP Drafts. The send and the edit of an IMAP draft row can lose data (§10.4.18).
   - Fences: `test_email_imap_import.py`, `test_email_imap_import_r8.py` (R8).
22. **The IMAP reply headers.** `imap._reply_header_id` gives the value of `In-Reply-To` and `References`, for a send and for a draft.
   - A UID is a provider id and never a Message-ID, so it never goes into a header. Fence: `test_email_imap_reply_headers.py`.
23. **A file of an IMAP mail** (task 6029, `email_app_master_plan.md` §10.4.12). The stored id of the file is its place in `imap._file_parts`, and not a MIME section.
   - ⚠️ The import and the read of a file share `_file_parts`. A change of its rule gives a stored id to another file, so it needs a migration of the stored ids.
   - `IMAPProvider.get_checked_mail` reads the body and some files of one mail in one fetch. It uses `BODY.PEEK[]`, after `RFC822.SIZE` passes `FILE_MAIL_MAX_BYTES`. `get_attachment` refuses, because an ordinal alone can name another file.
   - 🔴 An IMAP UID can name ANOTHER mail after the server builds the folder again. The IMAP parse sets `provider_id_reusable`, and `persist._empty_row_of_another_mail` empties a row with another Message-ID before the upsert. A new column that the upsert keeps, or a new table on the row id, joins it. `persist.OTHER_MAIL_SQL` is the one text of the rule, and the facts job of the gateway uses it too (MIQ-9m). Fence: `test_email_row_of_another_mail_r8.py` (R8).
   - The part must have the stored name and size, and the mail must have the stored Message-ID. Else it is a `ProviderFileRefused`, and never another file. A search for a moved mail leaves out Junk, Trash and Drafts. Fence: `test_email_imap_files.py`.
24. **An inline file and an attached mail** (task 6040, `email_app_master_plan.md` §10.4.12).
   - `base.inline_document` is the ONE rule for an inline part that is a file. Gmail, Outlook and IMAP use it. An inline picture is not in it.
   - Old IMAP mail gets its inline files from the hook `fill_old_mail`, last in a loop cycle. The gateway owns it (`transport/imap_inline_files.py`). Fence: `test_email_imap_inline_backfill.py` (R8).
   - The hook `store_attachment_texts` queues the file text of new mail in each cycle (WS-MIQ MIQ-2). The gateway owns it (`transport/attachment_texts.py`), and it reads its flag before any session. Fence: `test_email_attachment_texts_r8.py` (R8).
   - The text fill (`body_backfill`) stores the row of EACH file with the text, in one transaction (WS-MIQ MIQ-9i). The facts job reads a file from its row. Do not filter that list. Fences: `test_email_upsert_guard.py` and `test_email_insights_job.py` (R8).
   - ⚠️ An IMAP inline file has its own ids (`i` and its place in `walk()`). Never count it with the attachments. Fence: `test_email_imap_files.py`.
25. **The read of a stored IMAP mail** (task 6066). A stored UID can name another mail. So each read that shows or stores the text of a row calls `base.read_stored_mail`, with the `StoredMail` of the row. The gateway gets it from `core._stored_mail`.
   - IMAP proves the mail by its own Message-ID. A row with none, or with an id that Python cut, also needs the arrival date. With no proof it raises `ProviderFileRefused`, and the caller shows no text and writes nothing.
   - ⚠️ `get_message` and `get_message_body` prove nothing. A write of a fetched body asks `body_backfill.still_the_mail` first. Fence: `test_email_imap_checked_read.py`.

## Inbound SMTP Server

`inbound.py` runs an aiosmtpd SMTP server that accepts inbound emails and
persists them directly to `email_messages`. The gateway lifespan starts and stops it.

- Config: `EMAIL_INBOUND_HOST`, `EMAIL_INBOUND_PORT`, `EMAIL_INBOUND_ACCOUNT_ID`
- Wire your domain's MX record or email forwarding at this host:port

## Background Sync Scheduler

`scheduler.py` manages per-account asyncio tasks that call `_sync_account()` in a loop.
- The gateway lifespan launches it unconditionally. The kill switch `EMAIL_SYNC_ENABLED` (default on) lives INSIDE `start_background_sync()`, never at the call site. Fence: `test_launch_defang_kill_switches.py`.
- **Tenancy.** The scheduler opens no engine of its own. The startup sweep reads `organization` unbound, then opens one `tenant_session(org)` for each organization. `_sync_account` raises `TenantUnbound` with no tenant.
- ⚠️ **No `commit()` inside a `tenant_session` block**, because a commit ends `SET LOCAL`. Give each phase its own `tenant_session(org)`. Fence: `test_email_scheduler_tenancy.py`.
- ⚠️ **No session across an external call.** Read in one block, call the provider or the model with no session open, then write in a second block.
- ⚠️ **The error path keeps refreshed credentials.** Microsoft can rotate a refresh token on use. Fence: `test_email_provider_401_retry.py`.
- ⚠️ **The import floor binds every sync, and the ceiling binds every path.** `import_window.py` is the one owner of the ceiling (180 days), the range and the floor. Do not write a second date rule. Fence: `test_email_import_floor.py`.
  - **The start of the imported mail (MIQ-9s).** `held_from` says how far back the mail goes with no gap. ⚠️ Never read `import_since` alone for that: it is the date that was asked for. Fence: `test_the_start_of_each_phase`.
  - **The window of a mailbox (WS-17 HIST-1).** `window_policy.window_max_days(row)` is the one source of `max_days` for `sync_floor`. It gives 180 days while `EMAIL_SYNC_WINDOW_CHOICE` is off, while `html_tier.hot_only()` is false, or for a row with `window_chosen_at` NULL. Else it gives the chosen window, at most `MAX_WINDOW_DAYS` (730).
  - The scheduler passes it to `sync_floor` and sets `provider.window_max_days`, which the IMAP import reads. Never pass a literal `max_days`. Fence: `test_email_import_floor.py` (section 10 and the R8 section 11).
  - **The history run (WS-17 HIST-2).** A cycle in the phase `history` reads one share below `import_reached_at` with `history=True`, then sweeps new mail. Each statement of the run holds `WHERE import_phase = 'history'`, so Stop wins. ⚠️ The recurring sweep takes `import_window.sweep_floor`, never a floor below `history_before`. The run never writes `initial_sync_done` or the phase `limit`. Fences: `test_email_history_extend.py`, `test_email_history_extend_r8.py` (R8).
- ⚠️ **The import runs in batches.** `_write_messages` is the one write of phase (c). A failure never stops new mail: the recurring sweep runs after each import. Fence: `test_email_import_batches.py`.
- ⚠️ **A sweep folder that stops short keeps the watermark.** Only a cycle of the loop (`from_loop=True`) counts a miss. After `CATCH_UP_MAX_MISSES` misses the watermark moves on.
- ⚠️ `_skips_folder` in `providers/outlook.py` is the one rule for a 403 or a 404 on a folder. An Outlook import pages by time, never by `$skip`.
- ⚠️ **The Graph delta runs in shadow only, and the sweep stays the one writer.** `scheduler.outlook_delta_mode` is the one reader, and `on` resolves to `shadow`.
  - 🔴 `_graph_link` checks that each link starts with `GRAPH_API_BASE` and a slash, or the bearer goes to another host.
  - 🔴 A value other than `off` on a box is OWNER-GATE (`enforcement-flip`). Fence: `test_outlook_delta_shadow.py`.
- ⚠️ **Three guards protect the reconcile of a member-act import** (`reconcile.import_reconcile_candidates`, the 50-row and 2% skip, `trash_import_rows`). A failed lookup keeps its row.
- ⚠️ **Each mailbox has a storage limit.** `storage.py` is the one owner of the limit, the meter and the removal, and it imports nothing from `providers`.
  - The meter sums `pg_column_size`. Do not use `octet_length`. The removal deletes Metorite's copy only and skips `drafts` (`KEPT_FOLDERS_SQL`). Fence: `test_email_storage_limit.py`.
  - **The resume (EM-T6f).** A loop cycle resumes an import in the phase `limit` when the meter is under the limit by `storage.resume_margin_bytes()` (20 MB, or 1% of the limit). `storage.import_resumes` is the one rule, and `storage.resume_import` is the one conditional write. Phase (a) calls them under the mailbox lock. `STORAGE_RESUME_GAP_SECS` lets one mailbox resume in each gap.
  - **The meter of an import.** Do not run the full meter after each batch. `storage.ImportMeter` runs it after the first batch and near the limit, at most `IMPORT_FULL_METERS` times in a run. Each other batch adds the growth of its own rows.
  - **The share of a cycle.** `scheduler._cycle_mails` is the one rule. An import that goes on from `import_reached_at` reads at most `RESUME_CYCLE_MAILS` (1,000) in a cycle, so the sweep runs between the shares (Q2). Fences: the `email-storage-t6f-*` set in `test_email_storage_limit.py`.
  - **The end of an import (EM-T6g).** `done` means "read with no gap down to `import_since`". An end writes the start through `import_window.true_start_sql`, and a share pauses only when `import_window.share_moved` says yes. A provider that clamps its floor again must set `import_floor`. The days of an import that is not finished count from `import_window.choice_anchor` (part A), and the sweep and each member act count from now. A removal ends a history run only when no gap is left (HIST-4). Fences: `test_email_import_from_choice_r8.py`, `test_email_import_true_start_r8.py` and `test_email_history_extend_r8.py`.
  - **A long pause (EM-T6i, D-EM-86).** `import_window.sweep_floor` goes back to the last good sync, 730 days at most, when a pause is longer than the window. The provider call and `_drop_below_floor` take the same value. A sweep that leaves new mail for the next cycle must set `rate_limited`, or the watermark moves past that mail. A sweep that read nothing must set `catch_up_incomplete`, because nobody reads `errors`. The range of a member act binds its import, never its sweep. A resync keeps the cursor after a long pause (`_apply_resync`). After a shorter pause it replaces the cursor only when its import read everything (`_reset_cursor_after_import`, EM-T6j). A folder list or a label that failed is no good sync. A Stop and the storage limit write the start through `import_window.cut_start_sql`. Fence: `test_email_long_pause_r8.py`.
  - **The Hard resync (EM-T6h, D-EM-84).** `hard_resync.run` is the one act that deletes mail to read it again. It deletes only after the first batch of the real import, in one transaction with the state of a first import. ⚠️ A mail that may not come back stays, so do not take a line out of `_GOES`. A provider names the folders that it reads in `import_folders`. An import that cannot read a folder now must raise, and never end as `done`. While that read is open (`_waits_for_folders`), the import never takes a short folder list. The scheduler sets `import_waits_for_all`, and the provider then raises where another import skips a folder or a mail. Fence: `test_email_hard_resync_r8.py`.
- ⚠️ `post_sync.triage_once_per_cycle` is the one reader of `EMAIL_TRIAGE_ONCE_PER_CYCLE`, and `post_sync.status_skips_rule_match` of `EMAIL_STATUS_SKIPS_RULE_MATCH`. Fence: `test_email_triage_once.py`. `post_sync.classify_one_at_a_time` is the one reader of `EMAIL_CLASSIFY_ONE_AT_A_TIME` (H-285, default off). With it on, a second classify of one mailbox skips while the first runs, in one gateway process. Fence: `test_email_classify_one_at_a_time.py`.
- ⚠️ **A sign-in failure waits on a ladder** (task 4211). `auth_failure.py` is the one classifier (`is_auth_failure`, `needs_reconnect`). The gateway imports it and keeps no copy of the pattern.
  - Before each sync, the loop reads the account and the newest sync-log rows in one query (`_auth_wait_left`). It waits 1 hour after the first sign-in failure since the last success, then 6 hours, then 24 hours.
  - The wait comes from the database, so a restart keeps it. A reconnect or a success clears `sync_error`, and the wait ends.
  - A tick in the wait calls no sync and no hook and writes no log row. A manual sync never reads the wait. Fence: `test_email_auth_wait.py` (R8 cases).
  - `authenticate` gives False only for a refusal of the provider. A timeout, a network error, a 5xx or a 429 raises `ProviderSignInUnchecked` (`base.sign_in_fault`), and its text holds no URL. Do not catch it into False. Fence: `test_email_sign_in_check.py`.
- Interval: `email_accounts.sync_interval_secs` (default 300s)
- `refresh_account_sync(account_id, organization_id)` and `remove_account_sync()` serve the CRUD routes. The organization comes from the session or the verified OAuth state, never from request input.
- ⚠️ **Call `remove_account_sync` with no session open**, because it waits for the loop task. Fence: `test_email_disconnect_order.py`.
- ⚠️ **One sync at a time for each mailbox.** Call `_sync_account` and never `_sync_cycle`. A new call must pass a constant mode, with no session open. Fence: `test_email_sync_one_at_a_time.py`.
- ⚠️ **A member act that is not a sync holds the same lock through `hold_mailbox`.** Do not add a second lock beside it.
- `get_scheduler_status()` returns state for health checks.

## Dependencies

- `aiosmtpd>=1.4.6` — inbound SMTP server
- `sqlalchemy[asyncio]>=2.0` — async Postgres access
- `asyncpg>=0.29.0` — Postgres driver
- `httpx>=0.27.0` — HTTP client for REST APIs (Gmail, Outlook)
- `acb-llm` — credential encryption/decryption
- `acb-common` — settings, logging

## Child DOX Index

None — leaf directory.
