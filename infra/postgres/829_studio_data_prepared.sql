-- 827: the prepared migration of a Studio app (STU-MCP S3d, task 6516).
--
-- Spec: project-docs/specs/ai_studio.md §6.9, "The apps of other members (S3d)".
-- An outside agent prepares the migration of an app that the organization or a group
-- installed. This column holds what the owner reads before the press: the version, the
-- tables that go and the counts. It holds no value of a record.
--
-- R6: one nullable column, so the old code runs on the new schema.
BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_data_backups
    ADD COLUMN IF NOT EXISTS prepared JSONB NULL;

COMMIT;
