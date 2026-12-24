-- ============================================================================
-- 833_pm_project_board_views.sql: one Board view for each node (task 6725).
--
-- What: a `pm_views` row of type `board` at position 200, for each project and
--       folder that has none below position 300.
-- Why:  project-docs/specs/project_management_app.md §3.9. The Projects page
--       keeps the hand order of the cards on the board view of the OPEN
--       project. Only a space got that view, so a drag in a child project did
--       not hold. The app now makes the view with each node
--       (`core.seed_order_board`). This file repairs the nodes made before.
--
-- ── The predicate ──────────────────────────────────────────────────────────
--
-- A member can save a board view of their own. The app stores it at position
-- 300, and the chat stores it with no position. Such a view is not the order
-- board, so "has a board view" is not enough: the test is "below 300".
--
-- ── The dates ──────────────────────────────────────────────────────────────
--
-- A new row takes `created_at` and `updated_at` of its project. The discard of
-- an import reads a view that is newer than the end of the run as the work of
-- a member (`import_discard.NODE_WORK_SQL`), and refuses. A row at `now()`
-- would block the discard of each recent import.
--
-- ── Row security ───────────────────────────────────────────────────────────
--
-- FORCE RLS binds a table owner that is not a superuser. So a role that RLS
-- binds fills the rows of each org in turn, in the shape of 794. The first
-- path sets no `app.tenant_id`.
--
-- R5: rows in a table that already carries `organization_id` and its policies.
-- R6: expand only. No DDL. The old code reads a new view as one more view.
--     The old code can make a project between this file and the restart, and
--     that project gets no board. Run this file again to repair it.
-- Idempotent: a node that has the view is left out.
-- Depends on: 146 (`pm_projects`, `pm_views`), 161 (`organization_id`).
-- Fence: tests/unit/test_project_board_views_r8.py (R8, this file as a bound
--   owner under FORCE and as a superuser).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $backfill_board_views$
DECLARE
    org uuid;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles
                WHERE rolname = current_user AND (rolsuper OR rolbypassrls)) THEN
        INSERT INTO pm_views (organization_id, project_id, name, view_type,
                              config, position, created_by, created_at, updated_at)
        SELECT p.organization_id, p.id, 'Board', 'board',
               '{"column_by": "status", "sort_by": "manual", "filters": {"include_subtree": true}}'::jsonb,
               200, p.created_by, p.created_at, p.created_at
          FROM pm_projects p
         WHERE NOT EXISTS (
               SELECT 1 FROM pm_views v
                WHERE v.project_id = p.id
                  AND v.organization_id = p.organization_id
                  AND v.view_type = 'board'
                  AND v.position < 300);
        RETURN;
    END IF;
    FOR org IN SELECT o.id FROM organization o LOOP
        PERFORM set_config('app.tenant_id', org::text, true);
        INSERT INTO pm_views (organization_id, project_id, name, view_type,
                              config, position, created_by, created_at, updated_at)
        SELECT p.organization_id, p.id, 'Board', 'board',
               '{"column_by": "status", "sort_by": "manual", "filters": {"include_subtree": true}}'::jsonb,
               200, p.created_by, p.created_at, p.created_at
          FROM pm_projects p
         WHERE p.organization_id = org
           AND NOT EXISTS (
               SELECT 1 FROM pm_views v
                WHERE v.project_id = p.id
                  AND v.organization_id = org
                  AND v.view_type = 'board'
                  AND v.position < 300);
    END LOOP;
    PERFORM set_config('app.tenant_id', '', true);
END
$backfill_board_views$;

COMMIT;
