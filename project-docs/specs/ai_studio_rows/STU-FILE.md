# STU-FILE

Tier: HIGH

Gate: AGENT-SAFE. Prerequisite MT-1g-2 holds the OWNER-GATE step OD-9. Each flag flip is `enforcement-flip`

Verified against code at `9e9466147b` (`origin/stu-landing`), 2026-12-09. Task 5760. Design only: no slice is built.

## What

**A member puts a real file into a `file` field of a Studio record, and sees it again later.** Examples are a receipt photo, a proof-of-delivery PDF and a site photo. The owner said on 2026-12-09 that the storage, the tenancy, the access and the limits of Studio files must be sound before anyone builds them.

### What fails today

- The kit `FileDrop` gives `File` objects and uploads nothing (`src/lib/studio/kit/app.tsx`, `FileDropProps.onFiles`).
- A screen then puts a `File` in `door.run` args. `realDoor.ts` sends `JSON.stringify(body)`, so the gateway gets `{}`.
- The store takes only `{"id": "<file uuid>"}` (`studio_fields._file`). The id must name a row of `studio_record_files` (D13b-2, `objects_store._check_files`).
- A create that names a file id gets 422 (`objects_store._refuse_files_on_create`), because `record_id` is NOT NULL with a foreign key.
- No route takes the bytes of a file. `files_store.put_file` has one caller, the render of D13c.
- The preview gives each file field a fake value. `sampleRows.one()` gives a fake UUID, and `makeRefusingDoor` gives `sample-<key>-<n>.pdf`.
- `ai_studio.md` §19.6 says "A `file` field holds an `attachments` id". That is stale. The id is a `studio_record_files` id (migration 523). This row corrects the line.

### The shape in one paragraph

The screen uploads the bytes first. The gateway checks them, puts them in the one object store, and writes a **staged** row with no record. The answer is `{id}`. The screen then saves `{"id": ...}` with the usual create or update.

That write **claims** the staged row for the record. It passes the door, the card and the row rules, as each write does. A later write that removes the file **releases** its row. A daily sweep deletes the staged rows that nobody saved, and each object that no row names.

## The decisions

### Q1. Where the bytes live: the object store

**Decision.** The bytes of an upload go to the one object store, through `acb_common/object_store.py` only. Postgres keeps the metadata row in `studio_record_files`. With `OBJECT_STORE_ENABLED` off, the route refuses the upload with a plain sentence. It never writes the bytes into Postgres.

**Why.**

- D108 (owner, 2026-10-20) decides it. Item 1 names one store for file bytes. Item 4 says that a new upload path writes to the store from the day the seam is on. The seam says "Postgres keeps rows a query reads. This store keeps file bytes".
- Production Supabase (`wbjpwtxigkileyjsgahk`) already had one outage from a small plan with a full I/O budget (2026-10-07). The database was 2.66 GB on 2026-11-02, with email at 77%. Member files in BYTEA would grow the database, the nightly `pg_dump`, the restore drill and the restore time with each upload.
- Storage costs about $0.02 for each GB each month (D108), and the database disk costs more.
- The seam checks the org prefix of each key, so the store keeps each tenant apart (D108 item 2).

**The key.** `object_store.put_bytes("studio", data, content_type=<sniffed type>, organization_id=<the session org>)`. So the key is `<org>/studio/<32 hex>`, from `new_key`. The org comes from `user.organization_id`, never from request input (R5). The key has no suffix, and no part of it comes from the name of the file.

**The row.** `studio_record_files` keeps the id, the org, the package, the object, the record, the field and the name. It also keeps the sniffed type, the size, `app_version`, `created_by` and three new columns: `sha256`, `source` and `object_key`. `files_store.py` stays the one module that runs SQL on the table.

**Two kinds of row.** A render (D13c) keeps its PDF in `content`, as today. Task 701 (MT-1g) moves those bytes later, and this row moves none of them. An upload holds `object_key`, and `content` is NULL. A CHECK holds that each row has exactly one home for its bytes. The serve route reads both kinds (Q7).

**The prerequisite.** Production has no bucket yet. **MT-1g-2** of `saas_multitenancy.md` must land first: the buckets, the files user, the storage policies, the secrets entry and the nightly copy into the off-box backup. Its Auth provider step OD-9 is OWNER-GATE. The Aroh deployment uses the `gcs` backend instead (`docs/aroh_files_mail_backup.md` §1). There the Storage Object Admin role on the bucket is still missing.

### Q2. The route and its door order

**Decision.** One route, `POST /studio/packages/{pid}/objects/{name}/files?field=<key>&name=<file name>`, in `routes/studio/files.py`. The body is the bytes of one file. The route names no record. A staged row has `record_id` NULL until a create or an update claims it (Q3). So a new record with a file needs one write and one card, not two.

**Why no record in the path.** `record_id` is NOT NULL today, so a staged row would need a record that exists. Then a screen that makes a record with a photo needs a card for the create and a second card for the update. A staged row with no record removes that second card.

**The order.** Each check runs before the next one. It follows `invoke._check` and the serve route.

