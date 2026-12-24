-- ============================================================================
-- 617_agent_run_account_switch.sql - the record of an account switch: the job
-- kind account_switch and four columns on the job (FLEET-9, Metorite task 5090)
-- ============================================================================
-- Spec: project-docs/specs/agent_coordination.md §3.14 rules F4 and F7,
--   §3.12.11 ("The job") and §3.12.19 (the machine record) · D252 · R1 · R5 ·
--   R6.
--
-- R1: the lane booked 617 on 2026-12-04 (~/lanes/reserve_migration.sh). Main
--   held 615 that day. Check the number again at merge (scripts/premerge.sh).
--
-- Why: the outside orchestrator switches the account of a machine (F1, F5).
--   Rule F7 asks that each switch leave a record on the run of the
--   orchestrator, through `report_job`. The record holds masked names only
--   (F4). The machine read then shows the last switch of each machine.
--
-- What: a sixth job kind, four nullable columns and six named CHECKs on
--   `pm_agent_runs`.
--   * `pm_agent_runs_job_kind_check_v2` holds the five kinds of 519 and
--     `account_switch`. It replaces `pm_agent_runs_job_kind_check`.
--   * `switch_box`: NULL, or the label of the machine, 1 to 60 characters
--     (`agent_oauth.BOX_HOST_LABEL_MAX`) with no `@`.
--   * `switch_from`: NULL, or a masked name (`a***@example.com`).
--   * `switch_to`: NULL, or a masked name.
--   * `switch_test`: NULL, or `passed`, `failed` or `not_run`: the result of
--     the test call after the switch (rule F6).
--   * The box, the target and the test are all NULL or all set, and the
--     source is set only with them (`pm_agent_runs_switch_all_or_none`).
--   * A record sits only on a job of kind `account_switch`
--     (`pm_agent_runs_switch_on_switch_job`). The CHECK uses
--     `IS NOT DISTINCT FROM`, because `=` passes on a NULL `job_kind`.
--   The masked pattern is `agent_oauth.BOX_ACCOUNT_MASKED_PATTERN`, anchored.
--   A pin test holds the two equal.
--
-- The gateway holds more rules, and no CHECK does: a record comes only with a
--   final state, the state `passed` needs the test `passed`, the job name has
--   no `@`, and the box has no control or format character.
--
-- Display data only: a record grants nothing. No authorization check, no
--   visibility rule, no run slot, no merge gate and no session key reads the
--   four columns or the kind. So this file adds no index. Fence:
--   tests/unit/test_agent_label_fence.py.
--
-- Who writes it: only `gateway/routes/projects/agent_runs.py`, through
--   `POST /projects/agent-runs/{run_id}/jobs` (the edge tool `report_job`).
--   Who reads it: `gateway/routes/box_health.py` (`last_switch` of
--   `GET /agent-machines`), by `switch_box IS NOT NULL`, never by the kind.
--
-- Expand only (R6): four new nullable columns with no default and no
--   backfill, so each ADD changes only the catalog. Old code names each column
--   of its INSERT, so it never writes them. Old code reads `r.*` with
--   `getattr`, so an extra column changes no old reply. The new kind CHECK
--   takes each value that the old one takes, so old code writes as before.
--   Each CHECK passes on NULL, so it goes in NOT VALID, and the file then
--   validates it under SHARE UPDATE EXCLUSIVE. The old kind CHECK drops only
--   after the new one is valid, so no moment holds no kind CHECK.
--   Idempotent: ADD COLUMN IF NOT EXISTS, each CHECK is added only while
--   `pg_constraint` lacks its name, and the drop uses IF EXISTS. A second run
--   changes nothing.
--
-- No outer transaction, as 519 and 552: each statement commits by itself, so
--   each VALIDATE holds only SHARE UPDATE EXCLUSIVE, and run reads and writes
--   pass while it scans. A failure part way leaves a state that the next run
--   of the file completes, because each step is idempotent.
--
-- Tenancy (R5): `pm_agent_runs` is tenant-scoped, with FORCE RLS and the
--   generated policies. A new column changes neither. So this file adds no
--   table, no policy and no `gen_tenant_migration.EXEMPT` row. The columns
--   hold no member address: a masked name keeps one character of the local
--   part. So the member purge needs no change.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and each run
--   write takes this table. So the file sets `lock_timeout` first, as 519
--   does. On a lock timeout the runner tries the whole file again.
--
-- Depends on: 267_pm_agent_runs.sql (the table),
--   519_agent_run_job.sql (`job_kind` and its first CHECK).
-- Pinned by: tests/unit/test_agent_account_switch_r8.py and
--   tests/unit/test_agent_label_fence.py, which find this file by CONTENT,
--   never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS switch_box TEXT NULL;
ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS switch_from TEXT NULL;
ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS switch_to TEXT NULL;
ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS switch_test TEXT NULL;

