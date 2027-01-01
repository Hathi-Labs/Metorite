-- ============================================================================
-- 931_crm_quote_lines_gst_bp.sql — the GST rate of a line of a quote (CRX rung
--   10g-6a, task 7507, epic 2732).
--
-- What: `crm_quote_lines.gst_bp`, the GST rate of the product on the day that the line
--       took its price, in basis points: 18% is 1800. NULL is no rate on record, never 0.
-- Why:  a tax sum needs the rate of each line, and a quote keeps the values of its own
--       day. Spec project-docs/specs/crm_complete.md §16 10g.
--
-- Expand only (R6). The column is nullable and has no default, so the ADD does not
--   rewrite the table. Old code never reads it, and its INSERT leaves NULL. There is no
--   backfill: a customer can hold a page of an old quote with no rate.
-- The rule of the column covers the kind too: a section and a note have no rate.
-- Idempotent: IF NOT EXISTS for the column together with its rule. A second run changes
--   nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT and no policy: the column has those of its table (905).
-- Depends on: 905_crm_quotes.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_quotes_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_quote_lines ADD COLUMN IF NOT EXISTS gst_bp INT NULL
    CONSTRAINT crm_quote_lines_gst
        CHECK (gst_bp IS NULL OR (kind = 'item' AND gst_bp BETWEEN 0 AND 10000));

COMMENT ON COLUMN crm_quote_lines.gst_bp IS
    'CRX 10g-6a (task 7507): the GST rate of the product in basis points, a copy of its day. '
    'NULL: no rate is on record. The product had none, or the line is older than this '
    'column. Only gateway/routes/crm/quotes.py writes it.';
