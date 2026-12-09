-- ============================================================================
-- 663_pm_notifications_agent_review.sql — the bell of the reviewer of agent
-- work (WS-MCP SW-18c, task 4581).
--
-- What: the CHECK `pm_notifications_kind_check` takes one more kind,
--       'agent_review'. No table, no column.
-- Why:  spec project-docs/specs/agent_coordination.md SW-18c, G3 and G4. When
--       an agent's done starts a wait for review
--       (`routes/projects/agent_review.record_request`), the reviewer, or the
--       nearest lead, gets ONE bell row through `notifications.notify`.
-- Depends on: 332_pm_decisions.sql, the last migration that defined the CHECK.
--
-- ⚠️ The CHECK and `notifications.NOTIFICATION_KINDS` are ONE rule in two
-- places. tests/unit/test_projects_notifications.py reads the whole ladder and
-- holds the last definition to the tuple.
--
-- Expand only (R6): this only WIDENS a CHECK. Old code never writes
-- 'agent_review', so the gateway before the restart keeps working. The new
-- CHECK is added NOT VALID and then validated, so the scan of the rows holds
-- no lock that stops a write. The file waits 5 seconds for the lock and then
-- fails, so the runner tries again.
-- Tenancy (R5): no new table. `pm_notifications` keeps its FORCE row level
-- security.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE pm_notifications DROP CONSTRAINT IF EXISTS pm_notifications_kind_check;

ALTER TABLE pm_notifications
    ADD CONSTRAINT pm_notifications_kind_check
    CHECK (kind IN ('assigned', 'mention', 'comment', 'nudge', 'agent_question', 'decision',
                    'agent_review'))
    NOT VALID;

COMMIT;

ALTER TABLE pm_notifications VALIDATE CONSTRAINT pm_notifications_kind_check;
