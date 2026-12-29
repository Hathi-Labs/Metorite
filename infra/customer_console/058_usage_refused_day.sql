-- 058 — the days of which the Console refused the use of somebody.
--
-- Spec: `project-docs/specs/operator_usage_analytics.md` section 5.4 (USG-3, task
-- 7036, D279).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `usage_refused_day`: a day that the box reported as `not_measured`. Somebody was
--   active, and nobody counted that person. So the day never reads 0: with no row in
--   `usage_company_day` it has no row in `usage_report`. A row stays until the purge
--   of the customer. It names nobody.
--
-- It is the fifth table of the use, beside the four of 051.
-- `customer_console/usage_days.py` is the one writer of the five.
--
-- ⚠️ `organization_id` has no foreign key, for the reason that 051 gives. So new code
-- that deletes or moves a customer must do the same with these rows, under
-- `usage_days.lock_use`.
--
-- R6: expand only, one new table. The old code does not read it. Each deploy replays
-- this file, so the statement is IF NOT EXISTS.
--
-- R1: 053 to 057 belong to other open branches. Check again at merge.
--
-- Fence (R7): `tests/unit/test_usage_days_r8.py` (R8).

CREATE TABLE IF NOT EXISTS usage_refused_day (
    organization_id  UUID NOT NULL,
    day              DATE NOT NULL,
    PRIMARY KEY (organization_id, day)
);

COMMENT ON TABLE usage_refused_day IS
    'USG-3: an India day of which the Console refused the use of somebody. It names '
    'nobody. The purge of the customer deletes it. operator_usage_analytics.md §5.4.';
