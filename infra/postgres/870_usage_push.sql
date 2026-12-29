-- ============================================================================
-- 870_usage_push.sql - what the box pushed of module use to the Console, and
--                      whom the Console must forget (USG-3, Metorite task 7036)
-- ============================================================================
-- Spec: project-docs/specs/operator_usage_analytics.md §5.3.
-- R1 · R5 · R6.
--
-- R1: main holds 869 (task 7002) on 2026-12-29, so this file takes 870. Check the
--   number again at merge (scripts/premerge.sh).
--
-- What:
--   `usage_push_mark` holds the SHA-256 of the rows of one person and India day
--     that the Console accepted or refused. A day with an equal digest is not
--     sent again. `refused_on` is the India day of a refusal, and the same rows go
--     again on the next one.
--   `usage_push_member` holds each person of whom the box ever sent a row. The
--     job commits the row before the first send. It is the evidence of a forget.
--     `dropped_on` is the India day on which the Console last said that it holds
--     no membership of the person. The job does not send the person again that day.
--   `usage_forget` holds the address of a purged person who was sent, until the
--     Console says that it deleted the named rows.
--   `usage_push_refused` holds each day of which the Console refused a batch, until
--     it took rows of the day and no mark of the day has `refused_on`. `told` is true when the Console knows that
--     the day is not measured, and each send of the day sets it back. It names no
--     person.
--
-- 🔴 `usage_forget` is the ONE table of these four that holds an address. It
--   holds one only for a person who was sent. A person who was never sent
--   leaves no row. The row goes after a 200 to a send at least 1 hour after
--   `created_at`, or after 13 months at the latest.
--
-- Who writes them: `gateway/usage_push.py` only. The job writes the marks and
--   the members for an org in USAGE_PUSH_ORGS. The default is empty. The purge
--   of a member calls `usage_push.record_forget`.
--
-- A person who goes: the marks and the member row cascade from `app_user`. The
--   forget row has no key to `app_user`, because it outlives the person. It goes
--   with the organization.
--
-- `app_audit` gets no index here. Spec §5.2 "The cost of the acts" holds the
--   measurement.
--
-- R6, expand only: four new tables that no old code names. No backfill. A second
--   run changes nothing.
--
-- Tenancy (R5): FORCE row level security, in the NULLIF form.
--
-- Never wait for the lock: the foreign keys take SHARE ROW EXCLUSIVE on
--   `organization` and `app_user` for a moment. So the file sets `lock_timeout`
--   first. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_usage_push_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS usage_push_mark (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    day              DATE NOT NULL,
    digest           TEXT NOT NULL
                     CONSTRAINT usage_push_mark_digest
                     CHECK (digest ~ '^[0-9a-f]{64}$'),
    refused_on       DATE,
    PRIMARY KEY (user_id, organization_id, day)
);
CREATE INDEX IF NOT EXISTS usage_push_mark_org_day
    ON usage_push_mark (organization_id, day);

CREATE TABLE IF NOT EXISTS usage_push_member (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    dropped_on       DATE,
    PRIMARY KEY (user_id, organization_id)
);
CREATE INDEX IF NOT EXISTS usage_push_member_org
    ON usage_push_member (organization_id);

CREATE TABLE IF NOT EXISTS usage_forget (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    email            TEXT NOT NULL
                     CONSTRAINT usage_forget_email
                     CHECK (email = lower(email) AND char_length(email) BETWEEN 1 AND 320),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, email)
);

CREATE TABLE IF NOT EXISTS usage_push_refused (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    day              DATE NOT NULL,
    told             BOOLEAN NOT NULL DEFAULT false,
    PRIMARY KEY (organization_id, day)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('usage_push_mark')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE usage_push_mark ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_push_mark FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS usage_push_mark_tenant_isolation ON usage_push_mark;
        CREATE POLICY usage_push_mark_tenant_isolation ON usage_push_mark
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('usage_push_member')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE usage_push_member ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_push_member FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS usage_push_member_tenant_isolation ON usage_push_member;
        CREATE POLICY usage_push_member_tenant_isolation ON usage_push_member
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('usage_forget')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE usage_forget ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_forget FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS usage_forget_tenant_isolation ON usage_forget;
        CREATE POLICY usage_forget_tenant_isolation ON usage_forget
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('usage_push_refused')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE usage_push_refused ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_push_refused FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS usage_push_refused_tenant_isolation ON usage_push_refused;
        CREATE POLICY usage_push_refused_tenant_isolation ON usage_push_refused
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE usage_push_mark IS
    'USG-3: the digest of the rows of one person and day that the Console accepted '
    'or refused. '
    'Only gateway/usage_push.py writes it. operator_usage_analytics.md §5.3.';
COMMENT ON TABLE usage_push_member IS
    'USG-3: each person of whom the box ever sent a row. It is the evidence of a '
    'forget. Only gateway/usage_push.py writes it. operator_usage_analytics.md §5.3.';
COMMENT ON TABLE usage_forget IS
    'USG-3: a purged person whom the Console must still forget. It holds the '
    'address until the second 200, for 13 months at most. operator_usage_analytics.md §5.3.';
COMMENT ON TABLE usage_push_refused IS
    'USG-3: a day of which the Console refused a batch, until nobody of it is refused. '
    'Only gateway/usage_push.py writes it. operator_usage_analytics.md §5.3.';

COMMIT;
