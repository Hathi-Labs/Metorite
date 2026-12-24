-- ============================================================================
-- 822_agent_box_health_cli_order.sql: "Update now" for a coding CLI, the slot
-- of the order on the machine record
-- (CLI-3b, Metorite task 6654, epic 5929, metorite_forge.md §20.6).
--
-- What: eight nullable columns on the machine record of SW-77a (539):
--       * `cli_updates`: the CLI keys that the machine lets Metorite update,
--         at most 8. NULL means that the machine did not agree.
--       * `cli_order_id`: the id of the last order. The server makes it.
--       * `cli_order_agent`: the CLI key of that order.
--       * `cli_order_state`: the stored state. A read makes `expired` and
--         `lost`, so no row holds them as a state.
--       * `cli_order_result`: one closed word of the machine.
--       * `cli_order_at`, `cli_order_taken_at`, `cli_order_ended_at`: times of
--         the database clock.
--       Two CHECKs hold the bounds and the shape of each state.
-- Why:  one order for each machine. `pm_agent_run_starts` cannot hold it,
--       because an update has no run and no task. Only routes/box_health.py
--       writes the columns.
-- Depends on: 539_agent_box_health.sql (the table).
--
-- Expand only (R6): each column is nullable, with no default and no backfill.
-- Old code names no new column. Each CHECK goes in NOT VALID inside a guard on
-- pg_constraint, and then the file validates it. A second run changes nothing.
-- Tenant-scoped (R5): the table keeps its organization_id, FORCE row level
-- security and its policy.
-- Untrusted values: `cli_updates` and `cli_order_result` come from the machine.
-- The route checks each one first (422).
--
-- The number (R1) was booked. Check it again at merge. The tests find this
-- file by CONTENT, never by number.
-- Fences: tests/unit/test_foreman_wire.py and
-- tests/unit/test_forge_cli_update_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_box_health
    ADD COLUMN IF NOT EXISTS cli_updates        JSONB,
    ADD COLUMN IF NOT EXISTS cli_order_id       UUID,
    ADD COLUMN IF NOT EXISTS cli_order_agent    TEXT,
    ADD COLUMN IF NOT EXISTS cli_order_state    TEXT,
    ADD COLUMN IF NOT EXISTS cli_order_result   TEXT,
    ADD COLUMN IF NOT EXISTS cli_order_at       TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cli_order_taken_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cli_order_ended_at TIMESTAMPTZ;

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_cli_updates'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_cli_updates CHECK (
            cli_updates IS NULL
            OR CASE WHEN jsonb_typeof(cli_updates) = 'array'
                    THEN jsonb_array_length(cli_updates) <= 8 ELSE false END
        ) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_cli_order'
    ) THEN
        -- No arm can give NULL, because a CHECK takes NULL as a pass.
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_cli_order CHECK (
            CASE
                WHEN cli_order_state IS NULL THEN
                    num_nonnulls(cli_order_id, cli_order_agent, cli_order_result,
                                 cli_order_at, cli_order_taken_at, cli_order_ended_at) = 0
                WHEN num_nulls(cli_order_id, cli_order_agent, cli_order_at) > 0 THEN false
                WHEN cli_order_agent !~ '^[a-z0-9][a-z0-9:_.-]{0,63}$' THEN false
                WHEN cli_order_state = 'waiting' THEN
                    num_nonnulls(cli_order_result, cli_order_taken_at, cli_order_ended_at) = 0
                WHEN cli_order_state IN ('taken', 'running') THEN
                    cli_order_taken_at IS NOT NULL
                    AND num_nonnulls(cli_order_result, cli_order_ended_at) = 0
                WHEN num_nulls(cli_order_result, cli_order_taken_at, cli_order_ended_at) > 0
                    THEN false
                WHEN cli_order_state = 'ended' THEN cli_order_result IN (
                    'updated', 'unchanged', 'failed', 'returned', 'broken', 'lost')
                WHEN cli_order_state = 'refused' THEN cli_order_result IN (
                    'not_allowed', 'not_installed', 'not_native', 'no_version', 'busy',
                    'admin', 'bad_order')
                ELSE false
            END
        ) NOT VALID;
    END IF;
END
$checks$;

ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_cli_updates;
ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_cli_order;

COMMIT;
