-- ============================================================================
-- 557_pm_github_writeback.sql — the ledger of SF-8a: one row for each step
-- of the write-back that Metorite posted, or skipped, on a GitHub issue.
--
-- What: one new table, `pm_github_writeback`. The job kind
--       `github.writeback` (gateway/github_writeback.py) is the only writer.
--       After GitHub takes the comment, the handler writes the row with the
--       id of the comment, so a retry edits that comment and never posts a
--       second one. `state` is `posted`, or `skipped` when GitHub answers
--       403, 404, 410 or 422. A `skipped` row stops each later try of the
--       step. The ledger keys on `repo_id`, the number that GitHub gives the
--       repo, so a rename of the repo does not break it.
--       The table holds no task text, no comment body and no member email.
-- Why:  WS-SF SF-8a, task 4315, spec project-docs/specs/software_factory.md
--       §4.3.3.
-- Depends on: 130_org_access_control.sql (organization).
--
-- Expand only (R6): one new table and one new unique index. No rename, no
-- drop, no UPDATE, and no change to an existing table. Old code names no new
-- object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE UNIQUE INDEX IF NOT EXISTS, and an RLS block guarded on
-- relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 538_pm_release_events.sql. `REFERENCES` comes before `DEFAULT`, because the
-- tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two
-- with no comma between. The foreign key is inline, never
-- `ADD CONSTRAINT <table>_org_fk`, because generated phase 3 adds that name.
-- The org of a new row comes from the DEFAULT, the bound tenant. No GRANT:
-- the roles of 130 hold the default privileges.
-- The number is taken at build time (R1). It is booked for this lane in
-- ~/lanes/migration-numbers.tsv (547, task 4315). Main held 541 on
-- 2026-11-30. The merge gate renumbered it to 557 above main's 554 (CIV-RN,
-- 2026-11-30). Check it again at merge. The tests find this file by CONTENT,
-- never by number.
--
-- Fences: tests/unit/test_github_writeback_r8.py (FORCE RLS as a role that is
-- not a superuser, not the owner and not BYPASSRLS, the unique key, and two
-- orgs that never meet), tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_github_writeback (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The number that GitHub gives the repo. A rename keeps it.
    repo_id          BIGINT NOT NULL
                     CONSTRAINT pm_github_writeback_repo_id_positive
                     CHECK (repo_id > 0),
    issue_number     INTEGER NOT NULL
                     CONSTRAINT pm_github_writeback_issue_number_positive
                     CHECK (issue_number > 0),
    step             TEXT NOT NULL
                     CONSTRAINT pm_github_writeback_step
                     CHECK (step IN ('triaged', 'in_progress', 'live')),
    -- The id of the comment on GitHub. NULL for a step that GitHub refused
    -- before a comment existed.
    comment_id       BIGINT NULL
                     CONSTRAINT pm_github_writeback_comment_id_positive
                     CHECK (comment_id IS NULL OR comment_id > 0),
    state            TEXT NOT NULL
                     CONSTRAINT pm_github_writeback_state
                     CHECK (state IN ('posted', 'skipped')),
    posted_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row for each step of one issue. A retry finds it and edits.
CREATE UNIQUE INDEX IF NOT EXISTS pm_github_writeback_key
    ON pm_github_writeback (organization_id, repo_id, issue_number, step);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_github_writeback')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_github_writeback ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_github_writeback FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_github_writeback_tenant_isolation ON pm_github_writeback;
        CREATE POLICY pm_github_writeback_tenant_isolation ON pm_github_writeback
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_github_writeback IS
    'WS-SF SF-8a: one write-back step on a GitHub issue, posted or skipped. '
    'Only gateway/github_writeback.py writes it. software_factory.md §4.3.3.';

COMMIT;
