-- ============================================================================
-- 705_team_chat_insights.sql: what happened in a team chat (TC-5a, task 6077).
--
-- What:
--   1. `team_channels.insight_seq` and `.insight_tries`: how far the job read
--      the group, and the failed tries at the next batch.
--   2. `uq_team_channel_messages_channel_id`: the target of the key of 3.
--   3. `team_channel_insights`: one insight of one message.
--   4. `team_channel_insight_marks`: what one member did with one insight.
--      TC-6 writes it. No code of this slice does.
-- Why:  D271. project-docs/specs/team_chats.md §3, §6.2 and §7.6, and D-TCH-9.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 693. The generated phase 4 carries each.
--   * An insight names its message by `(organization_id, channel_id,
--     message_id)`. So it can name a message of its own org and channel only.
--     A foreign key check skips RLS, and this key closes that gap. A delete of
--     the message deletes the insight. So the sweep, the remove of a group and
--     the purge need no new code.
--   * A mark names its insight by `(organization_id, insight_id)` for the same
--     reason, and it goes with its insight and with its member.
--   * An insight holds no words of the message, no sender and no time. The
--     label is the model's own line.
--   * The unique key of an insight starts with the three columns of its foreign
--     key, and the primary key of a mark starts with the two of its own. The
--     sweep deletes 1,000 messages in one statement, so each cascade needs its
--     index.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables, one nullable column, one column with a constant default
--     and one more unique index. The primary key makes it true already, so the
--     index can refuse no row. No old code reads or writes the new columns.
--
-- Idempotent: each statement has IF NOT EXISTS, and the RLS block runs only
--   while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 693_team_chats.sql and 09_app_user.sql.
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_chats_insights_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. How far the job read a group ─────────────────────────────────────────

BEGIN;

ALTER TABLE team_channels
    ADD COLUMN IF NOT EXISTS insight_seq BIGINT NULL;
ALTER TABLE team_channels
    ADD COLUMN IF NOT EXISTS insight_tries SMALLINT NOT NULL DEFAULT 0
    CONSTRAINT team_channels_insight_tries CHECK (insight_tries >= 0);

COMMENT ON COLUMN team_channels.insight_seq IS
    'TC-5a (task 6077): the seq up to which the job of the insights read the '
    'group. NULL means that it read nothing. team_chats.md §6.2.';

COMMENT ON COLUMN team_channels.insight_tries IS
    'TC-5a (task 6077): the bad answers at the next batch. The third one moves '
    'the group past it. team_chats.md §6.2.';

COMMIT;

-- ── 2. The key of a message ─────────────────────────────────────────────────

CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_messages_channel_id
    ON team_channel_messages (organization_id, channel_id, id);

-- ── 3. The insights ─────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_insights (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    message_id       UUID NOT NULL,
    kind             TEXT NOT NULL,
    -- One line that the model wrote. It is data and never an instruction.
    label            TEXT NOT NULL,
    due_on           DATE NULL,
    -- False when the model says that it is not sure.
    sure             BOOLEAN NOT NULL DEFAULT false,
    state            TEXT NOT NULL DEFAULT 'open',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_insights_message
        FOREIGN KEY (organization_id, channel_id, message_id)
        REFERENCES team_channel_messages (organization_id, channel_id, id)
        ON DELETE CASCADE,
    CONSTRAINT team_channel_insights_kind
        CHECK (kind IN ('promise', 'question', 'problem', 'decision')),
    CONSTRAINT team_channel_insights_label
        CHECK (char_length(label) BETWEEN 1 AND 120),
    CONSTRAINT team_channel_insights_state
        CHECK (state IN ('open', 'closed'))
);

-- One message gives one insight of each kind. It is the index of the foreign
-- key too, and of the read of one group.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_insights_message_kind
    ON team_channel_insights (organization_id, channel_id, message_id, kind);

-- The target of the key of a mark.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_insights_org_id
    ON team_channel_insights (organization_id, id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_insights')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_insights ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_insights FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_insights_tenant_isolation ON team_channel_insights;
        CREATE POLICY team_channel_insights_tenant_isolation ON team_channel_insights
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_insights IS
    'TC-5a (task 6077): one promise, question, problem or decision of a team '
    'chat. Only gateway/team_channels/insights.py writes it, and only a named '
    'reader of the group reads it. team_chats.md §3 and §6.2.';

COMMIT;

-- ── 4. The marks of a member ────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_insight_marks (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    insight_id       UUID NOT NULL,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    state            TEXT NOT NULL,
    -- The task that the member made. It has no key: TC-6 reads it as the member.
    task_id          UUID NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_insight_marks_pkey
        PRIMARY KEY (organization_id, insight_id, user_id),
    CONSTRAINT team_channel_insight_marks_insight
        FOREIGN KEY (organization_id, insight_id)
        REFERENCES team_channel_insights (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_insight_marks_state
        CHECK (state IN ('not_needed', 'task'))
);

-- The cascade of a member row.
CREATE INDEX IF NOT EXISTS idx_team_channel_insight_marks_user
    ON team_channel_insight_marks (user_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_insight_marks')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_insight_marks ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_insight_marks FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_insight_marks_tenant_isolation ON team_channel_insight_marks;
        CREATE POLICY team_channel_insight_marks_tenant_isolation ON team_channel_insight_marks
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_insight_marks IS
    'TC-5a (task 6077): what one member did with one insight. TC-6 writes it. '
    'team_chats.md §3 and §6.3.';

COMMIT;
