-- ============================================================================
-- 943_crm_quote_templates.sql — the quote templates of a company (CRX rung 10j-4,
-- task 7564, epic 2732).
--
-- What: `crm_quote_templates`: a name, the lines of a quote, its days and its own words.
-- Why:  most quotes of a company repeat the same lines and terms. Spec
--       project-docs/specs/crm_complete.md §16, "The slices of 10j".
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS, on the
--     pattern of 905. The generated phase 4 carries it.
--   * `lines` is one value, because nobody reads one line of a template alone. A line has
--     {kind, text} or {kind, product_id, sku, name, qty, discount_bp, optional}.
--   * ⚠️ It holds no price, tax rate, HSN code, unit, currency or address. A quote from a
--     template reads each of them from the product on that day.
--   * A quote has no link to its template. So no change here changes a quote.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads it, and no table changes.
--
-- Idempotent: IF NOT EXISTS, and the RLS block only while FORCE is off.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 905.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_quote_templates_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_quote_templates (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    name             TEXT NOT NULL,
    -- `import_plan.fold` of the name: two names that differ by case are one.
    name_fold        TEXT NOT NULL,
    -- The days that a quote from it stays valid. 0 ends it on its own date. NULL takes the days of the company.
    validity_days    INT NULL,
    -- {payment_terms, delivery_terms, warranty}, as `crm_quotes.terms`.
    terms            JSONB NULL,
    lines            JSONB NOT NULL,
    created_by       TEXT NOT NULL,
    updated_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_quote_templates_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT crm_quote_templates_one_name UNIQUE (organization_id, name_fold),
    CONSTRAINT crm_quote_templates_name CHECK (char_length(name) BETWEEN 1 AND 80),
    CONSTRAINT crm_quote_templates_fold CHECK (char_length(name_fold) BETWEEN 1 AND 400),
    CONSTRAINT crm_quote_templates_days CHECK (validity_days BETWEEN 0 AND 365),
    CONSTRAINT crm_quote_templates_terms CHECK (
        jsonb_typeof(terms) = 'object' AND octet_length(terms::text) <= 16384),
    CONSTRAINT crm_quote_templates_lines CHECK (
        jsonb_typeof(lines) = 'array' AND octet_length(lines::text) <= 524288),
    CONSTRAINT crm_quote_templates_created_by CHECK (char_length(created_by) BETWEEN 1 AND 320),
    CONSTRAINT crm_quote_templates_updated_by CHECK (char_length(updated_by) BETWEEN 1 AND 320)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_quote_templates') AND relrowsecurity AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_quote_templates ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_quote_templates FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_quote_templates_tenant_isolation ON crm_quote_templates;
        CREATE POLICY crm_quote_templates_tenant_isolation ON crm_quote_templates
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_quote_templates IS
    'CRX 10j-4 (task 7564): the quote templates of a company. Only '
    'gateway/routes/crm/quote_templates.py writes it. crm_complete.md 16.';

COMMIT;