1. The switch `STUDIO_ORGS`, then `STUDIO_FILE_UPLOAD_ORGS`. A dark org gets 404 with no session and no body read.
2. The ids. A package id that is not a UUID gets 404. An object name outside `NAME_PATTERN` and a field key outside its grammar get 404 too. A name of 0 or more than 255 characters gets 422 `file_invalid`. So does a name with a control character or an invisible character (`acb_skills.untrusted.is_invisible`). The card must draw the whole name (Q3).
3. The size. No `Content-Length`, or one over `MAX_UPLOAD_BYTES`, gets 413 `file_too_large` before the body read.
4. The store. `object_store.enabled()` false gets 503 `files_off` with "File uploads are not ready for this workspace yet." before any session.
5. The residency. For an org on `STUDIO_RESIDENCY_ORGS`, `studio_residency.require_path(org, "object_store")` runs. The registry holds the region of the store as `unknown` until MT-1g-2 lands the Mumbai bucket. So such an org gets 409 `residency_refused` with the sentence of the guard.
6. Session A, with `tenant_session()`, in the order of `invoke._check`:
   - `reach.reach_package`. No package gives 404. A paused package of the owner gives 423 `package_paused`.
   - The connection gate of I1a (`invoke._needs_connection`), with the id of the declared write. A refusal gives 409 `needs_connection`.
   - The declaration. The manifest must declare `object:<name>.create` or `object:<name>.update`. Else 403 `not_declared`, as the door and the CSV import (C11b) answer.
   - A viewer of an install gets 403 `read_only`. J2a says that a viewer writes nothing, and `invoke.refusal_for` refuses each class B and C action of a viewer.
   - The object of the package. None gives 404.
   - The field must be a `file` field of the object. Else 422 `field_invalid`.
   - An object with a `writer` gets 422 `access_denied`, as the render of D13c does. Only its module writes it, so no screen write can claim a file there.
   - The limits of Q5, as a cheap first check, so that a refused upload reads no byte.
   - The session closes.
7. The body read, with no session open. The read stops past `MAX_UPLOAD_BYTES` with 413, as `invoke._read_body` does.
8. The sniff and the encode, with no session (Q5). The type comes from the bytes, never from the name or the client.
9. The put, with no session. A store fault gives 503 `store_unavailable`.
10. Session B. It runs the checks of step 6 again on a fresh read, as the door runs `_check` twice. It takes the writer slot of the org (`invoke._writer_slot`, 503 `store_busy`).
    - It locks in the one order of `objects_store.lock_record` and the package delete: the `apps` row `FOR KEY SHARE` first, then `objects_store.lock_org`. The foreign key of the INSERT then needs no new lock class.
    - Under the lock it checks the limits of Q5 again, then writes the staged row and the audit row.
    - A refusal in session B leaves the new object in the store. The sweep of Q9 deletes it after one hour, because no row names it.
11. The answer is 201 `{id, name, mime, size_bytes}`.

**The role rules of a write.** They run at the claim, not at the upload. The claim is a create or an update in `objects_store._apply_write`, so `_check_write`, the row rules and the refusal of a hidden key all bind it. An append-only object refuses an update, so only a create can claim a file there.

**No proof of a direct call.** An upload changes no record that anyone can see, so it needs no proof and no card. The write that names the file needs the proof or the card, as each write does (Q3). The BFF forwards an upload only from a page of this origin (Q6).

**Orphans.** The sweep (Q9) deletes a staged row that no write claims within 24 hours. The same sweep deletes an object that no row names and that is older than one hour. That covers a put whose row never committed.

**D24b.** D24b planned `POST .../records/{rid}/files` behind `STUDIO_CAPTURE_ORGS`, which was never built. This row replaces that route and that flag. One route and one flag stay.

### Q3. The write rule: the upload stages, the write claims

**Decision.** An upload is not a write of a record. The record write is the usual `object:<name>.create` or `object:<name>.update` that names `{"id": ...}`.

- A block page sends it as a direct call, with the proof of the BFF.
- A custom screen sends it with `door.run`, and the parent asks the member on a card (STU-L1c).
- The card cannot carry the bytes. `open_request` refuses a call over 32 KiB of JSON, and a spend sends no body.

**The claim** (`objects_store._apply_write`, in the SAVEPOINT of the write):

- For each file id that the write adds to a field, the store first reads the rows that the record already holds (`held_files`, as today).
- Each other id must name a staged row of the same org, package, object and field, made by the same member, with `record_id` NULL.
- ONE UPDATE sets `record_id` on those rows. An id that is not claimed gets 422 with the sentence "Field `x` takes a file that you uploaded to this field. Upload it again."
- The claim runs on a create as well. This replaces the refusal of D13b-2 (`_refuse_files_on_create`). The reason of that refusal was that no row can name a record that does not exist. A staged row names no record, so the reason goes.
- A refused write rolls the claim back. A preview write (G4) always rolls back, so it claims nothing.
- Two writes that claim one staged row cannot both win. The UPDATE needs `record_id IS NULL`, so the second write gets 422.

**The release.** A write can change a file field. Then the store deletes each **upload** row that the old value named and the new value does not name. A render row stays under the sweep of D13c-3 (`drop_replaced`), so the fences of that row keep their meaning. The object goes at the next sweep (Q9).

**The card** shows each file by its name, type and size, never by its id.

- `invoke._run_ask` reads that text with `files_store.describe`, from the ids that the digested body names. It reads metadata only and never bytes.
- `_run_ask` passes the text in the `title` argument of `app_requests.open_request`, after `_card_title(ref)`. For example: "Change a receipt. Attach receipt.jpg (PNG, 2.1 MB)."
- `open_request` stores the title in `request.card.title`, and `AppRequestCard` draws it. The digest covers the call and the binding only, so the title does not change the digest.
- The text comes from rows of the server, so a screen cannot change what the card shows. Step 2 of Q2 refused each invisible character of the name, so the card draws the whole name.

### Q4. The `app_version` of an upload, and the new `source`

**Decision.** An upload writes `app_version` NULL and `source = 'upload'`. A render writes `source = 'render'` from slice 1 on. NULL in `source` means a render row from before this row.

**The serve rule** (`routes/studio/files.py`, step 9). The version compare of D13c-3 binds each row whose `source` is not `'upload'`. A NULL version still closes such a row to each viewer. An upload row has no version compare.

**Why.** The version rule exists because a render PDF holds values of other fields, and a later publish can hide those values. An upload holds no value of the record. Steps 4 to 7 of the serve route still bind each upload:

