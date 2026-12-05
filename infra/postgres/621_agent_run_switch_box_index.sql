-- ============================================================================
-- 621_agent_run_switch_box_index.sql - one partial index for the read of the
-- last account switch of each machine (FLEET-9c, Metorite task 5160)
-- ============================================================================
-- Spec: project-docs/specs/agent_coordination.md §3.14 rule F7 and the row
--   FLEET-9c · R1 · R5 · R6.
--
-- R1: the lane booked 621 on 2026-12-05. Main held 619 that day, and 620
--   belongs to the open pull request of another lane. Check the number again
--   at merge (scripts/premerge.sh).
--
-- Why: `_MACHINES_SQL` of gateway/routes/box_health.py finds the newest
--   switch record of each machine. Its CTE `last_switch` reads the rows of
--   `pm_agent_runs` with `switch_box IS NOT NULL` in the bound organization,
--   by `DISTINCT ON (member_email, lower(btrim(switch_box)))`. Without an
--   index, each read of GET /agent-machines scans the run table. A switch
--   record is rare, so a partial index holds a few rows only.
--
-- What: `pm_agent_runs_switch_box`, a plain btree on (organization_id,
--   member_email, lower(btrim(switch_box)), ended_at DESC NULLS LAST,
--   id DESC) WHERE switch_box IS NOT NULL. The keys follow the ORDER BY of
--   the CTE, so the index gives the order with no sort. Under FORCE ROW LEVEL
--   SECURITY the planner uses a clause as an index condition only when each
--   function in it is LEAKPROOF. The equality of `uuid` and of `text` is
--   leakproof. The expression key serves the order only, and no filter.
--   Fence: tests/unit/test_agent_switch_index_r8.py.
--
-- The index grants nothing. No authorization check, visibility rule, run
--   slot, merge gate or session key reads it. The label fence takes this one
--   statement, word for word (tests/unit/test_agent_label_fence.py).
--
-- R6, expand only: the file adds one index and changes no column, no CHECK
--   and no row. Old code does not know the index, and the planner uses it
--   for old code too.
--
-- The index builds with CONCURRENTLY, so it blocks no run write. The runner
--   (scripts/apply_migrations.sh) pipes this file to psql with no single
--   transaction, so this file has NO BEGIN. A failed CONCURRENTLY build leaves
--   an INVALID index, and IF NOT EXISTS would then skip it. The DO block drops
--   such an index first, so a second run builds it again. Idempotent.
--
-- Tenancy (R5): `pm_agent_runs` is tenant-scoped, with FORCE RLS and the
--   generated policies. An index changes no policy. No new table and no
--   `gen_tenant_migration.EXEMPT` row.
--
-- Depends on: 617_agent_run_account_switch.sql (the column `switch_box`).
-- Pinned by: tests/unit/test_agent_switch_index_r8.py and
--   tests/unit/test_agent_label_fence.py, which find this file by CONTENT,
--   never by number (R1).
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname = 'pm_agent_runs_switch_box'
          AND c.relnamespace = current_schema()::regnamespace
          AND NOT i.indisvalid
    LOOP
        EXECUTE format('DROP INDEX %I', leftover);
    END LOOP;
END
$do$;

-- CONCURRENTLY waits for each older transaction in the database, and that
-- wait obeys lock_timeout. The runner sets 5s, so a long open transaction
-- could fail the release. Raise it to 10 minutes for this statement only. It
-- stays finite, so an idle session cannot stall a release forever. psql runs
-- with no transaction, so SET holds for the session.
SET lock_timeout = '10min';
CREATE INDEX CONCURRENTLY IF NOT EXISTS pm_agent_runs_switch_box ON pm_agent_runs (organization_id, member_email, lower(btrim(switch_box)), ended_at DESC NULLS LAST, id DESC) WHERE switch_box IS NOT NULL;
RESET lock_timeout;