DO $pm_switch$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_job_kind_check_v2'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_job_kind_check_v2
            CHECK (job_kind IS NULL
                   OR job_kind IN ('github_action', 'ci_local', 'merge_queue',
                                   'release', 'review', 'account_switch'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_switch_box_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_switch_box_check
            CHECK (switch_box IS NULL
                   OR (char_length(switch_box) BETWEEN 1 AND 60
                       AND strpos(switch_box, '@') = 0))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_switch_from_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_switch_from_check
            CHECK (switch_from IS NULL
                   OR switch_from ~ '^[A-Za-z0-9._%+-][*]{3}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$')
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_switch_to_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_switch_to_check
            CHECK (switch_to IS NULL
                   OR switch_to ~ '^[A-Za-z0-9._%+-][*]{3}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$')
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_switch_test_check'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_switch_test_check
            CHECK (switch_test IS NULL
                   OR switch_test IN ('passed', 'failed', 'not_run'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_switch_all_or_none'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_switch_all_or_none
            CHECK (num_nonnulls(switch_box, switch_to, switch_test) = 3
                   OR num_nonnulls(switch_box, switch_from, switch_to, switch_test) = 0)
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_switch_on_switch_job'
                      AND conrelid = to_regclass('pm_agent_runs')) THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_switch_on_switch_job
            CHECK (switch_box IS NULL OR job_kind IS NOT DISTINCT FROM 'account_switch')
            NOT VALID;
    END IF;
END $pm_switch$;

ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_job_kind_check_v2;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_switch_box_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_switch_from_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_switch_to_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_switch_test_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_switch_all_or_none;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_switch_on_switch_job;

-- The new kind CHECK is valid now, so the old one goes. Each value that the
-- old one took, the new one takes too.
ALTER TABLE pm_agent_runs DROP CONSTRAINT IF EXISTS pm_agent_runs_job_kind_check;

COMMENT ON COLUMN pm_agent_runs.job_kind IS
    'WS-MCP SW-116. The kind of an external job of a run: github_action, ci_local, merge_queue, release, review or account_switch (FLEET-9). Set only on a child (kind = child). NULL for a sub-agent and for a plain run. The job name is in agent_label and its link in external_link. Display data only: no authorization check, run slot, merge gate or session key reads it. Only routes/projects/agent_runs.py writes it.';
COMMENT ON COLUMN pm_agent_runs.switch_box IS
    'FLEET-9. The label of the machine whose account switched (host_label of the machine record). Set only on an account_switch job, together with switch_to and switch_test. NULL for every other row. Display data only: no authorization check, run slot, merge gate or session key reads it. Only routes/projects/agent_runs.py writes it. GET /agent-machines matches it to host_label of the same member.';
COMMENT ON COLUMN pm_agent_runs.switch_from IS
    'FLEET-9. The masked name of the account before the switch (a***@example.com), or NULL when the orchestrator did not know it. Never a full address and never a token (rule F4). See switch_box.';
COMMENT ON COLUMN pm_agent_runs.switch_to IS
    'FLEET-9. The masked name of the account after the switch (a***@example.com). Never a full address and never a token (rule F4). See switch_box.';
COMMENT ON COLUMN pm_agent_runs.switch_test IS
    'FLEET-9. The result of the test call after the switch (rule F6): passed, failed or not_run. A switch job in state passed needs passed. See switch_box.';
