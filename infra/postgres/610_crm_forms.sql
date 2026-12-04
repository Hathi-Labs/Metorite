-- ============================================================================
-- 610_crm_forms.sql — the form store of CRM-M10 (CRM-FORMS slice S2, task
-- 4936): the forms, their submissions and the source `form` on four CRM tables.
--
-- What:
--   1. `crm_forms`: one web form of an org. It holds the target (`lead` or
--      `deal`), the pipeline and stage, the fields, the owner rule, the
--      allowed origins, the thank-you answer, the limits and the state
--      (`draft`, `live`, `paused`, `closed`). A published form names its row
--      of `public_doors` (migration 607) and keeps its token in clear text.
--      The token is public. The door keeps only its hash. A delete is soft
--      (`deleted_at`).
--   2. `crm_form_submissions`: one post to a form. It holds the outcome, the
--      source tag, the utm keys, the page, the answers, the record that the
--      post made or found, and the hashed address. Slice S3 writes it. S2
--      makes the table and the read route only.
--   3. The `source` CHECK of `crm_companies`, `crm_contacts`, `crm_leads` and
--      `crm_deals` takes one more value, `form`.
-- Why:  WS CRM-FORMS slice S2 (task 4936, epic 4933). Spec
--       project-docs/specs/crm_conversational.md "CRM-M10. Forms" and its
--       "S2 build notes".
--
-- ── The tables ─────────────────────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 607. The generated phases carry both.
--   * `crm_forms.target` holds the shape of a target id only. The gateway
--     registry of form targets (`gateway/form_targets.py`) holds the list.
--   * The pipeline, the stage and `campaign_id` have no foreign key. A
--     deleted stage must not delete a form or block the delete (FX-9), and
--     CRM-M8 adds the campaign later. The gateway checks each id on a save.
--   * `door_id` references `public_doors (id)`. A draft has no door, and each
--     other state has one: CHECK `crm_forms_door`. A door row is never
--     deleted on its own (a close sets its state). ON DELETE NO ACTION keeps
--     it so, and still lets an org purge remove both rows in one statement.
--   * A submission names its form by `(organization_id, form_id)`, so it can
--     name a form of its own org only. A foreign key check skips RLS, and
--     this key closes that gap. ON DELETE NO ACTION keeps a form with
--     submissions (the form delete is soft), and still lets the cascade of an
--     org purge remove both tables in one statement. RESTRICT would check
--     before the cascade reaches the submissions.
--
-- ── The source CHECK (step 3) ─────────────────────────────────────────────
--
--   144 made each CHECK inline, so Postgres named it `<table>_source_check`.
--   A box that renamed `crm_organizations` can hold the old name. So the
--   file adds a new named CHECK `<table>_source_known` NOT VALID, validates
--   it, and then drops every other CHECK on the `source` column of the table.
--   The new set holds every old value, so each row passes.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables. No old code reads or writes them.
--   * Each NOT NULL column has a default or a value that the one writer
--     (`gateway/routes/crm/forms.py`) always gives.
--   * The CHECK widens. The old gateway never writes `form`.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, the
--   RLS block only while FORCE is off, the new CHECK only when it is absent,
--   and the drop only of a CHECK that is not the new one. A second run
--   changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ADD of a
--   NOT VALID CHECK holds its lock for a moment only. VALIDATE scans each
--   table under a lock that lets reads and writes go on.
-- Depends on: 130_org_access_control.sql (`organization`), 144_crm.sql (the
--   four tables), 607_public_doors.sql (`public_doors`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_forms.py, tests/unit/test_crm_forms_r8.py
--   (R8, finds this file by CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py, tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The forms ────────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_forms (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL
                        REFERENCES organization (id) ON DELETE CASCADE
                        DEFAULT current_setting('app.tenant_id', true)::uuid,
    name                TEXT NOT NULL,
    -- A target id of the gateway registry, such as `lead` or `deal`.
    target              TEXT NOT NULL DEFAULT 'lead',
    lead_pipeline_id    UUID NULL,
    deal_pipeline_id    UUID NULL,
    deal_stage_id       UUID NULL,
    -- [{key, label, type, required, placeholder, options, maps_to}]
    fields              JSONB NOT NULL DEFAULT '[]'::jsonb,
    -- {"kind":"member","email":...} or {"kind":"round_robin","emails":[...]}
    owner_rule          JSONB NOT NULL,
    -- The next member of a round robin. S3 moves it under FOR UPDATE.
    rr_cursor           INT NOT NULL DEFAULT 0,
    -- https origins with no path. Empty means any origin.
    allowed_origins     TEXT[] NOT NULL DEFAULT '{}',
    -- {"kind":"message","text":...} or {"kind":"redirect","url":...}
    thank_you           JSONB NOT NULL,
    show_marketing_box  BOOLEAN NOT NULL DEFAULT true,
    source_tags         TEXT[] NOT NULL DEFAULT '{}',
    daily_cap           INT NOT NULL DEFAULT 500,
    privacy_contact     TEXT NULL,
    -- CRM-M8 adds the campaigns. No foreign key until then (D246.1).
    campaign_id         UUID NULL,
    closes_at           TIMESTAMPTZ NULL,
    status              TEXT NOT NULL DEFAULT 'draft',
    version             INT NOT NULL DEFAULT 1,
    door_id             UUID NULL REFERENCES public_doors (id) ON DELETE NO ACTION,
    -- The door token in clear text. The token is public (CRM-M10 "The door").
    token               TEXT NULL,
    submissions_total   INT NOT NULL DEFAULT 0,
    created_by          TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ NULL,
    CONSTRAINT crm_forms_name CHECK (char_length(btrim(name)) BETWEEN 1 AND 80),
    CONSTRAINT crm_forms_target CHECK (target ~ '^[a-z][a-z0-9_]{0,39}$'),
    CONSTRAINT crm_forms_fields CHECK (jsonb_typeof(fields) = 'array'
                                       AND jsonb_array_length(fields) <= 60),
    CONSTRAINT crm_forms_owner_rule CHECK (owner_rule ->> 'kind' IN ('member', 'round_robin')),
    CONSTRAINT crm_forms_rr_cursor CHECK (rr_cursor >= 0),
    CONSTRAINT crm_forms_origins CHECK (cardinality(allowed_origins) <= 32),
    CONSTRAINT crm_forms_thank_you CHECK (thank_you ->> 'kind' IN ('message', 'redirect')),
    CONSTRAINT crm_forms_source_tags CHECK (cardinality(source_tags) <= 50),
    CONSTRAINT crm_forms_daily_cap CHECK (daily_cap BETWEEN 1 AND 10000),
    CONSTRAINT crm_forms_privacy_contact CHECK (privacy_contact IS NULL
                                                OR char_length(privacy_contact) <= 254),
    CONSTRAINT crm_forms_status CHECK (status IN ('draft', 'live', 'paused', 'closed')),
    CONSTRAINT crm_forms_version CHECK (version >= 1),
    CONSTRAINT crm_forms_door CHECK ((status = 'draft') = (door_id IS NULL)),
    CONSTRAINT crm_forms_token CHECK (token IS NULL OR token ~ '^[A-Za-z0-9_-]{43}$'),
    CONSTRAINT crm_forms_token_door CHECK (token IS NULL OR door_id IS NOT NULL),
    CONSTRAINT crm_forms_submissions_total CHECK (submissions_total >= 0),
    CONSTRAINT crm_forms_created_by CHECK (created_by = lower(created_by))
);

-- The target of the composite key of a submission.
CREATE UNIQUE INDEX IF NOT EXISTS crm_forms_org_id_key
    ON crm_forms (organization_id, id);

-- The list: the forms of an org that are not deleted, newest change first.
CREATE INDEX IF NOT EXISTS crm_forms_list_idx
    ON crm_forms (organization_id, updated_at DESC, id DESC)
    WHERE deleted_at IS NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_forms')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_forms ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_forms FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_forms_tenant_isolation ON crm_forms;
        CREATE POLICY crm_forms_tenant_isolation ON crm_forms
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_forms IS
    'CRM-FORMS S2 (task 4936): one web form of an org, a Lead or a Deal target. '
    'Only gateway/routes/crm/forms.py writes it. A delete is soft. '
    'crm_conversational.md CRM-M10.';

COMMIT;

-- ── 2. The submissions ──────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_form_submissions (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    form_id          UUID NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    outcome          TEXT NOT NULL,
    tag              TEXT NULL,
    utm              JSONB NULL,
    page_url         TEXT NULL,
    referrer         TEXT NULL,
    -- The answers by field key. Outside data (CRM-M10 "The form").
    answers          JSONB NOT NULL DEFAULT '{}'::jsonb,
    record_kind      TEXT NULL,
    record_id        UUID NULL,
    -- The hashed client address of acb_common.door_limiter, never the address.
    address_hash     TEXT NULL,
    CONSTRAINT crm_form_submissions_form
        FOREIGN KEY (organization_id, form_id)
        REFERENCES crm_forms (organization_id, id) ON DELETE NO ACTION,
    CONSTRAINT crm_form_submissions_outcome
        CHECK (outcome IN ('created', 'linked', 'duplicate', 'failed', 'needs_fix')),
    CONSTRAINT crm_form_submissions_tag CHECK (tag IS NULL OR tag ~ '^[a-z0-9][a-z0-9_-]{0,39}$'),
    CONSTRAINT crm_form_submissions_utm CHECK (utm IS NULL OR jsonb_typeof(utm) = 'object'),
    CONSTRAINT crm_form_submissions_page_url CHECK (page_url IS NULL
                                                    OR char_length(page_url) <= 2048),
    CONSTRAINT crm_form_submissions_referrer CHECK (referrer IS NULL
                                                    OR char_length(referrer) <= 2048),
    CONSTRAINT crm_form_submissions_answers CHECK (jsonb_typeof(answers) = 'object'),
    CONSTRAINT crm_form_submissions_record_kind CHECK (record_kind IS NULL
                                                       OR record_kind ~ '^[a-z][a-z0-9_]{0,39}$'),
    CONSTRAINT crm_form_submissions_record CHECK ((record_kind IS NULL) = (record_id IS NULL)),
    CONSTRAINT crm_form_submissions_address CHECK (address_hash IS NULL
                                                   OR char_length(address_hash) <= 128)
);

CREATE INDEX IF NOT EXISTS crm_form_submissions_form_idx
    ON crm_form_submissions (organization_id, form_id, created_at);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_form_submissions')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_form_submissions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_form_submissions FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_form_submissions_tenant_isolation ON crm_form_submissions;
        CREATE POLICY crm_form_submissions_tenant_isolation ON crm_form_submissions
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_form_submissions IS
    'CRM-FORMS S2 (task 4936): one post to a CRM form. S3 writes it. A form '
    'delete is soft, so the rows stay. crm_conversational.md CRM-M10.';

COMMIT;

-- ── 3. The source `form` on the four record tables ──────────────────────────

-- 3a. The new CHECK, NOT VALID: a short lock and no scan.
BEGIN;

DO $add$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['crm_companies', 'crm_contacts', 'crm_leads', 'crm_deals'] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
             WHERE conrelid = to_regclass(t) AND conname = t || '_source_known'
        ) THEN
            EXECUTE format(
                'ALTER TABLE %I ADD CONSTRAINT %I CHECK (source IN '
                '(''manual'', ''import'', ''email'', ''agent'', ''form'')) NOT VALID',
                t, t || '_source_known');
        END IF;
    END LOOP;
END
$add$;

COMMIT;

-- 3b. VALIDATE scans each table under SHARE UPDATE EXCLUSIVE, so reads and
-- writes go on. A second run of a valid CHECK does nothing.
ALTER TABLE crm_companies VALIDATE CONSTRAINT crm_companies_source_known;
ALTER TABLE crm_contacts  VALIDATE CONSTRAINT crm_contacts_source_known;
ALTER TABLE crm_leads     VALIDATE CONSTRAINT crm_leads_source_known;
ALTER TABLE crm_deals     VALIDATE CONSTRAINT crm_deals_source_known;

-- 3c. Drop each other CHECK on `source`: the inline CHECK of 144, by any name.
BEGIN;

DO $drop$
DECLARE
    t text;
    c record;
BEGIN
    FOREACH t IN ARRAY ARRAY['crm_companies', 'crm_contacts', 'crm_leads', 'crm_deals'] LOOP
        FOR c IN
            SELECT con.conname
              FROM pg_constraint con
              JOIN pg_attribute a
                ON a.attrelid = con.conrelid AND a.attname = 'source'
             WHERE con.conrelid = to_regclass(t)
               AND con.contype = 'c'
               AND con.conkey = ARRAY[a.attnum]
               AND con.conname <> t || '_source_known'
        LOOP
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', t, c.conname);
        END LOOP;
    END LOOP;
END
$drop$;

COMMIT;