- The installed version is the live version.
- The viewer reads the record.
- The visible value of a visible file field names the id.

So a later publish that hides the field hides the file too. With a version compare, each publish would close every uploaded file to each viewer.

**The migration** `<N>_studio_record_files_upload.sql` (R6, expand only). Book `<N>` at build time (R1), and check it again at merge.

- `SET LOCAL lock_timeout = '5s'`, as 595 does.
- `ADD COLUMN IF NOT EXISTS` for `source TEXT`, `object_key TEXT` and `sha256 TEXT`. Each is nullable with no default.
- `ALTER COLUMN content DROP NOT NULL` and `ALTER COLUMN record_id DROP NOT NULL`. Each one widens what the table takes. Old code writes no NULL there, and each old read binds `record_id = :rid`, so it never meets a staged row.
- Six CHECKs, each added only while `pg_constraint` lacks its name:
  - `source IS NULL OR source IN ('render', 'upload')`.
  - `(content IS NULL) <> (object_key IS NULL)`: one home for the bytes. Each old row has `content`, so it passes.
  - `object_key IS NULL OR object_key ~ '^[0-9a-f-]{36}/studio/[0-9a-f]{32}$'`.
  - `object_key IS NULL OR split_part(object_key, '/', 1) = organization_id::text`: a row names a key of its own org only.
  - `record_id IS NOT NULL OR source = 'upload'`: only an upload waits for a record.
  - `sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'`.
- `CREATE UNIQUE INDEX IF NOT EXISTS studio_upload_key_idx ON studio_record_files (object_key) WHERE object_key IS NOT NULL`.
- `CREATE INDEX IF NOT EXISTS studio_upload_member_idx ON studio_record_files (organization_id, created_by, created_at)`.
- No rename, no drop, no SET NOT NULL and no backfill. Do not write the text `CREATE TABLE IF NOT EXISTS studio_record_files`, because `test_studio_record_files.py` finds 523 by that text. Give no new index or table a name that starts with `studio_record_files`.
- The two CHECKs of 523 stay. A NULL `content` makes `size_bytes = octet_length(content)` NULL, and a CHECK passes on NULL. The 10,000,000 byte cap and the three types stay.

**Old code on the new schema.** The deploy applies the migration before the restart. Old code never writes a staged or object row, and the flag ships empty. So no old process reads a row with NULL `content`.

### Q5. Limits and types

| Limit | Value | Where |
|---|---|---|
| One upload, in | 15 MiB (`MAX_CAPTURE_UPLOAD_BYTES` of D24a) | The frame, the parent, the BFF and the route each check it |
| One stored image | 3 MiB, after the re-encode (`MAX_CAPTURE_OUTPUT_BYTES`) | `signature_image.encode_capture` |
| One stored PDF | 10,000,000 bytes (`files_store.MAX_FILE_BYTES`, the CHECK of 523) | The route, after the sniff |
| Files in one field | 1. A `many` file field holds at most 20 | `objects_store._check_files` |
| Staged files | At most 20 for each member at one time, as many as a `many` field holds. A staged row lives 24 hours | Session A and session B, then the sweep |
| Rate | At most 30 uploads for each member in each minute | One COUNT on `studio_upload_member_idx` in session B |
| Org total | Owner question Q1 below. The recommendation is 1 GB | One SUM of `size_bytes` of the org, under the org lock |
| At one time | The writer slot of the org, and the encoder slots of D24a | `invoke._writer_slot`, `signature_image.MAX_CHILDREN` |

A refusal names the limit and the next step, for example "This workspace holds 1 GB of app files, its limit. Remove old files, then try again." The org total answers 429 `storage_quota_exhausted`, the code of `routes/apps/runtime.py`.

**PLN-14.** The smallest plan of a seat allows a file of 100 MB, so the 10 MB cap of this row never goes past a plan. A later rung raises the cap with PLN-14. That needs a new CHECK and a put in parts (`object_store.put_file`).

**The org total and D13c-3 Q1.** The owner chose no org cap for renders on 2026-12-02 (task 4771, option A). The reason was that a render keeps one file for each field. An upload has no such bound, because a member adds files at will. So the total counts each row of the org, and the route refuses only an upload at the cap.

**Why no `door_limiter`.** `door_limiter.py` is the one limiter of the public doors. It keys each count by the hash of a client address. An upload is a member route: the session gives the member and the org, and the table itself is the ledger. One indexed COUNT is exact across processes, and it needs no Redis key.

**The type.** The route sniffs the magic bytes and nothing else. The name, its extension and the client type are not read.

- `\x89PNG\r\n\x1a\n` at offset 0 is PNG. `\xff\xd8\xff` is JPEG. Each goes through `encode_capture` (D24a): the confined child applies the EXIF orientation, keeps the long side at most 2048 px, and copies no metadata. So no EXIF, GPS or maker tag survives.
- `%PDF-` at offset 0 is PDF. The route stores it with no change.
- Each other type gets 415 `file_type` with "A file is a PDF, a PNG or a JPEG." That includes SVG, HTML, XML, GIF, WebP, HEIC and a PNG with the name `x.pdf`.
- The stored name keeps the name of the member, with its extension set from the sniffed type.

**The serve headers** of an upload row. `Content-Disposition: attachment` for each type, also for a PDF. `Content-Security-Policy: sandbox`, `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`. A render row keeps its headers, so its PDF still opens inline.

### Q6. The bridge: bytes from the frame to the gateway

**Decision.** Three new methods of `window.cc.door` in the screen SDK (`ccBridge.ts` `buildScreenSdk`):

| Call | Answer |
|---|---|
| `cc.door.upload(file, {object, field})` | `{id, name, mime, size}` |
| `cc.door.file({object, record, field, id})` | `{name, mime, size, bytes}`, with `bytes` an `ArrayBuffer` |
| `cc.door.openFile({object, record, field, id})` | `true`. The parent opens the file in a new tab |

