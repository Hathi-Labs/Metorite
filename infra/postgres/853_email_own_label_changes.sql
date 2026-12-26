-- ============================================================================
-- 853_email_own_label_changes.sql - the label changes that Metorite made
-- (WS-17, Metorite task 6680, slice S1)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §6.6.1 · R1 · R5 · R6.
--
-- R1: main held 850 on 2026-12-26, and open branches hold 849 to 861.
--   Check the number again at merge (scripts/premerge.sh).
--
-- Why: the label learner compares our copy of a mail with the read of a sync.
--   A label change of Metorite can look like an act of the member there. The
--   learner then stores a pattern, and a rule stops for a sender.
--
-- What: one table, `email_own_label_changes`. One row is one open note: "we
--   added this label to this mail", or "we removed it". `label` is in lower
--   case, as the learner compares names. The sync that shows the change
--   deletes the row, so the table holds the open changes only.
--
--   The key holds the direction, because a mail can have both notes of one
--   label. `account_id` has no foreign key. A write of a note holds the row of
--   its mail, and a key would then lock the row of the mailbox too. The mail
--   cascades from the mailbox, and the note from the mail.
--
--   The index serves two reads: the open notes of a mailbox, oldest first, and
--   the delete of an organization.
--
-- Who writes it: only `gateway/routes/email/automation/own_labels.py`, and
--   only with `EMAIL_OWN_LABEL_ORGS` on.
--
-- R6, expand only: a new table that no old code names. No backfill. A second
--   run changes nothing.
--
-- Tenancy (R5): `organization_id` comes from the bound tenant, with FORCE row
--   level security.
--
-- Never wait for the lock: the foreign key takes SHARE ROW EXCLUSIVE on
--   `email_messages` for a moment, and each sync writes that table. So the
--   file sets `lock_timeout` first. On a lock timeout the runner tries the
--   whole file again.
--
-- Pinned by: tests/unit/test_email_own_labels_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS email_own_label_changes (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    account_id       UUID NOT NULL,
    message_id       UUID NOT NULL
                     REFERENCES email_messages (id) ON DELETE CASCADE,
    label            TEXT NOT NULL,
    removed          BOOLEAN NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (message_id, label, removed)
);

CREATE INDEX IF NOT EXISTS idx_email_own_label_changes_account
    ON email_own_label_changes (organization_id, account_id, created_at);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('email_own_label_changes')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE email_own_label_changes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE email_own_label_changes FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS email_own_label_changes_tenant_isolation ON email_own_label_changes;
        CREATE POLICY email_own_label_changes_tenant_isolation ON email_own_label_changes
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE email_own_label_changes IS
    'Task 6680: a label change of Metorite that no sync showed yet. Only '
    'automation/own_labels.py writes it. email_app_master_plan.md §6.6.1.';

COMMIT;
