-- ============================================================================
-- 716_crm_imports.sql — the import of a CSV or an Excel file into the CRM (CRX
-- rung 6a, task 2735, epic 2732).
--
-- What:
--   1. `crm_import_runs`: one import of one file. It holds the name of the file,
--      its headings, the field of each column, the answers of the admin, and the
--      counts. It holds no file.
--   2. `crm_import_rows`: one row of that file. It holds the cells until the row
--      came in, then the outcome, the reason, and each record that it wrote.
-- Why:  a company starts with a spreadsheet. The rows are in the database, so a
--       lost page or a restart loses nothing, and one Undo takes back exactly
--       what the import made. Spec project-docs/specs/crm_complete.md §12 6a.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and FORCE
--     RLS on the pattern of 612 and 710. The generated phase 4 carries each.
--   * A row names its run by `(organization_id, run_id)`. A foreign key check
--     skips RLS, and this key closes that gap.
--   * The rows are personal data. The code deletes them after 30 days, and it
--     clears the cells at the end for each row that came in whole.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables. No old code reads or writes them, and no old table changes.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 612 and 710.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was free on 2026-12-11 (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_imports_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The imports ──────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_import_runs (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The API slug of the records, such as `leads`.
    entity           TEXT NOT NULL,
    file_name        TEXT NOT NULL,
    -- The hash of the bytes, to say "you imported this file before".
    file_sha         TEXT NOT NULL,
    sheet            TEXT NULL,
    sheets           JSONB NOT NULL DEFAULT '[]'::jsonb,
    encoding         TEXT NULL,
    -- The headings, and the field of each one (null: left out).
    headers          JSONB NOT NULL,
    mapping          JSONB NOT NULL,
    date_order       TEXT NULL,
    number_style     TEXT NULL,
    on_match         TEXT NOT NULL DEFAULT 'skip',
    state            TEXT NOT NULL DEFAULT 'draft',
    total            INTEGER NOT NULL,
    done             INTEGER NOT NULL DEFAULT 0,
    counts           JSONB NULL,
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at       TIMESTAMPTZ NULL,
    -- The last sign of life of the writer.
    beat_at          TIMESTAMPTZ NULL,
    finished_at      TIMESTAMPTZ NULL,
    -- The row of `crm_change_log` whose Undo takes the import back.
    change_id        UUID NULL,
    CONSTRAINT crm_import_runs_entity CHECK (entity IN ('leads', 'contacts', 'organizations')),
    CONSTRAINT crm_import_runs_file_name CHECK (char_length(file_name) BETWEEN 1 AND 200),
    CONSTRAINT crm_import_runs_date_order CHECK (date_order IN ('dmy', 'mdy')),
    CONSTRAINT crm_import_runs_number_style CHECK (number_style IN ('point', 'comma')),
    CONSTRAINT crm_import_runs_on_match CHECK (on_match IN ('skip', 'update')),
    CONSTRAINT crm_import_runs_state CHECK (state IN ('draft', 'running', 'done', 'undone')),
    CONSTRAINT crm_import_runs_created_by CHECK (char_length(created_by) BETWEEN 3 AND 320),
    -- The target of the composite key of a row.
    CONSTRAINT crm_import_runs_key UNIQUE (organization_id, id)
);

CREATE INDEX IF NOT EXISTS crm_import_runs_newest
    ON crm_import_runs (organization_id, created_at DESC);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_import_runs')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_import_runs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_import_runs FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_import_runs_tenant_isolation ON crm_import_runs;
        CREATE POLICY crm_import_runs_tenant_isolation ON crm_import_runs
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_import_runs IS
    'CRX 6a (task 2735): one import of a CSV or an Excel file into the CRM. Only '
    'gateway/routes/crm/imports.py writes it. crm_complete.md 12 6a.';

COMMIT;

-- ── 2. The rows of a file ───────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_import_rows (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    run_id           UUID NOT NULL,
    -- The row of the file, as a spreadsheet counts it. The heading is usually 1.
    n                INTEGER NOT NULL,
    -- The cells. Outside data, and personal data.
    cells            JSONB NULL,
    -- Null until the import reached the row.
    outcome          TEXT NULL,
    note             TEXT NULL,
    -- Each record that the row made or changed, for the Undo.
    writes           JSONB NULL,
    CONSTRAINT crm_import_rows_pkey PRIMARY KEY (organization_id, run_id, n),
    CONSTRAINT crm_import_rows_run
        FOREIGN KEY (organization_id, run_id)
        REFERENCES crm_import_runs (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT crm_import_rows_outcome
        CHECK (outcome IN ('made', 'changed', 'skipped', 'bad'))
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_import_rows')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_import_rows ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_import_rows FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_import_rows_tenant_isolation ON crm_import_rows;
        CREATE POLICY crm_import_rows_tenant_isolation ON crm_import_rows
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_import_rows IS
    'CRX 6a (task 2735): one row of the file of an import, and what it wrote. Only '
    'gateway/routes/crm/imports.py writes it. crm_complete.md 12 6a.';

COMMIT;
