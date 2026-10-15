-- ============================================================================
-- 272_pm_notification_prefs.sql — what a member does not want to hear about,
-- and a sixth notification kind.
--
-- What: one new table and one wider CHECK.
--       * `pm_notification_prefs` holds one row for each thing a member
--         silenced. The key is (organization_id, member_email, project_id,
--         kind), unique with NULLS NOT DISTINCT. Two shapes are in use:
--           - `kind` set and `project_id` NULL: a global opt-out of that kind.
--           - `project_id` set and `kind` NULL: a mute of that project and of
--             every project below it.
--         The table has NO kind CHECK on purpose (D-a). The gateway checks a
--         kind against `NOTIFICATION_KINDS` and answers 422 for an unknown
--         one, so a new kind needs no migration here.
--       * `pm_notifications_kind_check` gains `status_changed`, by DROP and
--         ADD as 214 and 267 do. `NOTIFICATION_KINDS` in
--         gateway/routes/projects/notifications.py gains the same kind.
--       `notify()` reads the table after `deliverable()`, so one silenced row
--       stops the Projects bell, the shell bell, My Day and Reach together.
-- Why:  WS-27aq-1, spec project-docs/specs/project_management_app.md, the box
--       "Audit outcome 2026-10-16 — WS-27aq-1" (D-a to D-i).
-- Depends on: 130_org_access_control.sql (organization), 146_projects.sql
--       (pm_projects), 152_projects_notifications.sql, 214 and 267 (the last
--       definition of pm_notifications_kind_check).
--
-- Expand only (R6): one new table, its indexes, and a CHECK that only
-- WIDENS. No rename and no drop of data. Old code never reads the table and
-- never writes `status_changed`, so the gateway that runs before the restart
-- keeps working against the new schema.
-- ⚠️ `UNIQUE NULLS NOT DISTINCT` needs Postgres 15 or later. Production and
-- the scratch ladder run 16. Without it, two global rows of one kind would
-- both insert, because a plain UNIQUE treats each NULL `project_id` as new.
-- tests/unit/test_projects_notification_prefs_r8.py proves the upsert keeps
-- one row on a real database (R8).
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, the RLS block guarded on relforcerowsecurity,
-- and a DROP IF EXISTS before the ADD of the CHECK. A second run changes
-- nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 267_pm_agent_runs.sql. `REFERENCES` comes before `DEFAULT`, because the
-- tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two
-- with no comma between. The organization comes from the bound session (the
-- column default), and the member comes from the identity, never from
-- request input.
-- The number is taken at build time (R1). On 2026-10-16 origin/main held
-- 270, so this file took 271. The R1 check before handover found
-- `271_reach_requests.sql` merged on main the same day, so this file takes
-- 272. Check it again at merge.
-- Pinned by tests/unit/test_projects_notification_prefs_r8.py, which finds
-- this file by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS pm_notification_prefs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL
                    REFERENCES organization (id) ON DELETE CASCADE
                    DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The member, from the session. Lower case, and never an agent: an agent
    -- gets no notification (rule 2 of notifications.py), so it has nothing to
    -- silence.
    member_email    TEXT NOT NULL,
    -- NULL means every project. CASCADE: a mute of a deleted project is a
    -- mute of nothing.
    project_id      UUID NULL REFERENCES pm_projects (id) ON DELETE CASCADE,
    -- NULL means every kind that a preference can silence. No CHECK (D-a).
    kind            TEXT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pm_notification_prefs_member_is_human
        CHECK (member_email NOT LIKE 'agent:%' AND member_email <> ''),
    CONSTRAINT pm_notification_prefs_member_lowercased
        CHECK (member_email = lower(member_email)),
    -- One row for each silenced thing. NULLS NOT DISTINCT makes a second
    -- global opt-out of one kind a conflict, so the PUT stays idempotent.
    CONSTRAINT pm_notification_prefs_one
        UNIQUE NULLS NOT DISTINCT (organization_id, member_email, project_id, kind)
);

-- A delete of a project cascades here through `project_id`. Without an index,
-- each such delete reads the whole table.
CREATE INDEX IF NOT EXISTS pm_notification_prefs_project
    ON pm_notification_prefs (project_id)
    WHERE project_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_notification_prefs')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_notification_prefs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_notification_prefs FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_notification_prefs_tenant_isolation
            ON pm_notification_prefs;
        CREATE POLICY pm_notification_prefs_tenant_isolation ON pm_notification_prefs
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_notification_prefs IS
    'WS-27aq-1: one row for each thing a member silenced. kind set and '
    'project_id NULL is a global opt-out of that kind. project_id set and kind '
    'NULL mutes that project and every project below it. notify() reads it. '
    'Only routes/projects/notifications.py writes it.';

-- The notification of a status move (D-e, D-f). WIDENS the CHECK that 267
-- last defined. tests/unit/test_projects_notifications.py reads the whole
-- ladder and holds the last definition to NOTIFICATION_KINDS.
ALTER TABLE pm_notifications DROP CONSTRAINT IF EXISTS pm_notifications_kind_check;

ALTER TABLE pm_notifications
    ADD CONSTRAINT pm_notifications_kind_check
    CHECK (kind IN ('assigned', 'mention', 'comment', 'nudge', 'agent_question',
                    'status_changed'));

COMMIT;
