-- ============================================================================
-- 676_pm_agent_run_strands_digest.sql — the digest of a backlog of stranded
-- agent runs: ONE strand row that holds many runs of one org (SW-62).
--
-- What: `pm_agent_run_strands` takes a third kind, `digest`.
--       * The CHECK of `reason` takes 'digest'.
--       * `run_id`, `task_id` and `member_email` become nullable. A digest
--         row names no one run, no one task and no one member. Its runs are
--         in `evidence -> 'runs'`. The new CHECK
--         `pm_agent_run_strands_digest_shape` keeps the old rule for the two
--         old kinds: each such row names its run, its task and its member.
--       * One partial unique index: ONE open digest for each org. The sweep
--         inserts with ON CONFLICT on it, so two processes write one row.
-- Why:  WS-MCP SW-62 items 1 to 3, spec
--       project-docs/specs/agent_coordination.md SW-62 (Metorite task 5789).
--       The first sweep meets a backlog. It writes one digest row, and no
--       bell for each run.
-- Depends on: 305_pm_agent_run_strands.sql (the table and the first CHECK).
--
-- Expand only (R6). This file only WIDENS. A NOT NULL that goes away and a
-- CHECK that takes one more value refuse no row that the old code writes.
-- The new shape CHECK holds every old row, because each old row names its
-- run, its task and its member. Each CHECK is added NOT VALID and then
-- validated, so the scan of the rows holds no lock that stops a write. The
-- gateway that runs before the restart never writes a digest. Each of its
-- reads of this table joins `run_id` to a run, so a digest row with no run
-- never shows there.
-- The old CHECK of `reason` has the name that Postgres gave it in 305. The
-- block below drops each CHECK of the table that names 'answer_unread' and
-- not 'digest', so the file does not depend on that name.
-- Idempotent: DROP ... IF EXISTS before each ADD, CREATE INDEX IF NOT EXISTS.
-- A second run changes nothing.
-- Tenancy (R5): no new table. `pm_agent_run_strands` keeps its FORCE row
-- level security and its policy. The digest takes its org from the column
-- default (the bound session), as every strand does.
-- The number is taken at build time (R1). On 2026-12-10 origin/main held 674,
-- and the open PRs 4187 and 4230 both held 675. So this file takes 676.
-- Check it again at merge. tests/unit/test_agent_run_sweep_r8.py finds this
-- file by CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $old_reason$
DECLARE
    con record;
BEGIN
    FOR con IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = to_regclass('pm_agent_run_strands') AND contype = 'c'
           AND pg_get_constraintdef(oid) LIKE '%answer_unread%'
           AND pg_get_constraintdef(oid) NOT LIKE '%digest%'
    LOOP
        EXECUTE format('ALTER TABLE pm_agent_run_strands DROP CONSTRAINT %I', con.conname);
    END LOOP;
END
$old_reason$;

ALTER TABLE pm_agent_run_strands DROP CONSTRAINT IF EXISTS pm_agent_run_strands_reason_check;

ALTER TABLE pm_agent_run_strands
    ADD CONSTRAINT pm_agent_run_strands_reason_check
    CHECK (reason IN ('agent_quiet', 'answer_unread', 'digest'))
    NOT VALID;

ALTER TABLE pm_agent_run_strands ALTER COLUMN run_id DROP NOT NULL;
ALTER TABLE pm_agent_run_strands ALTER COLUMN task_id DROP NOT NULL;
ALTER TABLE pm_agent_run_strands ALTER COLUMN member_email DROP NOT NULL;

ALTER TABLE pm_agent_run_strands DROP CONSTRAINT IF EXISTS pm_agent_run_strands_digest_shape;

-- A digest names no run, no task and no member, and it always holds its
-- list of runs. Each other row names all three, as before.
ALTER TABLE pm_agent_run_strands
    ADD CONSTRAINT pm_agent_run_strands_digest_shape
    CHECK (CASE WHEN reason = 'digest'
                THEN run_id IS NULL AND task_id IS NULL AND member_email IS NULL
                     AND evidence IS NOT NULL
                ELSE run_id IS NOT NULL AND task_id IS NOT NULL
                     AND member_email IS NOT NULL
           END)
    NOT VALID;

-- ONE open digest for each org. The sweep writes it with ON CONFLICT on
-- this index, so two processes write one row and merge their runs.
CREATE UNIQUE INDEX IF NOT EXISTS pm_agent_run_strands_open_digest
    ON pm_agent_run_strands (organization_id)
    WHERE reason = 'digest' AND cleared_at IS NULL;

COMMIT;

ALTER TABLE pm_agent_run_strands VALIDATE CONSTRAINT pm_agent_run_strands_reason_check;
ALTER TABLE pm_agent_run_strands VALIDATE CONSTRAINT pm_agent_run_strands_digest_shape;
