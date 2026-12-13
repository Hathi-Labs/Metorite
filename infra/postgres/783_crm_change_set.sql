-- ============================================================================
-- 783_crm_change_set.sql - the change set of the CRM Change history
-- (WS-CRM CRM-SET, slice SET-1a, task 6263)
-- ============================================================================
-- Spec: project-docs/specs/crm_conversational.md §15.4.
-- R1: the number was booked on 2026-12-12. Check it again at merge.
--
-- What: one nullable column, `crm_change_log.change_set_id`, and one partial
--   index on `(organization_id, change_set_id)`. A change set is the group of
--   rows that one apply of a CRM setup wrote (`POST /crm/setup/apply`). Each row
--   of the group holds the same id. NULL is a row of one change, and each row
--   stored before this file.
--
-- Why a column, and not a second table: a set has no data of its own. Its
--   time is the time of its first row, and its Undo is the Undo of each row.
--   So one column on the one log keeps one Undo (`change_log.py`).
--
-- Who writes it: only `gateway/routes/crm/change_log.py::log_change`, from the
--   context variable that `routes/crm/setup.py` sets for the apply. Nothing
--   clears it.
--
-- The guard: this file replaces `crm_change_log_guard_update` of 341. The new
--   body refuses a change of `change_set_id` too, so a row never leaves its set
--   and never joins another set. Each other rule of 341 stays as it was.
--
-- Expand only (R6): no default, no backfill, no rename. The old code names
--   each column by name, so it never reads the new column. An old INSERT leaves
--   it NULL. Idempotent: ADD COLUMN IF NOT EXISTS, CREATE INDEX IF NOT EXISTS
--   and CREATE OR REPLACE FUNCTION. The trigger of 341 calls the function by
--   name, so the file does not touch the trigger.
--
-- Tenancy (R5): `crm_change_log` already has the tenant `organization_id` and
--   FORCE RLS with its policy (341). The column changes neither, and this file
--   adds no table.
--
-- Never wait for the lock: `ALTER TABLE` takes ACCESS EXCLUSIVE on
--   `crm_change_log`, and each logged CRM setup write needs that table. So the
--   file sets `lock_timeout` itself. On a lock timeout the runner tries the
--   whole file again.
--
-- Depends on: 341_crm_change_log.sql (the table, the function and the trigger).
-- Pinned by: tests/unit/test_crm_setup_change_set.py (R8), which finds this
--   file by content, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_change_log ADD COLUMN IF NOT EXISTS change_set_id UUID;

-- The rows of one set, for the Undo of the set and its read.
CREATE INDEX IF NOT EXISTS idx_crm_change_log_change_set
    ON crm_change_log (organization_id, change_set_id)
    WHERE change_set_id IS NOT NULL;

-- A row never changes, and `undone_by` is set once. For each role, the table
-- owner too. 783 adds `change_set_id` to the columns that never change.
CREATE OR REPLACE FUNCTION crm_change_log_guard_update() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
       OR NEW.at IS DISTINCT FROM OLD.at
       OR NEW.actor_email IS DISTINCT FROM OLD.actor_email
       OR NEW.via IS DISTINCT FROM OLD.via
       OR NEW.approved_by IS DISTINCT FROM OLD.approved_by
       OR NEW.ladder_level IS DISTINCT FROM OLD.ladder_level
       OR NEW.area IS DISTINCT FROM OLD.area
       OR NEW.action IS DISTINCT FROM OLD.action
       OR NEW.entity_id IS DISTINCT FROM OLD.entity_id
       OR NEW.summary IS DISTINCT FROM OLD.summary
       OR NEW.before IS DISTINCT FROM OLD.before
       OR NEW.after IS DISTINCT FROM OLD.after
       OR NEW.mode IS DISTINCT FROM OLD.mode
       OR NEW.reversible IS DISTINCT FROM OLD.reversible
       OR NEW.private_to IS DISTINCT FROM OLD.private_to
       OR NEW.undoes_id IS DISTINCT FROM OLD.undoes_id
       OR NEW.change_set_id IS DISTINCT FROM OLD.change_set_id THEN
        RAISE EXCEPTION 'crm_change_log: a change row never changes'
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.undone_by IS NOT NULL OR NEW.undone_by IS NULL THEN
        RAISE EXCEPTION 'crm_change_log: undone_by is set once'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$fn$;

COMMENT ON COLUMN crm_change_log.change_set_id IS
    'CRM-SET SET-1a: the change set of this row. One apply of a CRM setup gives each of its rows one id, and one Undo reverses the set. NULL: a row of one change.';

COMMIT;
