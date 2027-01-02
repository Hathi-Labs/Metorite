# STU-FILE

Tier: HIGH

Gate: AGENT-SAFE. Prerequisite MT-1g-2 holds the OWNER-GATE step OD-9. Each flag flip is `enforcement-flip`

Verified against code at `9e9466147b` (`origin/stu-landing`), 2026-12-09. Task 5760. Rounds 2 and 3 apply the findings of an independent review and its re-review.

**Status (2026-12-22).** Slices 1 to 4 are built and dark: tasks 5769 to 5772. Their migrations are 673 and 674. Slices 1, 3 and 4 merged in PR 4219, and slice 2 in PR 4249. Slices 6 to 9 are built and dark: tasks 5774 to 5777. Slice 5, the sweep, merged in PR 4465 (task 5773). Slice 10 is built (task 5778): `dev_up.sh --files` and the live browser test pass on a local stack. The follow-ups are tasks 6451 and 6454. The owner answered the questions Q1 to Q3 on 2026-12-09, and each answer is the recommendation.

**The ready screens (task 6781, 2026-12-25).** The ready form has a file picker for a `file` field, one or many. It uses the upload route of this row, behind `STUDIO_FILE_UPLOAD_ORGS`. A get or a list answers `files`, which is `{id: {name, mime}}`, for each file that the member may open. A table shows the name. The record page shows the name, a small picture and a download. A viewer gets no name of a render, and no name while the live version differs from the installed one. Fence: `test_studio_file_upload_r8.py`.

## What

**A member puts a real file into a `file` field of a Studio record, and sees it again later.** Examples are a receipt photo, a proof-of-delivery PDF and a site photo. The owner said on 2026-12-09 that the storage, the tenancy, the access and the limits of Studio files must be sound before anyone builds them.

### What fails today

- The kit `FileDrop` gives `File` objects and uploads nothing (`src/lib/studio/kit/app.tsx`, `FileDropProps.onFiles`).
- A screen then puts a `File` in `door.run` args. `realDoor.ts` sends `JSON.stringify(body)`, so the gateway gets `{}`.
- The store takes only `{"id": "<file uuid>"}` (`studio_fields._file`). The id must name a row of `studio_record_files` (D13b-2, `objects_store._check_files`).
- A create that names a file id gets 422 (`objects_store._refuse_files_on_create`), because `record_id` is NOT NULL with a foreign key.
- No route takes the bytes of a file. `files_store.put_file` has two callers: the render of D13c, and the picture of a product (OI-6b-5a).
- The preview gives each file field a fake value. `sampleRows.one()` gives a fake UUID, and `makeRefusingDoor` gives `sample-<key>-<n>.pdf`.
- `ai_studio.md` §19.6 said "A `file` field holds an `attachments` id". That was stale. The id is a `studio_record_files` id (migration 523). This row corrects the line.

### The shape

The screen asks for a file. The **parent page** opens the native file picker, reads the file that the member picks, and uploads it. The screen never holds the bytes and never names the file. The gateway checks the bytes, puts them in the one object store, and writes a **staged** row with no record. The screen gets `{id, name, mime, size}`.

The screen then saves `{"id": ...}` with the usual create or update. That write **claims** the staged row for the record. It passes the door, the card and the row rules, as each write does. A later write that removes the file **releases** its row. A daily sweep deletes the released rows, the staged rows that nobody saved, and each object that no row names.

## The decisions

### Q1. Where the bytes live: the object store

**Decision.** The bytes of an upload go to the one object store, through `acb_common/object_store.py` only. Postgres keeps the metadata row in `studio_record_files`. With `OBJECT_STORE_ENABLED` off, the route refuses the upload with a plain sentence. It never writes the bytes into Postgres.

**Why.**

- D108 (owner, 2026-10-20) decides it. Item 1 names one store for file bytes. Item 4 says that a new upload path writes to the store from the day the seam is on. The seam says "Postgres keeps rows a query reads. This store keeps file bytes".
- Production Supabase (`wbjpwtxigkileyjsgahk`) already had one outage from a small plan with a full I/O budget (2026-10-07). The database was 2.66 GB on 2026-11-02, with email at 77%. Member files in BYTEA would grow the database, the nightly `pg_dump`, the restore drill and the restore time with each upload.
- Storage costs about $0.02 for each GB each month (D108), and the database disk costs more.
- The seam checks the org prefix of each key, so the store keeps each tenant apart (D108 item 2).

**The key.** `object_store.put_bytes(UPLOAD_SLUG, data, content_type=<the stored type>, organization_id=<the session org>)`.

- `files_store.UPLOAD_SLUG` is `"studio-files"`. So the key is `<org>/studio-files/<32 hex>`, from `new_key`.
- The slug is for this upload only. A later Studio writer takes its own slug, so the sweep of Q9 never deletes its keys. A fence holds that only the upload route puts with this slug (slice 2).
- The org comes from `user.organization_id`, never from request input (R5).
- The key has no suffix, and no part of it comes from the name of the file.

**The row.** `studio_record_files` keeps the id, the org, the package, the object, the record, the field and the name. It also keeps the stored type, the size, `app_version` and `created_by`. Four columns are new: `sha256`, `source`, `object_key` and `released_at`. `files_store.py` stays the one module that runs SQL on the table.

**Two kinds of row.** A render (D13c) keeps its PDF in `content`, as today. Task 701 (MT-1g) moves those bytes later, and this row moves none of them. An upload holds `object_key`, and `content` is NULL. A CHECK holds that each row has exactly one home for its bytes. The serve route reads both kinds (Q7).

**The prerequisite.** Production has no bucket yet. **MT-1g-2** of `saas_multitenancy.md` must land first: the buckets, the files user, the storage policies, the secrets entry and the nightly copy into the off-box backup. Its Auth provider step OD-9 is OWNER-GATE. Round 2 adds a list of the keys under one prefix to the done-when of MT-1g-2, because the sweep lists.

The Aroh deployment uses the `gcs` backend instead (`docs/aroh_files_mail_backup.md` §1). There the Storage Object Admin role on the bucket is still missing.

### Q2. The route and its door order

**Decision.** One route, `POST /studio/packages/{pid}/objects/{name}/files?field=<key>&name=<file name>`, in `routes/studio/files.py`. The body is the bytes of one file. Only the parent page posts it (Q6).

The route names no record. A staged row has `record_id` NULL until a create or an update claims it (Q3). So a new record with a file needs one write and one card, not two.

**Why no record in the path.** `record_id` is NOT NULL today, so a staged row would need a record that exists. Then a screen that makes a record with a photo needs a card for the create and a second card for the update. A staged row with no record removes that second card.

**The order.** Each check runs before the next one. It follows `invoke._check` and the serve route.

1. The switch `STUDIO_ORGS`, then `STUDIO_FILE_UPLOAD_ORGS`. A dark org gets 404 with no session and no body read.
2. The ids. A package id that is not a UUID gets 404. An object name outside `NAME_PATTERN` and a field key outside its grammar get 404 too. A name of 0 or more than 255 characters gets 422 `file_invalid`. So does a name with a control character or an invisible character (`acb_skills.untrusted.is_invisible`). So does a name that is blank to the eye. The two joiners of `app_requests.JOINERS` stay legal after an Indian letter, because Hindi and Tamil need them. The card must show the whole name (Q3).
3. The size. No `Content-Length`, or one over `MAX_UPLOAD_BYTES`, gets 413 `file_too_large` before the body read.
4. The store. `object_store.enabled()` false gets 503 `files_off` with "File uploads are not ready for this workspace yet." before any session.
5. The residency. For an org on `STUDIO_RESIDENCY_ORGS`, `studio_residency.require_path(org, "object_store")` runs. The registry holds the region of the store as `unknown` until MT-1g-2 lands the Mumbai bucket. So such an org gets 409 `residency_refused` with the sentence of the guard.
6. The upload slots, before session A and before the body read (Q5). The member and the org come from the auth, as the door takes its slot before its session (`invoke._slot`). A member or an org past its bound gets 503 `store_busy` with `Retry-After`. The slots go back when the request ends.
7. Session A, with `tenant_session()`, in the order of `invoke._check`:
   - `reach.reach_package`. No package gives 404. A paused package of the owner gives 423 `package_paused`.
   - The connection gate of I1a (`invoke._needs_connection`), with the id of the declared write. A refusal gives 409 `needs_connection`.
   - The declaration. The manifest must declare `object:<name>.create` or `object:<name>.update`. Else 403 `not_declared`, as the door and the CSV import (C11b) answer.
   - A viewer of an install gets 403 `read_only`. J2a says that a viewer writes nothing, and `invoke.refusal_for` refuses each class B and C action of a viewer. SHARE-1f (task 6600) opens the upload for a member whose role writes the object, behind `STUDIO_APP_ROLES_ORGS`.
   - The object of the package. None gives 404.
   - The field must be a `file` field of the object. Else 422 `field_invalid`.
   - An object with a `writer` gets 422 `access_denied`, as the render of D13c does. Only its module writes it, so no screen write can claim a file there.
   - The limits of Q5, as a cheap first check, so that a refused upload reads no byte.
   - The session closes.
