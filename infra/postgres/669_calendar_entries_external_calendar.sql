-- ============================================================================
-- 669_calendar_entries_external_calendar.sql — the provider calendar of a
-- synced row (WS-CAL CE-10e).
--
-- What: two nullable columns on `calendar_entries`: `external_calendar_id`,
--       and `external_calendar_primary` (the copy of the member's own
--       calendar wins over the copy in a shared one, when one meeting is in
--       both).
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.1a point 6,
--       task 5839. The sync now reads every calendar that the member owns or
--       may edit, not only the primary one. Each `external` row records the
--       calendar it came from, so an unticked calendar loses its rows, and the
--       delete and the prune of one calendar never touch another. NULL is a
--       row from before this file: the sync read only the primary calendar
--       then, so the code reads NULL as the primary calendar.
-- Depends on: 331 (calendar_entries).
--
-- Expand only (R6): nullable columns with no default, so each ADD COLUMN
-- rewrites no row, and old code never writes it. No index: every read of the
-- column also names the connection, and the unique key of 331 starts with
-- (organization_id, connection_id).
-- Tenancy (R5): no new table. `calendar_entries` keeps its FORCE row level
-- security and its policy.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS. One
-- transaction. The number is taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_all_calendars.py, which finds this file by
-- CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS external_calendar_id TEXT NULL;

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS external_calendar_primary BOOLEAN NULL;

COMMENT ON COLUMN calendar_entries.external_calendar_id IS
    'CE-10e: the provider calendar of a synced row. NULL is a row read '
    'before CE-10e, which came from the primary calendar.';

COMMENT ON COLUMN calendar_entries.external_calendar_primary IS
    'CE-10e: true when external_calendar_id is the primary calendar of the '
    'account. NULL is a row read before CE-10e (the primary calendar).';

COMMIT;
