-- ============================================================================
-- 647_team_channel_policies.sql — the policy of a team channel (FO-43b,
-- task 5512).
--
-- What:
--   `team_channel_policies`: one row for each team channel. The row binds
--   the channel to one Metorite group (`group:<slug>`), and it holds the
--   scope that the bot may post there and the actions that its members may
--   ask for. A channel with no row reads nothing (D-CHT-1).
--   * `scope` is one JSON object with at most four keys: `apps`,
--     `projects`, `crm_kinds` and `fields`. The gateway checks the keys.
--     The empty object `{}` reads nothing.
--   * `actions` is a list of names. The closed list in the gateway is
--     empty, so each value is refused for now (A2).
-- Why:  WS-47 FO-43b. project-docs/specs/whatsapp_assistant_channel.md §19.3
--       FO-43b, and project-docs/specs/front_office_apps.md §2.7 rules 1
--       and 2.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 645. The generated phase 4 carries the policy.
--   * A policy names its channel by `(organization_id, channel_id)`, so it
--     can name a channel of its own org only. A foreign key check skips
--     RLS, and this key closes that gap (as in 645). The target is the
--     unique index `team_channels_org_id_key` of 645.
--   * One policy for each channel: the primary key is
--     `(organization_id, channel_id)`.
--   * `group_subject` is a whole `group:<slug>` subject in the folded form
--     of `normalize_grant_subject`.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it.
--   * Each NOT NULL column has a default, or a value that the one writer
--     (`gateway/team_channels/policy.py`) always gives.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and
--   the RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 645_team_channels.sql (`team_channels`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_channel_policy_r8.py (R8 and hermetic, finds
--   this file by CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_policies (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    -- The folded `group:<slug>` of `normalize_grant_subject`.
    group_subject    TEXT NOT NULL,
    -- At most four keys. The gateway checks them (FO-43b, A1).
    scope            JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- The closed list is in code (A2). No CHECK of the values.
    actions          TEXT[] NOT NULL DEFAULT '{}',
    -- The email of the admin, from the session.
    updated_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_policies_pkey
        PRIMARY KEY (organization_id, channel_id),
    CONSTRAINT team_channel_policies_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_policies_group_subject
        CHECK (group_subject LIKE 'group:_%'),
    CONSTRAINT team_channel_policies_scope
        CHECK (jsonb_typeof(scope) = 'object')
);

-- The gate of a group write reads the policies that bind one group.
CREATE INDEX IF NOT EXISTS idx_team_channel_policies_group
    ON team_channel_policies (organization_id, group_subject);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_policies')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_policies ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_policies FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_policies_tenant_isolation
            ON team_channel_policies;
        CREATE POLICY team_channel_policies_tenant_isolation ON team_channel_policies
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_policies IS
    'FO-43b (task 5512): the policy of one team channel. Only '
    'gateway/team_channels/policy.py writes it. No row reads nothing. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;
