-- ============================================================================
-- 644_crm_form_mails.sql — the thank-you mail block of a form and its queue
-- (CRM-FORMS slice S13b, task 5349, CRM-M12).
--
-- What:
--   1. `crm_forms.confirmation_mail`: a nullable JSONB object. It holds the
--      mail block of one form: `enabled`, `subject`, `body`,
--      `mailbox_account_id`, and the approval keys `approved_by`,
--      `approved_at` and `approved_hash` (B1, B2). NULL means no mail.
--   2. `crm_form_mails`: one row for each submission that the queue looked
--      at. A row is `queued` for the send job of S13c, or `skipped` with a
--      reason and no address (suppressed, a cap, no email, no approval).
--      A queued row keeps the address, its hash, the mailbox and, after
--      S13c mints it, the id of its `mail_optout_links` row.
-- Why:  WS CRM-FORMS slice S13b (task 5349, epic 4933). Spec
--       project-docs/specs/crm_conversational.md "S13 build notes" B1 to B9
--       and CRM-M12. No code sends a mail in S13b.
--
-- ── The keys ───────────────────────────────────────────────────────────────
--
--   * The queue names its form by `(organization_id, form_id)` and its
--     submission by `(organization_id, submission_id)`, each ON DELETE NO
--     ACTION, on the pattern of 622. So a row can name a row of its own org
--     only, a form delete (soft) keeps it, and the cascade of an org purge
--     still removes all three tables in one statement.
--   * One row for each submission: the unique index on
--     `(organization_id, submission_id)`.
--   * `mailbox_account_id` and `optout_link_id` have no foreign key. A
--     deleted mailbox must not delete or block a queue row, because the job
--     fails such a row (B8). `mail_suppression.py` owns the link table.
--   * `address_hash` is `mail_suppression.address_hash` of the address. The
--     caps count it (B3). A skipped row keeps no address and no hash.
--
-- ── The CRM start over and the member purge ────────────────────────────────
--
--   * The start over keeps the table (`core.RESET_KEEPS`), as it keeps the
--     forms and the submissions that the rows name.
--   * No column names a member, so the member purge never reads it. The
--     job checks the mailbox owner again at send time (B1).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new nullable column with no default, and one new table. No old
--     code reads or writes them. The CHECK on the new column holds for each
--     old row, because each old value is NULL.
--   * The new table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 622, with NULLIF in USING and WITH CHECK.
--     The generated phases carry it.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, CREATE TABLE IF NOT EXISTS, CREATE
--   INDEX IF NOT EXISTS, each CHECK only when it is missing, and the RLS
--   block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ADD
--   COLUMN on `crm_forms` takes a short ACCESS EXCLUSIVE lock. The table is
--   small and dark, and the column has no default, so no row is written.
-- Depends on: 130_org_access_control.sql (`organization`), 612_crm_forms.sql
--   (`crm_forms`, `crm_form_submissions`), 622_crm_consents.sql (the unique
--   index on `crm_form_submissions (organization_id, id)`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_thank_you_queue.py (R8, finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py, tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The mail block of a form ────────────────────────────────────────────

BEGIN;

ALTER TABLE crm_forms ADD COLUMN IF NOT EXISTS confirmation_mail JSONB NULL;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_forms')
           AND conname = 'crm_forms_confirmation_mail'
    ) THEN
        ALTER TABLE crm_forms ADD CONSTRAINT crm_forms_confirmation_mail CHECK (
            confirmation_mail IS NULL OR jsonb_typeof(confirmation_mail) = 'object');
    END IF;
END
$check$;

COMMENT ON COLUMN crm_forms.confirmation_mail IS
    'CRM-FORMS S13b (task 5349): the thank-you mail block of the form, or NULL. '
    'Only gateway/routes/crm/forms.py writes it. crm_conversational.md S13 build '
    'notes B1 and B2.';

COMMIT;

-- ── 2. The queue ───────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_form_mails (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL
                        REFERENCES organization (id) ON DELETE CASCADE
                        DEFAULT current_setting('app.tenant_id', true)::uuid,
    form_id             UUID NOT NULL,
    submission_id       UUID NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- queued → sending → sent | failed | dropped (S13c). skipped is final.
    status              TEXT NOT NULL,
    -- Why a skipped row sends nothing. NULL for every other status.
    skip_reason         TEXT NULL,
    -- The mailbox of the form when the row was made (B1).
    mailbox_account_id  UUID NULL,
    -- The address, trimmed and in lower case. NULL on a skipped row.
    to_address          TEXT NULL,
    -- mail_suppression.address_hash of the address. NULL on a skipped row.
    address_hash        TEXT NULL,
    -- The mail_optout_links row of the mail. The job of S13c sets it.
    optout_link_id      UUID NULL,
    -- The send job of S13c uses these. S13b writes the defaults only.
    attempts            INTEGER NOT NULL DEFAULT 0,
    next_attempt_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    claimed_at          TIMESTAMPTZ NULL,
    sent_at             TIMESTAMPTZ NULL,
    error_code          TEXT NULL,
    CONSTRAINT crm_form_mails_form
        FOREIGN KEY (organization_id, form_id)
        REFERENCES crm_forms (organization_id, id) ON DELETE NO ACTION,
    CONSTRAINT crm_form_mails_submission
        FOREIGN KEY (organization_id, submission_id)
        REFERENCES crm_form_submissions (organization_id, id) ON DELETE NO ACTION,
    CONSTRAINT crm_form_mails_status
        CHECK (status IN ('queued', 'sending', 'sent', 'failed', 'dropped', 'skipped')),
    CONSTRAINT crm_form_mails_skip
        CHECK ((status = 'skipped') = (skip_reason IS NOT NULL)),
    CONSTRAINT crm_form_mails_skip_reason
        CHECK (skip_reason IS NULL OR skip_reason ~ '^[a-z][a-z0-9_]{0,39}$'),
    -- A row that may send holds its address, hash and mailbox. A skipped
    -- row holds no address.
    CONSTRAINT crm_form_mails_address
        CHECK ((status = 'skipped' AND to_address IS NULL AND address_hash IS NULL)
               OR (status <> 'skipped' AND to_address IS NOT NULL
                   AND address_hash IS NOT NULL AND mailbox_account_id IS NOT NULL)),
    CONSTRAINT crm_form_mails_to_address
        CHECK (to_address IS NULL OR char_length(to_address) <= 254),
    CONSTRAINT crm_form_mails_address_hash
        CHECK (address_hash IS NULL OR address_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT crm_form_mails_error_code
        CHECK (error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_]{0,39}$'),
    CONSTRAINT crm_form_mails_attempts CHECK (attempts >= 0)
);

-- One row for each submission.
CREATE UNIQUE INDEX IF NOT EXISTS crm_form_mails_submission_key
    ON crm_form_mails (organization_id, submission_id);

-- The caps of B3: an address in 24 hours, and a mailbox in a day.
CREATE INDEX IF NOT EXISTS crm_form_mails_address_idx
    ON crm_form_mails (organization_id, address_hash, created_at)
    WHERE status <> 'skipped';
CREATE INDEX IF NOT EXISTS crm_form_mails_mailbox_idx
    ON crm_form_mails (organization_id, mailbox_account_id, created_at)
    WHERE status <> 'skipped';

-- The claim of the send job (S13c).
CREATE INDEX IF NOT EXISTS crm_form_mails_due_idx
    ON crm_form_mails (organization_id, next_attempt_at)
    WHERE status = 'queued';

-- The rows of one form, for the notes of S13d.
CREATE INDEX IF NOT EXISTS crm_form_mails_form_idx
    ON crm_form_mails (organization_id, form_id, created_at);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_form_mails')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_form_mails ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_form_mails FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_form_mails_tenant_isolation ON crm_form_mails;
        CREATE POLICY crm_form_mails_tenant_isolation ON crm_form_mails
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_form_mails IS
    'CRM-FORMS S13b (task 5349): the thank-you mail queue of the web forms. One '
    'row for each stored submission that the queue looked at: queued, or skipped '
    'with a reason. Only gateway/routes/crm/form_mail.py runs SQL on it. The CRM '
    'start over keeps it. crm_conversational.md S13 build notes and CRM-M12.';

COMMIT;