**The frame side** (`frameRuntime.ts`, `screenRuntime.ts` `frameDoor`).

- `upload` checks `file instanceof Blob` and `file.size` against `upload_bytes` before any post. Past the cap it rejects with `limit_exceeded` and posts nothing.
- It reads `await file.arrayBuffer()` and posts `{method: "door.upload", args: [{object, field, name}], buffer}`. The transfer list is `[buffer]`, so the bytes move and are not copied.
- The SDK `send` takes a transfer list for this one method.
- `upload` waits at most `upload_seconds` (120 s). The 30 s of `call_seconds` is too short for 15 MiB and the encode.

**The parent side** (`screenDispatcher`).

- `door.upload` checks the rate first, then `call.buffer instanceof ArrayBuffer`, then `byteLength` against `upload_bytes` again.
- `jsonBytes` measures an `ArrayBuffer` as `{}`, so it measures only `args`, and the buffer has its own check.
- One upload runs at a time. At most `uploads_per_mount` (20) run for each frame.
- A door with no `upload` refuses with "The preview keeps this file on this screen only. It is not saved."
- `door.file` takes a slot of the read queue, reads the bytes, checks them against `MAX_FILE_BYTES`, and replies with the transfer list `[bytes]`.
- `door.openFile` calls `window.open(<serve URL>, "_blank", "noopener")`. The frame has `sandbox="allow-scripts"` only, so it can open no tab and start no download itself.
- The click in the frame gives user activation to the parent too, and the message comes at once. When the browser still blocks the tab (`window.open` gives null), the parent shows the link "Open <name>" under the screen, and the member clicks it.
- `door.run` refuses args that hold a `Blob`, a `File` or an `ArrayBuffer`. The reason is "Upload the file with door.upload first, then save its {id}." The frame logs it with `console.error`, as STU-CF-R3 logs an unknown action, so the render check of the draft fails that screen.

**The limits twin.** `upload_bytes`, `upload_seconds` and `uploads_per_mount` join the `browser` kind of `acb_common/studio_limits.py` and its twin `limits.ts`. The golden file `tests/unit/golden/studio_code_errors.json` holds the two equal.

**The real door** (`realDoor.ts`).

- `upload(object, field, name, bytes)` posts the bytes to `/api/studio/packages/<pid>/objects/<object>/files?field=<key>&name=<URL-encoded name>`, with `Content-Type: application/octet-stream`.
- `file(ref)` reads the serve route and checks `Content-Length` first.
- `fileUrl(ref)` gives the URL for `openFile`.
- `writeBody` refuses a `Blob` too, so a block page cannot send `{}` for a file.
- The real door still gets no `fileAddress`, and `realDoor.test.ts` keeps that pin.

**The BFF** (`src/app/api/studio/[[...path]]/route.ts`). It uses the pattern of the Studio BFF, and the logo PUT (STU-LOGO) is the model for bytes.

- An exact-path branch: `POST` to `packages/<uuid>/objects/<name>/files`.
- It refuses a request that is not from this origin (`sameOrigin`) with 403.
- It refuses a `Content-Length` past the cap with 413, before the read.
- It forwards `await req.arrayBuffer()` as `application/octet-stream`, with a timeout of 120 s.
- `studioActionPath` does not list the path, so the BFF signs no proof.
- A file answer also passes `Content-Security-Policy` through.
- Next buffers each body for `src/proxy.ts` up to `proxyClientMaxBodySize`, which is 100 MB (`next.config.ts`). A chat upload of 25 MB already passes there, so 15 MiB passes too. Slice 10 sends a file near the cap from end to end.

### Q7. Showing a file in a screen

**Decision.** The gateway proxies the bytes. It hands out no signed URL.

**Why.**

- The frame has no network (`connect-src 'none'`). It can show only bytes that the bridge gives it.
- Each read must pass the door order of the serve route at that moment. That order holds the row rules, the projection of the viewer and the live version. A signed URL works after access is gone, and it skips the door.
- `ai_studio.md` §19.11.4 item 3 says that no file has a public link and no thumbnail skips the door.
- The seam has no signed URL today, and the key check of the seam is the tenant guard.

**The serve route** (`routes/studio/files.py`).

- `files_store.read_file` splits into a metadata read and the bytes. It reads `content` only for a row that has no `object_key`.
- A `content` row answers as today.
- For an `object_key` row, the route closes the session and gives back the reader slot. Then it awaits `object_store.iter_chunks(key, organization_id=<the session org>)` and returns a `StreamingResponse` with `Content-Length` set to `size_bytes`.
- `ObjectNotFound` gives 404, with the one body. `ObjectStoreDisabled` gives 503 `files_off`.
- No database session stays open while the bytes stream.
- The BFF already passes the bytes of a file answer through as a stream (STU-D13d).

**The frame.** `FRAME_CSP` (`lib/theme/sandbox-frame.ts`) changes `img-src data:` to `img-src data: blob:`. The kit makes a `blob:` URL from the bytes for a thumbnail, and frees it on unmount. A `data:` URL needs no change, but it holds each image in memory as text a third larger. `connect-src 'none'` stays. A PDF never shows inside the frame: the kit offers an Open button that calls `door.openFile`.

### Q8. The draft preview

**Decision.** No fake files.

- `sampleRows.one()` gives `null` for a `file` field, not a fake UUID.
- `makeRefusingDoor` drops its `sample-<key>-<n>.pdf` values.
- The canned Gallery of `sampleDoor.ts` keeps its shipped pictures. Those come from `sampleFileAddress` and no app data. When its rows read the ids from `sampleRowsFor`, the slice sets those ids in `sampleDoor.ts` itself.
- `FileField` keeps a picked file in the memory of the frame and shows it at once. The sample doors have no `upload`, so the preview never sends a byte. The field shows "The preview keeps this file on this screen only. It is not saved."
- The server rule that a file field takes no sample (`_check_sample_values`) stays.

