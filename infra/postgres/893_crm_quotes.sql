-- ============================================================================
-- 893_crm_quotes.sql — the quotes of a deal (CRX rung 10g-1, task 7089, epic 2732).
--
-- What:
--   1. `crm_quotes`: one quote of one deal, with its version, its currency, its
--      two days and its two addresses.
--   2. `crm_quote_lines`: the lines of a quote: an item, a section or a note. An
--      item holds a copy of the product and of its price on the day that the
--      line came in.
-- Why:  a member makes a quote on a deal, and code works out each sum. Spec
--       project-docs/specs/crm_complete.md §16 10g.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and FORCE
--     RLS on the pattern of 740. The generated phase 4 carries each.
--   * A line names its quote by `(organization_id, quote_id)`. A foreign key
--     check skips RLS, so the key itself holds the tenant. `replaces_id` too.
--   * `crm_quotes.deal_id` has NO foreign key, as `crm_record_tags.record_id`
--     has none. The quotes of a deal in the Recycle bin stay, and a restore of the
--     deal brings them back. `quotes.forget` removes them with the deal.
--   * Money is a whole number of minor units (paise, cents). No column holds a
--     line sum, a subtotal, a tax or a total: `quote_money.py` works each one
--     out. No column holds a detail of the seller, because the copy of
--     production on a developer PC keeps these tables.
--   * An item with no price has NULL in the three price columns, and never 0.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables. No old code reads them, and no table changes.
--
-- Idempotent: IF NOT EXISTS, and the RLS block only while FORCE is off. A second
--   run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 740.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_quotes_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_quotes (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    -- The deal. No foreign key (see above).
    deal_id          UUID NOT NULL,
    -- The key of the create. The same key again gives the same quote.
    idem_key         UUID NOT NULL,
    -- 1, 2, 3 in one deal.
    version          INT NOT NULL,
    -- The quote that this version takes the place of (10g-5).
    replaces_id      UUID NULL,
    -- One currency for the whole quote. It never changes.
    currency         TEXT NOT NULL,
    quote_date       DATE NOT NULL,
    valid_until      DATE NULL,
    -- {name, address, state_code, pin, gstin}, each a text.
    bill_to          JSONB NOT NULL DEFAULT '{}'::jsonb,
    ship_to          JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by       TEXT NOT NULL,
    updated_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_quotes_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT crm_quotes_one_idem UNIQUE (organization_id, idem_key),
    CONSTRAINT crm_quotes_one_version UNIQUE (organization_id, deal_id, version),
    CONSTRAINT crm_quotes_replaces FOREIGN KEY (organization_id, replaces_id)
        REFERENCES crm_quotes (organization_id, id) ON DELETE SET NULL (replaces_id),
    CONSTRAINT crm_quotes_version CHECK (version >= 1),
    CONSTRAINT crm_quotes_replaces_other CHECK (replaces_id IS DISTINCT FROM id),
    CONSTRAINT crm_quotes_currency CHECK (currency IN ('INR', 'USD', 'EUR', 'GBP', 'AED')),
    CONSTRAINT crm_quotes_days CHECK (valid_until IS NULL OR valid_until >= quote_date),
    CONSTRAINT crm_quotes_bill_to
        CHECK (jsonb_typeof(bill_to) = 'object' AND octet_length(bill_to::text) <= 8192),
    CONSTRAINT crm_quotes_ship_to
        CHECK (jsonb_typeof(ship_to) = 'object' AND octet_length(ship_to::text) <= 8192),
    CONSTRAINT crm_quotes_created_by CHECK (char_length(created_by) BETWEEN 1 AND 320),
    CONSTRAINT crm_quotes_updated_by CHECK (char_length(updated_by) BETWEEN 1 AND 320)
);

-- The delete of a quote clears `replaces_id`, so it reads by this key.
CREATE INDEX IF NOT EXISTS crm_quotes_replaces_idx
    ON crm_quotes (organization_id, replaces_id) WHERE replaces_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_quotes') AND relrowsecurity AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_quotes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_quotes FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_quotes_tenant_isolation ON crm_quotes;
        CREATE POLICY crm_quotes_tenant_isolation ON crm_quotes
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_quotes IS
    'CRX 10g-1 (task 7089): the quotes of the CRM deals. Only '
    'gateway/routes/crm/quotes.py writes it. crm_complete.md 16.';

COMMIT;

BEGIN;

CREATE TABLE IF NOT EXISTS crm_quote_lines (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    quote_id         UUID NOT NULL,
    -- The order of the lines: 0, 1, 2.
    position         INT NOT NULL,
    kind             TEXT NOT NULL,
    -- The product, a Studio record of the package `crm`, and a copy of it.
    product_id       UUID NULL,
    sku              TEXT NULL,
    name             TEXT NULL,
    hsn_sac          TEXT NULL,
    unit             TEXT NULL,
    -- The words of a section or a note.
    text             TEXT NULL,
    qty              NUMERIC(12, 3) NULL,
    -- The price of one unit in minor units, the price record that it came
    -- from, and the day that the server read it. All three, or none.
    price_minor      BIGINT NULL,
    price_id         UUID NULL,
    price_day        DATE NULL,
    -- 750 is 7.5%.
    discount_bp      INT NOT NULL DEFAULT 0,
    CONSTRAINT crm_quote_lines_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT crm_quote_lines_one_place UNIQUE (organization_id, quote_id, position),
    CONSTRAINT crm_quote_lines_quote FOREIGN KEY (organization_id, quote_id)
        REFERENCES crm_quotes (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT crm_quote_lines_kind CHECK (kind IN ('item', 'section', 'note')),
    CONSTRAINT crm_quote_lines_position CHECK (position BETWEEN 0 AND 99),
    CONSTRAINT crm_quote_lines_qty CHECK (qty > 0),
    CONSTRAINT crm_quote_lines_price
        CHECK (price_minor >= 0 AND price_minor < 100000000000000),
    CONSTRAINT crm_quote_lines_price_whole CHECK (
        (price_minor IS NULL) = (price_id IS NULL)
        AND (price_minor IS NULL) = (price_day IS NULL)),
    CONSTRAINT crm_quote_lines_discount CHECK (discount_bp BETWEEN 0 AND 10000),
    CONSTRAINT crm_quote_lines_text CHECK (char_length(text) BETWEEN 1 AND 1000),
    CONSTRAINT crm_quote_lines_item CHECK (
        kind <> 'item'
        OR (product_id IS NOT NULL AND name IS NOT NULL AND qty IS NOT NULL)),
    CONSTRAINT crm_quote_lines_words CHECK (
        kind = 'item'
        OR (text IS NOT NULL AND product_id IS NULL AND sku IS NULL AND name IS NULL
            AND hsn_sac IS NULL AND unit IS NULL AND qty IS NULL
            AND price_minor IS NULL AND discount_bp = 0))
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_quote_lines') AND relrowsecurity AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_quote_lines ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_quote_lines FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_quote_lines_tenant_isolation ON crm_quote_lines;
        CREATE POLICY crm_quote_lines_tenant_isolation ON crm_quote_lines
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_quote_lines IS
    'CRX 10g-1 (task 7089): the lines of a quote. Only '
    'gateway/routes/crm/quotes.py writes it. crm_complete.md 16.';

COMMIT;
