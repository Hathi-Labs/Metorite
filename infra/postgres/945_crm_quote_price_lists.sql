-- ============================================================================
-- 945_crm_quote_price_lists.sql — a company has a price list, and a quote line says which
--   one gave its price (CRX rung 10k-2, task 7582, epic 2732).
--
-- What: `crm_companies.price_list_id`, and on `crm_quote_lines` the list, its name, and the
--       range of quantities in which the price holds.
-- Why:  a dealer pays another price, and a big order gets a better one. Spec
--       project-docs/specs/crm_complete.md §16 "The slices of 10k".
--
-- Expand only (R6). Each column is nullable with no default, so no ADD rewrites a table. Old
--   code never reads them. ⚠️ Old code writes each line of a quote again at a save, so it
--   drops the range and keeps the price. Only an organization on CRM_PRICE_LISTS_ORGS can
--   have one, so that flag stays off until the new code serves.
-- The rule of the line: a name and an id of a list come together, and only with a price and a
--   range. A range starts at 0 or later, and it ends above its start.
-- `price_list_id` names a Studio record, as `price_id` and `product_id` do, so it has no
--   foreign key. No route deletes a list.
-- Idempotent: IF NOT EXISTS for each column together with its rule. A second run changes
--   nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT and no policy: each column has those of its table.
-- Depends on: 905_crm_quotes.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_quote_lists_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS price_list_id UUID NULL;

COMMENT ON COLUMN crm_companies.price_list_id IS
    'CRX 10k-2 (task 7582): the price list of the company, a Studio record of the object '
    'price_list. NULL is the standard price. Only an admin writes it, in '
    'gateway/routes/crm/price_lists.py.';

ALTER TABLE crm_quote_lines
    ADD COLUMN IF NOT EXISTS price_from_qty NUMERIC(12, 3) NULL
        CONSTRAINT crm_quote_lines_from_qty CHECK (
            price_from_qty IS NULL OR (price_from_qty >= 0 AND kind = 'item')),
    ADD COLUMN IF NOT EXISTS price_to_qty NUMERIC(12, 3) NULL
        CONSTRAINT crm_quote_lines_to_qty CHECK (
            price_to_qty IS NULL
            OR (price_from_qty IS NOT NULL AND price_to_qty > price_from_qty)),
    ADD COLUMN IF NOT EXISTS price_list_id UUID NULL,
    ADD COLUMN IF NOT EXISTS price_list TEXT NULL
        CONSTRAINT crm_quote_lines_price_list CHECK (
            (price_list IS NULL) = (price_list_id IS NULL)
            AND (price_list IS NULL OR (
                price_minor IS NOT NULL AND price_from_qty IS NOT NULL
                AND char_length(price_list) BETWEEN 1 AND 200)));

COMMENT ON COLUMN crm_quote_lines.price_from_qty IS
    'CRX 10k-2 (task 7582): the price holds from this quantity, and below price_to_qty. NULL: '
    'the company had no price list, and each quantity keeps the price.';
COMMENT ON COLUMN crm_quote_lines.price_list IS
    'CRX 10k-2 (task 7582): the name of the list that gave the price, on the day of it. NULL '
    'with a range: the standard price, because the list has no price for this quantity. No '
    'page for a customer prints it.';
