-- ============================================================================
-- 808_package_install_role_map.sql - the roles of the members of one install
-- (WS-STU SHARE-1a, Metorite task 6550)
-- ============================================================================
-- Spec: project-docs/specs/ai_studio_rows/SHARE-1a.md · ai_studio.md §19.7 ·
--   R1 · R5 · R6.
--
-- R1: on 2026-12-23 main held 803 as its top file. Open PRs 4815, 4832, 4833
--   and 4835 held 804 and 805 twice each. So this file took 808. Check the number again at merge
--   (scripts/premerge.sh).
--
-- Why: a member who does not own a Studio app gets `read_only` for each
--   write. This map gives a member a role of the installed version, or the
--   reserved role `+editor`. The row rules of C8a then decide each record.
--
-- What: one nullable column on `package_install`, with no default.
--   * `role_map`: {"<role>": ["<subject>", ...]}. A subject is an address,
--     `group:<slug>` or `org` (D12). NULL means that the install gives no
--     role.
--   One named CHECK, `package_install_role_map`: a map is a JSON object that
--   holds a role, and its text holds at most 131072 bytes.
--
-- Who writes it: only `gateway/package_host/store.py` (`set_role_map`), for
--   the route `PUT /studio/packages/{id}/install/roles`. The store holds the
--   caps (20 roles, 200 subjects), the grammar and the names of the roles.
--   Fences: tests/unit/test_studio_package_install_r8.py and
--   tests/unit/test_studio_row_rules.py.
--
-- Expand only (R6): one new nullable column with no default and no
--   backfill, so the ALTER changes only the catalog. Old code names each
--   column of its INSERT and of its SELECT, so it never reads or writes this
--   column. The column does nothing while STUDIO_APP_ROLES_ORGS is empty. The
--   CHECK passes on each row that exists, so it goes in NOT VALID and the
--   file then validates it. Idempotent: ADD COLUMN IF NOT EXISTS, and the
--   CHECK is added only while `pg_constraint` lacks its name.
--
-- Tenancy (R5): `package_install` is tenant-scoped, with FORCE RLS and the
--   policy of 324. A new column changes neither. So this file adds no table,
--   no policy and no `gen_tenant_migration.EXEMPT` row. The generated schema
--   files hold no `run_as` column (as for 611), so none changes.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and the
--   resolve reads this table on each shell load. So the file sets
--   `lock_timeout` first, as 611 does.
--
-- Depends on: 324_package_registry.sql (the table).
-- Pinned by: tests/unit/test_studio_row_rules.py, which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE package_install ADD COLUMN IF NOT EXISTS role_map JSONB NULL;

DO $role_map$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'package_install_role_map') THEN
        ALTER TABLE package_install ADD CONSTRAINT package_install_role_map
            CHECK (role_map IS NULL
                   OR (jsonb_typeof(role_map) = 'object' AND role_map <> '{}'::jsonb
                       AND octet_length(role_map::text) <= 131072))
            NOT VALID;
    END IF;
END $role_map$;

ALTER TABLE package_install VALIDATE CONSTRAINT package_install_role_map;

COMMENT ON COLUMN package_install.role_map IS
    'WS-STU SHARE-1a. The members of each role of this install: {"<role>": ["<address>", "group:<slug>", "org"]}. NULL gives no role. Only gateway/package_host/store.py (set_role_map) writes it, and gateway/package_host/resolve.py (member_roles) reads it, behind STUDIO_APP_ROLES_ORGS.';
