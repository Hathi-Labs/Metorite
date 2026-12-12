-- ============================================================================
-- 772_team_channel_posts.sql — the post ledger of a team channel (CH-TEAM-2b,
-- task 6008).
--
-- What:
--   * `team_channel_posts`: one row for each post that a workflow step
--     `channel_post` tries after the owner's approval. It holds the org, the
--     channel, the workflow, the run, the node, the reader, the decision, the
--     digest of the post, the state, the reason and the times.
-- Why:  WS-47 CH-TEAM-2. project-docs/specs/whatsapp_assistant_channel.md
--       §19.3 CH-TEAM-2 decision 6 and CH-TEAM-2b. The row gives the daily
--       count of the cap, the audit row of front_office_apps.md §2.7 rule 9,
--       and one send for each `(run, node)` on a resume.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 725. The generated phase 4 carries the policy.
--   * No foreign key to `team_channels`. The row is an audit row, so it stays
--     when the channel goes. RLS and the org key keep it in its own org.
--   * One row for each `(organization_id, run_id, node_id)`: the unique index.
--     A second resume of the same run finds the row, and nothing goes again.
--   * The state is `sending`, `sent`, `unsure`, `refused` or `failed`. A
--     parked post has no row until it resumes. `unsure` means that the mail
--     may have gone: a raise or a cancel after the send started. `sending`,
--     `sent` and `unsure` count toward the daily cap.
--   * `gateway/team_channels/posts.py` is the one writer.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it.
--   * Each NOT NULL column has a default, or a value that the one writer
--     always gives. No column is a nullable time.
--
-- The file sets lock_timeout first, and the runner tries the whole file again
-- on a lock timeout.
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Grants: none, as in 649, 693 and 725. The default privileges of the schema
--   give the app role its rights on a new table.
-- Depends on: 130 (`organization`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_workflow_channel_post_r8.py (R8),
--   tests/unit/test_workflow_channel_post.py (finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS team_channel_posts (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    channel_id       UUID NOT NULL,
    workflow_id      UUID NOT NULL,
    run_id           UUID NOT NULL,
    node_id          TEXT NOT NULL,
    -- The member who posts, in lower case: the workflow owner.
    reader           TEXT NOT NULL,
    -- The parked decision that approved the post (`pm_decisions.id`).
    decision_id      UUID NOT NULL,
    -- The sha256 of the channel id, the text, the refs and the reader.
    post_digest      TEXT NOT NULL,
    state            TEXT NOT NULL DEFAULT 'sending',
    -- The short code of a refusal or a failure. Empty for a post that went.
    reason           TEXT NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_posts_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT team_channel_posts_state
        CHECK (state IN ('sending', 'sent', 'unsure', 'refused', 'failed')),
    CONSTRAINT team_channel_posts_reader
        CHECK (reader = lower(reader) AND reader LIKE '%_@_%'),
    CONSTRAINT team_channel_posts_digest
        CHECK (post_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT team_channel_posts_node
        CHECK (char_length(node_id) BETWEEN 1 AND 200),
    CONSTRAINT team_channel_posts_reason
        CHECK (char_length(reason) <= 200)
);

-- One post for each node of each run.
CREATE UNIQUE INDEX IF NOT EXISTS team_channel_posts_run_node_key
    ON team_channel_posts (organization_id, run_id, node_id);

-- The daily count of one channel.
CREATE INDEX IF NOT EXISTS idx_team_channel_posts_channel_day
    ON team_channel_posts (organization_id, channel_id, created_at);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_posts')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_posts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_posts FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_posts_tenant_isolation
            ON team_channel_posts;
        CREATE POLICY team_channel_posts_tenant_isolation ON team_channel_posts
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_posts IS
    'CH-TEAM-2b (task 6008): one post of a workflow step to a team channel. '
    'Only gateway/team_channels/posts.py writes it. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;
