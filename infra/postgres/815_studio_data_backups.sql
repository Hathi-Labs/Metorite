-- ============================================================================
-- 815_studio_data_backups.sql — the backup of the data of a Studio app
-- (STU-MCP S3a-1, task 6507).
--
-- What: three new tables. `studio_data_backups` is one backup and the state of
--       its job. `studio_backup_rows` holds one whole row of the app as JSON:
--       an object, a field, a counter, a record or a history row.
--       `studio_backup_files` holds one file of a record.
-- Why:  ai_studio.md §6.9. A publish that changes the shape of the data needs
--       a copy that a restore can bring back, and the agent of the owner reads
--       the records from that copy.
-- Depends on: 130 (organization), 323 (the key `apps_org_id_key`), 523 and
--             673 (the columns of `studio_record_files`).
--
-- Expand only (R6): three new tables and their indexes. No old object changes.
-- Idempotent. Tenant-scoped (R5): `organization_id` with the bound tenant as
-- its DEFAULT, ENABLE and FORCE row level security, and one policy on each.
-- A foreign key check skips RLS, so each key starts with `organization_id`.
-- A deleted app takes its backups, and a deleted backup takes its rows.
--
-- The graphics of an app (`studio_app_assets`) are not in a backup. No publish
-- deletes one, and an old version still names its own.
-- `object_key` has NO unique key: two backups can name the same upload.
-- The number is taken at build time (R1). Check it again at the merge.
-- Fence: tests/unit/test_studio_data_backup_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS studio_data_backups (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    package_id       UUID NOT NULL,
    -- The live version of the app at the copy. NULL: the app has none.
    app_version      INTEGER NULL,
    reason           TEXT NOT NULL,
    state            TEXT NOT NULL DEFAULT 'running',
    -- Why the job failed: a short code, never a message with a value.
    failure          TEXT NULL,
    created_by       TEXT NOT NULL,
    -- The connection of the agent, or NULL for a person.
    via              TEXT NULL,
    -- The counts for each object, with its name, its id and its fields.
    summary          JSONB NOT NULL DEFAULT '{}',
    bytes            BIGINT NOT NULL DEFAULT 0,
    -- The hash of the data at the copy (objects_store.data_mark).
    data_mark        TEXT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The last sign of life of the job. An old one means that its process stopped.
    seen_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    ready_at         TIMESTAMPTZ NULL,
    -- When a migration used the backup (S3b).
    used_at          TIMESTAMPTZ NULL,
    expires_at       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT studio_data_backups_org_id_key UNIQUE (organization_id, id),
    CONSTRAINT studio_data_backups_package_fk FOREIGN KEY (organization_id, package_id)
        REFERENCES apps (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_data_backups_reason CHECK (reason IN ('export', 'before_restore')),
    CONSTRAINT studio_data_backups_state CHECK (state IN ('running', 'ready', 'failed')),
    CONSTRAINT studio_data_backups_ready CHECK (
        state <> 'ready' OR (data_mark IS NOT NULL AND ready_at IS NOT NULL)),
    CONSTRAINT studio_data_backups_created_by CHECK (
        created_by <> '' AND created_by = lower(created_by)),
    CONSTRAINT studio_data_backups_summary CHECK (jsonb_typeof(summary) = 'object')
);

-- One copy of an app runs at a time.
CREATE UNIQUE INDEX IF NOT EXISTS studio_data_backups_one_running
    ON studio_data_backups (organization_id, package_id) WHERE state = 'running';
CREATE INDEX IF NOT EXISTS studio_data_backups_package_idx
    ON studio_data_backups (organization_id, package_id, created_at);
CREATE INDEX IF NOT EXISTS studio_data_backups_expiry_idx
    ON studio_data_backups (organization_id, expires_at);

CREATE TABLE IF NOT EXISTS studio_backup_rows (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    backup_id        UUID NOT NULL,
    kind             TEXT NOT NULL,
    object_id        UUID NOT NULL,
    -- The id of an object, a record or a history row, the key of a field, or
    -- the key and the period of a counter.
    row_key          TEXT NOT NULL,
    body             JSONB NOT NULL,
    PRIMARY KEY (organization_id, backup_id, kind, object_id, row_key),
    CONSTRAINT studio_backup_rows_backup_fk FOREIGN KEY (organization_id, backup_id)
        REFERENCES studio_data_backups (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_backup_rows_kind CHECK (
        kind IN ('object', 'field', 'counter', 'record', 'history')),
    CONSTRAINT studio_backup_rows_body CHECK (jsonb_typeof(body) = 'object')
);

CREATE TABLE IF NOT EXISTS studio_backup_files (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    backup_id        UUID NOT NULL,
    -- The columns of studio_record_files, with the old id.
    id               UUID NOT NULL,
    object_id        UUID NOT NULL,
    record_id        UUID NOT NULL,
    field_key        TEXT NOT NULL,
    name             TEXT NOT NULL,
    mime             TEXT NOT NULL,
    size_bytes       INTEGER NOT NULL,
    content          BYTEA NULL,
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL,
    app_version      INTEGER NULL,
    source           TEXT NULL,
    object_key       TEXT NULL,
    sha256           TEXT NULL,
    PRIMARY KEY (organization_id, backup_id, id),
    CONSTRAINT studio_backup_files_backup_fk FOREIGN KEY (organization_id, backup_id)
        REFERENCES studio_data_backups (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_backup_files_one_home CHECK ((content IS NULL) <> (object_key IS NULL)),
    CONSTRAINT studio_backup_files_key_org CHECK (
        object_key IS NULL OR split_part(object_key, '/', 1) = organization_id::text)
);

-- The daily sweep asks which keys a backup still names.
CREATE INDEX IF NOT EXISTS studio_backup_files_key_idx
    ON studio_backup_files (organization_id, object_key) WHERE object_key IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_data_backups')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_data_backups ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_data_backups FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_data_backups_tenant_isolation ON studio_data_backups;
        CREATE POLICY studio_data_backups_tenant_isolation ON studio_data_backups
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_backup_rows')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_backup_rows ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_backup_rows FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_backup_rows_tenant_isolation ON studio_backup_rows;
        CREATE POLICY studio_backup_rows_tenant_isolation ON studio_backup_rows
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_backup_files')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_backup_files ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_backup_files FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_backup_files_tenant_isolation ON studio_backup_files;
        CREATE POLICY studio_backup_files_tenant_isolation ON studio_backup_files
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_data_backups IS
    'One backup of the data of a Studio app, and the state of its job (STU-MCP S3a). '
    'gateway/studio/data_backups.py owns it. RLS covers the org.';
COMMENT ON TABLE studio_backup_rows IS
    'The rows of one backup as JSON (STU-MCP S3a). RLS covers the org.';
COMMENT ON TABLE studio_backup_files IS
    'The files of one backup (STU-MCP S3a). An upload keeps its object_key, and '
    'files_store.held_keys counts it. RLS covers the org.';

COMMIT;
