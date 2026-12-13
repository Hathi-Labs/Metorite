-- ============================================================================
-- 785_workflow_channel_post_levels.sql — the level of a channel post step
-- (CH-TEAM-2c, task 6009).
--
-- What:
--   * `workflow_channel_post_levels`: one row for each `channel_post` node of
--     a workflow that a member moved. It holds the level (`ask_each_run` or
--     `act_and_report`), the channel and the config digest of the step when
--     the owner moved it up, the version, who set it, when, and why.
--   * `team_channel_posts.decision_id` drops NOT NULL. A post at Act and
--     report has no decision.
--   * `team_channel_posts.level`: the level of the post. A row with no
--     decision must be `act_and_report` (a CHECK, NOT VALID, then VALIDATE).
-- Why:  WS-47 CH-TEAM-2. project-docs/specs/whatsapp_assistant_channel.md
--       §19.3 CH-TEAM-2c, D131.3, D131.5, D131.6 and D131.8.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 784. The generated phase 4 carries the policy.
--   * The key is `(organization_id, workflow_id, node_id)`. The workflow has
--     a foreign key with ON DELETE CASCADE, so a level goes with its workflow.
--   * `set_by` is a member email in lower case, or `system:workflow:<id>`
--     for a set-back by a run.
--   * `gateway/team_channels/post_levels.py` is the one writer.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it.
--   * `DROP NOT NULL` is an expand step. The code of 784 always writes a
--     decision, so each of its rows keeps the new CHECK.
--   * The new column `level` has a constant default, so the ADD is a change
--     of the catalog only. The code of 784 does not name it.
--   * Each CHECK is added NOT VALID, then VALIDATE runs in the same
--     transaction. The earlier ALTERs of `team_channel_posts` hold ACCESS
--     EXCLUSIVE until COMMIT, so reads and writes of the table wait for the
--     whole file, the VALIDATE scan too. The table is new in 784 and small,
--     so the wait is short. lock_timeout stops a long wait for the lock.
--
-- The file sets lock_timeout first, and the runner tries the whole file again
-- on a lock timeout.
-- Idempotent: CREATE TABLE IF NOT EXISTS, ADD COLUMN IF NOT EXISTS, each
--   CHECK only when it is missing, and the RLS block only while FORCE is off.
--   A second run changes nothing.
-- Grants: none, as in 784. The default privileges of the schema give the app
--   role its rights on a new table.
-- Depends on: 130 (`organization`), 132 (`workflows`), 784
--   (`team_channel_posts`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_workflow_channel_post_ladder_r8.py (R8),
--   tests/unit/test_workflow_channel_post_ladder.py (finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS workflow_channel_post_levels (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    workflow_id      UUID NOT NULL
                     REFERENCES workflows (id) ON DELETE CASCADE,
    node_id          TEXT NOT NULL,
    -- The channel of the step when the owner moved the level up.
    channel_id       UUID NOT NULL,
    level            TEXT NOT NULL DEFAULT 'ask_each_run',
    -- The sha256 of the channel id, the text, the refs and the owner.
    config_digest    TEXT NOT NULL,
    -- The published version that the owner moved up.
    version          INTEGER NOT NULL,
    set_by           TEXT NOT NULL,
    set_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The short code of the last move. Empty for an up-move.
    reason           TEXT NOT NULL DEFAULT '',
    CONSTRAINT workflow_channel_post_levels_pkey
        PRIMARY KEY (organization_id, workflow_id, node_id),
    CONSTRAINT workflow_channel_post_levels_level
        CHECK (level IN ('ask_each_run', 'act_and_report')),
    CONSTRAINT workflow_channel_post_levels_digest
        CHECK (config_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT workflow_channel_post_levels_set_by
        CHECK (set_by = lower(set_by) AND char_length(set_by) BETWEEN 3 AND 320),
    CONSTRAINT workflow_channel_post_levels_node
        CHECK (char_length(node_id) BETWEEN 1 AND 200),
    CONSTRAINT workflow_channel_post_levels_version
        CHECK (version >= 1),
    CONSTRAINT workflow_channel_post_levels_reason
        CHECK (char_length(reason) <= 200)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('workflow_channel_post_levels')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE workflow_channel_post_levels ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workflow_channel_post_levels FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS workflow_channel_post_levels_tenant_isolation
            ON workflow_channel_post_levels;
        CREATE POLICY workflow_channel_post_levels_tenant_isolation
            ON workflow_channel_post_levels
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE workflow_channel_post_levels IS
    'CH-TEAM-2c (task 6009): the level of one channel_post step of a workflow. '
    'Only gateway/team_channels/post_levels.py writes it. '
    'whatsapp_assistant_channel.md §19.3.';

-- ── The post ledger: a post at Act and report has no decision ──────────────

ALTER TABLE team_channel_posts ALTER COLUMN decision_id DROP NOT NULL;

ALTER TABLE team_channel_posts
    ADD COLUMN IF NOT EXISTS level TEXT NOT NULL DEFAULT 'ask_each_run';

DO $checks$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('team_channel_posts')
           AND conname = 'team_channel_posts_level'
    ) THEN
        ALTER TABLE team_channel_posts
            ADD CONSTRAINT team_channel_posts_level
            CHECK (level IN ('ask_each_run', 'act_and_report')) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('team_channel_posts')
           AND conname = 'team_channel_posts_decision_or_level'
    ) THEN
        ALTER TABLE team_channel_posts
            ADD CONSTRAINT team_channel_posts_decision_or_level
            CHECK (decision_id IS NOT NULL OR level = 'act_and_report') NOT VALID;
    END IF;
END
$checks$;

ALTER TABLE team_channel_posts VALIDATE CONSTRAINT team_channel_posts_level;
ALTER TABLE team_channel_posts VALIDATE CONSTRAINT team_channel_posts_decision_or_level;

COMMIT;
