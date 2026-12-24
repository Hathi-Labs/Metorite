-- 828_studio_data_restore.sql: the job of a restore of the data of a Studio app
-- (STU-MCP S3c, task 6509, ai_studio.md §6.9).
--
-- A restore first copies the data of now into a new backup, with the reason
-- `before_restore`. The row of that new backup is also the row of the job:
--   * `restores` names the backup that comes back.
--   * `restore_key` is the idempotency key of the call. One app takes a key once,
--     so a repeat of a call reads the job and never starts a second one.
-- The answer goes in `migrate_result` (819).
--
-- R6: two nullable columns and one partial index on a table that is new and
-- dark, so the build of the index reads few rows. The file can run again.

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_data_backups
    ADD COLUMN IF NOT EXISTS restores    UUID NULL,
    ADD COLUMN IF NOT EXISTS restore_key TEXT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS studio_data_backups_restore_key
    ON studio_data_backups (organization_id, package_id, restore_key)
    WHERE restore_key IS NOT NULL;

COMMIT;
