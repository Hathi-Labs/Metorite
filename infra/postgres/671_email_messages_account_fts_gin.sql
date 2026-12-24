-- ============================================================================
-- 671_email_messages_account_fts_gin.sql — FS-5b (Metorite task 5873, epic
-- 5827): the two indexes that `email_search_ids` (670) reads (D264).
--
-- ⚠️ The number was taken at BUILD time (R1), and it is re-checked at merge
--    (`bash scripts/premerge.sh`). On 2026-12-10 origin/main held up to 668,
--    open PR 4179 held 669, and this slice took 670 for the function. The
--    fences find this file by NAME (`*_email_messages_account_fts_gin.sql`),
--    never by number.
--
-- What: two indexes on `email_messages`.
--
--   idx_email_messages_account_fts  GIN (account_id, fts)
--       `btree_gin` (670) gives the operator class for `uuid`. One bitmap
--       scan takes `account_id = ANY (...)` and `fts @@ <tsquery>` together.
--   idx_email_messages_fts_todo     btree (account_id) WHERE fts IS NULL
--       The rows that the backfill of migration 314 has not reached. The
--       second branch of `email_search_ids` reads them. It is empty when the
--       backfill is done (production, 2026-12-09: no NULL row).
--
-- rls-index-ok: email_search_ids (670) reads it as its owner, a SECURITY DEFINER role that bypasses RLS on Supabase; the app role never gets it
--
-- Why: under FORCE RLS the app role gets no index condition from `@@`
-- (`docs/rls_and_indexes.md`). The function of 670 runs as its owner, and
-- on Supabase the owner bypasses RLS. So only that function reads these
-- indexes. FS-4 (667) dropped two GIN indexes that no read could use. This
-- one has its read: the keyword search of mail, behind
-- `MAIL_SEARCH_INDEX_ORGS`. Each new mail pays to update it.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. No index is dropped. No new table, so nothing for R5 to key.
-- `email_messages` keeps its FORCE RLS policy. The running gateway does not
-- name either index.
--
-- ── The lock ────────────────────────────────────────────────────────────────
--
-- CREATE INDEX CONCURRENTLY takes a SHARE UPDATE EXCLUSIVE lock on
-- `email_messages`. That lock does not block a SELECT, an INSERT, an UPDATE
-- or a DELETE, so a mail sync and the Email app go on. The build waits for
-- each older transaction in the database, and that wait obeys lock_timeout.
-- The runner sets it to 5s. Raise it to 10 minutes for these statements, as
-- 433, 635 and 667 do. It stays finite, so an idle-in-transaction session
-- cannot stall a release forever.
--
-- The runner (`scripts/apply_migrations.sh`) pipes this file to psql with no
-- single transaction, so this file has NO BEGIN, as 433, 635 and 667. The
-- function, its grants and the extension are in 670, in one transaction. A
-- failed build here re-runs only this file at the next release.
--
-- A failed CONCURRENTLY build leaves an INVALID index, and IF NOT EXISTS
-- would then skip it. The DO block drops such an index first, so a second
-- run builds it again. Idempotent.
--
-- The test ladder (`tests/unit/_tenant_ladder.py`) runs each file in a
-- transaction, so it removes CONCURRENTLY from the statement.
--
-- Fences: tests/unit/test_email_messages_no_expression_gin.py (the note),
--         tests/unit/test_email_search_ids_source.py (this file),
--         tests/unit/test_email_search_ids_r8.py (the plan).
-- Depends on: 670 (`btree_gin`), 314 (`email_messages.fts`).
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('idx_email_messages_account_fts',
                            'idx_email_messages_fts_todo')
          AND c.relnamespace = current_schema()::regnamespace
          AND NOT i.indisvalid
    LOOP
        EXECUTE format('DROP INDEX %I', leftover);
    END LOOP;
END
$do$;

SET lock_timeout = '10min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_email_messages_account_fts
    ON email_messages USING gin (account_id, fts);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_email_messages_fts_todo
    ON email_messages (account_id) WHERE fts IS NULL;

RESET lock_timeout;
