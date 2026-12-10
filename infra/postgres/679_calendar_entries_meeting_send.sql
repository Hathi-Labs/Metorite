-- ============================================================================
-- 679_calendar_entries_meeting_send.sql — the account and the call of a
-- meeting that Metorite sends (MEET-1, task 5915).
--
-- What: two nullable columns on `calendar_entries`:
--       * `push_connection_id`: the calendar account that sends the meeting.
--         The key is (organization_id, push_connection_id) to
--         integration_connections (organization_id, id), NO ACTION, as
--         `calendar_entries_connection_fk` of 331. So a row of one org never
--         names an account of another org.
--       * `call_kind`: `meet`, `teams` or `link`. NULL is no call.
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.5 rule 6.
--       The row saves BEFORE the provider create, as `pending`. The CHECK
--       `calendar_entries_external_pair` of 331 forbids `connection_id`
--       without `external_id`, so a pending row cannot name its account
--       there. A Try again after a lost answer must know the account, to look
--       the event up by its client id and never send a second invite.
-- Depends on: 331 (calendar_entries, integration_connections_org_id_uq).
--
-- Expand only (R6): nullable columns with no default, so each ADD COLUMN
-- rewrites no row, and old code never writes them. Each new CHECK holds for
-- every old row (both columns are NULL), so no NOT VALID step is needed.
-- The key is added NOT VALID, then validated. The ADD COLUMN already holds
-- ACCESS EXCLUSIVE for the transaction, so each step scans the table under it.
-- That is safe at the size of calendar_entries today (review P2).
-- A disconnect clears both columns (connections._CLEAR_OWN_SQL), so the
-- delete of a connection never fails on a meeting.
-- Tenancy (R5): no new table. `calendar_entries` keeps its FORCE row level
-- security and its policy.
-- Idempotent per infra/postgres/README.md. One transaction. The number is
-- taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_sync_write.py, which finds this file by
-- CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS push_connection_id UUID NULL;

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS call_kind TEXT NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'calendar_entries_push_connection_fk') THEN
        ALTER TABLE calendar_entries
            ADD CONSTRAINT calendar_entries_push_connection_fk
            FOREIGN KEY (organization_id, push_connection_id)
            REFERENCES integration_connections (organization_id, id) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'calendar_entries_call_kind') THEN
        ALTER TABLE calendar_entries
            ADD CONSTRAINT calendar_entries_call_kind CHECK (
                call_kind IS NULL OR call_kind IN ('meet', 'teams', 'link'));
    END IF;
    -- A send names its provider, and only an event made in Metorite sends.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'calendar_entries_push_connection_needs_push') THEN
        ALTER TABLE calendar_entries
            ADD CONSTRAINT calendar_entries_push_connection_needs_push CHECK (
                push_connection_id IS NULL
                OR (push_to_provider IS NOT NULL AND kind = 'event'));
    END IF;
END $$;

ALTER TABLE calendar_entries VALIDATE CONSTRAINT calendar_entries_push_connection_fk;

-- The check of a connection delete, as the partial index of 331 serves
-- `connection_id`.
CREATE INDEX IF NOT EXISTS calendar_entries_push_connection_idx
    ON calendar_entries (organization_id, push_connection_id)
    WHERE push_connection_id IS NOT NULL;

COMMENT ON COLUMN calendar_entries.push_connection_id IS
    'MEET-1: the calendar account that sends this meeting. Set from the save '
    'of a pending row, before the provider gives an id.';

COMMENT ON COLUMN calendar_entries.call_kind IS
    'MEET-1: the call of a sent meeting: meet, teams or link. NULL is no call.';

COMMIT;
