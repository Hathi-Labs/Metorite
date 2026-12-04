-- ============================================================================
-- 615_agent_box_health_limits_three.sql — a third limit kind, signed_out
-- (FLEET-3, Metorite task 5083, agent_coordination.md §3.12.20, D252).
--
-- What: the CHECK `agent_box_health_limits` of migration 580 holds the
--       `limits` list to at most 2 items. FLEET-3 adds the kind `signed_out`
--       (a lost Claude or Metorite sign-in), so a box can report 3 items.
--       This file replaces the CHECK with the same rule and a bound of 3.
-- Why:  the route, the edge schema and the reporter take 3 items now
--       (`agent_oauth.BOX_LIMITS_MAX`). The CHECK holds the same bound.
-- Depends on: 580_agent_box_health_limits.sql (the columns and the CHECK).
--
-- Expand only (R6): the bound gets wider, so each stored row still passes.
-- Old code writes at most 2 items, and the new CHECK takes them. The file
-- drops the CHECK by name, adds it NOT VALID, and then validates it. A second
-- run does the same work and gives the same result. No column, table or
-- policy changes. 580 stays as it is.
-- Tenant-scoped (R5): the table keeps its organization_id, FORCE row level
-- security and its policy from 539.
--
-- The number (R1): 614 is booked by an open pull request (3617), so this
-- slice takes 615. Re-check it at merge. Pinned by
-- tests/unit/test_agent_limit_alerts_r8.py, which finds this file by CONTENT,
-- never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_box_health DROP CONSTRAINT IF EXISTS agent_box_health_limits;

ALTER TABLE agent_box_health ADD CONSTRAINT agent_box_health_limits CHECK (
    (limits IS NULL OR (jsonb_typeof(limits) = 'array'
                        AND jsonb_array_length(limits) <= 3))
    AND (limits_notified IS NULL OR jsonb_typeof(limits_notified) = 'object')
) NOT VALID;

ALTER TABLE agent_box_health VALIDATE CONSTRAINT agent_box_health_limits;

COMMIT;