### Q9. The audit row and the delete paths

**The audit.** Each upload that reaches session A writes ONE `app_audit` row with `record_app_audit_in`.

- The detail is `{op: "upload", object, field, file_id, size_bytes, mime, sha256, outcome, reason}`.
- A refusal in session A writes the row in session A.
- A success or a refusal in session B writes the row in session B, in the transaction of the file row.
- The row holds no file name, no bytes and no object key.
- A refusal before the package read writes no row, as at the door. Examples are the switch and a bad id.
- The audit row of the write that claims a file adds `files_claimed` and `files_released` as counts.

**The deletes.** The bytes leave in one place only: the sweep. No route and no write deletes an object. So one module deletes objects, and one test proves it.

| Event | The row | The object |
|---|---|---|
| A write replaces or clears the file | The release of Q3 deletes the upload row in the SAVEPOINT | The next sweep |
| A render replaces the file | `drop_replaced` (D13c-3) | A render row holds no object |
| A record is deleted | The foreign key cascades | The next sweep |
| A package is deleted | The foreign key cascades | The next sweep |
| Nobody saves an upload | The sweep deletes the staged row after 24 hours | The next sweep |
| A row never committed after the put | None | The next sweep, after one hour |
| A member is purged | The rows stay with the records (FO-11) | Stays |

**The sweep** (`gateway/studio/files_sweep.py`), on the model of `package_host/expiry_loop.py`.

- One tick each day, with a first delay after the start, the clock guard and logs of counts only.
- For each org, in its own `tenant_session(org)`:
  - `files_store.drop_stale_staged` deletes staged rows older than 24 hours, at most 500 in one tick.
  - The new seam call `object_store.list_keys("studio", organization_id=org)` lists the keys under `<org>/studio/`. The prefix comes from the tenant check of the seam, never from text of the caller.
  - For each key older than one hour, `files_store.held_keys` reads which keys a row holds, 1000 in one statement. `object_store.delete` deletes the other keys.
- The org list is the one unbound read. It is a tenant discovery site, registered in `test_db_engine_seam.py`.
- The switch is `STUDIO_FILE_SWEEP_ENABLED`, a bool with default off that only a restart changes, as `PACKAGE_EXPIRY_ENABLED` is. With the store off, a tick reads nothing.

**Why a sweep and not a delete in the write.** A cascade of a record or package delete runs no code of ours, so an object delete in the write misses those. A trigger with a queue table fails on an org delete: the new queue row names an org that the same statement deletes. A list of the keys catches each case, also a crash between the put and the INSERT.

**An org delete** removes its rows by cascade. Its prefix `<org>/` in the bucket stays, because the sweep visits only orgs that exist. The offboarding of an org must delete that prefix. MT-1g owns it, and this row builds none of it. The nightly copy of MT-1g-2 keeps a deleted object in the backup until the backup ages out.

### Q10. The flag, the kit and Mira

**The flag.** `STUDIO_FILE_UPLOAD_ORGS`, a comma list of org ids with `*` for all and default empty.

- Its one reader is `flags.file_upload_allowed` in `routes/studio/flags.py`.
- It is registered as `STUDIO_DOCUMENTS_ORGS` is: `flag_registry.py` (`studio_file_upload_orgs: str = ""`), a section of `docs/flag_reload.md`, the map of `tests/unit/test_flag_reload.py`, and the Studio list of `apps/services/gateway/AGENTS.md`.
- A SIGHUP reloads it.
- A flip in production is `enforcement-flip`. It waits for MT-1g-2 and for slice 5, the sweep. Without the sweep, a removed file keeps its bytes.

**The kit** (`src/lib/studio/kit/app.tsx`, the `@cc/ui/blocks` exports).

- `FileDrop` stays a picker of files, for example of a CSV that the screen reads. Its doc names `FileField` for a record file.
- A new `FileField({door, object, field, value, onChange, accept, label})` shows the picked file at once and calls `door.upload`. It then calls `onChange({id})`, and the screen saves that value with `door.run`.
- A new `FileView({door, object, record, field, value})` reads `door.file`. It draws an image from a `blob:` URL. It shows a PDF as its name and an Open button that calls `door.openFile`.
- Both take the door as a prop, as `StudioForm` does. A screen passes its own `door`.

**Mira** (`_STUDIO_CODE_FIRST_RULES` in `packages/acb_skills/acb_skills/tool_packs.py`).

- Add `FileField` and `FileView` to the kit list and to KIT SIGNATURES.
- Add the rule "FILES. A file field holds {id}. Pick and upload with FileField, then save its {id} with door.run create or update. Show a file with FileView. Never put a File in door.run args. FileDrop only picks files that the screen reads."

### Q11. The fences

Each slice below names its fences. Together they cover five kinds:

- **Hermetic:** the door order, the sniff, the store shape and the migration shape.
- **R8:** two orgs with the app role and NOBYPASSRLS, on the model of `test_studio_record_files_r8.py`. It runs the claim, the release, the CHECKs, the serve rule and the sweep.
- **The bridge:** `ccBridge.test.ts` and `frameRuntime.test.ts`.
- **The kit:** `kit.test.tsx` and `renderEveryExport.test.tsx`.
- **The browser:** one e2e that uploads a real PNG and a real PDF and reads them back.

## Slices

Each slice is a task under the epic of WS-STU. The coordinator makes the tasks. The order is the number. Each slice is AGENT-SAFE, and its gate line says so. No slice flips a flag.

