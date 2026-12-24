-- ============================================================================
-- 536_sandbox_capabilities_refusal_mark.sql — the mark of a lost refusal
-- count (SBX-5b1, Metorite task 4231).
--
-- What: one column on `sandbox_capabilities`, `refusal_count_lost`. It is
--       true when the door refused a call of the capability and the Redis
--       INCR of the refusal counter failed. Then the count of that token is
--       short, so a persist must not trust it.
--       packages/acb_auth/acb_auth/sandbox_capabilities.py is the one writer
--       (`count_refusal`) and the one reader (`refusal_marked`).
-- Why:  project-docs/specs/agent_sandbox.md §12.6, decision 10 (the gap G1)
--       and done-when 18 and 19. Decision 8 lets a persist pass only when
--       the refusal count is 0, and a lost count must not read as 0.
-- Depends on: 503_sandbox_capabilities.sql (the table).
--
-- Expand only (R6): one column with a constant default. No rename, no drop
-- and no change to a row.
-- * A NOT NULL column with a constant default changes only the catalog in
--   Postgres 11 and later. The ALTER rewrites no row, and each old row reads
--   false.
-- * The old code names no new column. Its INSERT (`mint`) gets the default,
--   and its SELECT (`lookup`) names its own columns.
--
-- Tenancy (R5): the table is RLS-EXEMPT (503). It is in
-- `gen_tenant_migration.EXEMPT`, and `test_tenant_coverage.py` pins it. This
-- file adds no table, no policy and no grant. `acb_app` already has UPDATE.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE on
-- `sandbox_capabilities`, and the door reads it on each sandbox call. So the
-- file sets lock_timeout first, as 534 does. On a lock timeout the runner
-- tries the whole file again, and the file is idempotent.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS, and a
-- COMMENT that a second run writes again with the same text.
--
-- The number is taken at build time (R1): 536 is the number for task 4231 on
-- 2026-11-29. Check it again at merge. Pinned by
-- tests/unit/test_sandbox_capability.py, which finds this file by CONTENT,
-- never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE sandbox_capabilities
    ADD COLUMN IF NOT EXISTS refusal_count_lost BOOLEAN NOT NULL DEFAULT false;

COMMENT ON COLUMN sandbox_capabilities.refusal_count_lost IS
    'True when the door refused a call of this capability and the Redis count '
    'of that refusal failed (SBX-5b1). A persist refuses a run with a marked row. '
    'Only acb_auth/sandbox_capabilities.py writes it. '
    'project-docs/specs/agent_sandbox.md §12.6 decision 10.';

COMMIT;
