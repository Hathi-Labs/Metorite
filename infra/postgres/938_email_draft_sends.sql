-- ============================================================================
-- 935_email_draft_sends.sql — the claim of one send of a saved draft.
--
-- What: one new table, `email_draft_sends`. One row is one send of one draft
--       that runs now, or one whose end is not known. A send that ends, or
--       that fails with nothing sent, deletes its row.
-- Why:  `POST /email/drafts/send` held an open transaction through the mail
--       provider, and its guard against two sends was an advisory lock of
--       that transaction (task 5642). EM-T4a-4 slice 5 (task 599) closes the
--       session before the provider call, so the guard must be a stored row.
--       The crash rule stands in email_app_master_plan.md, "Slice 5".
-- Depends on: 130_org_access_control.sql (organization),
--             17_email_accounts.sql (email_accounts).
--
-- Expand only (R6): one new table. Old code names no new object.
-- Idempotent per infra/postgres/README.md.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security. The organization is a part of the key, because `draft_id` comes
-- from a request: a row of another tenant must never block a claim.
-- Roll back: there is none (R6). A row that is left behind only asks the
-- member to look in Sent first.
-- The number is taken at build time (R1), and checked again at merge.
-- Pinned by tests/unit/test_email_draft_send_no_session_r8.py.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS email_draft_sends (
    organization_id      UUID NOT NULL
                         REFERENCES organization (id) ON DELETE CASCADE
                         DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
    -- The local row of the draft. No foreign key: the sync deletes a draft row
    -- while its send runs, and the claim must stay.
    draft_id             UUID NOT NULL,
    account_id           UUID NOT NULL REFERENCES email_accounts (id) ON DELETE CASCADE,
    -- A new one for each send. A send that lost its claim sends nothing.
    token                UUID NOT NULL,
    -- checking: nothing went. sending: the provider call can run.
    -- unsure: the call ended with no clear answer. warned: the member was
    -- told to look in Sent.
    stage                TEXT NOT NULL DEFAULT 'checking',
    -- The provider draft that a native send tries. NULL for a new mail (IMAP).
    provider_message_id  TEXT NULL,
    stage_at             TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (organization_id, draft_id),
    CONSTRAINT email_draft_sends_stage CHECK (
        stage IN ('checking', 'sending', 'unsure', 'warned'))
);

-- The delete of a mailbox, and the sweep of its old claims.
CREATE INDEX IF NOT EXISTS email_draft_sends_account_idx
    ON email_draft_sends (account_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('email_draft_sends')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE email_draft_sends ENABLE ROW LEVEL SECURITY;
        ALTER TABLE email_draft_sends FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS email_draft_sends_tenant_isolation ON email_draft_sends;
        CREATE POLICY email_draft_sends_tenant_isolation ON email_draft_sends
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE email_draft_sends IS
    'The claim of one send of a saved draft. Only gateway/routes/email/'
    'automation/draft_claim.py writes it. email_app_master_plan.md, Slice 5.';

COMMIT;
