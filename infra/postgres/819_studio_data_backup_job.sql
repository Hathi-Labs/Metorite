-- STU-MCP S3b-2 (task 6508): the job of a publish that migrates the data of a
-- Studio app. Spec: project-docs/specs/ai_studio.md 6.9.
--
-- The state of the job sits on the backup that it reads, so one backup has one
-- job at most. ADDITIVE (R6): five nullable columns, and old code reads none.
-- No new table, so 04_policies.sql does not change.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_data_backups
    -- The tree_sha of the draft that the job publishes.
    ADD COLUMN IF NOT EXISTS migrate_tree    TEXT NULL,
    -- One id for each claim, so a job that lost the row cannot write on it.
    ADD COLUMN IF NOT EXISTS migrate_job     UUID NULL,
    -- running, failed or done. NULL: no job.
    ADD COLUMN IF NOT EXISTS migrate_state   TEXT NULL,
    -- The start of the job. An old one means that its process stopped.
    ADD COLUMN IF NOT EXISTS migrate_seen_at TIMESTAMPTZ NULL,
    -- The answer of the publish, or the refusal. It holds no value of a record.
    ADD COLUMN IF NOT EXISTS migrate_result  JSONB NULL;

COMMIT;