8. The body read, with no session open. The read stops past `MAX_UPLOAD_BYTES` with 413, as `invoke._read_body` does.
9. The sniff and the encode, with no session (Q5). The type of the bytes decides, never the name or the client.
10. The limits of Q5 with the real size, in a short session of their own. A refusal here leaves no object. Then the put, with no session. A store fault gives 503 `store_unavailable`.
11. Session B. It runs the checks of step 7 again on a fresh read, as the door runs `_check` twice. It takes the writer slot of the org (`invoke._writer_slot`, 503 `store_busy`).
    - It locks in the one order of `objects_store.lock_record` and the package delete: the `apps` row `FOR KEY SHARE` first, then `objects_store.lock_org`. The foreign key of the INSERT then needs no new lock class.
    - Under the lock it checks the limits of Q5 again, then writes the staged row and the audit row.
    - A refusal in session B leaves the new object in the store. The sweep of Q9 deletes it after one hour, because no row names it.
12. The answer is 201 `{id, name, mime, size_bytes}`.

**The role rules of a write.** They run at the claim, not at the upload. The claim is a create or an update in `objects_store._apply_write`, so `_check_write`, the row rules and the refusal of a hidden key all bind it. An append-only object refuses an update, so only a create can claim a file there.

**No proof of a direct call.** An upload changes no record that anyone can see, so it needs no proof and no card. The write that names the file needs the proof or the card, as each write does (Q3). The BFF forwards an upload only from a page of this origin (Q6).

**Orphans.** The sweep (Q9) deletes a staged row that no write claims within 48 hours. A card lives at most 24 hours (`app_requests.REQUEST_TTL`). So a card that a member opens after the first 24 hours of the file can outlive its row. Its Approve then gets 422 "Upload it again", and nothing is written. The same sweep deletes an object that no row names and that is older than one hour. That covers a put whose row never committed.

**D24b.** D24b planned `POST .../records/{rid}/files` behind `STUDIO_CAPTURE_ORGS`, which was never built. This row replaces that route and that flag. One route and one flag stay.

### Q3. The write rule: the upload stages, the write claims

**Decision.** An upload is not a write of a record. The record write is the usual `object:<name>.create` or `object:<name>.update` that names `{"id": ...}`.

- A block page sends it as a direct call, with the proof of the BFF.
- A custom screen sends it with `door.run`, and the parent asks the member on a card (STU-L1c).
- The card cannot carry the bytes. `open_request` refuses a call over 32 KiB of JSON, and a spend sends no body.

**The claim** (`objects_store._apply_write`, in the SAVEPOINT of the write):

- For each file id that the write adds to a field, the store first reads the rows that the record already holds (`held_files`). From slice 3 on, `held_files` skips a row with `released_at` set, so a write cannot take back a released file.
- Each other id must name a staged row of the same org, package, object and field, made by the same member, with `record_id` NULL.
- ONE UPDATE sets `record_id` on those rows. An id that is not claimed gets 422 with the sentence "Field `x` takes a file that you uploaded to this field. Upload it again."
- The claim runs on a create as well. This replaces the refusal of D13b-2 (`_refuse_files_on_create`). The reason of that refusal was that no row can name a record that does not exist. A staged row names no record, so the reason goes.
- A refused write rolls the claim back. A preview write (G4) always rolls back, so it claims nothing.
- Two writes that claim one staged row cannot both win. The UPDATE needs `record_id IS NULL`, so the second write gets 422.

**The release.** A write can change a file field. Then the store sets `released_at = now()` on each **upload** row that the old value named and the new value does not name. The row stays until the sweep, so the org total of Q5 still counts its bytes. A render row stays under the sweep of D13c-3 (`drop_replaced`), so the fences of that row keep their meaning.

**Each file once (task 6735, 2026-12-26).** A list that names one file twice stores it once, in its first place (`objects_store.one_of_each_file`). The rule covers a create, an update and a migration, and the cap of 20 counts the files. A double that is stored already stays until its list changes, so it never reads as a change that a member did not make.

**The card.** Two parts, by the rules of D8 of `AppRequestCard.tsx`:

- **The title holds server words only.** `invoke._run_ask` adds them after `_card_title(ref)`, through the `title` argument of `app_requests.open_request`. For example: "Change a receipt. Attach 1 file (PNG, 2.1 MB)." A write that takes files out adds "Remove 1 file." The type and the size come from the staged rows, never from the screen.
- **The name is a value.** `_run_ask` reads the names with `files_store.describe`, metadata only. It passes them in a new optional `files` argument of `open_request`, which stores them in `request.card.files`. `AppRequestCard` shows each name as one value under the mark "Text from the agent. Check it." (D8 rule 2).
- **Each id is canonical first.** `invoke._canon_file_ids` reads each id with `str(uuid.UUID(...))`. `studio_fields._file` stores that form, and the claim binds it. So an upper-case id, braces, `urn:uuid:` and bare hex name the same file. The card then names each file that Approve claims (verifier P1, slice 9).
- **Each change shows, and no id shows** (D8 rule 1). `card.files` holds one `{field, change}` for each file of each file field that the write names. Only an `add` holds a `name`.
  - `add` is a staged upload of the member.
  - `keep` is a file that the record holds.
  - `remove` is a file that the write takes out.
  - `unknown` is an id that the claim refuses.
- Each file field keeps one row on the card, with one bullet for each file. A bullet is the name, "A file that the record holds", "Removes" and the name, or the words of a refused id. The words are server words in muted text, and only a name has the style of a value (verifier P2-B). The value of the field leaves the `data` row, so the card never shows a file id. Since task 6727, the card reads in words, and the fold "Show the exact values" holds the `data` row.
- A card that names a refused id says so before the buttons, and Approve is a secondary button there.
- **A write after the ask refuses the spend** (verifier P2-A). For an update that names a file field, the stored call holds the `updated_at` of the record that the ask read, as `if_match`. The spend locks the record and compares. A moved record gives 409 `record_changed`, and nothing is written. So a file that a direct write adds after the ask is never released by the spend. A busy read of the record at the ask opens no card (verifier P3-2).
- A file field with more ids than `MAX_FILES_PER_FIELD` gets the 422 of the store at the ask (verifier P3-1).
- The digest covers the call and the binding only, so neither part changes the digest.
- No statement UPDATEs the name, the type or the size of a row. So the names of `card.files` match the rows that the write claims. A fence scans the SQL of `files_store.py` (slice 1).

**Why the name can be trusted this far.** The parent opens the picker and reads the file (Q6). So the name and the bytes come from the file that the member picked. A screen cannot upload its own bytes under the name of another file.

### Q4. The `app_version` of an upload, and the new columns

**Decision.** An upload writes `app_version` NULL and `source = 'upload'`. A render writes `source = 'render'` from slice 1 on. NULL in `source` means a render row from before this row.

**The serve rule** (`routes/studio/files.py`, step 9). The version compare of D13c-3 binds each row whose `source` is not `'upload'`. A NULL version still closes such a row to each viewer. An upload row has no version compare.

**Why.** The version rule exists because a render PDF holds values of other fields, and a later publish can hide those values. An upload holds no value of the record. Steps 4 to 7 of the serve route still bind each upload:

- The installed version is the live version.
- The viewer reads the record.
- The visible value of a visible file field names the id.

So a later publish that hides the field hides the file too. With a version compare, each publish would close every uploaded file to each viewer.

**The migration** `<N>_studio_record_files_upload.sql` (R6, expand only). Book `<N>` at build time (R1), and check it again at merge.

- `SET LOCAL lock_timeout = '5s'`, as 595 does.
- `ADD COLUMN IF NOT EXISTS` for `source TEXT`, `object_key TEXT`, `sha256 TEXT` and `released_at TIMESTAMPTZ`. Each is nullable with no default.
- `ALTER COLUMN content DROP NOT NULL` and `ALTER COLUMN record_id DROP NOT NULL`. Each one widens what the table takes. Old code writes no NULL there, and each old read binds `record_id = :rid`, so it never meets a staged row.
- Eight CHECKs, each added only while `pg_constraint` lacks its name:
  - `source IS NULL OR source IN ('render', 'upload')`.
  - `(content IS NULL) <> (object_key IS NULL)`: one home for the bytes. Each old row has `content`, so it passes.
  - `object_key IS NULL OR object_key ~ '^[0-9a-f-]{36}/studio-files/[0-9a-f]{32}$'`.
  - `object_key IS NULL OR split_part(object_key, '/', 1) = organization_id::text`: a row names a key of its own org only.
  - `record_id IS NOT NULL OR source IS NOT DISTINCT FROM 'upload'`: only an upload waits for a record.
  - `released_at IS NULL OR source IS NOT DISTINCT FROM 'upload'`: only an upload row is released.
  - `(source IS NOT DISTINCT FROM 'upload') = (object_key IS NOT NULL)` (`studio_record_files_upload_key`): an upload holds a key, and no other row holds one. So an upload never keeps its bytes in Postgres.
  - `sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'`.
