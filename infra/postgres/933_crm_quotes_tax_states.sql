-- ============================================================================
-- 933_crm_quotes_tax_states.sql — what the tax of a quote needs beside its lines
--   (CRX rung 10g-6c, task 7509, epic 2732).
--
-- What, on `crm_quotes`:
--   1. `tax_seller_state`: the state of the GSTIN that sells, on the day of the write.
--   2. `tax_place_state`: the place of supply of that write.
--   3. `tax_off`: a member turned the tax sum of this quote off.
--   4. `tax_at`: the `updated_at` of the write that worked the two states out.
-- Why:  the tax settings are live, and a later change must not alter the tax of a quote
--       that a customer holds. Spec project-docs/specs/crm_complete.md §16 10g.
--
-- ⚠️ The two states count only while `tax_at = updated_at`. Code that does not know these
--   columns can save a new address. Its save moves `updated_at` alone, so the old place
--   of supply then gives no sum. NULL: no state is on record, and the quote has no sum.
-- No column holds a tax, a total or the GSTIN that sells. `quote_tax.py` works the sums
--   out, and the copy of production on a developer PC keeps this table.
--
-- Expand only (R6). Three columns are nullable with no default, and `tax_off` has a
--   constant default, so no ADD rewrites the table. Old code never reads them. There is
--   no backfill: a customer can hold a page of an old quote with no tax.
-- Idempotent: IF NOT EXISTS for each column together with its rule. A second run changes
--   nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT and no policy: the columns have those of their table (905).
-- Depends on: 905_crm_quotes.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_quote_tax_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_quotes
    ADD COLUMN IF NOT EXISTS tax_seller_state TEXT NULL
        CONSTRAINT crm_quotes_tax_seller CHECK (tax_seller_state ~ '^[A-Z]{2}$'),
    ADD COLUMN IF NOT EXISTS tax_place_state TEXT NULL
        CONSTRAINT crm_quotes_tax_place CHECK (tax_place_state ~ '^[A-Z]{2}$'),
    ADD COLUMN IF NOT EXISTS tax_off BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS tax_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN crm_quotes.tax_seller_state IS
    'CRX 10g-6c (task 7509): the state of the GSTIN that sells, at the write of tax_at. NULL: '
    'GST was off, or the details were not readable. Only gateway/routes/crm/quotes.py writes it.';
COMMENT ON COLUMN crm_quotes.tax_place_state IS
    'CRX 10g-6c (task 7509): the place of supply, at the write of tax_at. NULL: the quote did '
    'not settle it.';
COMMENT ON COLUMN crm_quotes.tax_off IS
    'CRX 10g-6c (task 7509): a member turned the tax sum of this quote off.';
COMMENT ON COLUMN crm_quotes.tax_at IS
    'CRX 10g-6c (task 7509): the updated_at of the write that worked the two states out. '
    'Another value than updated_at: the states are old, and the quote has no tax sum.';
