-- ============================================================================
-- 702_crm_form_pictures.sql — the pictures of landing pages (CRM-FORMS WF-4,
-- slice LP-3, task 5900, epic 4933).
--
-- What: one new table, `crm_form_pictures`. One row holds one picture as the
--       gateway wrote it again: a PNG or a JPEG of at most 184,320 bytes and
--       at most 1,280 pixels on a side. `sha256` is the hash of those bytes,
--       and an org holds each picture once. `name` is the name of the file
--       that a member uploaded, or NULL. Only a member of the org reads it. A
--       part of `crm_forms.landing` names a row by its id, and no foreign key
--       does.
-- Why:  a landing page shows pictures. The page draws each one as a `data:`
--       value, so a picture has no address of its own. Spec
--       project-docs/specs/crm_conversational.md "WF-4 build notes".
--
-- ── A row that nothing names ───────────────────────────────────────────────
--
--   A picture has no foreign key to a form, because a page is JSON and an
--   editor holds an id before the first save. An upload into a full shelf (100
--   pictures) removes each row that no form names and that is older than an
--   hour (`routes/crm/form_pictures.py`). An org purge removes the rest.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   One new table. No old code reads or writes it. No rename, no drop and no
--   change of an old column, CHECK or row.
--
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level security,
--   and one policy with USING and WITH CHECK, in the NULLIF form of 644. The
--   org of a new row comes from the DEFAULT, the bound tenant. The generated
--   phases carry the table.
-- The CRM start over keeps it (`core.RESET_KEEPS`), as it keeps the forms. No
--   column names a member, so the member purge never reads it.
-- Idempotent: CREATE TABLE IF NOT EXISTS, and the RLS block only while FORCE
--   is off. A second run changes nothing.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_form_pictures.py (finds this file by CONTENT),
--   tests/unit/test_crm_form_pictures_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_form_pictures (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The SHA-256 of `data`, in lower-case hex.
    sha256           TEXT NOT NULL,
    data             BYTEA NOT NULL,
    width            INTEGER NOT NULL,
    height           INTEGER NOT NULL,
    -- The name of the uploaded file, cleaned. Outside data: a label, no path.
    name             TEXT,
    -- The last upload of these bytes. The sweep spares a young row.
    uploaded_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_form_pictures_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT crm_form_pictures_size CHECK (octet_length(data) BETWEEN 1 AND 184320),
    CONSTRAINT crm_form_pictures_side CHECK (
        width BETWEEN 1 AND 1280 AND height BETWEEN 1 AND 1280),
    CONSTRAINT crm_form_pictures_name CHECK (char_length(name) BETWEEN 1 AND 120)
);

-- One row for the same bytes in one org, and the count of an org.
CREATE UNIQUE INDEX IF NOT EXISTS crm_form_pictures_bytes
    ON crm_form_pictures (organization_id, sha256);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_form_pictures')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_form_pictures ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_form_pictures FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_form_pictures_tenant_isolation ON crm_form_pictures;
        CREATE POLICY crm_form_pictures_tenant_isolation ON crm_form_pictures
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_form_pictures IS
    'The pictures of landing pages (CRM-FORMS WF-4 LP-3, task 5900). Only '
    'gateway/routes/crm/form_pictures.py writes it. RLS covers the org.';

COMMIT;
