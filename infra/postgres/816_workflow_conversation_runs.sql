-- ============================================================================
-- 816: a workflow run that waits for the next WhatsApp message (WB-46b-1)
-- ============================================================================
-- Spec: project-docs/specs/whatsapp_bots.md §14.3, "WB-46b. The second design
--       pass" (task 6518).
--
-- 1. `workflow_run_pauses.reason` takes the value `message`.
-- 2. `workflow_runs.conversation_key` names the conversation of a run:
--    `wa:<workflow_id>:<chat_id>`. NULL means that the run is no conversation.
-- 3. One run of a key lives at a time (queued, running or paused).
--
-- Depends on: 132_workflows.sql, 427_workflow_pause_task.sql.
--
-- Expand only (R6). The CHECK widens. The column is nullable with no default,
-- so no row is written again. The old gateway writes neither the column nor
-- the reason, so it meets no refusal.
--
-- R5: no new table. Both tables keep their `organization_id`, their FORCE ROW
-- LEVEL SECURITY and their policy from the generated phases. The index names
-- no `organization_id`, because those phases add that column later (the note
-- of migration 420). The key holds only ids that are unique across orgs, so
-- a clash never shows the row of another org.
--
-- Two transactions, one for each table. `resume_run` reads the run first and
-- the pause second, so one transaction with both locks could deadlock with it.
-- Each statement is idempotent, so a part that ran is safe to run again.
--
-- The number was taken at build time (R1). On 2026-12-23 main held 811. Check
-- it again at merge.
--
-- Idempotent: DROP CONSTRAINT IF EXISTS then ADD, and IF NOT EXISTS.
--
-- Fence: tests/unit/test_channel_events_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE workflow_run_pauses DROP CONSTRAINT IF EXISTS workflow_run_pauses_reason_check;
ALTER TABLE workflow_run_pauses ADD CONSTRAINT workflow_run_pauses_reason_check
    CHECK (reason IN ('approval', 'wait', 'oauth', 'task', 'message'));

COMMIT;

BEGIN;

ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS conversation_key TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS workflow_runs_live_conversation_uniq
    ON workflow_runs (conversation_key)
    WHERE conversation_key IS NOT NULL AND status IN ('queued', 'running', 'paused');

COMMENT ON COLUMN workflow_runs.conversation_key IS
    'WB-46b: wa:<workflow_id>:<chat_id>. NULL = the run is no conversation.';

COMMIT;
