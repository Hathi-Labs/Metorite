-- ============================================================================
-- 804_pm_project_grants_role.sql - the role of a person or a group in a project
-- (WS-64 PJM-1, D-OP-18, Metorite task 6511)
-- ============================================================================
-- Spec: project-docs/specs/one_projects_app.md §9f.3 rules 2 and 3 · R1 · R5 · R6.
--
-- R1: check the number again at merge (scripts/premerge.sh).
--
-- Why: a grant says who sees a project. It does not say who runs it, so only
--   a lead or an org admin could add a person or change the project.
--
-- What: one column on `pm_project_grants`, `role text`, nullable, with no
--   default and no backfill. NULL reads as 'member'. The first CHECK holds the
--   two words. The second keeps 'admin' off the `org` grant, so "everyone" is
--   never a project admin.
--
-- Who writes it: `tree.create_grant` and `authority.grant_lead`, while PROJECT_MEMBERS_ORGS holds the
--   org. Who reads it: `authority.project_reach` and `authority.project_admins`,
--   under the same flag. Flag off, the column changes nothing.
--
-- R6, expand only: old code names no new column, so it runs on the new schema
--   unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`, and a guard on each constraint.
--
-- Tenancy (R5): no new table. `pm_project_grants` is tenant-scoped with FORCE
--   RLS, and the new column falls under its policies.
--
-- The locks: `ADD COLUMN` and `ADD CONSTRAINT` take ACCESS EXCLUSIVE for a
--   moment. NOT VALID keeps the scan out of that lock. VALIDATE then scans
--   under a lock that lets each read and write go on.
--
-- Pinned by: tests/unit/test_project_members_r8.py, which finds this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE pm_project_grants
    ADD COLUMN IF NOT EXISTS role TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'pm_project_grants'::regclass
           AND conname = 'pm_project_grants_role_check'
    ) THEN
        ALTER TABLE pm_project_grants
          ADD CONSTRAINT pm_project_grants_role_check
          CHECK (role IN ('member', 'admin')) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'pm_project_grants'::regclass
           AND conname = 'pm_project_grants_org_role_check'
    ) THEN
        ALTER TABLE pm_project_grants
          ADD CONSTRAINT pm_project_grants_org_role_check
          CHECK (subject <> 'org' OR role IS DISTINCT FROM 'admin') NOT VALID;
    END IF;
END $$;

ALTER TABLE pm_project_grants VALIDATE CONSTRAINT pm_project_grants_role_check;
ALTER TABLE pm_project_grants VALIDATE CONSTRAINT pm_project_grants_org_role_check;
