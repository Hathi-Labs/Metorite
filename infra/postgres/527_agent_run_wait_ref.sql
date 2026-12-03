-- ============================================================================
-- 527_agent_run_wait_ref.sql - what a wait of an agent run waits on, by name
-- (WS-MCP SW-117, Metorite task 4224)
-- ============================================================================
-- Spec: project-docs/specs/agent_coordination.md §3.12.12 ("SW-117, the wait
--   target") and the slice SW-117 · R1 · R5 · R6 · R8.
--
-- R1: the lane booked 522 on 2026-11-28, then 524, then 527, because main
--   took 523, 524 and 525 first. So this file takes 527. Check the number again
--   at merge (scripts/premerge.sh).
--
-- Why: the owner wants the map to show who holds each piece of work now
--   (§3.12.12, rule 1, the baton line). A wait of task 1045a names only a
--   station: ci, review, deploy, member or agent. This file lets the wait
--   name its holder too.
--
-- What: two nullable columns on `pm_agent_runs`, and two named CHECKs.
--   * `waiting_ref_kind`: NULL, or one of `run`, `job`, `member` and
--     `question`. The CHECK `pm_agent_runs_waiting_ref_kind_check`.
--   * `waiting_ref_target`: NULL, or 1 to 254 characters. The id of another
--     run, the id of an open job (a child run of SW-116) of the same run, the
--     address of a member, or the id of the activity of an open question.
--   * `pm_agent_runs_waiting_ref_pair`: both NULL or both set.
--
-- Who writes them: only `gateway/routes/projects/agent_runs.py`. `_move_run`
--   sets the two columns in the same assignment as `waiting_on`. An activity
--   with `waiting.ref` sets them, and every other move clears them. The
--   gateway checks the target first (`agent_runs.wait_ref_of`). A bad target
--   gets 422, and the row does not change.
--
-- Display data only: the ref grants nothing. No authorization check, no
--   visibility rule, no run slot and no session key reads it. The map read
--   (`agent_summary.py`) gives the target only to a viewer who may see it. So
--   this file adds no index. Fence: tests/unit/test_agent_label_fence.py.
--
-- A member address: `waiting_ref_target` can hold the address of a member, as
--   `member_email` and `stopped_by` of this table do. The member purge keeps
--   the rows of `pm_agent_runs` (D63), so it needs no change. The next
--   activity of the run clears the ref.
--
-- Expand only (R6): two new nullable columns with no default and no backfill,
--   so each ADD changes only the catalog. Old code names each column of its
--   UPDATE, so it never writes these. Only new code sets a ref. While old
--   and new code both run, an old `_move_run` can leave a ref in place. The
--   map gives a ref only while the run reads `waiting`, so a cleared wait
--   shows no ref. A new wait of old code can show the old ref until the next
--   activity. That window ends when the new code runs. Each CHECK passes on NULL, so it
--   goes in NOT VALID, and the file then validates it under SHARE UPDATE
--   EXCLUSIVE. Idempotent: ADD COLUMN IF NOT EXISTS, and each CHECK is added
--   only while `pg_constraint` lacks its name. A second run changes nothing.
--
-- No outer transaction, as 470 and 519: each statement commits by itself, so
--   each VALIDATE holds only SHARE UPDATE EXCLUSIVE, and run reads and writes
--   pass while it scans. A failure part way leaves a state that the next run
--   of the file completes, because each step is idempotent.
--
-- Tenancy (R5): `pm_agent_runs` is tenant-scoped, with FORCE RLS and the
--   generated policies. A new column changes neither. So this file adds no
--   table, no policy and no `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and each run
--   write takes this table. So the file sets `lock_timeout` first, as 403 and
--   470 do. On a lock timeout the runner tries the whole file again.
--
-- Depends on: 267_pm_agent_runs.sql (the table), 403_agent_run_waiting.sql
--   (`waiting_on`), 519_agent_run_job.sql (`job_kind`).
-- Pinned by: tests/unit/test_agent_run_wait_ref_r8.py and
--   tests/unit/test_agent_label_fence.py, which find this file by CONTENT,
--   never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS waiting_ref_kind TEXT NULL;
ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS waiting_ref_target TEXT NULL;

DO $pm_wait_ref$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_waiting_ref_kind_check') THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_waiting_ref_kind_check
            CHECK (waiting_ref_kind IS NULL
                   OR waiting_ref_kind IN ('run', 'job', 'member', 'question'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_waiting_ref_target_length') THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_waiting_ref_target_length
            CHECK (waiting_ref_target IS NULL
                   OR char_length(waiting_ref_target) BETWEEN 1 AND 254)
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_waiting_ref_pair') THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_waiting_ref_pair
            CHECK ((waiting_ref_kind IS NULL) = (waiting_ref_target IS NULL))
            NOT VALID;
    END IF;
END $pm_wait_ref$;

ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_waiting_ref_kind_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_waiting_ref_target_length;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_waiting_ref_pair;

COMMENT ON COLUMN pm_agent_runs.waiting_ref_kind IS
    'WS-MCP SW-117. What holds the work that the run waits on: run (another run), job (an open job of this run), member or question (an open question on the task). Set only with waiting_on, and cleared with it. Display data only: no authorization check, run slot or session key reads it. Only routes/projects/agent_runs.py writes it.';
COMMENT ON COLUMN pm_agent_runs.waiting_ref_target IS
    'WS-MCP SW-117. The holder of the wait: a run id, the id of a job (a child run), a member address or the activity id of a question, at most 254 characters. Set with waiting_ref_kind, and cleared with waiting_on. The map gives it only to a viewer who may see it. Only routes/projects/agent_runs.py writes it.';
