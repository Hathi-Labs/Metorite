-- ============================================================================
-- 538_pm_release_events.sql — the release record of SW-72: one row for each
-- release that a deploy proved live.
--
-- What: one new table, `pm_release_events`, and three indexes. The deploy
--       workflow job `release-record` posts a signed record to
--       `POST /releases` (gateway/routes/releases.py). That route is the only
--       writer. It runs one INSERT ... ON CONFLICT DO UPDATE in
--       tenant_session(RELEASE_RECORD_ORG). A second post of one served
--       commit merges `pr_refs` as a union, cut at 500. The org comes only
--       from the box setting, never from the body.
--       `pr_refs` holds the merged pull requests of the release, each as the
--       key of `pm_task_refs.ref`: `owner/repo#N` in lower case
--       (gateway/routes/projects/refs_classify.py). The read
--       `work_stage.release_records` joins the two tables on that key and
--       derives the stages `release` and `live`. No stage is stored.
-- Why:  WS-MCP SW-72, task 4251, spec project-docs/specs/agent_coordination.md
--       row SW-72 and the table of the stages (SW-71).
-- Depends on: 130_org_access_control.sql (organization),
--       255_pm_task_refs.sql (the ref key that `pr_refs` holds).
--
-- Expand only (R6): one new table and three new indexes. No rename, no drop,
-- no UPDATE, and no change to an existing table. Old code names no new
-- object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE [UNIQUE] INDEX IF NOT EXISTS, and an RLS block guarded on
-- relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 255_pm_task_refs.sql. `REFERENCES` comes before `DEFAULT`, because the
-- tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two
-- with no comma between. The foreign key is inline, never
-- `ADD CONSTRAINT <table>_org_fk`, because generated phase 3 adds that name.
-- The org of a new row comes from the DEFAULT, the bound tenant. No GRANT:
-- the roles of 130 hold the default privileges.
-- The CHECKs repeat the shapes that the route checks, so a row of another
-- shape can never land.
-- The number is taken at build time (R1). It is booked for this lane in
-- ~/lanes/migration-numbers.tsv (532, task 4251). Main held 528 on
-- 2026-11-29. Check it again at merge. The tests find this file by CONTENT,
-- never by number.
--
-- Fences: tests/unit/test_release_events_r8.py (FORCE RLS as a role that is
-- not a superuser, not the owner and not BYPASSRLS, the replay key, and the
-- read), tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_release_events (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    repository       TEXT NOT NULL
                     CONSTRAINT pm_release_events_repository_shape
                     CHECK (repository ~ '^[a-z0-9._-]{1,100}/[a-z0-9._-]{1,100}$'),
    release_sha      TEXT NOT NULL
                     CONSTRAINT pm_release_events_release_sha_shape
                     CHECK (release_sha ~ '^[0-9a-f]{40}$'),
    served_sha       TEXT NOT NULL
                     CONSTRAINT pm_release_events_served_sha_shape
                     CHECK (served_sha ~ '^[0-9a-f]{40}$'),
    applied_sha      TEXT NULL
                     CONSTRAINT pm_release_events_applied_sha_shape
                     CHECK (applied_sha IS NULL OR applied_sha ~ '^[0-9a-f]{40}$'),
    base_sha         TEXT NULL
                     CONSTRAINT pm_release_events_base_sha_shape
                     CHECK (base_sha IS NULL OR base_sha ~ '^[0-9a-f]{40}$'),
    -- The merged pull requests of the release, each `owner/repo#N` in lower
    -- case, the key of pm_task_refs.ref.
    pr_refs          TEXT[] NOT NULL DEFAULT '{}'
                     CONSTRAINT pm_release_events_pr_refs_count
                     CHECK (cardinality(pr_refs) <= 500),
    -- The JSON object that GET /version served when the record was made.
    version_line     JSONB NOT NULL
                     CONSTRAINT pm_release_events_version_line_shape
                     CHECK (jsonb_typeof(version_line) = 'object'
                            AND octet_length(version_line::text) <= 8192),
    run_url          TEXT NULL
                     CONSTRAINT pm_release_events_run_url_shape
                     CHECK (run_url IS NULL
                            OR (run_url ~ '^https://github\.com/'
                                AND char_length(run_url) <= 300)),
    released_at      TIMESTAMPTZ NOT NULL,
    live_at          TIMESTAMPTZ NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The replay key. A second post of one served commit finds it. The route
-- merges its new refs, or answers {"duplicate": true} when nothing changes.
CREATE UNIQUE INDEX IF NOT EXISTS pm_release_events_key
    ON pm_release_events (organization_id, repository, served_sha);

-- The read joins on `pr_refs @> ARRAY[ref]`.
CREATE INDEX IF NOT EXISTS pm_release_events_pr_refs_idx
    ON pm_release_events USING gin (pr_refs);

-- The newest releases of one org.
CREATE INDEX IF NOT EXISTS pm_release_events_org_released_idx
    ON pm_release_events (organization_id, released_at DESC);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_release_events')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_release_events ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_release_events FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_release_events_tenant_isolation ON pm_release_events;
        CREATE POLICY pm_release_events_tenant_isolation ON pm_release_events
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_release_events IS
    'WS-MCP SW-72: one release that a deploy proved live. Only '
    'routes/releases.py writes it. work_stage.release_records reads it. '
    'agent_coordination.md row SW-72.';

COMMIT;
