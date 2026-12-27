-- ============================================================================
-- 818_studio_migration_rows.sql — the records that an agent stages for a
-- migration of a Studio app (STU-MCP S3b-1, task 6508).
--
-- What: one new table. A row is one record as it must be after the migration:
--       its new values, or NULL when the migration removes the record.
-- Why:  ai_studio.md §6.9, "The import and the publish that migrates". An
--       import changes no live record. The publish of S3b-2 reads these rows.
-- Depends on: 130 (organization) and 817 (studio_data_backups).
--
-- Expand only (R6): one new table. No old object changes. Idempotent.
-- Tenant-scoped (R5): `organization_id` with the bound tenant as its DEFAULT,
-- ENABLE and FORCE row level security, and one policy. The foreign key starts
-- with `organization_id`, because a foreign key check skips RLS.
-- A deleted backup takes its staged rows.
--
-- The number is taken at build time (R1). Check it again at the merge.
-- Fence: tests/unit/test_studio_data_import_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS studio_migration_rows (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    backup_id        UUID NOT NULL,
    -- The id of the record in the backup, or the id that a new record gets.
    record_id        UUID NOT NULL,
    -- The table of the draft that holds the record after the migration.
    object_name      TEXT NOT NULL,
    -- True: the backup holds no record of this id.
    is_new           BOOLEAN NOT NULL,
    -- NULL: the migration removes the record.
    data             JSONB NULL,
    -- The bytes of data as text, so the limit of the org reads no value.
    size_bytes       INTEGER NOT NULL DEFAULT 0,
    created_by       TEXT NOT NULL,
    -- The connection of the agent, or NULL for a person.
    via              TEXT NULL,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- One record is staged once, so a second import of it replaces the first.
    PRIMARY KEY (organization_id, backup_id, record_id),
    CONSTRAINT studio_migration_rows_backup_fk FOREIGN KEY (organization_id, backup_id)
        REFERENCES studio_data_backups (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_migration_rows_data CHECK (data IS NULL OR jsonb_typeof(data) = 'object'),
    CONSTRAINT studio_migration_rows_new CHECK (data IS NOT NULL OR NOT is_new)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_migration_rows')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_migration_rows ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_migration_rows FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_migration_rows_tenant_isolation ON studio_migration_rows;
        CREATE POLICY studio_migration_rows_tenant_isolation ON studio_migration_rows
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_migration_rows IS
    'The staged records of a migration of a Studio app (STU-MCP S3b). '
    'gateway/studio/data_migrate.py owns it. RLS covers the org.';

COMMIT;
