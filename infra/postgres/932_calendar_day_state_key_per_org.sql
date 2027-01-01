-- ============================================================================
-- 932_calendar_day_state_key_per_org.sql - one saved day for each
-- organization, member and day. The CONTRACT half of task 3915 (H-312c).
-- ============================================================================
-- Spec: project-docs/specs/calendar_focus_os.md · Metorite task 3915 ·
-- R1 · R5 · R6 · R8.
-- R1: origin/main held 930 as its highest file on 2027-01-01, and task 7507
-- booked 931. Check the number again at merge (scripts/premerge.sh).
--
-- What: move the primary key of `calendar_day_state` from `(user_id, day)` to
--       `(organization_id, user_id, day)`.
--
-- **Why.** FORCE RLS hides the row of another organization, but a unique key
-- does not. So when org A holds a day of a member, the save of the same day
-- in org B is lost, and the route answers the empty day. With the new key,
-- each organization keeps its own row.
--
-- ⚠️ **ONE-WAY, AND IT SHIPS ONLY AFTER PR 5522 (faa5be7d9c) SERVES ON EACH
-- PRODUCTION (R6).** The gateway before that commit names
-- `ON CONFLICT (user_id, day)`. With no unique rule on those two columns, each
-- of its saves would fail. The gateway since that commit names no conflict
-- target, so it is right on both keys. The merger checks the serving commit
-- of each production, and the commit of a rollback folder. Restore from
-- backup is the only way back.
--
-- **The table always has a primary key.** One ALTER TABLE drops the old key
-- and adds the new one. A table with no primary key has no replica identity,
-- and a logical publication would then refuse each UPDATE and DELETE on it.
--
-- **The old key has more than one name.** Migration 92 renamed the table, and
-- a rename keeps the name of a constraint. So the block reads the name from
-- the catalog (the lesson of 239 and 474). No foreign key references it.
--
-- **Rows.** Nothing is deleted or rewritten, and no duplicate can block the
-- key, because `(user_id, day)` was unique. The new key needs NOT NULL.
-- Production has that (generated phase 3). A database that never ran the
-- tenancy phases can hold a NULL `organization_id` (migration 515 leaves the
-- row of an unknown address). The file then refuses with a clear message.
-- Under FORCE RLS the count cannot see such a row. Then the ALTER TABLE
-- itself refuses it, because it reads the whole table.
--
-- Tenancy (R5): no new table, no policy and no change of RLS.
-- Locks: ACCESS EXCLUSIVE until COMMIT, on a small table (one row for each
-- member and day). The file sets lock_timeout first. On a lock timeout the
-- runner tries the whole file again.
--
-- Depends on: 92_gtd_day_state.sql, 515_calendar_task_accounts_org.sql.
-- Idempotent: the block skips when the key is already the new one.
-- Pinned by tests/unit/test_task_routes_per_org_r8.py, which finds this file
-- by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $h312c_rekey$
DECLARE
    old_pk text;
BEGIN
    SELECT conname INTO old_pk
      FROM pg_constraint
     WHERE conrelid = 'calendar_day_state'::regclass AND contype = 'p';

    IF old_pk IS NOT DISTINCT FROM 'calendar_day_state_org_user_day_pkey' THEN
        RETURN;
    END IF;

    IF EXISTS (SELECT 1 FROM calendar_day_state WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION
            'calendar_day_state has rows with no organization: refusing to '
            're-key. Resolve them before the next run (task 3915).';
    END IF;

    IF old_pk IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE calendar_day_state DROP CONSTRAINT %I, '
            'ADD CONSTRAINT calendar_day_state_org_user_day_pkey '
            'PRIMARY KEY (organization_id, user_id, day)', old_pk);
    ELSE
        ALTER TABLE calendar_day_state
            ADD CONSTRAINT calendar_day_state_org_user_day_pkey
            PRIMARY KEY (organization_id, user_id, day);
    END IF;
END $h312c_rekey$;

COMMIT;
