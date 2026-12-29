-- 057 — how well each module works for a customer, in totals.
--
-- Spec: `project-docs/specs/operator_usage_analytics.md` section 4.4 (USG-6, task
-- 7054, D279).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `usage_health_day`: a count of a customer for an India day and a closed key.
-- * `usage_health_report`: the kinds that the box could count on that day. So a kind
--   that nobody measured and a kind with 0 are not the same.
--
-- 🔴 No row holds a person: no id, no address, no name and no text of a customer.
-- `makers` is how many people are behind a count, so that the read can hide a small
-- day. Both tables go with the purge of the customer, and after 13 months.
--
-- ⚠️ `organization_id` has no foreign key, for the reason in migration 051: an INSERT
-- with one stops the AI calls of the customer. `customer_console/usage_health.py` is
-- the one writer, under `usage_days.lock_use`, and its sweep finds a row with no
-- customer.
--
-- R6: expand only, two new tables. Each deploy replays each file, so each statement
-- is IF NOT EXISTS. R1: 056 belongs to another open branch. Check again at merge.
--
-- Fence (R7): `tests/unit/test_usage_health_r8.py` (R8).

CREATE TABLE IF NOT EXISTS usage_health_day (
    organization_id UUID NOT NULL,
    day             DATE NOT NULL,
    kind            TEXT NOT NULL
                    CONSTRAINT usage_health_day_kind
                    CHECK (kind IN ('answer', 'error', 'vote', 'input', 'record')),
    key             TEXT NOT NULL
                    CONSTRAINT usage_health_day_key_shape
                    CHECK (key ~ '^[a-z][a-z_]{0,39}$'),
    -- Only for an answer. NULL is Unknown.
    module          TEXT
                    CONSTRAINT usage_health_day_module_shape
                    CHECK (module IS NULL OR (kind = 'answer' AND module ~ '^[a-z][a-z-]{0,39}$')),
    -- NULL until USG-4 sends it.
    department      TEXT
                    CONSTRAINT usage_health_day_department
                    CHECK (department IS NULL OR (kind = 'record' AND char_length(department) <= 60)),
    count           BIGINT NOT NULL
                    CONSTRAINT usage_health_day_count CHECK (count >= 0),
    -- NULL for an answer and an error, which measure the product.
    makers          INTEGER
                    CONSTRAINT usage_health_day_makers CHECK (makers BETWEEN 0 AND count),
    CONSTRAINT usage_health_day_makers_of_kind
        CHECK ((makers IS NULL) = (kind IN ('answer', 'error')))
);

CREATE UNIQUE INDEX IF NOT EXISTS usage_health_day_once
    ON usage_health_day (organization_id, day, kind, key,
                         COALESCE(module, ''), COALESCE(department, ''));

CREATE TABLE IF NOT EXISTS usage_health_report (
    organization_id UUID NOT NULL,
    day             DATE NOT NULL,
    kind            TEXT NOT NULL
                    CONSTRAINT usage_health_report_kind
                    CHECK (kind IN ('answer', 'error', 'vote', 'input', 'record')),
    PRIMARY KEY (organization_id, day, kind)
);

COMMENT ON TABLE usage_health_day IS
    'USG-6: how well the modules work for a customer on one India day, in counts of '
    'closed keys. It holds no person. 13 months. operator_usage_analytics.md §4.4.';
COMMENT ON TABLE usage_health_report IS
    'USG-6: the kinds that the box could count on an India day. It names nobody.';
