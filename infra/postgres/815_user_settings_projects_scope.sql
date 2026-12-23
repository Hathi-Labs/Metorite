-- ============================================================================
-- 815_user_settings_projects_scope.sql - which projects the sidebar of a
-- person draws (WS-64 PJM-3, task 6513)
-- ============================================================================
-- Spec: project-docs/specs/one_projects_app.md §9g.3 rule 9 (D-OP-18)
-- · R5 · R6 · R8. R1: booked 2026-12-23. Check the number again at merge
-- (scripts/premerge.sh).
--
-- What: one nullable column, `user_settings.projects_scope TEXT`. `mine` draws
--   the projects that the person is in. `all` draws each project that the
--   person can see. NULL reads as `mine`, and so does each row stored before
--   this file. It is a view filter, and it gives no right.
--
-- Who writes it: only `PUT /projects/my/scope` (`routes/projects/scope.py`),
--   through the one write of the row (`tasks/settings.write_member_settings`).
-- Who reads it: only `GET /projects/tree`, for a holder of `data:org:read`,
--   while `PROJECT_MEMBERS_ORGS` holds the organization.
--
-- Expand only (R6): no default, no backfill, no NOT NULL and no rename. The
--   CHECK is new with the column, so no stored row can break it. Idempotent.
-- Tenancy (R5): the table carries `organization_id` and FORCE RLS already
--   (239, `generated/04_policies.sql`). A column changes neither.
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, so the file
--   sets `lock_timeout`. The runner tries an idempotent file again.
--
-- Depends on: 51_gtd_settings.sql, 239_user_settings_per_org.sql.
-- Pinned by: tests/unit/test_project_scope_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS projects_scope TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'user_settings_projects_scope_check'
          AND conrelid = 'user_settings'::regclass
    ) THEN
        ALTER TABLE user_settings
            ADD CONSTRAINT user_settings_projects_scope_check
            CHECK (projects_scope IS NULL OR projects_scope IN ('mine', 'all'));
    END IF;
END $$;
