-- ============================================================================
-- 725_team_channel_acts.sql — a write that a tag asks for parks for the
-- asker (FO-43c-2a, task 6099).
--
-- What:
--   * The CHECK `pm_decisions_source` of `pm_decisions` takes `channel` as
--     well as the three sources that it took before. A channel decision is
--     the My Day card of a write that a tag in a team channel asked for.
--   * `team_channel_acts`: one row for each write that a tag parks. It holds
--     the org, the channel, the asker, the decision and the digest of the
--     write. It holds the planned `project_id`, `title` and `description`,
--     the `task_id` (NULL until the settle of FO-43c-2b), the state and the
--     times. Each column that FO-43c-2b needs is here, so 2b adds no
--     migration (Q-D).
-- Why:  WS-47 FO-43c-2. project-docs/specs/whatsapp_assistant_channel.md
--       §19.3 FO-43c-2 (Q-C, Q-D and Q-E), and front_office_apps.md §2.7
--       rule 3a.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 649. The generated phase 4 carries the policy.
--   * An act names its channel by `(organization_id, channel_id)`, so it can
--     name a channel of its own org only. A foreign key check skips RLS, and
--     this key closes that gap (as in 649).
--   * One act for each decision: the unique index on
--     `(organization_id, decision_id)`.
--   * The state is `parked`, `running`, `done`, `refused` or `expired`. A
--     parked act holds no task.
--   * `gateway/team_channels/acts.py` is the one writer.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The CHECK of `source` widens. Old code writes the three old sources,
--     and each one still passes.
--   * One new table. No old code reads or writes it.
--   * Each NOT NULL column has a default, or a value that the one writer
--     always gives.
--
-- Each CHECK is added NOT VALID and then validated, as 359 does. The file
-- sets lock_timeout first, and the runner tries the whole file again on a
-- lock timeout.
-- Idempotent: DROP CONSTRAINT IF EXISTS then ADD, CREATE TABLE IF NOT
--   EXISTS, CREATE INDEX IF NOT EXISTS, and the RLS block only while FORCE
--   is off. A second run changes nothing.
-- Grants: none, as in 649 and 693. The default privileges of the schema
--   give the app role its rights on a new table.
-- Depends on: 332 and 359 (`pm_decisions`), 647 (`team_channels`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_channel_write_as_asker_r8.py (R8 and
--   hermetic, finds this file by CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- A team channel asks the asker: the source `channel`.
ALTER TABLE pm_decisions DROP CONSTRAINT IF EXISTS pm_decisions_source;
ALTER TABLE pm_decisions
    ADD CONSTRAINT pm_decisions_source
    CHECK (source IN ('align', 'auto', 'person', 'channel')) NOT VALID;
ALTER TABLE pm_decisions VALIDATE CONSTRAINT pm_decisions_source;

CREATE TABLE IF NOT EXISTS team_channel_acts (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    channel_id       UUID NOT NULL,
    -- The member who tagged the bot, in lower case, from the run.
    asker            TEXT NOT NULL,
    -- The My Day decision of the asker (`pm_decisions.id`).
    decision_id      UUID NOT NULL,
    -- The sha256 of the planned write (Q-E).
    write_digest     TEXT NOT NULL,
    -- The planned write. The personal project of the asker (Q-A).
    project_id       UUID NOT NULL,
    title            TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    state            TEXT NOT NULL DEFAULT 'parked',
    -- The task that the settle made. NULL until then.
    task_id          UUID NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    settled_at       TIMESTAMPTZ NULL,
    CONSTRAINT team_channel_acts_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT team_channel_acts_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_acts_state
        CHECK (state IN ('parked', 'running', 'done', 'refused', 'expired')),
    CONSTRAINT team_channel_acts_parked_has_no_task
        CHECK (state <> 'parked' OR task_id IS NULL),
    CONSTRAINT team_channel_acts_asker
        CHECK (asker = lower(asker) AND asker LIKE '%_@_%'),
    CONSTRAINT team_channel_acts_digest
        CHECK (write_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT team_channel_acts_title
        CHECK (char_length(title) BETWEEN 1 AND 300),
    CONSTRAINT team_channel_acts_description
        CHECK (char_length(description) <= 4000)
);

-- One act for each decision.
CREATE UNIQUE INDEX IF NOT EXISTS team_channel_acts_decision_key
    ON team_channel_acts (organization_id, decision_id);

-- The settle of FO-43c-2b reads the parked acts of one org.
CREATE INDEX IF NOT EXISTS idx_team_channel_acts_parked
    ON team_channel_acts (organization_id, created_at)
    WHERE state = 'parked';

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_acts')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_acts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_acts FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_acts_tenant_isolation
            ON team_channel_acts;
        CREATE POLICY team_channel_acts_tenant_isolation ON team_channel_acts
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_acts IS
    'FO-43c-2a (task 6099): one write that a tag in a team channel parked '
    'for the asker. Only gateway/team_channels/acts.py writes it. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;
