-- ============================================================================
-- 635_nulls_last_run_indexes.sql — DIG-3b (Metorite task 5268, epic 5250,
-- split from DIG-3, task 5254): two indexes for the newest-first run reads of
-- CRM and Projects that now say NULLS LAST.
--
-- ⚠️ The number was booked for this slice at BUILD time (R1), and it is
--    re-checked at merge. `tests/unit/test_nulls_last_run_indexes_r8.py`
--    finds each index by NAME, never by the file number.
--
-- What: two btree indexes.
--
--   crm_sync_runs_org_started_nl_idx
--       crm_sync_runs (organization_id, started_at DESC NULLS LAST)
--   idx_agent_run_agent_started_nl
--       agent_run (agent_name, started_at DESC NULLS LAST, run_id DESC)
--
-- Why: the DIG-3 fence (`tests/unit/test_order_nulls_last.py`) refuses a
-- `DESC` sort on a nullable time column with no NULLS order. The fence reads
-- column names, not tables, so it flags `started_at` in these two tables.
-- There `started_at` is NOT NULL. The reads now say `DESC NULLS LAST`.
--
-- Postgres does not use NOT NULL to match a sort order. The old indexes
-- `crm_sync_runs_org_started_idx (organization_id, started_at DESC)` and
-- `idx_agent_run_agent_started (agent_name, started_at DESC)` hold
-- `DESC NULLS FIRST`. So a `DESC NULLS LAST` read cannot take its top rows
-- from them, and the planner reads every row of the org or the agent and
-- sorts it. A new index in the new order gives back the top-N read:
--
--   * `crm_sync/runs.py` (`_LATEST_SQL`, `_RECENT_SQL`,
--     `_RESUMABLE_IMPORT_SQL`) and `routes/crm/cutover.py`
--     (`_NEWEST_OK_SQL`, `_NEWEST_ESTIMATE_SQL`, `_FINAL_RUN_SQL`): the
--     newest runs of one org, `ORDER BY started_at DESC NULLS LAST LIMIT n`.
--   * `routes/projects/agent_summary.py` (`_CHAT_RUNS_SQL`): the newest chat
--     runs of one agent, `ORDER BY ar.started_at DESC NULLS LAST,
--     ar.run_id DESC LIMIT :cap`. The index ends on `run_id DESC`, so a
--     forward scan returns the page in order with no Sort node.
--
-- The other reads of DIG-3b sort a small set (one project, one task, one
-- org's profile versions) or sort inside an aggregate. No index serves
-- their order now, so they need none.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. No index is dropped. Other reads still order `started_at
-- DESC` with no NULLS order (`order_nulls_last_baseline.txt`), and some of
-- them use the old indexes. A later release can drop
-- `crm_sync_runs_org_started_idx` and `idx_agent_run_agent_started` in a
-- migration of its own, when no read needs them. No new table, so nothing
-- for R5 to key. Each table keeps its RLS policy. The running gateway does
-- not know the indexes, and it does not need to.
--
-- Each index builds with CONCURRENTLY, so it blocks no write. The runner
-- pipes this file to psql with no single transaction, so this file has NO
-- BEGIN, as 433 and 631. A failed CONCURRENTLY build leaves an INVALID
-- index, and IF NOT EXISTS would then skip it. The DO block drops such an
-- index first, so a second run builds it again. Idempotent.
--
-- Depends on: 246 (`crm_sync_runs`), 50 (`agent_run`).
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('crm_sync_runs_org_started_nl_idx',
                            'idx_agent_run_agent_started_nl')
          AND c.relnamespace = current_schema()::regnamespace
          AND NOT i.indisvalid
    LOOP
        EXECUTE format('DROP INDEX %I', leftover);
    END LOOP;
END
$do$;

-- CONCURRENTLY waits for every older transaction in the database, and that
-- wait obeys lock_timeout. The runner sets lock_timeout to 5s. Raise it to 10
-- minutes for these statements, as 433 and 631 do. It stays finite, so an
-- idle-in-transaction session cannot stall a release forever. psql runs with
-- no transaction, so SET holds for the session.
SET lock_timeout = '10min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS crm_sync_runs_org_started_nl_idx
    ON crm_sync_runs (organization_id, started_at DESC NULLS LAST);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_agent_run_agent_started_nl
    ON agent_run (agent_name, started_at DESC NULLS LAST, run_id DESC);

RESET lock_timeout;
