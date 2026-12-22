-- ============================================================================
-- 797_email_thread_counterparts.sql — the customer of a mail thread
-- (WS-MIQ MIQ-9a, task 5663).
--
-- What:
--   * `email_thread_counterparts`: one row for each thread of a mailbox. It
--     names the outside party of the thread, and the CRM company when the
--     graph gives one.
-- Why:  project-docs/specs/mail_intelligence.md §6.2. Mail linked to people
--       only, so no read could sum the facts of one customer.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * `counterpart_company_id` is the graph node `company:<id>`, a pointer.
--     No `kb_entities` row is made for it (KG-31b).
--   * A delete of the company sets the pointer to NULL, and the next pass
--     resolves the thread again. So no CHECK ties `outcome` to a company: a
--     delete or a merge in the CRM would then fail.
--   * `counterpart_key` is a domain, or a full address on a free-mail host.
--     It is NULL for an internal thread.
--   * `basis_message_id` is the mail that named the counterpart. It cascades,
--     so a removal of older mail takes the row (R-MIQ-3). A disconnect, a
--     member purge and a purge of the mailbox take it through `account_id`.
--   * The table has no retention of its own. It lives with the mail.
--   * `stored_bytes` does not count it. It counts stored text, and this table
--     holds ids, one word and one key.
--   * A row comes from the mail of ONE mailbox (R-MIQ-2). Row level security
--     binds the organization only. The mailbox check is in the gateway
--     (`mailbox_predicate`), as for each `email_*` table.
--   * `gateway/routes/email/automation/thread_counterparts.py` is the one
--     writer.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it.
--   * The foreign keys take a short lock on `organization`, `email_accounts`,
--     `email_messages` and `crm_companies`. The new table is empty, so no
--     check scans a row. The file sets lock_timeout first, and the runner
--     tries the whole file again on a lock timeout.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Grants: none, as in 796. The default privileges of the schema give the app
--   role its rights on a new table.
-- Depends on: 17 (`email_accounts`, `email_messages`), 130 (`organization`),
--   144 (`crm_companies`).
-- The number was booked at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_mail_counterpart_link_r8.py (R8),
--   tests/unit/test_mail_intel_privacy_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_admin_member_purge.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS email_thread_counterparts (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id         UUID NOT NULL
                            REFERENCES organization (id) ON DELETE CASCADE
                            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
    account_id              UUID NOT NULL REFERENCES email_accounts (id) ON DELETE CASCADE,
    -- `thread_id` of the mail, or the id of a mail with no thread.
    thread_key              TEXT NOT NULL,
    basis_message_id        UUID NOT NULL REFERENCES email_messages (id) ON DELETE CASCADE,
    counterpart_company_id  UUID REFERENCES crm_companies (id) ON DELETE SET NULL,
    counterpart_key         TEXT,
    -- How the resolve ended. The first three named a company.
    outcome                 TEXT NOT NULL,
    -- The time of the last change of the row, not of the last pass.
    resolved_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT email_thread_counterparts_outcome
        CHECK (outcome IN ('contact', 'domain', 'connection', 'ambiguous', 'none', 'internal'))
);

-- One row for each thread. The job upserts on it, and a read finds the row by
-- it. It also serves the cascade of a mailbox.
CREATE UNIQUE INDEX IF NOT EXISTS uq_email_thread_counterparts_thread
    ON email_thread_counterparts (account_id, thread_key);

-- The cascade of a message.
CREATE INDEX IF NOT EXISTS idx_email_thread_counterparts_basis
    ON email_thread_counterparts (basis_message_id);

-- The threads of one customer, and the delete of a company.
CREATE INDEX IF NOT EXISTS idx_email_thread_counterparts_company
    ON email_thread_counterparts (counterpart_company_id, account_id)
    WHERE counterpart_company_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('email_thread_counterparts')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE email_thread_counterparts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE email_thread_counterparts FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS email_thread_counterparts_tenant_isolation
            ON email_thread_counterparts;
        CREATE POLICY email_thread_counterparts_tenant_isolation ON email_thread_counterparts
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE email_thread_counterparts IS
    'MIQ-9a (task 5663): the outside party of one mail thread, and its CRM '
    'company when the graph gives one. Private to the readers of the mailbox. '
    'Only gateway/routes/email/automation/thread_counterparts.py writes it. '
    'mail_intelligence.md §6.2.';

COMMIT;
