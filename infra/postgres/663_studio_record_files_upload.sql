-- ============================================================================
-- 663_studio_record_files_upload.sql — a member upload in the file store of a
-- Studio record (WS-STU STU-FILE, slice 1, task 5769).
--
-- What: expand-only changes to the file store of 523. No new table.
--   1. Four nullable columns with no default:
--      - `source`: 'render' or 'upload'. NULL is a render row from before
--        this file.
--      - `object_key`: the key of the bytes of an upload in the one object
--        store (acb_common/object_store.py, D108). The key is
--        `<org>/studio-files/<32 hex>`.
--      - `sha256`: the hex digest of the stored bytes of an upload.
--      - `released_at`: the time when a write took the file out of its field.
--        The daily sweep then deletes the row and its object.
--   2. `content` and `record_id` drop NOT NULL. An upload keeps its bytes in
--      the object store, so `content` is NULL. A staged upload names no
--      record until a create or an update claims it.
--   3. Eight CHECKs, each added only while `pg_constraint` lacks its name:
--      one home for the bytes, the shape and the org of the key, the source,
--      the rule that only an upload waits for a record or is released, the
--      rule that an upload and only an upload holds a key, and the shape of
--      the digest. A NULL `source` is a render row from before this file, so
--      the rules on the source use IS NOT DISTINCT FROM: a NULL fails them,
--      where `source = 'upload'` would give NULL and pass.
--   4. Three indexes: one key for each row, the staged rows of a member, and
--      the released rows of an org.
-- Why:  ai_studio_rows/STU-FILE.md Q1, Q3 and Q4. Postgres never holds the
--       bytes of an upload (D108). gateway/studio/files_store.py stays the one
--       module that runs SQL on the table.
--
-- Depends on: 523 (the table), 595 (`app_version`).
--
-- Expand only (R6). No rename, no drop of a column, no SET NOT NULL and no
-- backfill. The two DROP NOT NULL lines widen what the table takes. Old code
-- writes no NULL in `content` or `record_id`, and each old read binds
-- `record_id = :rid`, so it never meets a staged row. Each old row has
-- `content`, no key, no source, a record and no release, so it passes each new
-- CHECK. A render of new code writes `source = 'render'` and no key, so it
-- passes too. The INSERT of a render from before this file names none of the new
-- columns, and it still works. STUDIO_FILE_UPLOAD_ORGS ships empty, so no old
-- process reads a row with NULL `content`.
--
-- The two CHECKs of 523 on the size and the type stay. A NULL `content` makes
-- `size_bytes = octet_length(content)` NULL, and the 10,000,000 byte bound
-- still binds an upload row.
--
-- The ALTER TABLE takes the ACCESS EXCLUSIVE lock of the table, so the file
-- sets lock_timeout first, as 595 does, and the runner tries the whole file
-- again on a lock timeout. The table is small: only the render writes it.
-- Idempotent per infra/postgres/README.md: `ADD COLUMN IF NOT EXISTS`,
-- `DROP NOT NULL` (a no-op on a nullable column), a CHECK only while
-- `pg_constraint` lacks its name, and `CREATE INDEX IF NOT EXISTS`.
--
-- No new index has a name that starts with the name of the table, because the
-- fences of 523 find their objects by that text.
--
-- Tenant-scoped (R5): no new table. RLS and the policy of 523 and of the
-- generated phases cover the new columns. The CHECK on the key holds that a
-- row names a key of its own org only.
--
-- The number is taken at build time (R1): 660 on 2026-12-09, when main held
-- up to 656 and the landing tip held 659. Main then took 660 and 661, and
-- another branch took 662, so it moved to 663 the same day. Check it again
-- at merge (scripts/premerge.sh). Pinned by
-- tests/unit/test_studio_record_files.py and
-- tests/unit/test_studio_file_upload_r8.py, which find this file by CONTENT,
-- never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS source TEXT;
ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS object_key TEXT;
ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS sha256 TEXT;
ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS released_at TIMESTAMPTZ;

ALTER TABLE studio_record_files ALTER COLUMN content DROP NOT NULL;
ALTER TABLE studio_record_files ALTER COLUMN record_id DROP NOT NULL;

DO $upload_checks$
DECLARE
    c RECORD;
BEGIN
    FOR c IN
        SELECT * FROM (VALUES
            ('studio_record_files_source',
             $chk$source IS NULL OR source IN ('render', 'upload')$chk$),
            ('studio_record_files_one_home',
             $chk$(content IS NULL) <> (object_key IS NULL)$chk$),
            ('studio_record_files_object_key',
             $chk$object_key IS NULL OR object_key ~ '^[0-9a-f-]{36}/studio-files/[0-9a-f]{32}$'$chk$),
            ('studio_record_files_key_org',
             $chk$object_key IS NULL OR split_part(object_key, '/', 1) = organization_id::text$chk$),
            ('studio_record_files_staged',
             $chk$record_id IS NOT NULL OR source IS NOT DISTINCT FROM 'upload'$chk$),
            ('studio_record_files_released',
             $chk$released_at IS NULL OR source IS NOT DISTINCT FROM 'upload'$chk$),
            ('studio_record_files_upload_key',
             $chk$(source IS NOT DISTINCT FROM 'upload') = (object_key IS NOT NULL)$chk$),
            ('studio_record_files_sha256',
             $chk$sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'$chk$)
        ) AS v(name, expr)
    LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
             WHERE conrelid = to_regclass('studio_record_files')
               AND conname = c.name
        ) THEN
            EXECUTE format('ALTER TABLE studio_record_files ADD CONSTRAINT %I CHECK (%s)',
                           c.name, c.expr);
        END IF;
    END LOOP;
END
$upload_checks$;

-- One row for each object of the store, so two rows never share one key.
CREATE UNIQUE INDEX IF NOT EXISTS studio_upload_key_idx
    ON studio_record_files (object_key) WHERE object_key IS NOT NULL;

-- The staged rows of a member: the cap of Q5 and the sweep of Q9.
CREATE INDEX IF NOT EXISTS studio_upload_staged_idx
    ON studio_record_files (organization_id, created_by, created_at)
    WHERE record_id IS NULL;

-- The released rows of an org: the sweep of Q9.
CREATE INDEX IF NOT EXISTS studio_upload_released_idx
    ON studio_record_files (organization_id, released_at)
    WHERE released_at IS NOT NULL;

COMMENT ON COLUMN studio_record_files.source IS
    'render or upload (STU-FILE). NULL: a render row from before migration 663.';
COMMENT ON COLUMN studio_record_files.object_key IS
    'The object store key of the bytes of an upload (D108). NULL for a row with content.';
COMMENT ON COLUMN studio_record_files.sha256 IS
    'The hex sha256 of the stored bytes of an upload.';
COMMENT ON COLUMN studio_record_files.released_at IS
    'When a write took the upload out of its field. The daily sweep deletes the row.';

COMMIT;
