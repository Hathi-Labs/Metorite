-- ============================================================================
-- 713_crm_form_versions.sql — the draft and the old versions of a live form
-- (CRM-FORMS WF-3c, task 6092, epic 4933).
--
-- What: `crm_forms` gains `pending`, a nullable JSONB object. It holds the
--       changes of a live form that nobody published yet, by key of a form.
--       NULL is no change, and it is the value of each row of today.
--       `pending_base` holds the live value of each of those keys when it went
--       into the draft, so an Update never takes back a newer live change.
--       `pending_by` and `pending_at` are the last save of the draft.
--       One new table, `crm_form_versions`. One row holds each value of a form
--       at one Update. `number` counts from 1 in one form, and the gateway
--       keeps the newest 50. `changed` names the keys that differ from the
--       version before. `actor_email` is the member who pressed Update,
--       or NULL for the version that was live before an Update.
-- Why:  a person edits a live form in safety, presses Update, and can go back.
--       Spec project-docs/specs/crm_conversational.md "WF-3c build notes".
--
-- ── Safe by shape ──────────────────────────────────────────────────────────
--
--   The public door reads the live columns by name, and `pending` is not one of
--   them. No row of `crm_form_versions` holds a token, a door, an approval or a
--   value of a visitor.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   Four nullable columns with no default, and one new table. No old code reads
--   or writes either. No backfill, no rename and no drop.
--
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level security,
--   and one policy with USING and WITH CHECK, in the NULLIF form of 644. A
--   version names its form by `(organization_id, form_id)`, because a foreign
--   key check skips RLS. The generated phases carry the table.
-- The CRM start over keeps it (`core.RESET_KEEPS`), as it keeps the forms. An
--   org purge takes it. `actor_email` stays with the address, as
--   `crm_forms.created_by` and `crm_change_log.actor_email` do.
-- Idempotent: IF NOT EXISTS, the CHECK only when it is missing, and the RLS
--   block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ALTERs take
--   a short ACCESS EXCLUSIVE lock on `crm_forms`, which is small.
-- Depends on: 130 (`organization`) and 612 (`crm_forms` and its unique key).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_form_versions_r8.py (R8, finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py, tests/unit/test_crm_reset_r8.py,
--   tests/unit/test_org_purge_tenant.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_forms
    ADD COLUMN IF NOT EXISTS pending JSONB,
    ADD COLUMN IF NOT EXISTS pending_base JSONB,
    ADD COLUMN IF NOT EXISTS pending_by TEXT,
    ADD COLUMN IF NOT EXISTS pending_at TIMESTAMPTZ;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_forms')
           AND conname = 'crm_forms_pending'
    ) THEN
        ALTER TABLE crm_forms ADD CONSTRAINT crm_forms_pending CHECK (
            pending IS NULL
            OR (jsonb_typeof(pending) = 'object' AND octet_length(pending::text) <= 262144));
    END IF;
END
$check$;

COMMENT ON COLUMN crm_forms.pending IS
    'CRM-FORMS WF-3c (task 6092): the changes of a live form that wait for '
    'Update, or NULL. The public door never reads it. Only '
    'gateway/routes/crm/form_versions.py writes it.';

CREATE TABLE IF NOT EXISTS crm_form_versions (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    form_id          UUID NOT NULL,
    number           INTEGER NOT NULL,
    -- The keys of a form (`forms.FormIn`). No token and no visitor value.
    content          JSONB NOT NULL,
    -- The keys that differ from the version before, or NULL for the first one.
    changed          TEXT[] NULL,
    actor_email      TEXT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, form_id, number),
    CONSTRAINT crm_form_versions_form
        FOREIGN KEY (organization_id, form_id)
        REFERENCES crm_forms (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT crm_form_versions_number CHECK (number >= 1),
    CONSTRAINT crm_form_versions_content CHECK (
        jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 262144)
);

-- A database that ran an earlier build of this file has the table with no `changed`.
ALTER TABLE crm_form_versions ADD COLUMN IF NOT EXISTS changed TEXT[];

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_form_versions')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_form_versions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_form_versions FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_form_versions_tenant_isolation ON crm_form_versions;
        CREATE POLICY crm_form_versions_tenant_isolation ON crm_form_versions
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_form_versions IS
    'CRM-FORMS WF-3c (task 6092): the newest 50 versions of each live form. Only '
    'gateway/routes/crm/form_versions.py writes it. RLS covers the org.';

COMMIT;
