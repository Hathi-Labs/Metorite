-- ============================================================================
-- 707_calendar_one_live_contract.sql - drop the one-row index, so one member
-- can hold several calendar accounts of one provider (CE-10i-2, task 5924)
-- ============================================================================
-- Spec: project-docs/specs/calendar_events_reminders.md §8.1a point 5, §10
--   row CE-10i-2 · D267 · R1 · R6 · R7 · R8.
--
-- What (the CONTRACT half of 681): drop `integration_connections_one_live_idx`
--   of 245. `integration_connections_account_live_idx` (681) stays. It is the
--   same five parts plus `account_key`. The key is '' for every app except
--   `calendar`, so each other app still keeps one row.
--
-- R6: the code before this release (CE-10i-1, task 5910) names the six parts
--   in each ON CONFLICT, and it writes a second consent into the row that
--   exists. So it runs on this schema with no change. Evidence, 2026-12-11:
--   production served 2f5bfe0c83 and Aroh served 10316db392. Both hold
--   CE-10i-1 (d9aa4cf0ed).
--
-- ⚠️ One-way: after a member has two rows, the old index cannot come back.
--   Never run 245 again on a live box. It would make the index again.
-- R7: tests/unit/test_calendar_multi_account_r8.py (the ladder fence).
-- ============================================================================

SET lock_timeout = '5s';

-- The guard: without the 681 index, no ON CONFLICT would find its arbiter.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_index i
         WHERE i.indexrelid = to_regclass('integration_connections_account_live_idx')
           AND i.indisunique AND i.indisvalid
    ) THEN
        RAISE EXCEPTION '707: integration_connections_account_live_idx (681) is missing';
    END IF;
END
$$;

DROP INDEX IF EXISTS integration_connections_one_live_idx;

RESET lock_timeout;