**Which fence runs where (R7).** The store cases of `test_object_store.py` skip when `OBJECT_STORE_TEST_ENDPOINT` is not set, and no CI job sets it today. So each CI fence of slices 2, 4 and 5 runs on a fake of the seam functions (`put_bytes`, `iter_chunks`, `list_keys`, `delete`). The cases against a real MinIO are advisory until a CI lane sets the endpoint. Nothing runs `e2e/` in CI (`playwright.config.ts`), so slice 10 is advisory too. The verifier runs it by hand on `scripts/dev_up.sh`.

### Prerequisite: MT-1g-2 (not this row)

The production bucket, the files user, the storage policies, the secrets entry and the nightly copy. `saas_multitenancy.md` owns it. OD-9 is OWNER-GATE. Slices 1 to 10 build and test against a local MinIO or `moto_server`, so they do not wait for it. The flag flip does wait.

### Slice 1: the migration and the store (HIGH, migration)

Gate: AGENT-SAFE. A migration, so the full loop of a HIGH slice binds.

- **Files.** `infra/postgres/<N>_studio_record_files_upload.sql` (Q4). `gateway/studio/files_store.py`:
  - `stage_file` writes a row with `record_id` NULL and `source = 'upload'`.
  - `claim_staged` and `release_files` serve Q3.
  - `read_file` splits the metadata read from the bytes.
  - `describe` gives the text of the card.
  - `held_keys` and `drop_stale_staged` serve the sweep.
  - `put_file` writes `source = 'render'`.
  - `RecordFile` gets `object_key`, `source` and `sha256`, and its `content` becomes optional.
  - Each statement names `_BOUND_ORG`, and no INSERT names the org.
- **Done when.**
  - The migration runs twice with no error. The INSERT of a render of today, with no new column, still works.
  - Org B cannot read, claim or release a row of org A.
  - A row with both `content` and `object_key`, or with neither, is refused.
  - A key of another org is refused by the CHECK.
  - A staged render row is refused.
  - `files_store.py` is still the one module with SQL on the table.
- **Fences.**
  - `test_studio_record_files.py`: `test_the_upload_migration_is_expand_only` allows exactly the two `DROP NOT NULL` lines, and refuses SET NOT NULL, RENAME, DROP COLUMN and TYPE. Also `test_each_upload_statement_names_the_bound_org` and `test_one_module_runs_sql_on_the_table`, unchanged.
  - `test_studio_file_upload_r8.py` (new, R8): the two-org cases, the CHECKs, and the migration twice with an old INSERT.
  - `test_migration_prefixes.py`, `test_tenancy_boundary.py` and `test_tenant_coverage.py`.

### Slice 2: the upload route (HIGH)

Gate: AGENT-SAFE. The flag ships empty. Its flip is `enforcement-flip`, after MT-1g-2 and slice 5.

- **Files.** `routes/studio/files.py` (the POST and the order of Q2), `routes/studio/flags.py`, `flag_registry.py`, `docs/flag_reload.md`, `apps/services/gateway/AGENTS.md`.
- **Done when.**
  - A dark org gets 404 with no session.
  - A viewer gets 403 `read_only`.
  - An undeclared write gets 403 `not_declared`.
  - The store off gives 503 before the body read. A big `Content-Length` gives 413 before the body read.
  - An SVG, an HTML file and a PNG named `x.pdf` are refused by the sniff, and so is a WebP.
  - A JPEG with a GPS tag is stored with no `Exif` bytes.
  - The put runs with no session open.
  - A refusal in session B writes no row and deletes no object. The sweep removes that object later.
  - An org on `STUDIO_RESIDENCY_ORGS` gets 409 `residency_refused` while the region of the store is `unknown`.
  - The limits of Q5 refuse with their codes.
  - The audit row holds no name.
- **Fences.**
  - `test_studio_file_upload.py` (new, hermetic, with a fake store and a fake encoder).
  - `test_studio_file_upload_r8.py`: the caps under the org lock, where two uploads past the cap give one refusal. Also `test_r8_an_upload_and_a_package_delete_never_deadlock`.
  - `test_flag_reload.py`, and `test_studio_capture_image.py` unchanged.

### Slice 3: the claim and the release (HIGH)

Gate: AGENT-SAFE.

- **Files.** `gateway/studio/objects_store.py`: `_apply_write`, `_check_files`, and `_refuse_files_on_create` replaced by the claim. Also `invoke._audit_detail` for the counts.
- **Done when.**
  - An update claims a staged row of the same member and field.
  - A create claims one too, with one card.
  - A staged row of another member, field, object or package is refused with 422.
  - A second claim of one row is refused.
  - A refused write keeps the row staged.
  - A preview write claims nothing.
  - A replace deletes the old upload row and keeps a render row.
  - A `many` file field refuses a 21st file.
  - An update of an append-only object cannot claim, and a create of it can.
- **Fences.**
  - `test_studio_file_upload_r8.py`: the claim and release cases, R8 with two orgs.
  - `test_studio_file_field_check.py` and `test_studio_file_field_check_r8.py`, updated for the claim.
  - `test_studio_document_render_r8.py` stays green with no edit.

### Slice 4: the serve route for both kinds of row (HIGH)

Gate: AGENT-SAFE.

- **Files.** `routes/studio/files.py` (`_read`, the stream and the headers), and the BFF file answer (`Content-Security-Policy` passes through).
- **Done when.**
  - An upload row streams from the store with `attachment` and `Content-Security-Policy: sandbox`.
  - A render row answers as today.
  - A staged row gives 404, also to the owner.
  - An upload row stays open to a viewer after a publish that keeps the field visible. It closes after a publish that hides the field.
  - A row with NULL `source` and NULL version stays closed to a viewer.
  - A missing object gives the one 404 body.
  - No session is open during the stream.
  - The store off gives 503 `files_off`. It comes only after each check of the door passed, so it tells no one about a file that they cannot read.
