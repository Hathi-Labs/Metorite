# STU-CAP-3

Tier: HIGH

Gate: AGENT-SAFE for the build of slice A and slice A2. The flip is OWNER-GATE D4. Slice B is OWNER-GATE

Owner: WS-STU

Task: 7361. Parent: `ai_studio.md` §19.10 (STU-CAP-1).

## What

🔨 **Slice A BUILT, dark behind `STUDIO_DRAFT_BLOBS_ORGS` (2027-01-01, task 7361).** The migration is `944_studio_draft_blobs.sql`.

**Why.** Each save of a draft is a revision with the whole app (G17b). An app holds up to 5 MiB. So 200 small saves of one app took about 395 MiB, and no limit counts that table.

**The shape.** The history stores each file text one time for each app. A revision names its texts by hash.

| Part | What it holds |
|---|---|
| `studio_draft_blobs` | One text of one app, under the SHA-256 of its UTF-8 bytes. The key is `(organization_id, app_id, sha256)` |
| `studio_draft_revisions.files_map` | The map of path to SHA-256. NULL on a full row |
| `studio_draft_revisions.files` | On a reference row, the marker `{"#stored-apart": "1"}` |
| `studio_draft_revisions.files_sha256` | The hash of the REAL files, on both forms |

### Slices

| Slice | What | Tier | Gate |
|---|---|---|---|
| **A** | The table, the column, the reader, the dark writer and the tests | HIGH | AGENT-SAFE. The flip is OWNER-GATE D4 |
| **A2** | The manifest text by hash. Do not use `manifest_hash`, because it leaves the logo and the graphics out | HIGH | AGENT-SAFE, after the flip of A. It needs its own audit |
| **B** | The prune of old revisions, and then of texts that no map names (task 4870) | HIGH | OWNER-GATE. The owner first says how long to keep the history |

### The rules of slice A

1. **Three forms read back.** They are a revision from before G17b, a full row and a reference row. The reader has no flag.
2. **The read proves the files.** No foreign key goes from a map to a text. So the reader builds the files and compares `files_sha256`. A missing text or a wrong hash refuses with 422 and plain words. It never gives a part of the files, and it writes nothing.
3. **A damaged revision never blocks a write.** A save, a publish and a rollback after it pass. The diff of the next revision then says that the files before it cannot be read.
4. **The marker protects old code (R6).** Old code reads `files` only, and `check_file_paths` refuses the path of the marker. So an undo in old code stops and changes nothing. Never make that path legal. Two small faults stay after a rollback of the release. Old code shows the marker as a file of that revision. Its next save also stores a diff that names the marker as removed and each file as new. No file is lost.
5. **The writer holds the package row lock.** It asks which texts the app holds, and it sends only the others. It does not trust the map of an older revision.
6. **The flag opens the writer only.** With the flag off, the row of a save is the row of before.
7. **No text is shared between two apps.** So the delete of an app takes its texts, and no member learns that another app holds a text.
8. **The reduced copy of production looks for live tokens in the texts** (step 7 of `infra/staging/minimise.sql`).

### The order of the flip

1. The release holds the migration, the reader and the dark writer.
2. Wait until no old code can come back. Metorite production, Aroh production and `/opt/aroh/previous` must all hold the reader.
3. Flip the flag for one organization, then for all. Read one revision of each app that saved.
4. A flip back to off is safe. After a flip, do not revert the code. An undo of a reference row stops until the code is back, and no file is lost.

### Not in this slice

- The manifest stays in each row (slice A2).
- Nothing deletes a revision or a text (slice B).
- No backfill. An old row is whole, and the reader takes it.
- No limit counts the two tables. The storage meter counts mail only.

### Paths

- `infra/postgres/944_studio_draft_blobs.sql`
- `apps/services/gateway/gateway/studio/revision_files.py`
- `apps/services/gateway/gateway/studio/packages_store.py`
- `apps/services/gateway/gateway/routes/studio/packages.py`
- `packages/acb_common/acb_common/studio_flags.py`
- `infra/staging/minimise.sql`
- `tests/unit/test_studio_draft_blobs_r8.py` (R8, in `tests/fences.json` `must_run`)

## Done when

1. With the flag off, a save writes the same row as before.
2. With the flag on, a save of one changed file adds one text, and the revision holds no file text.
3. The read and the revert of an old revision give the same bytes, for each of the three forms.
4. A missing text, or a text with a wrong hash, refuses the read and the revert. The draft does not change. A later save, publish or rollback still passes.
5. The old code refuses the revert of a reference row, and the draft stays equal. The test holds a frozen copy of the old SQL and steps.
6. After a flip on and off, the next save writes a full row. Its diff names only the changed file.
7. Two saves at once, and a save beside a revert, give ordered revisions that read back.
8. Organization B reads and writes no text of organization A.
9. The delete of the app and of the organization leaves no text.
10. 200 small saves of a 5 MiB app with 500 files hold under 20 MiB. The map grows with the count of files, so an app with more files takes more:

    | Files | Size after 200 saves |
    |---|---|
    | 250 | 15 MiB |
    | 500 | 17 MiB |
    | 1,000 | 25 MiB |
    | 2,000 (the limit) | 35 MiB, where the form of before takes 446 MiB |

11. The reduced copy refuses a token-shaped value in a text.

The task is done only after slice B.

Verify, after `bash scripts/dev_db.sh` and `eval "$(bash scripts/dev_db.sh --export)"`:

    timeout 1700 uv run pytest -q -rs -n 2 tests/unit/test_studio_draft_blobs_r8.py tests/unit/test_studio_draft_revisions.py tests/unit/test_bounded_diff.py tests/unit/test_studio_draft_revisions_r8.py tests/unit/test_studio_draft_revisions_files_r8.py tests/unit/test_studio_revision_routes_r8.py tests/unit/test_studio_app_size_r8.py tests/unit/test_studio_package_delete_r8.py tests/unit/test_staging_minimise_r8.py

No R8 test may skip.