- **Why `IS NOT DISTINCT FROM`.** A CHECK passes when its test gives NULL. A NULL `source` makes `source = 'upload'` NULL, so a staged or released render from before migration 673 would pass. `IS NOT DISTINCT FROM` gives false for NULL, so such a row fails. The R8 case `test_r8_the_checks_refuse_each_bad_row` showed the gap of the `=` text, and it now holds the fix (slice 1, migration 673).
- `CREATE UNIQUE INDEX IF NOT EXISTS studio_upload_key_idx ON studio_record_files (object_key) WHERE object_key IS NOT NULL`.
- `CREATE INDEX IF NOT EXISTS studio_upload_staged_idx ON studio_record_files (organization_id, created_by, created_at) WHERE record_id IS NULL`.
- `CREATE INDEX IF NOT EXISTS studio_upload_released_idx ON studio_record_files (organization_id, released_at) WHERE released_at IS NOT NULL`.
- **A second file for the rate index.** `<N+1>_app_audit_upload_rate.sql` adds `CREATE INDEX CONCURRENTLY IF NOT EXISTS studio_upload_rate_idx ON app_audit (app_id, user_email, at) WHERE detail->>'op' = 'upload'`. The column names `app_id`, `user_email`, `at` and `detail` are those of migration 114. `app_audit` takes a row for each action of the door, so a plain build would block those writes. A CONCURRENTLY build cannot run in a transaction block, so this file has no BEGIN. It follows migration 635: it drops an INVALID leftover first, and it raises `lock_timeout` for the build.
- No rename, no drop, no SET NOT NULL and no backfill. Do not write the text `CREATE TABLE IF NOT EXISTS studio_record_files`, because `test_studio_record_files.py` finds 523 by that text. Give no new index or table a name that starts with `studio_record_files`.
- The two CHECKs of 523 stay. A NULL `content` makes `size_bytes = octet_length(content)` NULL, and a CHECK passes on NULL. The 10,000,000 byte cap and the three types stay.

**Old code on the new schema.** The deploy applies the migration before the restart. Old code never writes a staged or object row, and the flag ships empty. So no old process reads a row with NULL `content`.

### Q5. Limits and types

| Limit | Value | Where |
|---|---|---|
| One upload, in | 15 MiB (`MAX_CAPTURE_UPLOAD_BYTES` of D24a) | The parent, the BFF and the route each check it |
| One stored image | 3 MiB, after the re-encode (`MAX_CAPTURE_OUTPUT_BYTES`) | `signature_image.encode_capture` |
| One stored PDF | 10,000,000 bytes (`files_store.MAX_FILE_BYTES`, the CHECK of 523) | The route, after the sniff |
| Files in one field | 1. A `many` file field holds at most 20 | `objects_store._check_files` |
| Staged files | At most 20 for each member at one time, as many as a `many` field holds. A staged row lives 48 hours | `studio_upload_staged_idx`, in session A and session B |
| Uploads in flight | 2 for each member, 3 for each org and 6 in all, in the process | Upload slots in the shape of `invoke._slot`, before session A. The BFF has its own bound (Q6) |
| Encodes at one time | 1 for Studio, of the 2 children of `signature_image.MAX_CHILDREN` | A Studio semaphore around `encode_capture` |
| Rate | 30 uploads for each member in each minute, and 500 in each day, in one package | The upload rows of `app_audit`, in session B |
| Org total | The pooled quota of D108 item 5: 5 GB for each org until PLN-15 (owner, 2026-12-09) | One SUM of `size_bytes` of the org, under the org lock |
| Member total | 10 percent of the org total, for an upload to an app that the member does not own (SHARE-1f). It counts each upload of the member in the org. The owner of the app has no such limit | One SUM of `size_bytes` of the member, under the org lock |

A refusal names the limit and the next step. The org total answers 429 `storage_quota_exhausted`, the code of `routes/apps/runtime.py`, with "This workspace is at its storage limit. Remove old files, then try again."

**The codes that slice 2 must send.** The real door shows the `message` of the route for these codes only (slice 6, `UPLOAD_OWN_CODES` of `realDoor.ts`):

- `file_too_large`, `file_type`, `file_invalid` and `field_invalid`.
- `files_off`, `store_unavailable` and `residency_refused`.
- `storage_quota_exhausted`, `access_denied`, `package_paused` and `upload_rate`.

 The rate of Q5 answers 429 with the code `upload_rate`. This row named no code for it, so slice 6 chose that name. Each other code shows the plain sentence of the door.

**Slots across processes.** The upload slots and the writer slot count in the memory of the process, as `invoke._slot` does. The gateway runs one uvicorn worker (the note of `WRITERS_PER_ORG` in `invoke.py`), so the count of the process is the count of the box. A deploy with N processes allows N times each bound in flight. The checks of session B run in Postgres under the org lock: the staged count, the rate and the org total. So they stay exact for any number of processes.

**The encoder.** `signature_image._SLOT` holds 2 children for each process, and avatars and email signatures share it. A Studio upload first takes its own semaphore of 1, then the shared slot. So at most one Studio encode runs, and one child slot always stays for the other callers.

**The wait.** A Studio upload waits longer than one photo can hold the encoder (`files._encode_wait`, from the times of `signature_image`), and then it gets 503 `busy`. Each member has one place in that queue, and the member that encoded last lets each other member go first. So one member never holds the encoder of every tenant.

**The rate.** The rate counts the upload rows of `app_audit` of this member in this package: `detail->>'op' = 'upload'` and the outcome `ok`. It also counts a photo that used the encoder and was refused there or at a limit after it (`detail->>'encoder' = 'ran'`). A fault of the server never counts.

The rate does not count live file rows. A loop that claims and replaces a file deletes live rows, but its audit rows stay. A member can spread uploads over many packages, and the org total bounds that.

**The index of the rate.** The partial index `studio_upload_rate_idx` serves the count. Its conditions are on `app_id`, `user_email` and `at`, and those comparisons are leakproof. `->>` is not leakproof (`docs/rls_and_indexes.md`). So the R8 test reads the plan as the app role with `EXPLAIN`. The slice keeps the partial index only when that plan uses it.

**The org total.** It counts each row of the org that holds bytes: staged, claimed, released and render rows. A released row counts until the sweep deletes it. A cascade of a record or package delete removes rows at once. So their bytes leave the total up to one day before they leave the store. The gap is bounded, because each new byte still passes the rate and the total.

**How the total reads the quota.** D108 item 5 gives 5 GB for each seat, pooled for the org. The quota counts the bytes wherever they live (`artifact_management.md` §7.5).

- The gateway reads no seat count today. Seats live in the Customer Console (`customer_console/seats.py`).
- The meter of AM-5 and its settings `ARTIFACT_SEAT_QUOTA_MB` are not built.
- So until PLN-15 gives the gateway the storage limit of the org, the count takes one seat: 5 GB for each org.
- When AM-5 builds the one meter, the meter adds the Studio bytes through `files_store.used_bytes`. One pooled sum then holds artifacts and Studio files. No second meter is built.

**PLN-14.** The smallest plan of a seat allows a file of 100 MB, so the 10 MB cap of this row never goes past a plan. A later rung raises the cap with PLN-14. That needs a new CHECK and a put in parts (`object_store.put_file`).

**The org total and D13c-3 Q1.** The owner chose no org cap for renders on 2026-12-02 (task 4771, option A). The reason was that a render keeps one file for each field. An upload has no such bound, because a member adds files at will. So the route refuses only an upload at the total.

**Why no `door_limiter`.** `door_limiter.py` is the one limiter of the public doors. It keys each count by the hash of a client address. An upload is a member route: the session gives the member and the org, and `app_audit` is the ledger. One indexed COUNT is exact across processes, and it needs no Redis key.

**The type.** The route sniffs the magic bytes of the input. The name, its extension and the client type are not read.

- `\x89PNG\r\n\x1a\n` at offset 0 is PNG. `\xff\xd8\xff` is JPEG. Each goes through `encode_capture` (D24a): the confined child applies the EXIF orientation, keeps the long side at most 2048 px, and copies no metadata. So no EXIF, GPS or maker tag survives.
- The encoder can change the type. A PNG with no clear pixel comes out as a JPEG. So the route takes the stored type from `Encoded.content_type`, never from the sniff of the input. That type sets the `mime` of the row, the `content_type` of the put, the extension of the stored name and the type on the card.
- `%PDF-` at offset 0 is PDF. The route stores it with no change, and the type is `application/pdf`.
- Each other type gets 415 `file_type` with "A file is a PDF, a PNG or a JPEG." That includes SVG, HTML, XML, GIF, WebP, HEIC and a PNG with the name `x.pdf`.

**The serve headers** of an upload row. `Content-Disposition: attachment` for each type, also for a PDF. `Content-Security-Policy: sandbox`, `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`. A render row keeps its headers.

### Q6. The bridge: the parent owns the picker

**Decision.** The parent page opens the picker, reads the file and uploads it. The frame gets only `{id, name, mime, size}` and a thumbnail that the parent made. No byte goes from the frame to the parent. Three new methods of `window.cc.door` in the screen SDK (`ccBridge.ts` `buildScreenSdk`):

