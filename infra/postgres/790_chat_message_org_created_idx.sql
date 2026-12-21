-- ============================================================================
-- 790_chat_message_org_created_idx.sql — the index of the usage report on
-- `chat_message` (ORG-USAGE-2a, task 6260).
--
-- What: one partial btree index on `chat_message`.
--
--   idx_chat_message_org_created_user
--       chat_message (organization_id, created_at) WHERE role = 'user'
--
-- Why: spec project-docs/specs/launch_surface.md §12.8, ORG-USAGE-2 item 3.
-- The usage report (`gateway/routes/admin/usage.py`) counts the member turns
-- of one org in a window: `QUESTIONS_SQL` and the `chat_message` half of
-- `LAST_ACTIVE_SQL`. Until now `chat_message` had an index on
-- `organization_id` only, so each read went through every row of the org and
-- then filtered the window. ORG-USAGE-2 lets an admin pick any range up to 365
-- days, so the read must find the window by the index.
--
-- Both statements read `role = 'user'` only. The partial predicate keeps the
-- assistant and system rows out of the index, so about half of the writes of
-- a chat turn do not touch it. The conditions on `organization_id` (uuid =),
-- `created_at` (timestamptz >= and <) and `role` (text =) are leakproof, so the
-- app role can use the index under FORCE ROW LEVEL SECURITY
-- (`docs/rls_and_indexes.md`). The R8 test `test_org_usage_index_r8.py` reads
-- the plan of the report as the app role.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. One new index. No table, no column and no drop of an index.
-- The running gateway does not know the index, and it does not need to.
--
-- `chat_message` takes a row for each turn of each chat, so a plain build
-- would block those writes. The index builds with CONCURRENTLY, so it blocks
-- no write. The runner pipes this file to psql with no single transaction, so
-- this file has NO BEGIN, as 684. A failed CONCURRENTLY build leaves an
-- INVALID index, and IF NOT EXISTS would then skip it. The DO block drops such
-- an index first, so a second run builds it again. Idempotent.
--
-- Tenancy (R5): no new table. `chat_message` keeps its FORCE row level
-- security, and the index holds no tenant rule of its own.
--
-- **`organization_id` on the numbered ladder.** Production carries the
-- generated tenancy phases 01 to 04, and `generated/01_add_columns.sql` added
-- `chat_message.organization_id` there long ago. The numbered ladder never
-- reads `generated/`, so a fresh scratch database has no such column, and the
-- index would fail. The first block adds the column with the exact words of
-- `generated/01`, as 354 does for `agent_avatars`, and ONLY when it is
-- missing. On production the column exists, so the block runs no ALTER and
-- takes no lock on this busy table. A later run of `generated/01` keeps it as
-- it is (IF NOT EXISTS).
--
-- Depends on: 02 (`chat_message`, with `role` and `created_at`).
--
-- The number is taken at build time (R1): 786 on 2026-12-21, and 790 at merge (main took 786 and 787). Check it again at
-- merge (scripts/premerge.sh). The tests find this file by CONTENT
-- (`idx_chat_message_org_created_user`), never by number.
-- ============================================================================

-- The column of generated/01, on a database that lacks it. No ALTER runs
-- where the column exists.
DO $do$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'chat_message'
           AND column_name = 'organization_id'
    ) THEN
        ALTER TABLE chat_message
            ADD COLUMN IF NOT EXISTS organization_id UUID
            DEFAULT current_setting('app.tenant_id', true)::uuid;
    END IF;
END
$do$;

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('idx_chat_message_org_created_user')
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
-- statement, as 684 does. It stays finite, so an idle-in-transaction session
-- cannot stall a release forever. psql runs with no transaction, so SET holds
-- for the session.
SET lock_timeout = '10min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_chat_message_org_created_user
    ON chat_message (organization_id, created_at)
    WHERE role = 'user';

RESET lock_timeout;
