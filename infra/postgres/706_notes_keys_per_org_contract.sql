-- ============================================================================
-- 706_notes_keys_per_org_contract.sql - the CONTRACT half of task 3844.
-- The notes settings row and the glossary term are per organization only.
-- ============================================================================
-- Spec: project-docs/specs/multi_tenancy_leak_audit.md §4 item 5 · Metorite
-- task 3886 · R1 · R5 · R6 · R8.
-- R1: origin/main held 704 as its highest file on 2026-12-11, and open PR
-- 4294 holds 705. So this file is 706. Check the number again at merge
-- (scripts/premerge.sh).
--
-- What: (1) move the primary key of `copilot_config` from `owner_email`
--       alone (`copilot_config_pkey`) to the per-org unique index
--       `copilot_config_org_owner_key` of migration 487. The constraint takes
--       the name `copilot_config_org_owner_pkey`, and Postgres renames the
--       index to that name. (2) drop `notes_glossary_user_term_idx`, the
--       unique index on `(user_id, lower(term))` over all orgs.
--
-- **Why.** FORCE RLS hides the row of another org, but a unique index does
-- not. While the old keys stay, the insert of org B fails when org A holds
-- the key, and the error tells org B that another org holds it. Migration
-- 487 (expand) added the per-org keys, and the three writers name them as
-- their conflict targets. This file removes the old keys. Then each org
-- keeps its own row for one key.
--
-- ⚠️ **ONE-WAY, AND IT SHIPS ONLY AFTER 487 IS IN THE PRODUCTION LEDGER FROM
-- AN EARLIER RELEASE (R6).** The old gateway names `ON CONFLICT (owner_email)`
-- and `ON CONFLICT (user_id, lower(term))`. In the release of 487 such a
-- gateway could still run between the migration and the restart. With no
-- unique rule on the old columns, each of its upserts would fail. Release
-- fa0e23298d holds PR 2758 (migration 487) and the new conflict targets, so
-- no gateway that names an old target runs in production. Restore from backup
-- is the only way back.
--
-- **A primary key stays.** `PRIMARY KEY USING INDEX` re-uses the index of
-- 487, so no new index is built. The drop of the old key and the add of the
-- new one are ONE `ALTER TABLE` statement, so the table never has no primary
-- key, even for a moment. A table with no primary key has no replica
-- identity, and a logical publication would then refuse each UPDATE and
-- DELETE on it.
--
-- **The old key has one name, read from the catalog.** It is
-- `copilot_config_pkey` on each database that ran migration 125, but the
-- catalog is the fact (the lesson of 239 and 474). The block drops whatever
-- primary key the table holds, then adds the new one.
--
-- **No other object depends on the old keys.** No foreign key references
-- `copilot_config (owner_email)` or `notes_glossary`. No code names either
-- old key. `notes_glossary` keeps its `id` primary key.
--
-- **Rows.** Nothing is deleted or rewritten. `organization_id` is NOT NULL in
-- production (generated phase 3). A database that never ran the tenancy
-- phases can hold a NULL `organization_id` row. A primary key needs NOT NULL,
-- and a unique index does not constrain a NULL row. So the file refuses with
-- a clear message if either table holds such a row, as 239 and 474 do. No
-- duplicate can block the key: the unique index of 487 already holds.
--
-- Tenancy (R5): both tables keep the tenant key and FORCE RLS with a policy.
-- This file adds no table, no policy and no `gen_tenant_migration.EXEMPT` row.
--
-- Locks: each ALTER TABLE and the DROP INDEX take an ACCESS EXCLUSIVE lock
-- until COMMIT. Both tables are small, so the hold is short. Never wait for a
-- lock: the file sets lock_timeout first. On a lock timeout the runner tries
-- the whole file again, and the file is idempotent.
--
-- Depends on: 487_notes_keys_per_org.sql (the per-org indexes).
-- Idempotent: the block skips when the primary key is already the new one,
-- and DROP INDEX IF EXISTS skips when the old index is gone. One transaction,
-- so a lock timeout cannot leave a half state (the runner pipes the file to
-- psql without -1).
-- Pinned by tests/unit/test_notes_keys_per_org_r8.py, which finds this file
-- by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $$
DECLARE
    old_pk text;
BEGIN
    IF EXISTS (SELECT 1 FROM copilot_config WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION
            'copilot_config has rows with no organization: refusing to re-key. '
            'Resolve them before re-running the notes keys contract (task 3886).';
    END IF;
    IF EXISTS (SELECT 1 FROM notes_glossary WHERE organization_id IS NULL) THEN
        RAISE EXCEPTION
            'notes_glossary has rows with no organization: refusing to drop the '
            'old key. Resolve them before re-running the notes keys contract '
            '(task 3886).';
    END IF;

    SELECT conname INTO old_pk
      FROM pg_constraint
     WHERE conrelid = 'copilot_config'::regclass AND contype = 'p';

    IF old_pk IS DISTINCT FROM 'copilot_config_org_owner_pkey' THEN
        IF old_pk IS NOT NULL THEN
            EXECUTE format(
                'ALTER TABLE copilot_config DROP CONSTRAINT %I, '
                'ADD CONSTRAINT copilot_config_org_owner_pkey '
                'PRIMARY KEY USING INDEX copilot_config_org_owner_key',
                old_pk);
        ELSE
            ALTER TABLE copilot_config
                ADD CONSTRAINT copilot_config_org_owner_pkey
                PRIMARY KEY USING INDEX copilot_config_org_owner_key;
        END IF;
    END IF;
END $$;

COMMENT ON INDEX copilot_config_org_owner_pkey IS
    'Task 3844 and 3886: the primary key of copilot_config, one notes settings '
    'row per organization and member.';

DROP INDEX IF EXISTS notes_glossary_user_term_idx;

COMMENT ON INDEX notes_glossary_org_user_term_idx IS
    'Task 3844 and 3886: one glossary term per organization, member and '
    'case-folded term.';

COMMIT;