- **Fences.**
  - `test_studio_record_files.py`: the source rule, the headers, and no session in the stream. It runs on a fake store.
  - `test_studio_file_upload_r8.py`: the viewer cases.
  - `route.test.ts` of the BFF.
  - `test_studio_document_render_r8.py`, unchanged.

### Slice 5: the sweep (HIGH, the seam)

Gate: AGENT-SAFE. The start switch `STUDIO_FILE_SWEEP_ENABLED` ships off. Its flip is `enforcement-flip`. The agent names the box and the first counts of the log in the same message.

- **Files.** `acb_common/object_store.py` (`list_keys`, for the s3 and gcs backends), `gateway/studio/files_sweep.py`, `gateway/main.py` (start and stop), and `test_db_engine_seam.py` (the discovery site).
- **Done when.**
  - A staged row older than 24 hours goes, and a saved row stays.
  - An orphan key older than one hour goes, and a young orphan stays. A held key stays.
  - The list of org A never returns a key of org B.
  - A tick with the store off reads nothing.
  - Clock skew skips the org.
- **Fences.**
  - `test_object_store_gcs.py` (a fake of Google, runs in CI) and `test_object_store.py` (MinIO, advisory), for `list_keys`. A new hermetic case of `test_object_store.py` checks that the prefix comes from the tenant and never from the caller.
  - `test_studio_files_sweep_r8.py` (new), on the model of `test_package_expiry_loop_r8.py`. It runs the rows on a real Postgres and the keys on a fake store.

### Slice 6: the BFF and the real door (STANDARD)

Gate: AGENT-SAFE.

- **Files.** `src/app/api/studio/[[...path]]/route.ts`, `src/lib/studio/realDoor.ts`, `src/lib/studio/outsideKit/writeBody.ts`, and `src/lib/studio/dataDoor.tsx` (optional `upload`, `file` and `fileUrl`).
- **Done when.**
  - The upload posts the bytes to the exact path as `application/octet-stream`, with no proof.
  - A request from another origin gets 403. A big `Content-Length` gets 413 before the read.
  - `writeBody` refuses a `Blob`.
  - The real door still has no `fileAddress`.
- **Fences.** `route.test.ts` and `realDoor.test.ts`.

### Slice 7: the bridge (STANDARD)

Gate: AGENT-SAFE.

- **Files.** `src/app/build/apps/lib/ccBridge.ts` (the SDK, the dispatcher, the transfer of the reply), `src/lib/studio/screenRuntime.ts` (`frameDoor`), `src/lib/studio/limits.ts`, `acb_common/studio_limits.py` and the golden file.
- **Done when.**
  - The frame refuses a file over the cap with no post.
  - The parent refuses an `ArrayBuffer` over the cap.
  - The bytes move by transfer.
  - One upload runs at a time, and 20 run in one mount.
  - A door with no `upload` gives the preview sentence.
  - `door.run` with a `File` is refused and logged.
  - `door.file` replies with the bytes by transfer, and refuses more than 10 MB.
  - `door.openFile` shows the link "Open <name>" when `window.open` gives null.
- **Fences.** `ccBridge.test.ts`, `frameRuntime.test.ts` and `test_studio_code_error_codes.py`.

### Slice 8: the kit, the preview and Mira (STANDARD)

Gate: AGENT-SAFE.

- **Files.** `src/lib/studio/kit/app.tsx` (`FileField`, `FileView`), `src/lib/theme/sandbox-frame.ts` (`img-src data: blob:`), `src/lib/studio/sampleRows.ts`, `src/lib/studio/sampleDoor.ts` if its Gallery needs its own ids, and `tool_packs.py`.
- **Done when.**
  - `FileField` shows a picked file at once and gives `{id}` after the upload.
  - In the preview, `FileField` shows the preview sentence.
  - `FileView` draws an image and an Open button for a PDF.
  - No sample row of the frame holds a file value.
  - The Gallery sample still shows its pictures.
  - The rules of Mira name `FileField`.
- **Fences.**
  - `kit.test.tsx`, `renderEveryExport.test.tsx` and `customScreenFrame.test.ts` (the CSP pin with `blob:`, and still `connect-src 'none'`).
  - `sampleRows.test.ts`, the Gallery tests and `test_studio_code_tools.py`.

### Slice 9: the card names the file (STANDARD)

Gate: AGENT-SAFE.

- **Files.** `routes/studio/invoke.py`: `_run_ask` calls `files_store.describe` and passes the text in the `title` argument of `app_requests.open_request`. `AppRequestCard.tsx` needs no change, because it draws `request.card.title`.
- **Done when.** The card of a write that names a staged file shows its name, type and size, and never its id. The digest of the request does not change. A name of another member, or of another field, adds no text.
- **Fences.** `test_studio_file_upload_r8.py`: the ask reads metadata only, the title holds the name, and the digest equals the digest of the same call with no file text.

### Slice 10: the browser test (STANDARD)

Gate: AGENT-SAFE.

- **Files.** `workbench/control_plane/e2e/studio-file-upload.spec.ts` (new). `scripts/dev_up.sh` gets a local MinIO or `moto_server`, with `OBJECT_STORE_ENABLED` on.
- **The harness.** `e2e/studio-custom-screen.spec.ts` stubs each route with `page.route` and starts no server. This test needs the real gateway and the confined encoder child. So it runs against `scripts/dev_up.sh`, and it stubs nothing.
- **Done when.**
  - A published app with a custom screen takes a real PNG with a GPS tag and a real PDF, each after Approve on its card.
  - After a reload, the PNG shows as a thumbnail, and its bytes hold no GPS tag.
  - The PDF downloads with the sha256 of the stored row.
  - A PDF of 9.9 MB passes from the frame to the store.
  - A click on Open for the PDF opens a tab, or shows the link of the fallback.
