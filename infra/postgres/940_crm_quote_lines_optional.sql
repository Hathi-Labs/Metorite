-- ============================================================================
-- 940_crm_quote_lines_optional.sql — an optional line of a quote (CRX rung 10j-1,
--   task 7561, epic 2732).
--
-- What: `crm_quote_lines.optional`. True: the product shows apart from the others, and it
--       is in no subtotal, no tax and no total.
-- Why:  a customer wants to see an extra and its price before they choose it. Spec
--       project-docs/specs/crm_complete.md §16 10j.
--
-- Expand only (R6). The default is a constant, so the ADD does not rewrite the table. Old
--   code never reads the column, and its INSERT takes false. ⚠️ Old code writes each line of
--   a quote again at a save, so it removes the mark. Only an organization on
--   CRM_QUOTES_ORGS can have one, so that flag stays off until the new code serves.
-- The rule of the column: a section and a note are never optional.
-- Idempotent: IF NOT EXISTS for the column together with its rule. A second run changes
--   nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT and no policy: the column has those of its table (905).
-- Depends on: 905_crm_quotes.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_quote_optional_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_quote_lines ADD COLUMN IF NOT EXISTS optional BOOLEAN NOT NULL DEFAULT false
    CONSTRAINT crm_quote_lines_optional CHECK (NOT optional OR kind = 'item');

COMMENT ON COLUMN crm_quote_lines.optional IS
    'CRX 10j-1 (task 7561): true for a product that the customer may add. It is in no sum of '
    'the quote. Only gateway/routes/crm/quotes.py writes it.';
