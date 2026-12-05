-- ============================================================================
-- 631_email_messages_received_nulls_last.sql — DIG-3 (Metorite task 5254,
-- epic 5250, incident 5248): an index for the mail list that puts a mail with
-- no date last.
--
-- ⚠️ The number was booked for this slice at BUILD time (R1), and it is
--    re-checked at merge. `tests/unit/test_order_nulls_last.py` finds this
--    file by CONTENT (`idx_email_messages_received_nl`), never by number.
--
-- What: one btree index.
--
--   idx_email_messages_received_nl
--       email_messages (account_id, received_at DESC NULLS LAST, id DESC)
--
-- Why: some Outlook rows had a NULL `received_at` (incident 5248). A plain
-- `ORDER BY received_at DESC` means `DESC NULLS FIRST` in Postgres, so those
-- rows took the top of each mail folder. The list reads of
-- `gateway/routes/email/transport/messages.py`, `search.py` and
-- `contacts.py` now order `received_at DESC NULLS LAST`.
--
-- The old indexes `idx_email_messages_received (account_id, received_at
-- DESC)` and `idx_email_messages_account_folder (account_id, folder,
-- received_at DESC)` hold `DESC NULLS FIRST`. A forward scan of them gives
-- NULL first, and a backward scan gives `ASC`. So neither gives the new
-- order, and the planner reads every row of the mailbox and sorts it before
-- it can return the first page.
--
-- The new index ends on `id DESC`, because the list breaks a tie on
-- `id DESC` (`ORDER BY received_at DESC NULLS LAST, id DESC`). So a forward
-- scan returns the first page in order with no Sort node.
--
-- No folder index: the folder filter is `LOWER(em.folder) = LOWER(:folder)`
-- (`core.folder_scope`). A plain `folder` column in an index cannot serve it.
-- `lower()` is not LEAKPROOF, so under FORCE ROW LEVEL SECURITY the app role
-- cannot use it as an index condition either (`docs/rls_and_indexes.md`, as
-- in 433). So a copy of `idx_email_messages_account_folder` with NULLS LAST
-- would serve no read. The list reads the new index in order and filters
-- the folder on each row.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. No index is dropped. A later release can drop
-- `idx_email_messages_received` and `idx_email_messages_account_folder` in a
-- migration of its own, when no read orders `received_at DESC` with NULLS
-- FIRST. `tests/unit/order_nulls_last_baseline.txt` lists the reads that
-- still do. No new table, so nothing for R5 to key. `email_messages` keeps
-- its FORCE RLS policy. The running gateway does not know the index, and it
-- does not need to.
--
-- The index builds with CONCURRENTLY, so it blocks no write of a mail sync.
-- The runner pipes this file to psql with no single transaction, so this
-- file has NO BEGIN, as 433. A failed CONCURRENTLY build leaves an INVALID
-- index, and IF NOT EXISTS would then skip it. The DO block drops such an
-- index first, so a second run builds it again. Idempotent.
--
-- Depends on: 17 (`email_messages`).
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('idx_email_messages_received_nl')
          AND c.relnamespace = current_schema()::regnamespace
          AND NOT i.indisvalid
    LOOP
        EXECUTE format('DROP INDEX %I', leftover);
    END LOOP;
END
$do$;

-- CONCURRENTLY waits for every older transaction in the database, and that
-- wait obeys lock_timeout. The runner sets lock_timeout to 5s, so a long open
-- transaction (an email sync block) could fail the release. Raise it to 10
-- minutes for this statement, as 433 does. It stays finite, so an
-- idle-in-transaction session cannot stall a release forever. psql runs with
-- no transaction, so SET holds for the session.
SET lock_timeout = '10min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_email_messages_received_nl
    ON email_messages (account_id, received_at DESC NULLS LAST, id DESC);

RESET lock_timeout;
