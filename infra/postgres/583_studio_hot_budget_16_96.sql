-- ============================================================================
-- 583_studio_hot_budget_16_96.sql — a larger hot field budget for the Studio
-- object store (WS-STU C10c).
--
-- What: one CREATE OR REPLACE of the function `studio_object_fields_hot_budget`
--       of migration 323. The body is the body of 323. Only the two caps and
--       their two messages change: an object holds at most 16 hot fields (was
--       8), and an organization holds at most 96 (was 24).
--       `acb_common/studio_fields.MAX_HOT_PER_OBJECT` and `MAX_HOT_PER_ORG`
--       are the caps of record, and the store checks them first.
-- Why:  ai_studio.md §14 C10c, task 3094. The measure of the write cost of a
--       hot field is `scripts/measure_studio_hot.py`, and its table is a
--       comment on task 3094. The owner chose 16 and 96 on 2026-12-01.
-- Depends on: 323_studio_objects.sql (the table, the function, the trigger).
--
-- Expand only (R6): the trigger, its WHEN clause and the table do not change,
-- so the trigger of 323 calls the new body. Old code with the new function
-- refuses first at 8 and 24, in its own store checks. New code with the old
-- function fails closed: the trigger refuses at 8 and 24.
-- Idempotent per infra/postgres/README.md: CREATE OR REPLACE FUNCTION. A
-- second run changes nothing. A replay of 323 after this file puts the old
-- caps back, so the runner applies the files in number order, as it does.
-- CREATE OR REPLACE FUNCTION takes a lock on the function row only, but the
-- file sets lock_timeout first, as 323 and 338 do, and the runner tries the
-- whole file again on a lock timeout.
--
-- Tenant-scoped (R5): no new table. RLS and the policies of 323 cover
-- `studio_object_fields`, and the advisory lock key still starts with the org.
--
-- The number is taken at build time (R1). The box ledger booked 581 on
-- 2026-12-01, and then 583, because main passed 581 with 582. Check it again at merge
-- (scripts/premerge.sh). Pinned by tests/unit/test_studio_objects_r8.py,
-- which finds the latest file that defines the function by CONTENT, never by
-- number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- The body of 323, with the caps of C10c. Two writers at once take the
-- advisory lock of the org, so the second counts the first one's row.
CREATE OR REPLACE FUNCTION studio_object_fields_hot_budget() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
    org_count integer;
    object_count integer;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.hot
       AND OLD.organization_id = NEW.organization_id
       AND OLD.object_id = NEW.object_id AND OLD.key = NEW.key THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended('studio_objects:' || NEW.organization_id::text, 0));
    SELECT count(*) INTO org_count FROM studio_object_fields
     WHERE organization_id = NEW.organization_id AND hot
       AND NOT (object_id = NEW.object_id AND key = NEW.key);
    IF org_count >= 96 THEN
        RAISE EXCEPTION 'studio_object_fields_hot_budget: an organization holds at most 96 hot fields'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT count(*) INTO object_count FROM studio_object_fields
     WHERE organization_id = NEW.organization_id AND object_id = NEW.object_id
       AND hot AND key <> NEW.key;
    IF object_count >= 16 THEN
        RAISE EXCEPTION 'studio_object_fields_hot_budget: an object holds at most 16 hot fields'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$fn$;

COMMIT;
