-- ============================================================================
-- 681_calendar_account_key.sql - the account of a calendar connection, and a
-- 6-part unique key beside the old one (CE-10i-1, Metorite task 5910)
-- ============================================================================
-- Spec: project-docs/specs/calendar_events_reminders.md §8.1a point 5, §10
--   row CE-10i-1 · D267 · R1 · R5 · R6 · R7 · R8.
--
-- R1: booked as 681 on ~/lanes/migration-numbers.tsv (lane-calinv4,
--   2026-12-10). Check the number again at merge (scripts/premerge.sh).
--
-- What (the EXPAND half of two releases):
--   * `account_key`, a STORED generated column. For a `calendar` row it is
--     `provider_meta->>'account_id'` (the Google address or the Graph user
--     id that the callback writes, CE-10a). For every other app it is ''.
--   * `integration_connections_account_live_idx`, a unique index on the old
--     five parts plus `account_key`.
--
-- Why a generated column and not a plain column with a backfill: it needs
--   no backfill, and it cannot drift. Today's account switch writes a new
--   `account_id` into provider_meta, and the column follows it. Every other
--   app keeps '' and so keeps one row under the new index too.
--
-- R6, why the old index STAYS: Postgres picks the arbiter of an ON CONFLICT
--   from a unique index that holds exactly the listed parts. The code on
--   main before this release names the five parts. Without a full unique
--   index on exactly those parts, every upsert of every app fails with "no
--   unique or exclusion constraint matching the ON CONFLICT specification".
--   The deploy applies this file before it restarts the services, so the old
--   code meets this schema. The new code names the six parts, and both
--   indexes coexist. While the old index exists, a member still has one
--   calendar row for each provider. CE-10i-2 (task 5924) drops it in a LATER
--   release, after this release serves everywhere.
--
-- R5: no new table. The FORCE RLS policy of 245 covers the new column.
-- R7: tests/unit/test_calendar_account_key_r8.py.
-- R8: the same file runs as the NOBYPASSRLS role on a real database.
--
-- The column rewrites the table under an ACCESS EXCLUSIVE lock. The table
-- holds one row for each connection, so the rewrite is short. lock_timeout
-- makes a queued ALTER fail fast and not freeze each reader behind it.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE integration_connections
    ADD COLUMN IF NOT EXISTS account_key TEXT NOT NULL
    GENERATED ALWAYS AS (
        CASE WHEN owning_app = 'calendar'
             THEN COALESCE(provider_meta ->> 'account_id', '')
             ELSE '' END
    ) STORED;

CREATE UNIQUE INDEX IF NOT EXISTS integration_connections_account_live_idx
    ON integration_connections (
        organization_id, provider, owning_app, scope_kind,
        (COALESCE(member_email, '')), account_key
    );

RESET lock_timeout;
