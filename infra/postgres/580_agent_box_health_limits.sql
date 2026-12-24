-- ============================================================================
-- 580_agent_box_health_limits.sql — the Claude limit of a machine (LIMIT-1b,
-- Metorite task 4703, agent_coordination.md §3.12.20).
--
-- What: three nullable columns on the machine record of SW-77a (migration
--       539): `limits` (the list of open limits that the box reported),
--       `limits_at` (when the server stored that list) and `limits_notified`
--       (a map from each kind that sent a bell to its `since`). One CHECK
--       holds the JSON shape of the two JSONB columns.
-- Why:  the owner asked to see which machine ran out of Claude capacity
--       (§3.12.20). The state travels in the body of report_box_health, the
--       one channel of SW-77a, so no new table, route or tool exists. A paused
--       run is derived at read time from this record, never stored.
-- Depends on: 539_agent_box_health.sql (the table) and
--       572_agent_box_health_capacity.sql (host_label, which the match reads).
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
-- Untrusted values: each item of `limits` is display data of the box. The
-- route (`gateway/routes/box_health.py`) and the edge check each value first
-- (422), by the rules of acb_auth/agent_oauth.py (`BOX_LIMIT_*`).
--
-- The number (R1): 568 was booked first, and main then took 568 for
-- 568_studio_append_only.sql. The box ledger booked 571 for this slice on
-- 2026-12-01, then 573, because MCAP-1 took 572, and then 580, because main passed 573 with 575. Re-check it at merge. Pinned by
-- tests/unit/test_agent_limit_alerts_r8.py, which finds this file by CONTENT,
-- never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_box_health
    ADD COLUMN IF NOT EXISTS limits          JSONB,
    ADD COLUMN IF NOT EXISTS limits_at       TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS limits_notified JSONB;

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('agent_box_health')
           AND conname = 'agent_box_health_limits'
    ) THEN
        ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_limits CHECK (
            (limits IS NULL OR (jsonb_typeof(limits) = 'array'
                                AND jsonb_array_length(limits) <= 2))
            AND (limits_notified IS NULL OR jsonb_typeof(limits_notified) = 'object')
        ) NOT VALID;
    END IF;
END
$checks$;

ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_limits;

COMMIT;
