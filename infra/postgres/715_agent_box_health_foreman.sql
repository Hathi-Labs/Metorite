-- ============================================================================
-- 715_agent_box_health_foreman.sql: the Foreman columns of the machine record
-- (FORGE-4a, Metorite task 5957, epic 5929, metorite_forge.md §4.2 and §6.2).
--
-- What: four nullable columns on the machine record of SW-77a (539):
--       * `foreman_version`: the version of the Foreman, 1 to 20 characters.
--       * `agents`: at most 8 coding CLIs of the machine.
--       * `folders`: at most 32 folder labels, each with one project id. A
--         label is never a path.
--       * `foreman_seen_at`: the last sync of the Foreman, by the database
--         clock. NULL means that no Foreman ever called from this machine.
--         `reported_at` cannot say that, because the health runner writes it.
--       Two CHECKs hold the bounds.
-- Why:  a start order goes only to a machine that reported a Foreman. Only
--       POST /foreman/sync writes the four columns, through the one writer of
--       the record (routes/box_health.py `store_report`).
-- Depends on: 539_agent_box_health.sql (the table).
--
-- Expand only (R6): each column is nullable, with no default and no backfill.
-- Old code names no new column. Each CHECK goes in NOT VALID inside a guard on
-- pg_constraint, and then the file validates it. A second run changes nothing.
-- Tenant-scoped (R5): the table keeps its organization_id, FORCE row level
-- security and its policy.
-- Untrusted values: each column is display data of the machine, but for
-- `foreman_seen_at`. The route checks each value first (422).
--
-- The number (R1) was booked. Check it again at merge. The tests find this
-- file by CONTENT, never by number.
-- Fences: tests/unit/test_foreman_wire.py, tests/unit/test_foreman_sync_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_box_health
    ADD COLUMN IF NOT EXISTS foreman_version TEXT,
    ADD COLUMN IF NOT EXISTS agents          JSONB,
    ADD COLUMN IF NOT EXISTS folders         JSONB,
    ADD COLUMN IF NOT EXISTS foreman_seen_at TIMESTAMPTZ;

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_foreman_version'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_foreman_version CHECK (
            foreman_version IS NULL
            OR (char_length(foreman_version) BETWEEN 1 AND 20
                AND foreman_version !~ '[\x01-\x1f\x7f-\x9f]')
        ) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_foreman_lists'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_foreman_lists CHECK (
            (agents IS NULL OR CASE WHEN jsonb_typeof(agents) = 'array'
                                    THEN jsonb_array_length(agents) <= 8 ELSE false END)
            AND (folders IS NULL OR CASE WHEN jsonb_typeof(folders) = 'array'
                                         THEN jsonb_array_length(folders) <= 32 ELSE false END)
        ) NOT VALID;
    END IF;
END
$checks$;

ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_foreman_version;
ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_foreman_lists;

COMMIT;