| Call | Answer |
|---|---|
| `cc.door.pickFile({object, field, accept})` | `{id, name, mime, size, preview}`, or null when the member cancels |
| `cc.door.file({object, record, field, id})` | `{name, mime, size, bytes}`, with `bytes` an `ArrayBuffer` |
| `cc.door.download({object, record, field, id})` | `true`. The parent starts a download of the file |

**Why the parent picks.** A frame that uploads its own bytes can put any bytes under the name of the file that the member picked. The card would then show a true name for false bytes. When the parent reads the file, the name, the bytes and the card agree.

**The user activation.** The native picker needs transient user activation (the HTML Standard: `showPicker()` throws `NotAllowedError` without it). The HTML Standard also gives activation to each ancestor of the frame that the member clicks. That step has no origin condition (user activation, the activation notification steps, step 3). So a click in the sandboxed frame lets the parent open the picker for a short time.

- The dispatcher opens the picker at once, with no wait before it. It calls `showPicker()` on a hidden `<input type="file">` of the parent.
- When the browser refuses (`NotAllowedError`), the parent shows its own button under the screen. The button names the app and the field, for example "Choose a file for Receipt in Expense claims". The member clicks it, and the parent opens the picker from that click. That button belongs to the parent too, so the rule of the parent picker holds in both paths.
- The `cancel` event of the input answers null. After a cancel, the parent shows no button until a pick opens the picker again. So a screen cannot loop the button.
- The parent cannot see a click inside a cross-origin frame, so this rule reads the activation. A click in the frame opens the picker when the pick comes in the activation window. A pick with no activation while the parent is quiet answers null, with no button.
- The parent opens the picker only for a declared `file` field of the object (`PickWords.isFile`, verifier P2-4). It draws its button only for such a field. So the screen never chooses the words of the button. A host with no words refuses each pick.
- A real browser test proves the activation path (slice 7).

**The parent side** (`screenDispatcher`).

- **Each method checks its args before the parent builds a URL.** `object` must match `NAME_PATTERN`, `field` the grammar of a field key, and `record` and `id` must be canonical UUIDs. Each part goes into the path through `encodeURIComponent`. This binds `pickFile`, `file` and `download`, and the upload URL of the real door.
- **Why.** A screen could pass `object: "x/../../../../email/messages"`. The browser removes the dot segments, so the parent would read another route of the same origin with the cookie of the member. It would then hand those bytes to the frame or to the disk. The checks refuse such a part, also as `%2e%2e`, `/` and `\`.
- `door.file` and `door.download` refuse an answer that has no `Content-Disposition`. The serve route always sends one, so an answer with none came from another route.
- `door.pickFile` checks the rate first, then the args, then an optional `accept`.
- It checks `file.size` against `upload_bytes` before any read, and refuses past the cap with `limit_exceeded`.
- It posts the file with `door.upload` of the real door, and waits at most `pick_seconds` (300 s) for the member and the upload.
- For a PNG or a JPEG, the parent first reads the size in pixels from the header (`IHDR` or `SOF`). It decodes nothing for that. Above 40 million pixels (`MAX_SOURCE_PIXELS` of `signature_image.py`) it makes no thumbnail.
- Else a Worker of the parent decodes with `createImageBitmap(file, {resizeWidth})` and writes a JPEG of at most 512 px with `OffscreenCanvas.convertToBlob`. So a large decode never holds the page. A canvas writes no EXIF and no GPS, so the frame never sees them. The parent sends the thumbnail with the transfer list `[preview]`.
- One pick runs at a time. At most `uploads_per_mount` (20) run for each frame.
- A door with no `upload` (the preview) still opens the picker and makes the thumbnail. It sends no byte, and it answers `{id: null, name, mime, size, preview}`.
- `door.file` takes a slot of the read queue, reads the bytes, checks them against `MAX_FILE_BYTES`, and replies with the transfer list `[bytes]`.
- `door.download` first reads the file in the parent, through `door.file` and its checks: the `Content-Disposition` rule above and the cap of `MAX_FILE_BYTES`. A link click cannot read the headers of the answer, so the parent reads first. Then it clicks a hidden link of the parent with a `blob:` URL of this origin and the `download` attribute. The Blob is `application/octet-stream`, because that `blob:` URL carries no `Content-Security-Policy: sandbox` and no `nosniff`, so the browser must never render it. The frame has `sandbox="allow-scripts"` only, so it cannot start a download itself.
- A download needs the activation of a click in the frame, and one runs at a time for each frame. The frame keeps at most 2 `blob:` URLs of downloads alive, and frees each one when the frame goes (verifier P2-2).
- `door.run` refuses args that hold a `Blob`, a `File` or an `ArrayBuffer`. The reason is "Pick the file with door.pickFile first, then save its {id}." The frame logs it with `console.error`, as STU-CF-R3 logs an unknown action, so the render check of the draft fails that screen.

**The limits twin.** `upload_bytes`, `pick_seconds` and `uploads_per_mount` join the `browser` kind of `acb_common/studio_limits.py` and its twin `limits.ts`. The golden file `tests/unit/golden/studio_code_errors.json` holds the two equal.

**The real door** (`realDoor.ts`). Only the parent calls these.

- `upload(object, field, file)` posts the bytes to `/api/studio/packages/<pid>/objects/<object>/files?field=<key>&name=<URL-encoded name>`, with `Content-Type: application/octet-stream`.
- `file(ref)` reads the serve route and checks `Content-Length` first.
- `fileUrl(ref)` gives the URL for `download`.
- `writeBody` refuses a `Blob` too, so a block page cannot send `{}` for a file.
- The real door still gets no `fileAddress`, and `realDoor.test.ts` keeps that pin.

**The BFF** (`src/app/api/studio/[[...path]]/route.ts`). It uses the pattern of the Studio BFF, and the logo PUT (STU-LOGO) is the model for bytes.

- An exact-path branch: `POST` to `packages/<uuid>/objects/<name>/files`.
- It refuses a request that is not from this origin (`sameOrigin`) with 403.
- It refuses a `Content-Length` past the cap with 413, before the read.
- It bounds the uploads in flight before it reads the body: 2 for each member and 8 in the process, else 503 with `Retry-After`.
- It forwards `await req.arrayBuffer()` as `application/octet-stream`, with a timeout of 120 s.
- It does not stream the body. Next already buffers each body for `src/proxy.ts`, so a stream saves no memory. A stream would also stop the retry of `gatewayFetch`.
- `studioActionPath` does not list the path, so the BFF signs no proof.
- A file answer also passes `Content-Security-Policy` through.
- Next buffers each body for `src/proxy.ts` up to `proxyClientMaxBodySize`, which is 100 MB (`next.config.ts`). A chat upload of 50 MB already passes there, so 15 MiB passes too. Slice 10 sends a file near the cap from end to end.

### Q7. Showing a file in a screen

**Decision.** The gateway proxies the bytes. It hands out no signed URL.

**Why.**

- The frame has no network (`connect-src 'none'`). It can show only bytes that the bridge gives it.
- Each read must pass the door order of the serve route at that moment. That order holds the row rules, the projection of the viewer and the live version. A signed URL works after access is gone, and it skips the door.
- `ai_studio.md` §19.11.4 item 3 says that no file has a public link and no thumbnail skips the door.
- The seam has no signed URL today, and the key check of the seam is the tenant guard.

**The serve route** (`routes/studio/files.py`).

- `files_store.read_file` splits into a metadata read and the bytes. It reads `content` only for a row that has no `object_key`. A released row is never served: the serve needs a visible field that names the id.
- A `content` row answers as today.
- For an `object_key` row, the route takes a **stream slot** of the org after the session closes and before it opens the object. The route knows the kind of a row only after the read, so a render row takes no stream slot. The bound is 3 for each org and 6 in all, in the shape of `invoke._slot`. The route holds the slot until the body of the store is closed. The stream gives the slot back once: at the end, at a store fault, when the client stops reading, or when nobody reads the answer. The reader slot of a viewer goes back when the session closes, because it bounds the database sessions. The first build kept it until the stream ended. The review of PR 4219 found that three slow downloads then refused each read of the org.
- The route reads the row, closes the session, and then awaits `object_store.iter_chunks(key, organization_id=<the session org>)`. It returns a `StreamingResponse` with `Content-Length` set to `size_bytes`.
- `ObjectNotFound` gives 404, with the one body. `ObjectStoreDisabled` gives 503 `files_off`. That comes only after each check of the door passed, so it tells no one about a file that they cannot read.
- No database session stays open while the bytes stream.
- The BFF already passes the bytes of a file answer through as a stream (STU-D13d).

**The scope of the CSP.** `FRAME_CSP` serves each sandboxed frame, a chat artifact too. So `blob:` holds for each of them. A `blob:` URL of an opaque frame names only memory of that frame, and `connect-src 'none'` still holds.

**The frame.** `FRAME_CSP` (`lib/theme/sandbox-frame.ts`) changes `img-src data:` to `img-src data: blob:`. The kit makes a `blob:` URL from the bytes for a thumbnail, and frees it on unmount. A `data:` URL needs no change, but it holds each image in memory as text a third larger. `connect-src 'none'` stays. A PDF never shows inside the frame: the kit offers a Download button that calls `door.download`.

### Q8. The draft preview

**Decision.** No fake files.

- `sampleRows.one()` gives `null` for a `file` field, not a fake UUID.
- `makeRefusingDoor` drops its `sample-<key>-<n>.pdf` values.
- The canned Gallery of `sampleDoor.ts` keeps its shipped pictures. Those come from `sampleFileAddress` and no app data. When its rows read the ids from `sampleRowsFor`, the slice sets those ids in `sampleDoor.ts` itself.
- In the preview, `door.pickFile` opens the picker and gives the thumbnail, with `id: null`. The sample doors have no `upload`, so the preview never sends a byte.
- `FileField` shows the thumbnail and the line "The preview keeps this file on this screen only. It is not saved."
- The server rule that a file field takes no sample (`_check_sample_values`) stays.

### Q9. The audit row and the delete paths

**The audit.** Each upload that reaches session A writes ONE `app_audit` row with `record_app_audit_in`.

- The detail is `{op: "upload", object, field, file_id, size_bytes, mime, sha256, key, outcome, reason}`. `key` is the random part of the object key, and the sweep reads it.
- A refusal in session A writes the row in session A.
- A success or a refusal in session B writes the row in session B, in the transaction of the file row.
- The row holds no file name and no bytes.
- A refusal before the package read writes no row, as at the door. Examples are the switch and a bad id.
- The audit row of the write that claims a file adds `files_claimed` and `files_released` as counts.
- The rate of Q5 reads these rows.

**The deletes.** The bytes leave in one place only: the sweep. No route and no write deletes an object. So one module deletes objects, and one test proves it.

| Event | The row | The object |
|---|---|---|
| A write replaces or clears the file | The release of Q3 sets `released_at`. The sweep deletes the row | The next sweep |
| A render replaces the file | `drop_replaced` (D13c-3) | A render row holds no object |
| A record is deleted | The foreign key cascades | A sweep after 30 days, when the brake is clear |
| A package is deleted | The foreign key cascades | A sweep after 30 days, when the brake is clear. A bulk delete past the two numbers waits for a person |
| Nobody saves an upload | The sweep deletes the staged row after 48 hours | A sweep after 30 days more |
| A row never committed after the put | None | A sweep after 30 days |
| A member is purged | The rows stay with the records (FO-11) | Stays |

**The sweep** (`gateway/studio/files_sweep.py`), on the model of `package_host/expiry_loop.py`.

- One tick each day, with a first delay after the start, the clock guard and logs of counts only.
- For each org, in its own `tenant_session(org)`, the tick runs four steps in this order:
  1. `files_store.drop_stale_staged` deletes staged rows older than 48 hours, at most 500 in one tick.
  2. `files_store.drop_released` deletes released rows, at most 500 in one tick.
  3. The new seam call `object_store.list_keys(UPLOAD_SLUG, organization_id=org)` lists the keys under `<org>/studio-files/`. The prefix comes from the tenant check of the seam, never from text of the caller.
  4. For each key older than one hour, `files_store.held_keys` reads which keys a row holds, 1000 in one statement. `object_store.delete` deletes the other keys.
- **The wait (reviews of slice 5, 2026-12-10).** Only a released row loses its object at the next tick (owner, Q3). Each other key that no row names waits 30 days, from the tick that saw it first. A stale staged row goes after 48 hours, and its object waits too. So a restore of the database costs no file for that time.
- **The brake.** More than 20 orphans of an org, when they are more than a tenth of its keys, never go. A person lets the files of a real bulk delete go (`backup_and_restore.md` section 3b).
- The error line `studio.files_sweep.kept` names the org, the counts and what to do. The brake writes it at each tick. For new orphans, the sweep writes it once when no row of the org is left, or when no audit row of an upload holds the key.
- **The audit.** `app_audit` rows hold the random part of each key: the keys that go, the keys that wait, and the keys whose marks the sweep cleared because a row names them again. The row of a key that goes commits before the first delete.
- A failed list writes `studio.files_sweep.list_failed` at the level error, with the org id and the error type. That org then gets no delete of an object in this tick. A failed list never reads as a list with no keys.
- A failed delete writes an error line too, and the next tick tries again.
- The org list is the one unbound read. It is a tenant discovery site, registered in `test_db_engine_seam.py`.
- The switch is `STUDIO_FILE_SWEEP_ENABLED`, a bool with default off that only a restart changes, as `PACKAGE_EXPIRY_ENABLED` is. With the store off, a tick reads nothing.

**The SQL of the stale staged rows.** The predicate goes in the OUTER `WHERE` and in the subselect. The subselect locks with `FOR UPDATE SKIP LOCKED`. Do not copy `_PURGE_CHANGES_SQL` (`objects_store.py`, about lines 2380 to 2386), because it puts the predicate in the subselect only.

```sql
DELETE FROM studio_record_files
 WHERE organization_id = <_BOUND_ORG>
   AND record_id IS NULL AND created_at < :cutoff
   AND id = ANY(ARRAY(
       SELECT id FROM studio_record_files
        WHERE organization_id = <_BOUND_ORG>
          AND record_id IS NULL AND created_at < :cutoff
        ORDER BY created_at
        LIMIT :n
        FOR UPDATE SKIP LOCKED))
