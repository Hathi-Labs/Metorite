-- ============================================================================
-- 936_crm_quote_numbers.sql — the number of the quotes of a deal
--   (WS-43 rung OI-6b-3, task 7495, epic 2732).
--
-- What: `crm_quote_numbers`, one row for each deal that had a first download of a
--   quote. `number` is the text that the customer sees, and `seq` is its place in the
--   series of the company.
-- Why:  two quotes of two deals both print "Version 1", so a buyer cannot name one.
--       Spec project-docs/specs/organization_identity.md §4a, OI-6b-3.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * ⚠️ No code deletes a row or changes one. The highest `seq` IS the counter, so a
--     delete lets a number come twice. A deal that goes for good leaves its row, and the
--     start over of the CRM keeps the table (`RESET_KEEPS`).
--   * So `deal_id` has no foreign key. The row holds the id of a deal and no personal data.
--   * All versions of the quotes of a deal have the one number.
--   * `number` holds the prefix of its day, so a new prefix changes no old quote.
--
-- Expand only (R6): one new table. Old code never reads it, and no table changes.
-- Idempotent: IF NOT EXISTS, and the RLS block only while FORCE is off. A second run
--   changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the deploy gives the app role its default privileges, as for 905.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_quote_numbers_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_quote_numbers (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The deal. No foreign key (see above).
    deal_id          UUID NOT NULL,
    seq              INT NOT NULL,
    number           TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_quote_numbers_pkey PRIMARY KEY (organization_id, deal_id),
    CONSTRAINT crm_quote_numbers_one_seq UNIQUE (organization_id, seq),
    CONSTRAINT crm_quote_numbers_one_number UNIQUE (organization_id, number),
    CONSTRAINT crm_quote_numbers_seq CHECK (seq >= 1),
    CONSTRAINT crm_quote_numbers_number CHECK (char_length(number) BETWEEN 4 AND 24)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_quote_numbers') AND relrowsecurity AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_quote_numbers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_quote_numbers FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_quote_numbers_tenant_isolation ON crm_quote_numbers;
        CREATE POLICY crm_quote_numbers_tenant_isolation ON crm_quote_numbers
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_quote_numbers IS
    'OI-6b-3 (task 7495): the number of the quotes of each deal. Only '
    'gateway/routes/crm/quotes.py writes it, and nothing deletes a row: the highest seq is '
    'the counter. organization_identity.md 4a.';

COMMIT;
