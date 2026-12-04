-- ============================================================================
-- 614_crm_consents.sql — the consent record of a web form (CRM-FORMS slice S4,
-- task 1439, CRM-M11 items 1, 2 and 6).
--
-- What:
--   1. A unique index on `crm_form_submissions (organization_id, id)`, the
--      target of the composite key of a consent row.
--   2. `crm_consents`: one consent fact of one stored submission. Each
--      stored submission gets one `enquiry_notice` row. A valid tick of the
--      marketing box adds one `marketing_email` row. A row holds the wording
--      version and the text that the server rendered, never a value of the
--      client.
-- Why:  WS CRM-FORMS slice S4 (task 1439, epic 4933). Spec
--       project-docs/specs/crm_conversational.md "S4 build notes" and CRM-M11.
--
-- ── The table ──────────────────────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 612, with NULLIF in USING and WITH CHECK. The generated
--     phases carry it.
--   * Append only (B2). Only gateway/routes/crm/public_form.py inserts a row.
--     No code updates one. Only the cascade of an org purge deletes one (and
--     later UX-7, task 5017). The fence is a static scan and an R8 test. No
--     trigger.
--   * The submission key is `(organization_id, submission_id)` and the form
--     key is `(organization_id, form_id)`, so a row names a submission and a
--     form of its own org only. A foreign key check skips RLS, and these keys
--     close that gap. ON DELETE NO ACTION keeps the consent rows of a
--     submission. NO ACTION checks at the end of the statement, so the
--     cascade of an org purge still removes the three tables in one
--     statement.
--   * `record_kind` and `record_id` have no foreign key. A record delete and
--     the CRM start over must not touch a consent row (B8).
--   * `confirmed_at` stays NULL in S4. A tick is a record, not a permission
--     to send (B7). S13 or a double opt-in owns it.
--   * No `address_hash`, and no column with the name of a member column, so
--     the member purge never reads this table as a member's data.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table and one new index. No old code reads or writes them.
--   * The unique index on `crm_form_submissions` adds no rule that a row can
--     break, because `id` is the primary key.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE UNIQUE INDEX IF NOT EXISTS,
--   and the RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The index on
--   `crm_form_submissions` takes a SHARE lock for a short build, because the
--   table is new and small (S3 writes it, dark).
-- Depends on: 130_org_access_control.sql (`organization`), 612_crm_forms.sql
--   (`crm_forms`, `crm_form_submissions`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_consent.py, tests/unit/test_crm_consent_r8.py
--   (R8, finds this file by CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py, tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The target of the submission key ────────────────────────────────────

BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS crm_form_submissions_org_id_key
    ON crm_form_submissions (organization_id, id);

COMMIT;

-- ── 2. The consents ────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_consents (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    form_id          UUID NOT NULL,
    submission_id    UUID NOT NULL,
    purpose          TEXT NOT NULL,
    -- The version of the wording module, such as `v1`.
    wording_version  TEXT NOT NULL,
    -- The text that the server rendered for this purpose, as the visitor saw it.
    wording_text     TEXT NOT NULL,
    -- The address of the post, in lower case, or NULL.
    email            TEXT NULL,
    -- The dedupe key of the phone (the last 10 digits), or NULL.
    phone_key        TEXT NULL,
    -- The record that the post made or found. No foreign key (B8).
    record_kind      TEXT NULL,
    record_id        UUID NULL,
    -- NULL in S4. A NULL is never a permission to send (B7).
    confirmed_at     TIMESTAMPTZ NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_consents_submission
        FOREIGN KEY (organization_id, submission_id)
        REFERENCES crm_form_submissions (organization_id, id) ON DELETE NO ACTION,
    CONSTRAINT crm_consents_form
        FOREIGN KEY (organization_id, form_id)
        REFERENCES crm_forms (organization_id, id) ON DELETE NO ACTION,
    CONSTRAINT crm_consents_purpose
        CHECK (purpose IN ('enquiry_notice', 'marketing_email')),
    CONSTRAINT crm_consents_wording_version
        CHECK (wording_version ~ '^v[0-9]{1,3}$'),
    CONSTRAINT crm_consents_wording_text
        CHECK (char_length(wording_text) BETWEEN 1 AND 2000),
    CONSTRAINT crm_consents_email
        CHECK (email IS NULL OR (email = lower(email) AND char_length(email) <= 254)),
    CONSTRAINT crm_consents_marketing_email
        CHECK (purpose <> 'marketing_email' OR email IS NOT NULL),
    CONSTRAINT crm_consents_phone_key
        CHECK (phone_key IS NULL OR phone_key ~ '^[0-9]{1,15}$'),
    CONSTRAINT crm_consents_record_kind
        CHECK (record_kind IS NULL OR record_kind ~ '^[a-z][a-z0-9_]{0,39}$'),
    CONSTRAINT crm_consents_record
        CHECK ((record_kind IS NULL) = (record_id IS NULL))
);

-- One row of each purpose for each submission.
CREATE UNIQUE INDEX IF NOT EXISTS crm_consents_submission_purpose_key
    ON crm_consents (organization_id, submission_id, purpose);

-- The read of a person by address (UX-7 and S13).
CREATE INDEX IF NOT EXISTS crm_consents_email_idx
    ON crm_consents (organization_id, email)
    WHERE email IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_consents')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_consents ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_consents FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_consents_tenant_isolation ON crm_consents;
        CREATE POLICY crm_consents_tenant_isolation ON crm_consents
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_consents IS
    'CRM-FORMS S4 (task 1439): one consent fact of one form submission. Append '
    'only: only gateway/routes/crm/public_form.py inserts. confirmed_at NULL is '
    'never a permission to send. crm_conversational.md S4 build notes, CRM-M11.';

COMMIT;
