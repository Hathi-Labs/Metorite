-- ============================================================================
-- 722_crm_deleted_records.sql — the Recycle bin of the CRM (CRX rung 6d, task
-- 6114, epic 2735).
--
-- What: `crm_deleted_records`, one row for each CRM record that a member deleted.
--   It holds the record, its timeline rows and its links as JSON, so a restore
--   gives the same id back.
-- Why:  a delete is final today. Spec project-docs/specs/crm_complete.md §12 6d.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * It has the tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on
--     the pattern of 612 and 716. The generated phase 4 carries it.
--   * The rows are personal data. A daily job deletes each one after 30 days,
--     and an admin can delete one at once.
--   * Only `gateway/routes/crm/recycle.py` reads or writes it. So no list, no
--     report, no search, no chat and no sync sees a deleted record.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it, and no old table changes.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 612 and 716.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was free on 2026-12-11 (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_recycle_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_deleted_records (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The API slug of the record, such as `leads`, and its id.
    entity           TEXT NOT NULL,
    record_id        UUID NOT NULL,
    -- Its name, for the list.
    title            TEXT NOT NULL,
    deleted_by       TEXT NOT NULL,
    deleted_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The records that one act deleted together (6b and 6c). Null: one record.
    batch_id         UUID NULL,
    -- The row of the record.
    record           JSONB NOT NULL,
    -- The rows of `crm_activities` that the delete took.
    timeline         JSONB NOT NULL DEFAULT '[]'::jsonb,
    -- The rows of `crm_deal_contacts` that the delete took.
    pairs            JSONB NOT NULL DEFAULT '[]'::jsonb,
    -- Each value of another record that the delete cleared: {t, c, id, v}.
    links            JSONB NOT NULL DEFAULT '[]'::jsonb,
    -- The names of the stage, the pipeline and the lost reason of that day.
    names            JSONB NOT NULL DEFAULT '{}'::jsonb,
    timeline_count   INTEGER NOT NULL DEFAULT 0,
    -- The oldest timeline rows that were too many to keep.
    left_out         INTEGER NOT NULL DEFAULT 0,
    -- The links to other records that were too many to keep.
    links_left_out   INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT crm_deleted_records_entity
        CHECK (entity IN ('leads', 'deals', 'contacts', 'organizations')),
    CONSTRAINT crm_deleted_records_title CHECK (char_length(title) <= 300),
    CONSTRAINT crm_deleted_records_deleted_by CHECK (char_length(deleted_by) <= 320)
);

CREATE INDEX IF NOT EXISTS crm_deleted_records_newest
    ON crm_deleted_records (organization_id, deleted_at DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS crm_deleted_records_record
    ON crm_deleted_records (organization_id, record_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_deleted_records')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_deleted_records ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_deleted_records FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_deleted_records_tenant_isolation ON crm_deleted_records;
        CREATE POLICY crm_deleted_records_tenant_isolation ON crm_deleted_records
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_deleted_records IS
    'CRX 6d (task 6114): one deleted CRM record, for 30 days. Only '
    'gateway/routes/crm/recycle.py reads or writes it. crm_complete.md 12 6d.';

COMMIT;