- **Fence.** The e2e itself. It is advisory (R7), because nothing runs `e2e/` in CI. The CI fences of the GPS rule are `test_studio_capture_image.py` and `test_studio_file_upload.py`.

## The rungs (D211)

- **Rung 1: slices 1 to 10.** Demo task: "AI Studio · Rung 1 demo · attach a receipt photo and a delivery PDF in an app". The owner opens a published app of one pilot org. In a custom screen, the owner adds a photo and a PDF to a record and approves each card. After a reload, the owner sees the photo and opens the PDF. The sweep rides in rung 1, because the flag must not reach an org before removed files lose their bytes.
- **Rung 2, one line.** A `many` photo set in the kit, a `FileField` in the block Form of the parent, and the answers of the owner questions.
- **Rung 3, one line.** Larger files with PLN-14, restricted files with C9 and FO-10, and uploads by viewers when the door opens writes to viewers.

## Owner questions

**Q1. What org total holds app files until PLN-15 lands?**

- **A. 1 GB for each org (recommended).** One constant and one SUM. It bounds a runaway screen and the cost, and it holds about 1,500 photos after the re-encode. PLN-15 replaces it with the storage of the plan.
- **B. 5 GB for each seat, pooled (D108 item 5).** It needs the count of seats in session B.
- **C. No org total.** Only the per-file cap, the staged cap and the rate bound an org.

**Q2. Keep only the 2048 px copy of a photo, or the original too?**

- **A. Only the copy (recommended).** The re-encode of D24a removes GPS with certainty, and a photo stays under 3 MiB. FO-67 adds originals where a clinic needs them.
- **B. The original too.** It needs a GPS removal with no re-encode (the FO-67 work), and it doubles the storage of each photo.

**Q3. When a member removes a file, when do its bytes go?**

- **A. At the next daily sweep (recommended).** The record history then cannot bring the file back, and a removed photo does not stay in the store.
- **B. After 30 days.** An undo can bring the file back. It needs a removed state on the row and more storage.

## Conflicts with other rows

- **D24b** planned this upload with the record in the path and `STUDIO_CAPTURE_ORGS`. Neither was built. STU-FILE wins: one route with no record in the path, and one flag, `STUDIO_FILE_UPLOAD_ORGS`.
- **D13b-2** refuses a file id on a create. Slice 3 replaces that refusal with the claim (Q3).
- **§19.11.4 items 7 to 9** describe a BYTEA store that FO-10 encrypts in place. Under D108, an upload holds its bytes in the object store. So FO-10 must encrypt before the put. C9 is not built, so no field is restricted today. When C9 lands, the upload refuses a restricted field until FO-10 lands.
- **§19.6 "A file"** said `attachments`. This row corrects it.

## Non-goals

- No move of the render PDFs from `content` to the store. Task 701 (MT-1g) owns it.
- No upload by a viewer of an install. J2a refuses each write of a viewer, and this row follows the door.
- No file over 10,000,000 bytes, no video and no put in parts.
- No restricted file and no encryption (C9, FO-10).
- No original of a photo (FO-67).
- No read audit of a serve. C9 and §19.11.5 own it.
- No delete of the prefix of a deleted org.
- No signed URL and no public link.

## Verify

```bash
timeout 900 uv run pytest -q -o timeout_method=thread tests/unit/test_studio_record_files.py tests/unit/test_studio_file_upload.py tests/unit/test_studio_file_field_check.py tests/unit/test_studio_document_render.py tests/unit/test_studio_capture_image.py tests/unit/test_object_store.py tests/unit/test_object_store_gcs.py tests/unit/test_flag_reload.py tests/unit/test_studio_code_error_codes.py tests/unit/test_studio_code_tools.py tests/unit/test_migration_prefixes.py tests/unit/test_tenancy_boundary.py tests/unit/test_tenant_coverage.py tests/unit/test_db_engine_seam.py
R8RUN_FRESH=1 ~/lanes/r8run timeout 900 uv run pytest -q -rs tests/unit/test_studio_file_upload_r8.py tests/unit/test_studio_record_files_r8.py tests/unit/test_studio_file_field_check_r8.py tests/unit/test_studio_document_render_r8.py tests/unit/test_studio_files_sweep_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/build/apps/lib/ccBridge.test.ts src/lib/studio/realDoor.test.ts src/lib/studio/sampleRows.test.ts src/lib/studio/customScreenFrame.test.ts src/lib/studio/kit "src/app/api/studio/[[...path]]/route.test.ts"
python3 scripts/ai_studio_rows.py check
```

Run slice 10 with `scripts/dev_up.sh` and its local store, then `npx playwright test e2e/studio-file-upload.spec.ts`.

## Files

- `infra/postgres/<N>_studio_record_files_upload.sql` (new), `gateway/studio/files_store.py`, `gateway/studio/objects_store.py`, `gateway/studio/files_sweep.py` (new).
- `gateway/routes/studio/files.py`, `gateway/routes/studio/flags.py`, `gateway/routes/studio/invoke.py`, `gateway/main.py`.
- `acb_common/object_store.py`, `acb_common/flag_registry.py`, `acb_common/studio_limits.py`, `acb_skills/tool_packs.py`.
- `workbench/control_plane`: `src/app/api/studio/[[...path]]/route.ts`, `src/lib/studio/realDoor.ts`, `src/lib/studio/dataDoor.tsx`, `src/lib/studio/outsideKit/writeBody.ts`, `src/app/build/apps/lib/ccBridge.ts`, `src/lib/studio/screenRuntime.ts`, `src/lib/studio/limits.ts`, `src/lib/studio/kit/app.tsx`, `src/lib/theme/sandbox-frame.ts`, `src/lib/studio/sampleRows.ts`, `e2e/studio-file-upload.spec.ts` (new).
- `docs/flag_reload.md`, `apps/services/gateway/AGENTS.md`, `scripts/dev_up.sh`.
