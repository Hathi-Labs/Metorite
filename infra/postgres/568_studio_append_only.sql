-- ============================================================================
-- 568_studio_append_only.sql — the object options `append_only` and `writer`
-- of a Studio object (WS-OPS OPM-1a, task 4608).
--
-- What: two expand-only columns on `studio_objects`, and one row trigger on
--       `studio_records`. No new table.
--   1. `studio_objects.append_only` is boolean NOT NULL DEFAULT false. True
--      means that a record of the object never changes and never goes.
--   2. `studio_objects.writer` is a nullable text: the name of the one logic
--      module that may write records of the object. NULL means any path.
--      The CHECK `studio_objects_writer_name` holds the shape of a logic
--      module name (`studio_manifest.LOGIC_NAME`).
--   3. The trigger `studio_records_append_only` (BEFORE UPDATE OR DELETE, FOR
--      EACH ROW) refuses an update and a delete of a record whose object has
--      `append_only` true. It lets a DELETE through in two cases:
--        * `pg_trigger_depth() > 1`. A foreign-key cascade fires this trigger
--          at depth 2 or more: the delete of a package (`apps`), of an object
--          and of an organization. So an uninstall and an org removal work.
--        * `current_setting('studio.purge', true) = 'on'`. Only
--          `objects_store.purge_records` sets it, transaction-local, around
--          each chunk, and it sets it back to `off` after the chunk.
--      ⚠️ The setting is NOT a privilege boundary. Any SQL of the app role
--      can set it. It only marks the purge path for the trigger. The store
--      refuses an update and a delete of such a record first, with a clear
--      error, and the trigger is the backstop for a path that skips the store.
-- Why:  operations_apps.md §3.2 (D207.8). A stock ledger row and a posted
--       document never change. A correction posts a reversal (§3.3 rule 4).
--       `writer` is checked by the store only, never by the database: a
--       database cannot tell one logic module from another.
--
-- `studio_record_hot` gets no guard. It is the index side table, and the
-- store derives each of its rows from the record data. A field that turns
-- hot or cold (`objects_store.set_field_hot`) rewrites the hot rows of every
-- object, an append-only object too. The record row stays the truth.
--
-- The function pins its search_path and names `public.studio_objects`, so a
-- TEMP table of the same name cannot hide the real one (repair round 1).
-- The trigger is SECURITY INVOKER, so FORCE RLS binds its read as it binds
-- the statement that fired it. A role that sees a record sees its object,
-- because both rows carry the same `organization_id`. A delete that a cascade
-- fires returns before the read, so the order of a cascade does not matter.
--
-- Depends on: 323_studio_objects.sql (studio_objects, studio_records).
--
-- Expand only (R6): two new columns, one with a default and one nullable, a
-- CHECK that every existing row passes (NULL), one function and one trigger.
-- Old code never reads or writes the columns. Each existing object gets
-- `append_only` false, so the trigger refuses nothing that old code does.
-- Idempotent per infra/postgres/README.md: `ADD COLUMN IF NOT EXISTS`, the
-- CHECK goes in only while `pg_constraint` lacks its name, CREATE OR REPLACE
-- FUNCTION, then DROP TRIGGER IF EXISTS and CREATE TRIGGER.
-- The ALTER TABLE takes the ACCESS EXCLUSIVE lock of `studio_objects`, and
-- CREATE TRIGGER takes a SHARE ROW EXCLUSIVE lock of `studio_records`. So the
-- file sets lock_timeout first, as 436 does, and the runner tries the whole
-- file again on a lock timeout. An org holds at most 200 objects, so the
-- CHECK reads few rows.
--
-- Tenant-scoped (R5): no new table. RLS and the policies of 323 cover both
-- tables, and neither new column holds a tenant id.
--
-- The number is taken at build time (R1). On 2026-11-30 origin/main held up
-- to 560, and the box ledger booked 562 for this slice (renumbered to 568 before the merge, because main took 562). Check it again at
-- merge (scripts/premerge.sh). Pinned by tests/unit/test_studio_append_only.py
-- and tests/unit/test_studio_append_only_r8.py, which find this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_objects ADD COLUMN IF NOT EXISTS append_only BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE studio_objects ADD COLUMN IF NOT EXISTS writer TEXT;

DO $writer$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('studio_objects')
           AND conname = 'studio_objects_writer_name'
    ) THEN
        -- The shape of studio_manifest.LOGIC_NAME, the name of a logic module.
        ALTER TABLE studio_objects
            ADD CONSTRAINT studio_objects_writer_name CHECK (
                writer IS NULL OR writer ~ '^[a-z][a-z0-9_]{0,47}$');
    END IF;
END
$writer$;

CREATE OR REPLACE FUNCTION studio_records_append_only() RETURNS trigger
LANGUAGE plpgsql
-- A pinned search_path, with pg_temp last: else pg_temp comes first, and a
-- TEMP table named studio_objects of the session could hide the real one.
SET search_path = pg_catalog, public, pg_temp
AS $fn$
BEGIN
    IF TG_OP = 'DELETE' AND (pg_trigger_depth() > 1
                             OR current_setting('studio.purge', true) = 'on') THEN
        -- A cascade (a package, an object or an org goes), or the purge path.
        -- The setting is no privilege boundary: it only marks the purge.
        RETURN OLD;
    END IF;
    IF EXISTS (SELECT 1 FROM public.studio_objects o
                WHERE o.organization_id = OLD.organization_id
                  AND o.id = OLD.object_id AND o.append_only) THEN
        RAISE EXCEPTION 'studio_records_append_only: a record of an append-only object cannot change or go'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS studio_records_append_only ON studio_records;
CREATE TRIGGER studio_records_append_only
    BEFORE UPDATE OR DELETE ON studio_records
    FOR EACH ROW EXECUTE FUNCTION studio_records_append_only();

COMMIT;
