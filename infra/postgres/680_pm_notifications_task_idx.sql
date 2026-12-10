-- ============================================================================
-- 680_pm_notifications_task_idx.sql — the index of the unread bell rows of one
-- task (WS-MCP SW-18e, task 5932).
--
-- What: one partial btree index on `pm_notifications`.
--
--   idx_pm_notifications_unread_task
--       pm_notifications (task_id) WHERE read_at IS NULL
--
-- Why: spec project-docs/specs/agent_coordination.md SW-18e, item 1. When a
-- wait for review ends, `agent_review.close_review_bells` reads the unread
-- `agent_review` rows of ONE task (`agent_review._REVIEW_BELLS_SQL`). The
-- older indexes key on the recipient, so that read scanned every unread row
-- of the tenant. A move by hand, an approve, a request for changes, a status
-- remap and an archive run that read. Its conditions on `task_id`, `kind`,
-- `read_at` and `organization_id` are leakproof, so the app role can use the
-- index under FORCE ROW LEVEL SECURITY (`docs/rls_and_indexes.md`). The R8
-- test `test_pm_agent_review_r8.py` reads the plan of that exact statement as
-- the app role.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. One new index. No table, no column and no drop of an index.
-- The running gateway does not know the index, and it does not need to.
--
-- `pm_notifications` takes a row for each comment, mention and assignment, so
-- a plain build would block those writes. The index builds with CONCURRENTLY,
-- so it blocks no write. The runner pipes this file to psql with no single
-- transaction, so this file has NO BEGIN, as 674. A failed CONCURRENTLY build
-- leaves an INVALID index, and IF NOT EXISTS would then skip it. The DO block
-- drops such an index first, so a second run builds it again. Idempotent.
--
-- Tenancy (R5): no new table. `pm_notifications` keeps its FORCE row level
-- security, and the index holds no tenant rule of its own.
--
-- Depends on: 152 (`pm_notifications`, with `task_id` and `read_at`).
--
-- The number is taken at build time (R1): 680 on 2026-12-10. Check it again at
-- merge (scripts/premerge.sh). The tests find this file by CONTENT
-- (`idx_pm_notifications_unread_task`), never by number.
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('idx_pm_notifications_unread_task')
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
-- statement, as 674 does. It stays finite, so an idle-in-transaction session
-- cannot stall a release forever. psql runs with no transaction, so SET holds
-- for the session.
SET lock_timeout = '10min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_pm_notifications_unread_task
    ON pm_notifications (task_id)
    WHERE read_at IS NULL;

RESET lock_timeout;
