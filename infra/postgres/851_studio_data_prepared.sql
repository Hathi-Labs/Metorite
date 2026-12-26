-- 851: the prepared migration of a Studio app (STU-MCP S3d, task 6516).
--
-- Spec: project-docs/specs/ai_studio.md §6.9, "The apps of other members (S3d)".
-- An outside agent prepares the migration of an app that the organization or a group
-- installed. This column holds what the owner reads before the press: the version, the
-- tables that go and the counts. It holds no value of a record.
--
-- `app_versions.prepared` is TRUE for a version that was stored to wait for a person. No
-- statement changes it. The rules that read each version of an app leave such a version
-- out until its `publish` audit row exists.
--
-- R6: two nullable columns, so the old code runs on the new schema.
BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_data_backups
    ADD COLUMN IF NOT EXISTS prepared JSONB NULL;

ALTER TABLE app_versions
    ADD COLUMN IF NOT EXISTS prepared BOOLEAN NULL;

COMMIT;
