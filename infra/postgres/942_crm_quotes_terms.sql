-- ============================================================================
-- 942_crm_quotes_terms.sql — the own words of one quote (CRX rung 10j-3, task 7563,
--   epic 2732).
--
-- What: `crm_quotes.terms`, an object with `payment_terms`, `delivery_terms` and `warranty`.
--       NULL, and an empty key, mean the words of the company details.
-- Why:  one customer gets other payment terms than the usual ones, and a template of 10j-4
--       holds words too. Spec project-docs/specs/crm_complete.md §16 10j.
--
-- Expand only (R6). The column is nullable with no default, so the ADD rewrites nothing. Old
--   code never reads it, and its UPDATE leaves it alone. A page and a next version of old
--   code have the words of the company, so `CRM_QUOTES_ORGS` stays off until the new code serves.
-- The rule of the column: an object of 16 KB at most. quotes.py checks each key and its length.
--   ⚠️ It has no key for a bank detail. That stays in the company details, for admins only.
-- Idempotent: IF NOT EXISTS for the column together with its rule. A second run changes
--   nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT and no policy: the column has those of its table (905).
-- Depends on: 905_crm_quotes.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_quote_terms_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_quotes ADD COLUMN IF NOT EXISTS terms JSONB
    CONSTRAINT crm_quotes_terms CHECK (
        terms IS NULL OR (jsonb_typeof(terms) = 'object' AND octet_length(terms::text) <= 16384));

COMMENT ON COLUMN crm_quotes.terms IS
    'CRX 10j-3 (task 7563): the payment, delivery and warranty words of this quote. NULL or an '
    'empty key: the words of the company. Only gateway/routes/crm/quotes.py writes it.';