```

- A claim that holds the row lock makes the sweep skip that row.
- A sweep that holds the lock first deletes the row. The claim then finds no row with `record_id IS NULL`, and its write gets 422.
- The outer predicate checks the row again after any wait, so the sweep never deletes a row that a claim committed.
- `drop_released` has the same shape, with `released_at IS NOT NULL AND released_at < :cutoff` in both places.

**Why a sweep and not a delete in the write.** A cascade of a record or package delete runs no code of ours, so an object delete in the write misses those. A trigger with a queue table fails on an org delete: the new queue row names an org that the same statement deletes. A list of the keys catches each case, also a crash between the put and the INSERT.

**An org delete** removes its rows by cascade. Its prefix `<org>/` in the bucket stays, because the sweep visits only orgs that exist. The offboarding of an org must delete that prefix. MT-1g owns it, and this row builds none of it. The nightly copy of MT-1g-2 keeps a deleted object in the backup until the backup ages out.

### Q10. The flag, the kit and Mira

**The flag.** `STUDIO_FILE_UPLOAD_ORGS`, a comma list of org ids with `*` for all and default empty.

- The shell fact and the rules of Mira ask `acb_common.studio_flags.file_upload_on`. It also needs `STUDIO_CODE_FIRST_ORGS`, because only a code-first screen has the file parts. The upload route of slice 2 may ask its own reader in `routes/studio/flags.py`, over the same setting.
- Slice 2 registers it in `flag_registry.py` (`studio_file_upload_orgs: str = ""`), in `docs/flag_reload.md` and in the map of `tests/unit/test_flag_reload.py`.
- **What it holds (slices 6 to 9, 2026-12-10).** The shell read gives the fact `studio_file_upload`. Off, the SDK of a screen frame has no `pickFile`, `file` or `download`, and the page mounts no picker. So a `FileField` shows "This page cannot take a file here." and its button is off. Off, the rules of Mira name no file part. The guide of the outside kit names none either, until slice 2. The types of the kit hold them.
- A SIGHUP reloads it.
- A flip in production is `enforcement-flip`. It waits for MT-1g-2 and for slice 5, the sweep. Without the sweep, a removed file keeps its bytes.

**The kit** (`src/lib/studio/kit/app.tsx`, the `@cc/ui/blocks` exports).

- `FileDrop` stays a picker of files that the screen reads, for example a CSV. Its doc names `FileField` for a record file.
- A new `FileField({door, object, field, record, value, onChange, accept, label})` calls `door.pickFile` from the click of its button. It shows the thumbnail and the name, then calls `onChange({id})`. The screen saves that value with `door.run`.
- A new `FileView({door, object, record, field, value})` reads `door.file`. It draws an image from a `blob:` URL. It shows a PDF as its name and a Download button that calls `door.download`.
- Both take the door as a prop, as `StudioForm` does. A screen passes its own `door`.

**Mira** (`_STUDIO_FILE_RULES` in `packages/acb_skills/acb_skills/tool_packs.py`, only for an org on the flag).

- The block names `FileField` and `FileView` with their signatures.
- It holds the rule "FILES. A file field holds {id}. Use FileField: the member picks the file, and it gives {id}. Save that {id} with door.run create or update. Show a file with FileView. Never put a File in door.run args. FileDrop only picks files that the screen reads."

### Q11. The fences

Each slice below names its fences. Together they cover five kinds:

- **Hermetic:** the door order, the sniff, the store shape and the migration shape.
- **R8:** two orgs with the app role and NOBYPASSRLS, on the model of `test_studio_record_files_r8.py`. It runs the claim, the release, the CHECKs, the serve rule and the sweep.
- **The bridge:** `ccBridge.test.ts` and `frameRuntime.test.ts`, and one real browser test of the picker.
- **The kit:** `kit.test.tsx` and `renderEveryExport.test.tsx`.
- **The browser:** one e2e that uploads a real PNG and a real PDF and reads them back.

## Slices

Each slice is a task on the board, under the parent task 5760. The order is the number. Each slice is AGENT-SAFE, and its gate line says so. No slice flips a flag.

**Which fence runs where (R7).** The store cases of `test_object_store.py` skip when `OBJECT_STORE_TEST_ENDPOINT` is not set, and no CI job sets it today. So each CI fence of slices 2, 4 and 5 runs on a fake of the seam functions (`put_bytes`, `iter_chunks`, `list_keys`, `delete`). The cases against a real MinIO are advisory until a CI lane sets the endpoint. Nothing runs `e2e/` in CI (`playwright.config.ts`), so the browser tests of slices 7 and 10 are advisory too. The verifier runs them by hand.

### Prerequisite: MT-1g-2 (not this row)

The production bucket, the files user, the storage policies, the secrets entry and the nightly copy. `saas_multitenancy.md` owns it. OD-9 is OWNER-GATE. Round 2 adds a list case to its done-when. Slices 1 to 10 build and test against a local MinIO or `moto_server`, so they do not wait for it. The flag flip does wait.

### Slice 1: the migration and the store (HIGH, migration), task 5769

Gate: AGENT-SAFE. A migration, so the full loop of a HIGH slice binds.

- **Files.** `infra/postgres/<N>_studio_record_files_upload.sql` and `infra/postgres/<N+1>_app_audit_upload_rate.sql` (Q4). `gateway/studio/files_store.py`:
  - `UPLOAD_SLUG = "studio-files"`.
  - `stage_file` writes a row with `record_id` NULL and `source = 'upload'`.
  - `claim_staged` and `release_files` serve Q3. `held_files` skips a released row.
  - `read_file` splits the metadata read from the bytes.
  - `describe` gives the type, the size and the name for the card.
  - `staged_count` and `used_bytes` serve Q5.
  - `held_keys`, `drop_stale_staged` and `drop_released` serve the sweep, with the SQL of Q9.
  - `put_file` writes `source = 'render'`.
  - `RecordFile` gets `object_key`, `source`, `sha256` and `released_at`, and its `content` becomes optional.
  - Each statement names `_BOUND_ORG`, and no INSERT names the org.
- **Done when.**
  - The migration runs twice with no error. The INSERT of a render of today, with no new column, still works.
  - Org B cannot read, claim, release or sweep a row of org A.
  - A row with both `content` and `object_key`, or with neither, is refused.
  - A key of another org, or with a slug other than `studio-files`, is refused by the CHECK.
  - A staged render row and a released render row are refused.
  - `files_store.py` is still the one module with SQL on the table.
- **Fences.**
  - `test_studio_record_files.py`: `test_the_upload_migration_is_expand_only` allows exactly the two `DROP NOT NULL` lines, and refuses SET NOT NULL, RENAME, DROP COLUMN and TYPE. Also `test_each_upload_statement_names_the_bound_org`, `test_the_stale_sql_holds_its_predicate_outside_the_subselect` and `test_one_module_runs_sql_on_the_table`, unchanged.
  - `test_studio_record_files.py::test_no_statement_updates_the_name_type_or_size`: no UPDATE of `files_store.py` sets `name`, `mime`, `size_bytes`, `object_key` or `sha256`.
  - `test_studio_file_upload_r8.py` (new, R8): the two-org cases, the CHECKs, and the migration twice with an old INSERT. Also the plan of the rate count as the app role, and the rate migration twice.
  - `test_migration_prefixes.py`, `test_tenancy_boundary.py` and `test_tenant_coverage.py`.

### Slice 2: the upload route (HIGH), task 5770

Gate: AGENT-SAFE. The flag ships empty. Its flip is `enforcement-flip`, after MT-1g-2 and slice 5.

🔨 **BUILT, dark (2026-12-10, task 5770).** No migration. Read these notes before you change it:

- **The pool of the store.** The review of PR 4219 found that the store shared the default thread pool of the gateway. A slow store could then stop each other `to_thread` call. Now each call of `acb_common/object_store.py` runs in one pool of 12 threads of its own. Fence: `test_object_store.py::test_a_stalled_store_never_holds_the_default_thread_pool`.
- **A PNG named `x.pdf`.** Q5 says that the route reads no name, and its list refuses this file. So the magic bytes decide the type, and the name can only refuse. A PDF name on image bytes gets 415, and an image name on PDF bytes too. No other name changes the answer.
- **The codes of the limits.** The row names no code for two of them. The staged cap answers 429 `too_many_staged`. The rate answers 429 `upload_rate`, and the rate of a minute adds `Retry-After: 60`.
- **A refusal between the two sessions** writes its audit row with `record_app_audit_bound`, because no session is open then.
- **The two locks of session B** are `objects_store.lock_package`, the first two locks of `lock_record`.

- **Files.** `routes/studio/files.py` (the POST, the order of Q2, the upload slots and the Studio encode semaphore), `routes/studio/flags.py`, `flag_registry.py`, `docs/flag_reload.md`, `apps/services/gateway/AGENTS.md`.
- **Done when.**
  - A dark org gets 404 with no session.
  - A viewer gets 403 `read_only`.
  - An undeclared write gets 403 `not_declared`.
  - The store off gives 503 before the body read. A big `Content-Length` gives 413 before the body read.
  - A member with 2 uploads in flight gets 503 `store_busy` before session A opens.
  - Two Studio encodes never run at one time, and an avatar encode still gets a child while one Studio encode runs.
  - An SVG, an HTML file and a PNG named `x.pdf` are refused by the sniff, and so is a WebP.
  - A JPEG with a GPS tag is stored with no `Exif` bytes.
  - A PNG with no clear pixel is stored as `image/jpeg`: the row, the put and the name agree.
  - The put runs with no session open.
  - A refusal in session B writes no row and deletes no object. The sweep removes that object later.
  - An org on `STUDIO_RESIDENCY_ORGS` gets 409 `residency_refused` while the region of the store is `unknown`.
  - The 31st upload of a member in one minute gets 429, also after a loop of claims and replaces.
  - The audit row holds no name.
  - Only `routes/studio/files.py` puts with `UPLOAD_SLUG`.
- **Fences.**
  - `test_studio_file_upload.py` (new, hermetic, with a fake store and a fake encoder). It holds `test_only_the_upload_route_puts_with_the_upload_slug`, a scan of the tree.
  - `test_studio_file_upload_r8.py`: the caps under the org lock, where two uploads past the total give one refusal. The rate from `app_audit`. Also `test_r8_an_upload_and_a_package_delete_never_deadlock`.
  - `test_flag_reload.py`, and `test_studio_capture_image.py` unchanged.
- **A note from slice 1: the rate SQL.** Write `'upload'` as a SQL literal, never as a bind. Then a generic plan can still use the partial index `studio_upload_rate_idx`. Slice 1 holds the text in `files_store.UPLOAD_RATE_SQL`, and the R8 EXPLAIN reads the plan of that exact text. Use it, and do not copy it.
- **A note from slice 1: the member of the rate.** The upload route writes the audit `user_email` lower-cased and trimmed. `files_store.upload_rate` binds the member the same way, and `UPLOAD_RATE_SQL` compares `user_email = :me` as plain text. Do not compare `lower(user_email)`. `lower()` is not leakproof, so the app role gets no index condition from it under FORCE RLS. An index with the key `lower(user_email)` does not change that: `test_r8_lower_of_the_column_gives_the_app_role_no_index_condition` measured it. So 674 keeps the key `(app_id, user_email, at)`. Slice 2 adds a fence that the audit row of an upload holds `user_email` lower-cased and trimmed.

### Slice 3: the claim and the release (HIGH), task 5771

Gate: AGENT-SAFE.

- **Files.** `gateway/studio/objects_store.py`: `_apply_write`, `_check_files`, and `_refuse_files_on_create` replaced by the claim. Also `invoke._audit_detail` for the counts.
- **Done when.**
  - An update claims a staged row of the same member and field.
  - A create claims one too, with one card.
  - A staged row of another member, field, object or package is refused with 422.
  - A second claim of one row is refused.
  - A refused write keeps the row staged.
  - A preview write claims nothing.
  - A replace sets `released_at` on the old upload row and keeps a render row.
  - A write that names a released id gets 422.
  - A `many` file field refuses a 21st file.
  - An update of an append-only object cannot claim, and a create of it can.
- **Fences.**
  - `test_studio_file_upload_r8.py`: the claim and release cases, R8 with two orgs.
  - `test_studio_file_field_check.py` and `test_studio_file_field_check_r8.py`, updated for the claim.
  - `test_studio_document_render_r8.py` stays green with no edit.

### Slice 4: the serve route for both kinds of row (HIGH), task 5772

Gate: AGENT-SAFE.

- **Files.** `routes/studio/files.py` (`_read`, the stream, the stream slot and the headers), and the BFF file answer (`Content-Security-Policy` passes through).
- **Done when.**
  - An upload row streams from the store with `attachment` and `Content-Security-Policy: sandbox`.
  - A render row answers as today.
  - A staged row and a released row give 404, also to the owner.
  - An upload row stays open to a viewer after a publish that keeps the field visible. It closes after a publish that hides the field.
  - A row with NULL `source` and NULL version stays closed to a viewer.
  - A missing object gives the one 404 body.
  - No session is open during the stream.
  - The stream slot stays taken until the last chunk, and goes back when the client stops reading.
  - The store off gives 503 `files_off`, only after each check of the door passed.
- **Fences.**
  - `test_studio_record_files.py`: the source rule, the headers, the stream slot and no session in the stream. It runs on a fake store.
  - `test_studio_file_upload_r8.py`: the viewer cases.
  - `route.test.ts` of the BFF.
  - `test_studio_document_render_r8.py`, unchanged.

### Slice 5: the sweep (HIGH, the seam), task 5773

Gate: AGENT-SAFE. The start switch `STUDIO_FILE_SWEEP_ENABLED` ships off. Its flip is `enforcement-flip`. The agent names the box and the first counts of the log in the same message.

🔨 **BUILT, dark (2026-12-10, task 5773).** No migration. The owner chose the next daily sweep for a removed file (Q3, 2026-12-09). Read these notes before you change it:

- **The rows commit first.** Steps 1 and 2 of Q9 run in one session, and it commits before the list runs. A rollback after the delete of an object would leave a row with no bytes.
- **No session is open during the list or a delete.** Each read of `held_keys` opens its own session of the same org.
- **The times.** Each cutoff comes from the database clock, and the first tick waits 15 minutes after the start.
- **A store that refuses deletes.** After 20 failed deletes, the tick leaves that org, so a store that is down does not hold the tick for hours.
- ⚠️ **Do not switch the sweep on yet.** MT-1g-2 holds a nightly copy of the bucket, and nobody built it. Until it exists, a delete is final.
- ⚠️ **The database and the bucket of a box must be a pair.** The sweep deletes each object that its own database does not name. So `staging_refresh.sh` and `dev_up.sh` hold `STUDIO_FILE_SWEEP_ENABLED` off.
- ⚠️ **Switch the sweep off before a restore.** `backup_and_restore.md` section 3b holds the runbook and the blind spot, and `restore_db.sh` prints it.

- **Files.** `acb_common/object_store.py` (`list_keys`, for the s3 and gcs backends), `gateway/studio/files_sweep.py`, `gateway/main.py` (start and stop) and `test_db_engine_seam.py` (the discovery site). The list case of the MT-1g-2 row in `saas_multitenancy.md` is already written, in round 2 of this design.
- **Done when.**
  - A staged row older than 48 hours goes, and a saved row stays.
  - A released row goes, and its object goes in the same tick. Every other object waits (amended 2026-12-10).
  - A claim that holds its row lock while a tick runs keeps the row. After the claim commits, no tick deletes the row.
  - An orphan key older than one hour goes after the wait of 30 days, and a young orphan stays. A held key stays. (Amended 2026-12-10: the second review of slice 5.)
  - The list of org A never returns a key of org B. The sweep lists only `studio-files`.
  - A failed list writes `studio.files_sweep.list_failed` and deletes no object of that org.
  - A tick with the store off reads nothing.
  - Clock skew skips the org.
- **Fences.**
  - `test_object_store_gcs.py` (a fake of Google, runs in CI) and `test_object_store.py` (MinIO, advisory), for `list_keys`. A new hermetic case of `test_object_store.py` checks that the prefix comes from the tenant and never from the caller.
  - `test_studio_files_sweep_r8.py` (new), on the model of `test_package_expiry_loop_r8.py`. It runs the rows on a real Postgres and the keys on a fake store. It holds `test_r8_a_claim_in_flight_survives_the_sweep`, with two connections.

### Slice 6: the BFF and the real door (STANDARD), task 5774

Gate: AGENT-SAFE.

- **Files.** `src/app/api/studio/[[...path]]/route.ts`, `src/lib/studio/realDoor.ts`, `src/lib/studio/outsideKit/writeBody.ts`, and `src/lib/studio/dataDoor.tsx` (optional `upload`, `file` and `fileUrl`).
- **Done when.**
  - The upload posts the bytes to the exact path as `application/octet-stream`, with no proof.
  - A request from another origin gets 403. A big `Content-Length` gets 413 before the read.
  - `writeBody` refuses a `Blob`.
  - The real door still has no `fileAddress`.
  - The BFF refuses a third upload of one member in flight with 503, before the read.
  - The upload URL of the real door refuses an object or a field outside its grammar, and encodes each part.
- **Fences.** `route.test.ts` and `realDoor.test.ts`.

### Slice 7: the bridge and the parent picker (STANDARD), task 5775

Gate: AGENT-SAFE.

- **Files.**
  - `src/app/build/apps/lib/ccBridge.ts`: the SDK, the dispatcher, the parent picker, the thumbnail and the transfer of the reply.
  - `src/components/studio/CustomScreen.tsx`: the hidden input and the button "Choose a file".
  - `src/lib/studio/screenRuntime.ts` (`frameDoor`), `src/lib/studio/limits.ts`, `acb_common/studio_limits.py` and the golden file.
- **Done when.**
  - No method of the SDK takes bytes from the frame.
  - A click in the frame that calls `door.pickFile` opens the native picker of the parent, in a real Chromium.
  - With no activation, the parent shows a button that names the app and the field, and its click opens the picker. After a cancel, no button shows until the next click in the frame.
  - `pickFile`, `file` and `download` refuse each part with `..`, `%2e%2e`, `/` or `\`, and each id that is not a UUID. No fetch runs.
  - `door.file` and `door.download` refuse an answer with no `Content-Disposition`.
  - An image over 40 million pixels gets no thumbnail, and no decode runs on the page.
  - The parent refuses a file over the cap before any read.
  - The thumbnail holds no EXIF block.
  - One pick runs at a time, and 20 run in one mount.
  - A door with no `upload` opens the picker and sends no byte.
  - `door.run` with a `File` is refused and logged.
  - `door.file` replies with the bytes by transfer, and refuses more than 10 MB.
  - `door.download` starts a download of the file.
- **Fences.**
  - `ccBridge.test.ts`, `frameRuntime.test.ts` and `test_studio_code_error_codes.py`. `ccBridge.test.ts` holds `the file methods refuse a path part that leaves the route`, with the parts `..`, `%2e%2e`, `a/b` and `a\b`.
  - `e2e/studio-pick-file.spec.ts` (new). It uses the stubbed harness of `e2e/studio-custom-screen.spec.ts`. A click in the frame must fire the `filechooser` event of the page. The stubbed upload route must then get the bytes of the chosen file. Advisory (R7), as each e2e is.
- **A note for the thumbnail: it fails closed.** Choose PNG or JPEG by the magic bytes of the file, never by its name or type. Walk the JPEG segments by their length. Accept each SOFn marker: `C0` to `CF`, but not `C4`, `C8` and `CC`. When the walk finds no size, show no thumbnail.
- **The EXIF orientation turns the decode** (verifier P2-1). Read tag 0x0112 of IFD0. For the orientations 5 to 8, swap the sides before you set the size of the decode. Set both `resizeWidth` and `resizeHeight`. Then the bitmap is at most 512 x 512 px for each orientation.

### Slice 8: the kit, the preview and Mira (STANDARD), task 5776

Gate: AGENT-SAFE.

- **Files.** `src/lib/studio/kit/app.tsx` (`FileField`, `FileView`), `src/lib/theme/sandbox-frame.ts` (`img-src data: blob:`), `src/lib/studio/sampleRows.ts`, `src/lib/studio/sampleDoor.ts` if its Gallery needs its own ids, and `tool_packs.py`.
- **Done when.**
  - `FileField` calls `door.pickFile` from its button, and gives `{id}`.
  - In the preview, `FileField` shows the thumbnail and the preview sentence.
  - `FileView` draws an image and a Download button for a PDF.
  - No sample row of the frame holds a file value.
  - The Gallery sample still shows its pictures.
  - The rules of Mira name `FileField`.
- **Fences.**
  - `kit.test.tsx`, `renderEveryExport.test.tsx` and `customScreenFrame.test.ts` (the CSP pin with `blob:`, and still `connect-src 'none'`).
  - `sampleRows.test.ts`, the Gallery tests and `test_studio_code_tools.py`.

### Slice 9: the card names the file (STANDARD), task 5777

Gate: AGENT-SAFE.

- **Files.** `routes/studio/invoke.py` (`_run_ask` calls `files_store.describe`), `app_requests.open_request` (the optional `files` argument and `request.card.files`), and `AppRequestCard.tsx` with `src/lib/appRequest.ts` (each name as a value under the agent mark).
- **Done when.**
  - The title of the card holds server words only, such as "Attach 1 file (PNG, 2.1 MB)".
  - The name shows as a value under the mark "Text from the agent. Check it."
  - The card never shows the id.
  - The digest of the request does not change.
  - A name of another member, or of another field, adds nothing.
- **Fences.** `test_studio_file_upload_r8.py`: the ask reads metadata only, and the digest equals the digest of the same call with no file text. `AppRequestCard.test.ts`: a name is a value and never part of the title.

### Slice 10: the browser test of the whole path (STANDARD), task 5778

Gate: AGENT-SAFE.

🔨 **BUILT (2026-12-22, task 5778).** `bash scripts/dev_up.sh --profile studio --files` starts a MinIO (`pgsty/minio`, pinned by digest) and turns the upload on. `playwright.devup.config.ts` runs `e2e/studio-file-upload.spec.ts` against that stack, because `playwright.config.ts` starts its own server with no gateway. Both cases pass. The stack signs in one member, so the author and the reader of the app are the same person. The picked PNG is stored as a JPEG: the encoder writes a new image.

- **Files.** `workbench/control_plane/e2e/studio-file-upload.spec.ts` (new). `scripts/dev_up.sh` gets a local MinIO or `moto_server`, with `OBJECT_STORE_ENABLED` on.
- **The harness.** `e2e/studio-custom-screen.spec.ts` stubs each route with `page.route` and starts no server. This test needs the real gateway and the confined encoder child. So it runs against `scripts/dev_up.sh`, and it stubs nothing.
- **Done when.**
  - A published app with a custom screen takes a real PNG with a GPS tag and a real PDF. Each goes through the parent picker and Approve on its card.
  - After a reload, the PNG shows as a thumbnail, and its bytes hold no GPS tag.
  - A click on Download for the PDF saves a file with the sha256 of the stored row.
  - A PDF of 9.9 MB passes from the picker to the store.
- **Fence.** The e2e itself. It is advisory (R7), because nothing runs `e2e/` in CI. The CI fences of the GPS rule are `test_studio_capture_image.py` and `test_studio_file_upload.py`.

## The rungs (D211)

- **Rung 1: slices 1 to 10.** Demo task: "AI Studio · Rung 1 demo · attach a receipt photo and a delivery PDF in an app". The owner opens a published app of one pilot org. In a custom screen, the owner picks a photo and a PDF for a record and approves each card. After a reload, the owner sees the photo and downloads the PDF. The sweep rides in rung 1, because the flag must not reach an org before removed files lose their bytes.
- **Rung 2, one line.** A `many` photo set in the kit, a `FileField` in the block Form of the parent, and the answers of the owner questions.
- **Rung 3, one line.** Larger files with PLN-14, restricted files with C9 and FO-10, and uploads by viewers when the door opens writes to viewers.

## Owner questions: answered

The owner answered on 2026-12-09: "Approve all three recommendations". So option A of each question binds. The options stay here as the record.

- **Q1:** the pooled quota of D108. It is 5 GB for each org until PLN-15.
- **Q2:** only the 2048 px copy of a photo, with no metadata.
- **Q3:** a removed file goes at the next daily sweep.

**Q1. Which storage limit holds Studio upload files?**

- **A. The pooled quota of D108 item 5 (recommended).** Studio upload bytes count in the same pool as artifacts: 5 GB for each seat, pooled for the org. The gateway reads no seat count today, and the meter of AM-5 is not built. So until PLN-15 gives the gateway the limit of the org, the count takes one seat: 5 GB for each org. PLN-15 then sets the limit by tier, and AM-5 joins both sums in one meter.
- **B. The same quota, but no upload before PLN-15.** The flag flip waits until the gateway reads the real limit of the org.
- **C. No storage limit.** Only the file cap, the staged cap and the rate bound an org.

**Q2. Keep only the 2048 px copy of a photo, or the original too?**

- **A. Only the copy (recommended).** The re-encode of D24a removes GPS with certainty, and a photo stays under 3 MiB. FO-67 adds originals where a clinic needs them.
- **B. The original too.** It needs a GPS removal with no re-encode (the FO-67 work), and it doubles the storage of each photo.

**Q3. When a member removes a file, when do its bytes go?**

- **A. At the next daily sweep (recommended).** The record history then cannot bring the file back, and a removed photo does not stay in the store.
- **B. After 30 days.** An undo can bring the file back. `held_files` must then take back a released row of the same record and field, and the bytes count for 30 more days.

## Conflicts with other rows

- **`building_blocks.md` §2, the Files block.** It names `artifacts` as the one seam of stored files, with "Studio file fields" as a user. Its rule is "An app table holds a join, never bytes". Migration 523 (D13b) already started a second table, `studio_record_files`, and the render keeps its PDF bytes there. This row does not rebuild that fork. An upload holds its bytes in the one object store, so its row is metadata and a key, and the rule holds for uploads. The render bytes break the rule until task 701 moves them. Round 2 changes the Files row of `building_blocks.md` to name this path. The storage limit joins the pooled quota of D108 (Q1), so no second meter is built.
- **D24b** planned this upload with the record in the path and `STUDIO_CAPTURE_ORGS`. Neither was built. STU-FILE wins: one route with no record in the path, and one flag, `STUDIO_FILE_UPLOAD_ORGS`.
- **D13b-2** refuses a file id on a create. Slice 3 replaces that refusal with the claim (Q3).
- **§19.11.4 items 7 to 9** describe a BYTEA store that FO-10 encrypts in place. Under D108, an upload holds its bytes in the object store. So FO-10 must encrypt before the put. C9 is not built, so no field is restricted today. When C9 lands, the upload refuses a restricted field until FO-10 lands.
- **§19.6 "A file"** said `attachments`. This row corrects it.

## Non-goals

- No move of the render PDFs from `content` to the store. Task 701 (MT-1g) owns it.
- No upload by a viewer of an install. J2a refuses each write of a viewer, and this row follows the door. SHARE-1f (task 6600) adds that upload.
- No file over 10,000,000 bytes, no video and no put in parts.
- No restricted file and no encryption (C9, FO-10).
- No original of a photo (FO-67).
- No read audit of a serve. C9 and §19.11.5 own it.
- No delete of the prefix of a deleted org.
- No signed URL and no public link.
- No seat reader in the gateway. PLN-15 owns it.

## Verify

```bash
timeout 900 uv run pytest -q -o timeout_method=thread tests/unit/test_studio_record_files.py tests/unit/test_studio_file_upload.py tests/unit/test_studio_file_field_check.py tests/unit/test_studio_document_render.py tests/unit/test_studio_capture_image.py tests/unit/test_object_store.py tests/unit/test_object_store_gcs.py tests/unit/test_flag_reload.py tests/unit/test_studio_code_error_codes.py tests/unit/test_studio_code_tools.py tests/unit/test_migration_prefixes.py tests/unit/test_tenancy_boundary.py tests/unit/test_tenant_coverage.py tests/unit/test_db_engine_seam.py
R8RUN_FRESH=1 ~/lanes/r8run timeout 900 uv run pytest -q -rs tests/unit/test_studio_file_upload_r8.py tests/unit/test_studio_record_files_r8.py tests/unit/test_studio_file_field_check_r8.py tests/unit/test_studio_document_render_r8.py tests/unit/test_studio_files_sweep_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/build/apps/lib/ccBridge.test.ts src/lib/studio/realDoor.test.ts src/lib/studio/sampleRows.test.ts src/lib/studio/customScreenFrame.test.ts src/lib/studio/kit src/components/AppRequestCard.test.ts "src/app/api/studio/[[...path]]/route.test.ts"
python3 scripts/ai_studio_rows.py check
```

Run slice 7 with `npx playwright test e2e/studio-pick-file.spec.ts`. Run slice 10 with `bash scripts/dev_up.sh --profile studio --files`, then `E2E_APP_URL=http://localhost:<web port> npx playwright test -c playwright.devup.config.ts` from `workbench/control_plane`.

