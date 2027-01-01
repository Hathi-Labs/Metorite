-- ============================================================================
-- 916_crm_quotes_issued_at.sql — the first download of a quote (CRX rung 10g-3,
--   task 7296, epic 2732).
--
-- What: `crm_quotes.issued_at`, the moment that a member first got the PDF of the
--       quote. NULL means that nobody did.
-- Why:  a printed version never changes and never gives its number again. With a time
--       here, a save and a delete of the quote are 409 `quote_issued`. Spec
--       project-docs/specs/crm_complete.md §16 10g.
--
-- Expand only (R6). The column is nullable and has no default, so the ADD does not
--   rewrite the table. Old code never reads it, and its INSERT leaves NULL.
-- Idempotent: IF NOT EXISTS. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT and no policy: the column has those of its table (905).
-- Depends on: 905_crm_quotes.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_quote_pdf_r8.py (R8, finds this file by CONTENT) and
--   tests/unit/test_order_nulls_last.py.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_quotes ADD COLUMN IF NOT EXISTS issued_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN crm_quotes.issued_at IS
    'CRX 10g-3 (task 7296): the first PDF of this quote. After it, the quote takes no '
    'change and no delete. Only gateway/routes/crm/quotes.py writes it.';
