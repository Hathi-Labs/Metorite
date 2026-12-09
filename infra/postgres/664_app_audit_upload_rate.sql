-- ============================================================================
-- 664_app_audit_upload_rate.sql — the index of the upload rate of a Studio
-- file (WS-STU STU-FILE, slice 1, task 5769).
--
-- What: one partial btree index on `app_audit`.
--
--   studio_upload_rate_idx
--       app_audit (app_id, user_email, at) WHERE detail->>'op' = 'upload'
--
-- Why: ai_studio_rows/STU-FILE.md Q5. The upload route counts the upload rows
-- of one member in one package in the last minute and the last day. The
-- statement is `files_store.UPLOAD_RATE_SQL`. Its conditions on `app_id`,
-- `user_email` and `at` are leakproof, so the app role can use them as index
-- conditions under FORCE ROW LEVEL SECURITY (`docs/rls_and_indexes.md`).
-- `->>` is not leakproof, so the statement writes `'upload'` as a literal,
-- and the planner proves the predicate of the index from it. A bind would
-- leave a generic plan with no proof. The R8 test
-- `test_studio_file_upload_r8.py` reads the plan of that exact statement as
-- the app role.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. One new index. No table, no column and no drop of an index.
-- The running gateway does not know the index, and it does not need to.
--
-- `app_audit` takes a row for each action of the door, so a plain build would
-- block those writes. The index builds with CONCURRENTLY, so it blocks no
-- write. The runner pipes this file to psql with no single transaction, so
-- this file has NO BEGIN, as 635. A failed CONCURRENTLY build leaves an
-- INVALID index, and IF NOT EXISTS would then skip it. The DO block drops such
-- an index first, so a second run builds it again. Idempotent.
--
-- Depends on: 114 (`app_audit`, with `app_id`, `user_email`, `at` and
-- `detail`).
--
-- The number is taken at build time (R1): 661 on 2026-12-09. Main then took
-- 661, so it moved to 664 the same day, right after 663. Check it again at
-- merge (scripts/premerge.sh). The tests find this file by CONTENT
-- (`studio_upload_rate_idx`), never by number.
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('studio_upload_rate_idx')
          AND c.relnamespace = current_schema()::regnamespace
          AND NOT i.indisvalid
    LOOP
        EXECUTE format('DROP INDEX %I', leftover);
    END LOOP;
END
$do$;

-- CONCURRENTLY waits for every older transaction in the database, and that
-- wait obeys lock_timeout. The runner sets lock_timeout to 5s, so a long open
-- transaction could fail the release. Raise it to 10 minutes for this
-- statement, as 635 does. It stays finite, so an idle-in-transaction session
-- cannot stall a release forever. psql runs with no transaction, so SET holds
-- for the session.
SET lock_timeout = '10min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS studio_upload_rate_idx
    ON app_audit (app_id, user_email, at)
    WHERE detail->>'op' = 'upload';

RESET lock_timeout;
