-- ============================================================================
-- 868_usage_presence.sql - module use by the minute, and its daily totals
--                          (USG-2, Metorite task 7035)
-- ============================================================================
-- Spec: project-docs/specs/operator_usage_analytics.md §4.3, §5.1 and §5.2.
-- R1 · R5 · R6.
--
-- R1: main held 866 on 2026-12-28, and PRs 5284 and 5285 both hold 867. A gap
--   is legal. Check the number again at merge (scripts/premerge.sh).
--
-- What: `usage_minute` holds one row for each person, minute, module and app.
--   It lives 30 days. `usage_day` holds the totals of one person and India day,
--   for a module or an act. It lives 60 days.
--
-- 🔴 Neither table holds tenant text (§3). Each one holds ids, counts and a key
--   of a closed list (`acb_common/usage_keys.py`). The CHECKs on `module` and
--   `key` hold the shape of a key, so a URL or a title does not fit. The one
--   exception is `usage_day.department`, which USG-4 fills. Until then no code
--   writes `department` or `role`.
--
-- Who writes them: `gateway/usage_presence.py` writes `usage_minute`, and
--   `gateway/usage_totals.py` writes `usage_day`. Both write only for an org in
--   USAGE_PRESENCE_ORGS. The default is empty.
--
-- A person who goes: both foreign keys to `app_user` cascade. Each unique index
--   starts with `user_id`, so that cascade reads an index.
--
-- `app_id` has no foreign key, on purpose. It is an id only, and the totals of
--   an app stay after the app goes.
--
-- The unique indexes read a NULL `app_id` as the nil UUID, as 340 and 774 do.
--   NULLS NOT DISTINCT needs Postgres 15.
--
-- R6, expand only: two new tables that no old code names. No backfill. A second
--   run changes nothing.
--
-- Tenancy (R5): FORCE row level security, in the NULLIF form.
--
-- Never wait for the lock: the foreign keys take SHARE ROW EXCLUSIVE on
--   `organization` and `app_user` for a moment. So the file sets `lock_timeout`
--   first. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_usage_rls_r8.py, tests/unit/test_usage_totals_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS usage_minute (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    minute           TIMESTAMPTZ NOT NULL,
    module           TEXT NOT NULL
                     CONSTRAINT usage_minute_module_shape
                     CHECK (module ~ '^[a-z][a-z-]{0,39}$'),
    app_id           UUID,
    at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT usage_minute_app_of_custom_app
        CHECK (app_id IS NULL OR module = 'custom-app')
);

CREATE UNIQUE INDEX IF NOT EXISTS usage_minute_once
    ON usage_minute (user_id, organization_id, minute, module,
                     COALESCE(app_id, '00000000-0000-0000-0000-000000000000'::uuid));
CREATE INDEX IF NOT EXISTS usage_minute_org_minute
    ON usage_minute (organization_id, minute);

CREATE TABLE IF NOT EXISTS usage_day (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    day              DATE NOT NULL,
    kind             TEXT NOT NULL
                     CONSTRAINT usage_day_kind CHECK (kind IN ('module', 'act')),
    key              TEXT NOT NULL
                     CONSTRAINT usage_day_key_shape
                     CHECK (key ~ '^[a-z][a-z_-]{0,39}$'),
    app_id           UUID,
    count            INTEGER NOT NULL
                     CONSTRAINT usage_day_count CHECK (count >= 0),
    minutes          INTEGER NOT NULL DEFAULT 0
                     CONSTRAINT usage_day_minutes CHECK (minutes BETWEEN 0 AND 1440),
    department       TEXT
                     CONSTRAINT usage_day_department
                     CHECK (char_length(department) <= 60),
    role             TEXT NOT NULL DEFAULT 'unknown'
                     CONSTRAINT usage_day_role
                     CHECK (role IN ('owner', 'head', 'manager', 'member', 'unknown')),
    CONSTRAINT usage_day_act_has_no_minutes CHECK (kind = 'module' OR minutes = 0),
    CONSTRAINT usage_day_app_of_key
        CHECK (app_id IS NULL
               OR key IN ('custom-app', 'app_made', 'app_published', 'app_shared'))
);

CREATE UNIQUE INDEX IF NOT EXISTS usage_day_once
    ON usage_day (user_id, organization_id, day, kind, key,
                  COALESCE(app_id, '00000000-0000-0000-0000-000000000000'::uuid));
CREATE INDEX IF NOT EXISTS usage_day_org_day
    ON usage_day (organization_id, day);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('usage_minute')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE usage_minute ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_minute FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS usage_minute_tenant_isolation ON usage_minute;
        CREATE POLICY usage_minute_tenant_isolation ON usage_minute
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('usage_day')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE usage_day ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_day FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS usage_day_tenant_isolation ON usage_day;
        CREATE POLICY usage_day_tenant_isolation ON usage_day
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE usage_minute IS
    'USG-2: one row for each person, minute, module and app. No tenant text. Only '
    'gateway/usage_presence.py writes it. 30 days. operator_usage_analytics.md §5.1.';
COMMENT ON TABLE usage_day IS
    'USG-2: the daily totals of one person, for a module or an act. Only '
    'gateway/usage_totals.py writes it. 60 days. operator_usage_analytics.md §5.2.';

COMMIT;
