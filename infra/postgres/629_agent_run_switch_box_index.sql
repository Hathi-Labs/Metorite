-- ============================================================================
-- 629_agent_run_switch_box_index.sql - one partial index for the read of the
-- last account switch of each machine (FLEET-9c, Metorite task 5160)
-- ============================================================================
-- Spec: project-docs/specs/agent_coordination.md §3.14 rule F7 and the row
--   FLEET-9c · R1 · R5 · R6.
--
-- R1: the lane booked 629 on 2026-12-05, after main passed the first number
--   of this file. Check the number again at merge (scripts/premerge.sh).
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
-- The decision this file follows (owner, board answer 2026-11-23, SW-107b of
--   agent_coordination.md, for this table and this fence): a plain partial
--   index in a migration, with a lock_timeout. Not CONCURRENTLY. The task
--   text of 5160 asked for CONCURRENTLY. This file follows the recorded
--   decision, as 498 does.
--
-- Why a plain build is safe here: the table holds some thousands of rows, so
--   the build reads it in milliseconds. A plain build takes a SHARE lock:
--   reads pass, and run writes wait only for that short build. A plain build
--   that fails leaves no index, so the next run of the file builds it again.
--   A failed CONCURRENTLY build leaves an INVALID index that IF NOT EXISTS
--   then keeps. A long lock_timeout for CONCURRENTLY, times the retries of
--   the runner, can also overrun the time limit of the deploy.
--
-- The index grants nothing. No authorization check, visibility rule, run
--   slot, merge gate or session key reads it. The label fence takes this one
--   statement, word for word (tests/unit/test_agent_label_fence.py). The
--   owner allowed this one exact index (task 5160, 2026-12-05).
--
-- R6, expand only: the file adds one index and changes no column, no CHECK
--   and no row. Old code does not know the index, and the planner uses it
--   for old code too. Idempotent: the build uses IF NOT EXISTS, so a second
--   run changes nothing.
--
-- Tenancy (R5): `pm_agent_runs` is tenant-scoped, with FORCE RLS and the
--   generated policies. An index changes no policy. No new table and no
--   `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: the build takes SHARE, and each run write takes
--   this table. So the file sets `lock_timeout` first, as 498 does. On a lock
--   timeout the runner tries the whole file again.
--
-- Depends on: 617_agent_run_account_switch.sql (the column `switch_box`).
-- Pinned by: tests/unit/test_agent_switch_index_r8.py and
--   tests/unit/test_agent_label_fence.py, which find this file by CONTENT,
--   never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

CREATE INDEX IF NOT EXISTS pm_agent_runs_switch_box
    ON pm_agent_runs (organization_id, member_email, lower(btrim(switch_box)),
                      ended_at DESC NULLS LAST, id DESC)
    WHERE switch_box IS NOT NULL;
