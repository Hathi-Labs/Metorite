-- ============================================================================
-- 552_agent_run_review_record.sql - the review-round record: the verdict, the
-- round and the pull request of a review job (WS-SF SF-10, Metorite task 4318)
-- ============================================================================
-- Spec: project-docs/specs/software_factory.md §5.3 · agent_coordination.md
--   §3.12.11 ("The job") · R1 · R5 · R6.
--
-- R1: the lane booked 545 on 2026-11-29. Main reached 550 first, so the lane
--   booked 552 on 2026-11-30 (~/lanes/reserve_migration.sh). Check the number
--   again at merge (scripts/premerge.sh).
--
-- Why: the first-pass share of a lane needs a real source. A review job
--   (SW-116, `job_kind = 'review'`) holds a state only. It has two final
--   states, and a review has three verdicts. So no column of 267 to 531 can
--   hold the verdict, the round and the pull request. Nothing guesses them
--   from comment text. With no record, there is no figure.
--
-- What: three nullable columns and five named CHECKs on `pm_agent_runs`.
--   * `review_verdict`: NULL, or `approve`, `changes` or `block`.
--   * `review_round`: NULL, or a round from 1 to 1000.
--   * `review_pr`: NULL, or `owner/repo#N` in lower case. It is the key of
--     `pm_task_refs.ref` for a pull request (`refs_classify._github`), and
--     the shape of `releases._PR_REF`. A later read joins on it.
--   * The three columns are all NULL or all set
--     (`pm_agent_runs_review_all_or_none`).
--   * A record sits only on a review job
--     (`pm_agent_runs_review_on_review_job`). The CHECK uses
--     `IS NOT DISTINCT FROM`, because `=` passes on a NULL `job_kind`.
--
-- The gateway holds one more rule, and no CHECK does: `approve` goes with the
--   status `completed`, and `changes` and `block` go with `failed`. A record
--   comes only with a final report.
--
-- Display data only: a record grants nothing. No authorization check, no
--   visibility rule, no run slot, no merge gate and no session key reads the
--   three columns. So this file adds no index. The read of SF-10b adds one if
--   it needs one. Fence: tests/unit/test_agent_label_fence.py.
--
-- Who writes it: only `gateway/routes/projects/agent_runs.py`, through
--   `POST /projects/agent-runs/{run_id}/jobs` (the edge tool `report_job`).
--
-- Expand only (R6): three new nullable columns with no default and no
--   backfill, so each ADD changes only the catalog. Old code names each
--   column of its INSERT, so it never writes them. Old code reads `r.*` with
--   `getattr`, so an extra column changes no old reply. Each CHECK passes on
--   NULL, so it goes in NOT VALID, and the file then validates it under SHARE
--   UPDATE EXCLUSIVE. Idempotent: ADD COLUMN IF NOT EXISTS, and each CHECK is
--   added only while `pg_constraint` lacks its name. A second run changes
--   nothing.
--
-- No outer transaction, as 519: each statement commits by itself, so each
--   VALIDATE holds only SHARE UPDATE EXCLUSIVE, and run reads and writes pass
--   while it scans. A failure part way leaves a state that the next run of the
--   file completes, because each step is idempotent.
--
-- Tenancy (R5): `pm_agent_runs` is tenant-scoped, with FORCE RLS and the
--   generated policies. A new column changes neither. So this file adds no
--   table, no policy and no `gen_tenant_migration.EXEMPT` row. The columns
--   hold no member address, so the member purge needs no change.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and each run
--   write takes this table. So the file sets `lock_timeout` first, as 519
--   does. On a lock timeout the runner tries the whole file again.
--
-- Depends on: 267_pm_agent_runs.sql (the table),
--   519_agent_run_job.sql (`job_kind`).
-- Pinned by: tests/unit/test_agent_review_record_r8.py and
--   tests/unit/test_agent_label_fence.py, which find this file by CONTENT,
--   never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS review_verdict TEXT NULL;
ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS review_round INTEGER NULL;
ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS review_pr TEXT NULL;

DO $pm_review$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_review_verdict_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_review_verdict_check
            CHECK (review_verdict IS NULL
                   OR review_verdict IN ('approve', 'changes', 'block'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_review_round_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_review_round_check
            CHECK (review_round IS NULL OR review_round BETWEEN 1 AND 1000)
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_review_pr_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_review_pr_check
            CHECK (review_pr IS NULL
                   OR review_pr ~ '^[a-z0-9._-]{1,100}/[a-z0-9._-]{1,100}#[1-9][0-9]{0,9}$')
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_review_all_or_none'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_review_all_or_none
            CHECK (num_nonnulls(review_verdict, review_round, review_pr) IN (0, 3))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_review_on_review_job'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_review_on_review_job
            CHECK (review_verdict IS NULL OR job_kind IS NOT DISTINCT FROM 'review')
            NOT VALID;
    END IF;
END $pm_review$;

ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_review_verdict_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_review_round_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_review_pr_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_review_all_or_none;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_review_on_review_job;

COMMENT ON COLUMN pm_agent_runs.review_verdict IS
    'WS-SF SF-10. The verdict of one review round: approve, changes or block. Set only on a review job (job_kind = review), together with review_round and review_pr. NULL for every other row. Display data only: no authorization check, run slot, merge gate or session key reads it. Only routes/projects/agent_runs.py writes it.';
COMMENT ON COLUMN pm_agent_runs.review_round IS
    'WS-SF SF-10. The review round of that verdict, from 1. See review_verdict.';
COMMENT ON COLUMN pm_agent_runs.review_pr IS
    'WS-SF SF-10. The pull request of that verdict, owner/repo#N in lower case: the key of pm_task_refs.ref. See review_verdict.';
