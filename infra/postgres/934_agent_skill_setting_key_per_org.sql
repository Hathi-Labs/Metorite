-- ============================================================================
-- 934_agent_skill_setting_key_per_org.sql - one skill switch for each
-- organization, agent, instance and family (task 3861, H-201f).
-- ============================================================================
-- Spec: project-docs/specs/skills_registry.md §3.1 · Metorite task 3861 ·
-- R1 · R5 · R6 · R8.
-- R1: origin/main held 931 as its highest file on 2027-01-01. PR 5627 holds
-- 932 and task 7509 holds 933. Check the number again at merge
-- (scripts/premerge.sh).
--
-- What: move the primary key of `agent_skill_setting` from
--       `(agent_name, instance, family)` to
--       `(organization_id, agent_name, instance, family)`. Add the column on
--       the NUMBERED ladder first, only where it is missing.
--
-- **Why.** FORCE RLS hides the row of another organization, but a unique key
-- does not. So when org A holds a family of an agent, the save of the same
-- family in org B fails with a 500. With the new key each organization keeps
-- its own switch.
--
-- **One release, and not two (R6).** An expand release moves a writer off the
-- old conflict target before the old key goes. This table has one writer
-- (`gateway/routes/agent_skills.py`). It runs a DELETE and a plain INSERT, and
-- no version of it named a conflict target. So the old gateway is right on the
-- new key between the migration and the restart, and after a rollback that
-- runs no migration. An expand release would change nothing.
--
-- **The table always has a primary key.** One ALTER TABLE drops the old key
-- and adds the new one. The block reads the old name from the catalog (the
-- lesson of 239 and 474). No foreign key references it.
--
-- **Rows.** Nothing is deleted, and no duplicate can block the key, because
-- the new key holds each column of the old one. The new key needs NOT NULL:
--   * A promoted database (each production): the column is there and NOT NULL
--     (generated phase 3). The file changes the key only.
--   * A database that never ran the tenancy phases: the column is new here. If
--     the database has exactly one organization, its rows go to it, as in 239.
--     With more, a guess could give a switch to the wrong customer. So the
--     file refuses with a clear message, and nothing changes.
-- Under FORCE RLS the count cannot see a NULL row. Then the ALTER TABLE itself
-- refuses it, because it reads the whole table.
--
-- rls-backfill-ok: where RLS is on, phase 3 made the column NOT NULL, so no row needs this update
--
-- Tenancy (R5): no new table, no policy and no change of RLS.
-- Locks: ACCESS EXCLUSIVE until COMMIT, on a small table (one row for each
-- switch). The file sets lock_timeout first. On a lock timeout the runner
-- tries the whole file again.
--
-- Depends on: 142_agent_skill_settings.sql, 130_org_access_control.sql.
-- Idempotent: ADD COLUMN IF NOT EXISTS, a backfill whose WHERE empties, and a
-- block that skips when the key is already the new one.
-- Pinned by tests/unit/test_agent_skills_per_org_r8.py, which finds this file
-- by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- Same type and default as `generated/01_add_columns.sql`, plus the cascade
-- that the purge path needs. `REFERENCES` precedes `DEFAULT`, as in 515.
ALTER TABLE agent_skill_setting
    ADD COLUMN IF NOT EXISTS organization_id UUID
    REFERENCES organization (id) ON DELETE CASCADE
    DEFAULT current_setting('app.tenant_id', true)::uuid;

DO $h201f_rekey$
DECLARE
    old_pk text;
BEGIN
    SELECT conname INTO old_pk
      FROM pg_constraint
     WHERE conrelid = 'agent_skill_setting'::regclass AND contype = 'p';

    IF old_pk IS NOT DISTINCT FROM 'agent_skill_setting_org_pkey' THEN
        RETURN;
    END IF;

    IF (SELECT count(*) FROM organization) = 1 THEN
        UPDATE agent_skill_setting
           SET organization_id = (SELECT id FROM organization)
         WHERE organization_id IS NULL;
    END IF;

    IF EXISTS (SELECT 1 FROM agent_skill_setting WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION
            'agent_skill_setting has rows with no organization: refusing to '
            're-key. Delete these rows, or add the organization_id column by '
            'hand and fill it, before the next run (task 3861).';
    END IF;

    IF old_pk IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE agent_skill_setting DROP CONSTRAINT %I, '
            'ADD CONSTRAINT agent_skill_setting_org_pkey '
            'PRIMARY KEY (organization_id, agent_name, instance, family)', old_pk);
    ELSE
        ALTER TABLE agent_skill_setting
            ADD CONSTRAINT agent_skill_setting_org_pkey
            PRIMARY KEY (organization_id, agent_name, instance, family);
    END IF;
END $h201f_rekey$;

COMMIT;
