-- ============================================================================
-- 734_org_group_force_rls.sql — the groups of one company are visible only to
-- that company (task 6061, slice 6061b).
--
-- What: `org_group` gets the tenant policy of every other tenant table, and
--       ENABLE and FORCE row level security. Nothing else changes.
-- Why:  `org_group` was on the EXEMPT list of scripts/gen_tenant_migration.py
--       ("carries organization_id since 138"). A slug is unique only inside one
--       organization. Two reads that named no organization showed the groups of
--       every company (task 6042). Each SQL statement names the org now, and
--       this file makes the database hold the same rule.
--
-- ── The policy ──────────────────────────────────────────────────────────────
--
--   The NULLIF form of 608 (tests/unit/test_tenant_policy_nullif.py). An unset
--   or empty app.tenant_id matches no row, and an INSERT that names another
--   organization fails WITH CHECK (42501).
--
-- ── Expand only (R6) ────────────────────────────────────────────────────────
--
--   The code that runs before this file is the code of 6061a. Each read of
--   `org_group` in it already runs in a bound tenant session, or it joins
--   `org_group_member` or `app_user` with an INNER JOIN. Those two tables have
--   FORCE row level security since generated phase 4, so an unbound read of
--   the join already finds no row. The list of readers and their binding is in
--   tests/unit/test_org_group_rls_r8.py.
--   A role with BYPASSRLS, or a superuser, sees no change at all.
--   ⚠️ A later migration that writes `org_group` must bind `app.tenant_id`. On
--   Cloud SQL the migration owner does not bypass RLS. An unbound UPDATE or
--   DELETE then changes 0 rows and raises no error.
--   A foreign key check and an ON DELETE CASCADE ignore row level security, so
--   `org_group_member` and the purge of an organization work as before.
--
-- ── How it runs ─────────────────────────────────────────────────────────────
--
--   One DO block, so one transaction. It holds one ACCESS EXCLUSIVE lock on
--   `org_group` for an instant, under lock_timeout. The policy comes first, so
--   no moment exists where row security is on and no policy admits a row.
--   Idempotent: DROP POLICY IF EXISTS, then CREATE. ENABLE and FORCE on a
--   table that has them change nothing. A second run gives the same state.
--
-- Depends on: 138_groups_and_session_participants.sql (`org_group`).
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_org_group_rls_r8.py (R8, finds this file by NAME
--   pattern), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_tenant_policy_nullif.py,
--   tests/unit/test_org_group_reads_name_the_org.py.
-- ============================================================================

SET lock_timeout = '5s';

DO $rls$
BEGIN
    DROP POLICY IF EXISTS org_group_tenant_isolation ON org_group;
    CREATE POLICY org_group_tenant_isolation ON org_group
        USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    ALTER TABLE org_group ENABLE ROW LEVEL SECURITY;
    ALTER TABLE org_group FORCE  ROW LEVEL SECURITY;
END
$rls$;
