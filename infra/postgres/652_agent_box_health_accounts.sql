-- ============================================================================
-- 652_agent_box_health_accounts.sql — the accounts of a machine (FLEET-8,
-- Metorite task 5089, agent_coordination.md §3.14 rules F2 to F4, D252).
--
-- What: two nullable columns on the machine record of SW-77a (migration
--       539): `accounts` (the list of provider logins that the box reported)
--       and `accounts_at` (when the server stored that list). One CHECK
--       holds the JSON shape of `accounts`: an array of at most 8 items.
-- Why:  the outside orchestrator must see which accounts each machine holds,
--       which one is live, and its use and reset times, before it switches
--       one (§3.14). The list travels in the body of report_box_health, the
--       one channel of SW-77a, so no new table, route or tool exists. An
--       account is keyed by its 12-hex hub id, never by an address (owner,
--       answer 79b874eb, 2026-12-06). No item holds a token (F3, F4).
-- Depends on: 539_agent_box_health.sql (the table).
--
-- Expand only (R6): ADD COLUMN IF NOT EXISTS with no default and no backfill.
-- Old code does not name the new columns, so they stay NULL until the new
-- code writes them. No rename, no drop, no new table, no policy change. The
-- CHECK goes in NOT VALID inside a guard on pg_constraint, and then the file
-- validates it. A second run adds nothing.
-- Tenant-scoped (R5): the table keeps its organization_id, FORCE row level
-- security and its policy from 539. The writer still takes the org from the
-- bound tenant and the connection from the token row.
--
-- Untrusted values: each item of `accounts` is display data of the box. The
-- route (`gateway/routes/box_health.py`) and the edge check each value first
-- (422), by the one rule of acb_auth/agent_oauth.py (`box_accounts_ok`).
--
-- The number (R1): main holds 651 on 2026-12-08, so this slice takes 652
-- (renumbered from 642 at merge). Re-check it at merge. Pinned by
-- tests/unit/test_agent_box_health_r8.py, which finds this file by CONTENT,
-- never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_box_health
    ADD COLUMN IF NOT EXISTS accounts    JSONB,
    ADD COLUMN IF NOT EXISTS accounts_at TIMESTAMPTZ;

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_accounts'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_accounts CHECK (
            accounts IS NULL OR (jsonb_typeof(accounts) = 'array'
                                 AND jsonb_array_length(accounts) <= 8)
        ) NOT VALID;
    END IF;
END
$checks$;

ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_accounts;

COMMIT;