## Files

- `infra/postgres/<N>_studio_record_files_upload.sql` (new), `gateway/studio/files_store.py`, `gateway/studio/objects_store.py`, `gateway/studio/files_sweep.py` (new).
- `gateway/routes/studio/files.py`, `gateway/routes/studio/flags.py`, `gateway/routes/studio/invoke.py`, `gateway/app_requests.py`, `gateway/main.py`.
- `acb_common/object_store.py`, `acb_common/flag_registry.py`, `acb_common/studio_limits.py`, `acb_skills/tool_packs.py`.
- `workbench/control_plane`: `src/app/api/studio/[[...path]]/route.ts`, `src/lib/studio/realDoor.ts`, `src/lib/studio/dataDoor.tsx`, `src/lib/studio/outsideKit/writeBody.ts`, `src/app/build/apps/lib/ccBridge.ts`, `src/components/studio/CustomScreen.tsx`, `src/lib/studio/screenRuntime.ts`, `src/lib/studio/limits.ts`, `src/lib/studio/kit/app.tsx`, `src/lib/theme/sandbox-frame.ts`, `src/lib/studio/sampleRows.ts`, `src/components/AppRequestCard.tsx`, `src/lib/appRequest.ts`, `e2e/studio-pick-file.spec.ts` (new), `e2e/studio-file-upload.spec.ts` (new).
- `docs/flag_reload.md`, `apps/services/gateway/AGENTS.md`, `scripts/dev_up.sh`, `project-docs/specs/building_blocks.md`, `project-docs/specs/saas_multitenancy.md`.
