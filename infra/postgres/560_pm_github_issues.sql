-- ============================================================================
-- 560_pm_github_issues.sql — GitHub issues on the board: one row for each
-- repository of an organization, and one row for each issue.
--
-- What: two new tables.
--       `pm_github_repos` holds the opt-in of one repository of the GitHub
--       App installation: the repo id, the installation id, the full name,
--       the switch with its time and admin, the intake project, the linked
--       project (SF-7a), the cursor of the reconcile poll and the second
--       opt-in of SF-8 (`writeback_enabled`, which SF-7 does not use).
--       `pm_github_issues` holds one row for each issue that became a task:
--       the task, the last `updated_at` and state of GitHub, the hash of the
--       last issue text seen, the hash of the text last written to the task,
--       the type last written and the marks of the events already applied.
--       A deleted task keeps its row with a NULL `task_id`. That row is the
--       tombstone, so Metorite never creates the task again. The tables hold
--       NO issue text. Only gateway/github_issues.py writes them.
-- Why:  WS-SF SF-7 (task 4314), spec project-docs/specs/software_factory.md
--       §4.2 and §4.2.1.
-- Depends on: 130_org_access_control.sql (organization), 146_projects.sql
--       (pm_projects, pm_tasks), 161_projects_tenancy.sql (the org of both).
--
-- Expand only (R6): two new tables and their indexes. No rename, no drop, and
-- no change to an existing table. Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS, CREATE
-- INDEX IF NOT EXISTS, CREATE OR REPLACE FUNCTION and an RLS block guarded on
-- relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK on each table.
-- `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The number is booked for task 4314 (R1). Check it again at merge.
-- Pinned by tests/unit/test_github_issues_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_github_repos (
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The numeric id of GitHub. It is the key, so a rename keeps the row.
    repo_id            BIGINT NOT NULL,
    installation_id    BIGINT NOT NULL,
    full_name          TEXT NOT NULL,
    -- The opt-in. It is the only switch of the issues of this repo.
    issues_enabled     BOOLEAN NOT NULL DEFAULT false,
    enabled_at         TIMESTAMPTZ NULL,
    -- The admin who turned the repo on. The vector job can bill this member.
    enabled_by         TEXT NULL,
    -- The second opt-in, of SF-8 (task 4315): write-back. SF-7 never reads
    -- or writes it. A NULL reads as off.
    writeback_enabled  BOOLEAN DEFAULT false,
    intake_project_id  UUID NULL
                       REFERENCES pm_projects (id) ON DELETE SET NULL,
    -- SF-7a (§4.2.1). One project links to one repo at most.
    linked_project_id  UUID NULL
                       REFERENCES pm_projects (id) ON DELETE SET NULL,
    -- The `updated_at` up to which the reconcile has applied every issue.
    cursor_at          TIMESTAMPTZ NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, repo_id),
    CONSTRAINT pm_github_repos_ids CHECK (repo_id > 0 AND installation_id > 0),
    CONSTRAINT pm_github_repos_opt_in
        CHECK (NOT issues_enabled OR enabled_at IS NOT NULL)
);

CREATE UNIQUE INDEX IF NOT EXISTS pm_github_repos_linked_project_idx
    ON pm_github_repos (linked_project_id)
    WHERE linked_project_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS pm_github_repos_intake_project_idx
    ON pm_github_repos (intake_project_id)
    WHERE intake_project_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS pm_github_issues (
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    repo_id            BIGINT NOT NULL,
    issue_number       INTEGER NOT NULL,
    -- NULL means that a person deleted the task. The row stays (tombstone).
    task_id            UUID NULL
                       REFERENCES pm_tasks (id) ON DELETE SET NULL,
    -- The `updated_at` of GitHub of the newest event applied.
    issue_updated_at   TIMESTAMPTZ NOT NULL,
    state              TEXT NOT NULL,
    -- SHA-256 of the last issue title and body seen.
    seen_hash          TEXT NOT NULL,
    -- SHA-256 of the title and description that Metorite last wrote.
    written_hash       TEXT NOT NULL,
    -- The type that Metorite last wrote. No key: it is a mark, not a link.
    written_type_id    UUID NULL,
    -- The events of `issue_updated_at` that were applied, as digests.
    seen_events        TEXT[] NOT NULL DEFAULT '{}',
    -- The `updated_at` of the last reopen that was handled.
    reopened_at        TIMESTAMPTZ NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, repo_id, issue_number),
    CONSTRAINT pm_github_issues_repo_fkey
        FOREIGN KEY (organization_id, repo_id)
        REFERENCES pm_github_repos (organization_id, repo_id) ON DELETE CASCADE,
    CONSTRAINT pm_github_issues_number CHECK (issue_number > 0),
    CONSTRAINT pm_github_issues_state CHECK (state IN ('open', 'closed'))
);

CREATE INDEX IF NOT EXISTS pm_github_issues_task_idx
    ON pm_github_issues (task_id)
    WHERE task_id IS NOT NULL;

-- The cap of new tasks of one repo in 24 hours reads this.
CREATE INDEX IF NOT EXISTS pm_github_issues_created_idx
    ON pm_github_issues (organization_id, repo_id, created_at);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_github_repos')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_github_repos ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_github_repos FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_github_repos_tenant_isolation ON pm_github_repos;
        CREATE POLICY pm_github_repos_tenant_isolation ON pm_github_repos
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_github_issues')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_github_issues ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_github_issues FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_github_issues_tenant_isolation ON pm_github_issues;
        CREATE POLICY pm_github_issues_tenant_isolation ON pm_github_issues
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_github_repos IS
    'WS-SF SF-7: the opt-in of one repository of the GitHub App. Only '
    'gateway/github_issues.py writes it. software_factory.md §4.2.';
COMMENT ON TABLE pm_github_issues IS
    'WS-SF SF-7: one row for each GitHub issue that became a task. Keys, '
    'hashes, times and a state only, never issue text. A NULL task_id is the '
    'tombstone. Only gateway/github_issues.py writes it. '
    'software_factory.md §4.2.';

-- A key names a project or a task of the SAME organization (R5, the fence of
-- tests/unit/test_pm_fk_same_org_r8.py: `test_every_pm_key_has_a_guard`). A
-- foreign key check ignores RLS, so the database refuses it here. Each check
-- runs on an INSERT, and on an UPDATE that changes the key or the org. So a
-- delete that sets a key to NULL passes, also when the other key names a row
-- that the same delete removes.
CREATE OR REPLACE FUNCTION pm_github_repos_same_org() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
    moved BOOLEAN := TG_OP = 'INSERT';
BEGIN
    IF TG_OP = 'UPDATE' THEN
        moved := NEW.organization_id IS DISTINCT FROM OLD.organization_id;
    END IF;
    IF NEW.intake_project_id IS NOT NULL
       AND (moved OR NEW.intake_project_id IS DISTINCT FROM OLD.intake_project_id)
       AND NOT EXISTS (SELECT 1 FROM pm_projects
                        WHERE id = NEW.intake_project_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_github_repos: the intake project is not a project of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.linked_project_id IS NOT NULL
       AND (moved OR NEW.linked_project_id IS DISTINCT FROM OLD.linked_project_id)
       AND NOT EXISTS (SELECT 1 FROM pm_projects
                        WHERE id = NEW.linked_project_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_github_repos: the linked project is not a project of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS pm_github_repos_same_org ON pm_github_repos;
CREATE TRIGGER pm_github_repos_same_org
    BEFORE INSERT OR UPDATE OF organization_id, intake_project_id, linked_project_id
    ON pm_github_repos
    FOR EACH ROW EXECUTE FUNCTION pm_github_repos_same_org();

CREATE OR REPLACE FUNCTION pm_github_issues_same_org() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
    moved BOOLEAN := TG_OP = 'INSERT';
BEGIN
    IF TG_OP = 'UPDATE' THEN
        moved := NEW.organization_id IS DISTINCT FROM OLD.organization_id
                 OR NEW.task_id IS DISTINCT FROM OLD.task_id;
    END IF;
    IF NEW.task_id IS NOT NULL AND moved
       AND NOT EXISTS (SELECT 1 FROM pm_tasks
                        WHERE id = NEW.task_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_github_issues: the task is not a task of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS pm_github_issues_same_org ON pm_github_issues;
CREATE TRIGGER pm_github_issues_same_org
    BEFORE INSERT OR UPDATE OF organization_id, task_id
    ON pm_github_issues
    FOR EACH ROW EXECUTE FUNCTION pm_github_issues_same_org();

COMMIT;
