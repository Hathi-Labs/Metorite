-- ============================================================================
-- 721_crm_tags.sql — the tags of CRM records (CRX rung 6e, task 6132, epic 2732).
--
-- What:
--   1. `crm_tags`: the tags of one organization. `name_fold` is the name with
--      its case and its spaces folded (`routes/crm/import_plan.py::fold`), so
--      "Expo 2026" and "expo  2026" are one tag. `color` is a name of
--      `src/lib/statusAccent.ts`, and never a value of a colour.
--   2. `crm_record_tags`: one tag on one lead, deal, person or company.
--   3. `crm_import_runs.tag_id`: the tag that an import puts on its records.
-- Why:  a team wants its own short lists, such as "Expo 2026". Spec
--       project-docs/specs/crm_complete.md §12 6e.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 713. The generated phase 4 carries each.
--   * A record names its tag by `(organization_id, tag_id)`. A foreign key check
--     skips RLS, so the key itself holds the tenant. The delete of a tag takes it
--     off each record.
--   * `crm_record_tags.record_id` has no foreign key, because it names one of four
--     tables. A row of a deleted record holds two ids and shows nowhere. It is
--     the reason why a record that comes back with its id has its tags again.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables and one column that can be NULL. No old code reads them.
--
-- Idempotent: IF NOT EXISTS, and the RLS block only while FORCE is off. A second
--   run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 612 and 693.
-- Depends on: 130_org_access_control.sql (`organization`), 716_crm_imports.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_tags_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_tags (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    name             TEXT NOT NULL,
    -- The name with its case and its spaces folded.
    name_fold        TEXT NOT NULL,
    color            TEXT NOT NULL DEFAULT 'gray',
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_tags_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT crm_tags_one_name UNIQUE (organization_id, name_fold),
    CONSTRAINT crm_tags_name CHECK (name = btrim(name) AND char_length(name) BETWEEN 1 AND 40),
    CONSTRAINT crm_tags_name_fold CHECK (char_length(name_fold) BETWEEN 1 AND 80),
    CONSTRAINT crm_tags_color CHECK (color IN ('gray', 'red', 'amber', 'green', 'blue', 'violet')),
    CONSTRAINT crm_tags_created_by CHECK (char_length(created_by) BETWEEN 1 AND 320)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_tags') AND relrowsecurity AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_tags ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_tags FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_tags_tenant_isolation ON crm_tags;
        CREATE POLICY crm_tags_tenant_isolation ON crm_tags
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_tags IS
    'CRX 6e (task 6132): the tags of the CRM records of one organization. Only '
    'gateway/routes/crm/tags.py writes it. crm_complete.md 12.';

COMMIT;

BEGIN;

CREATE TABLE IF NOT EXISTS crm_record_tags (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The API slug of the entity: `leads`, `deals`, `contacts`, `organizations`.
    entity           TEXT NOT NULL,
    tag_id           UUID NOT NULL,
    record_id        UUID NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The filter of a list reads by this key: the entity, then the tag.
    CONSTRAINT crm_record_tags_pkey PRIMARY KEY (organization_id, entity, tag_id, record_id),
    CONSTRAINT crm_record_tags_tag FOREIGN KEY (organization_id, tag_id)
        REFERENCES crm_tags (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT crm_record_tags_entity
        CHECK (entity IN ('leads', 'deals', 'contacts', 'organizations'))
);

-- The tags of one record.
CREATE INDEX IF NOT EXISTS crm_record_tags_record_idx
    ON crm_record_tags (organization_id, entity, record_id);
-- The cascade of a tag.
CREATE INDEX IF NOT EXISTS crm_record_tags_tag_idx
    ON crm_record_tags (organization_id, tag_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_record_tags') AND relrowsecurity AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_record_tags ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_record_tags FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_record_tags_tenant_isolation ON crm_record_tags;
        CREATE POLICY crm_record_tags_tenant_isolation ON crm_record_tags
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_record_tags IS
    'CRX 6e (task 6132): one tag on one CRM record. Only gateway/routes/crm/tags.py '
    'writes it. crm_complete.md 12.';

COMMIT;

-- The tag that an import puts on each record that it adds or updates.
ALTER TABLE crm_import_runs ADD COLUMN IF NOT EXISTS tag_id UUID NULL;
