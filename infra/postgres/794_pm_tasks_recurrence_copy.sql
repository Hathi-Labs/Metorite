-- ============================================================================
-- 794_pm_tasks_recurrence_copy.sql — the durable mark of a recurring copy
-- (ORG-USAGE follow-up, task 6272).
--
-- What:
--   * `pm_tasks.recurrence_copy`: TRUE on a task that the close of a
--     recurring task made. FALSE on each other task.
--   * A backfill: each copy that the database can still name gets TRUE.
-- Why:  project-docs/specs/launch_surface.md §12 (D273). The usage report
--       counts a task as a hand act of its creator. A copy keeps the series
--       creator as `created_by` and takes `created_at = now()`, so the report
--       must leave it out. It found a copy through `recurrence_id`. "Stop
--       repeating" clears that link, and a delete of the first row makes the
--       next copy look like the first. The mark survives both.
--       The owner chose the column and the backfill on 2026-12-22 (task 6272,
--       answer d77581a1).
--
-- ── How the backfill knows a copy ──────────────────────────────────────────
--
--   1. The series still has its rule: the task is newer than the rule. A rule
--      is always made after its first task (`set_recurrence` attaches it to a
--      task that exists), and each copy is made after the rule. So the first
--      row never matches, and a series whose first row was deleted is right.
--   2. The series was stopped: the close wrote a `system` activity on the
--      closed task, with the id of the copy in `meta.successor_id`. That line
--      survives the stop.
--   A copy with no rule AND with its closed task deleted has neither trace.
--   No read can name it, so it stays FALSE.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One nullable column with a constant default, so the ADD is a change of
--     the catalog only. No code before this file names the column.
--   * The ADD commits first. So the ACCESS EXCLUSIVE lock of the table does
--     not last for the time of the backfill, which takes row locks only.
--   * The backfill does not SET `updated_at`, so no task looks edited and the
--     delta feed sends nothing. The trigger of 304 moves `fields_at` of a
--     marked row. A client that holds the current version still writes. When
--     a comment then moves `updated_at`, that client gets 412 once and reads
--     the task again.
--   * The old code can make a copy between this file and the restart. That
--     copy stays FALSE. The gap can be long: a refused release or a rollback
--     leaves the old code on this schema. So the report also leaves out a task
--     that is newer than its live rule. An unmarked copy counts again only
--     when someone later stops its series, because then the rule is gone.
--
-- ── Row security ───────────────────────────────────────────────────────────
--
-- FORCE RLS binds a table owner that is not a superuser, and an unbound
-- UPDATE would change no row and say nothing. So a role that RLS binds fills
-- the rows of each org in turn, in the shape of 792 and 620. The first path
-- sets no `app.tenant_id`, for the reason that 792 gives.
--
-- R5: a column on a table that already carries `organization_id` and its
-- policies. No new table, policy or exemption. Each join names the org too.
-- Idempotent: ADD COLUMN IF NOT EXISTS, and the backfill sets only a row that
-- is not marked. The runner tries the whole file again on a lock timeout.
-- Depends on: 146 (`pm_tasks`, `pm_activities`), 160 (`pm_recurrences`), 161
-- (`organization_id` on each of them).
-- The number was taken at build time (R1): main held 792, and PR 4739 held
-- 793. Check it again at merge.
-- Fences: tests/unit/test_recurrence_copy_backfill_r8.py (R8, this file as a
--   bound owner under FORCE), tests/unit/test_org_usage_r8.py (R8, the real
--   close, stop and delete), tests/unit/test_org_usage_sql.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE pm_tasks
    ADD COLUMN IF NOT EXISTS recurrence_copy BOOLEAN DEFAULT FALSE;

COMMENT ON COLUMN pm_tasks.recurrence_copy IS
    'TRUE when the close of a recurring task made this task (task 6272). Only '
    'recurrence.spawn_successor writes it. "Stop repeating" and a delete of '
    'the first row leave it. The usage report reads it: a copy is no hand act.';

COMMIT;

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $backfill_recurrence_copy$
DECLARE
    org uuid;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles
                WHERE rolname = current_user AND (rolsuper OR rolbypassrls)) THEN
        UPDATE pm_tasks t
           SET recurrence_copy = TRUE
          FROM pm_recurrences r
         WHERE r.id = t.recurrence_id
           AND r.organization_id = t.organization_id
           AND t.created_at > r.created_at
           AND t.recurrence_copy IS NOT TRUE;
        UPDATE pm_tasks t
           SET recurrence_copy = TRUE
          FROM pm_activities a
         WHERE a.type = 'system'
           AND a.meta ->> 'successor_id' = t.id::text
           AND a.organization_id = t.organization_id
           AND t.recurrence_copy IS NOT TRUE;
        RETURN;
    END IF;
    FOR org IN SELECT o.id FROM organization o LOOP
        PERFORM set_config('app.tenant_id', org::text, true);
        UPDATE pm_tasks t
           SET recurrence_copy = TRUE
          FROM pm_recurrences r
         WHERE t.organization_id = org
           AND r.organization_id = org
           AND r.id = t.recurrence_id
           AND t.created_at > r.created_at
           AND t.recurrence_copy IS NOT TRUE;
        UPDATE pm_tasks t
           SET recurrence_copy = TRUE
          FROM pm_activities a
         WHERE t.organization_id = org
           AND a.organization_id = org
           AND a.type = 'system'
           AND a.meta ->> 'successor_id' = t.id::text
           AND t.recurrence_copy IS NOT TRUE;
    END LOOP;
    PERFORM set_config('app.tenant_id', '', true);
END
$backfill_recurrence_copy$;

COMMIT;
