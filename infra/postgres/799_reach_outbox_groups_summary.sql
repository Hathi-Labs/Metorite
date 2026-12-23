-- ============================================================================
-- 799_reach_outbox_groups_summary.sql — the outbox of Reach takes the morning
-- push of the WhatsApp groups.
--
-- What: one wider CHECK on `reach_outbox` (migration 266, widened by 271, 318
--       and 330). `reach_outbox_kind_known` gains `groups_summary`: one web
--       push row for one member and one local day, the counts of yesterday in
--       the groups that the member reads. gateway/reach/groups_push.py plans
--       the row, and gateway/reach/push_channel.py sends it. Only
--       gateway/reach/outbox.py writes the table. No new table, no new column
--       and no new index.
-- Why:  TC-9d, task 6328, D-TCH-13, spec
--       project-docs/specs/team_chats.md §7.13.5.
-- Depends on: 330_reach_outbox_due_summary.sql.
--
-- Expand only (R6): one CHECK that allows MORE values. Old code writes none
-- of the new kind. Old send code that meets a row of the new kind ends it as
-- `skipped`, with the reason `unknown_kind`.
-- Idempotent per infra/postgres/README.md: the CHECK is replaced only while
-- its definition does not yet name the new value. The guard of 330 looks for
-- `due_summary`, and this CHECK keeps it, so a replay of 330 changes nothing.
-- The number is taken at build time (R1). On 2026-12-22 main held 796, and
-- open work held 797 (task 5663) and 798 (task 6464). Check it at merge.
-- Pinned by tests/unit/test_team_chats_day_push_r8.py, which finds this file
-- by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('reach_outbox')
           AND conname = 'reach_outbox_kind_known'
           AND pg_get_constraintdef(oid) LIKE '%groups_summary%'
    ) THEN
        ALTER TABLE reach_outbox DROP CONSTRAINT IF EXISTS reach_outbox_kind_known;
        ALTER TABLE reach_outbox
            ADD CONSTRAINT reach_outbox_kind_known CHECK (
                kind IN ('brief', 'interrupt', 'request', 'reminder_due',
                         'reminder_check', 'reminder_unconfirmed', 'due_summary',
                         'groups_summary')
            );
    END IF;
END
$checks$;

COMMENT ON COLUMN reach_outbox.kind IS
    'brief, interrupt and request go on WhatsApp. The three reminder kinds, '
    'due_summary and groups_summary go by web push. The two summaries are one '
    'row for one member and one local day, and the body holds the kind only: '
    'never a task title (RX-5), and never a message, a name or a group '
    '(TC-9d, team_chats.md §7.13.5).';

COMMIT;
