-- ============================================================================
-- 908 — BRAIN-12b (task 7256): the two ids of a CRM merge that is older than 30 days.
--
-- Spec: project-docs/specs/ai_studio_rows/BRAIN-12.md, 12b.
-- Code: gateway/routes/crm/recycle.py is the one writer and the one reader.
--
-- The Recycle bin (727, 741) forgets a merge after 30 days. A record of a Studio app
-- that can never change keeps the id of the record that went for years. So the cleanup
-- of the bin keeps the pair: the id that went, and the id that stayed.
-- ⚠️ No name and no other value goes in here. A pair whose kept record is gone for good
-- goes with the next cleanup.
--
-- Expand only (R6): one new table. Old code never reads it. Idempotent.
-- The number (R1) comes from the fixed order of 2026-12-30. Check it again at merge.
-- Fence: tests/unit/test_crm_merge_studio_links_r8.py, tests/unit/test_crm_recycle_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_merged_ids (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The API slug of the two records, such as `leads`.
    entity           TEXT NOT NULL,
    gone_id          UUID NOT NULL,
    kept_id          UUID NOT NULL,
    -- The time of the merge.
    merged_at        TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (organization_id, entity, gone_id),
    CONSTRAINT crm_merged_ids_entity CHECK (entity IN ('leads', 'contacts', 'organizations')),
    CONSTRAINT crm_merged_ids_two CHECK (gone_id <> kept_id)
);

-- The cleanup looks for the pairs of a kept record.
CREATE INDEX IF NOT EXISTS crm_merged_ids_kept
    ON crm_merged_ids (organization_id, entity, kept_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_merged_ids')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_merged_ids ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_merged_ids FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_merged_ids_tenant_isolation ON crm_merged_ids;
        CREATE POLICY crm_merged_ids_tenant_isolation ON crm_merged_ids
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_merged_ids IS
    'BRAIN-12b (task 7256): the id that a CRM merge took away and the id that stayed, after the '
    'bin forgot the merge. Ids only. Only gateway/routes/crm/recycle.py reads or writes it.';

COMMIT;

RESET lock_timeout;
