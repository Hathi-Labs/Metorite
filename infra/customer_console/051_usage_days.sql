-- 051 — how the people of each customer use the platform, in counts.
--
-- Spec: `project-docs/specs/operator_usage_analytics.md` sections 4.3 and 5.4
-- (USG-3, task 7036, D279).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `usage_person_day`: the rows of a person and an India day, as the box of the
--   customer sent them. It names a person, so a row lives 13 months at most, a
--   forget deletes it, and the purge of a customer deletes it.
-- * `usage_company_day`: the totals of a customer for a day and a key. Kept.
-- * `usage_company_active`: the different people of the 1, 7 and 30 days that end
--   on that day. Kept. A push also writes the 29 days after its day, because it
--   changes their counts. So a day with no push has its counts too.
-- * `usage_report`: the days on which the box of the customer reported. So a day with
--   nobody and a day with no tracking are not the same. The purge deletes it.
--
-- 🔴 No text of a customer: a key of a closed list, ids, counts and minutes.
-- `customer_console/usage_days.py` is the one writer of the four tables.
--
-- ⚠️ `organization_id` has no foreign key, on purpose. An INSERT with one locks the
-- row of the customer until the commit, and each AI call of that customer takes the
-- same row FOR UPDATE (`store.locked_balance`). So each push would stop the AI. The
-- one writer finds the customer in `organization` first, no code deletes a row
-- there, and `usage_days.lock_use` keeps a push and the purge apart.
--
-- 🔴 So the database deletes nothing here by itself. New code that deletes a customer,
-- or moves it to another box or id, must delete or move its rows in all four tables,
-- under `usage_days.lock_use`. `usage_days.sweep_orphans` is only the net below it.
-- Fence: `test_nothing_deletes_the_row_of_a_customer`.
--
-- R6: expand only, four new tables. The old code reads none of them. The ladder
-- has no ledger, and each deploy replays each file, so each statement is IF NOT
-- EXISTS.
--
-- R1: 050 belongs to another open branch. Check again at merge.
--
-- Fence (R7): `tests/unit/test_usage_days_r8.py` (R8).

CREATE TABLE IF NOT EXISTS usage_person_day (
    organization_id  UUID NOT NULL,
    user_identity_id UUID NOT NULL REFERENCES user_identity (id) ON DELETE CASCADE,
    day              DATE NOT NULL,
    kind             TEXT NOT NULL
                     CONSTRAINT usage_person_day_kind CHECK (kind IN ('module', 'act')),
    key              TEXT NOT NULL
                     CONSTRAINT usage_person_day_key_shape
                     CHECK (key ~ '^[a-z][a-z_-]{0,39}$'),
    app_id           UUID,
    count            INTEGER NOT NULL
                     CONSTRAINT usage_person_day_count CHECK (count >= 0),
    minutes          INTEGER NOT NULL DEFAULT 0
                     CONSTRAINT usage_person_day_minutes CHECK (minutes BETWEEN 0 AND 1440),
    -- USG-4 writes these two. Before it, they are NULL and `unknown`.
    department       TEXT
                     CONSTRAINT usage_person_day_department
                     CHECK (char_length(department) <= 60),
    role             TEXT NOT NULL DEFAULT 'unknown'
                     CONSTRAINT usage_person_day_role
                     CHECK (role IN ('owner', 'head', 'manager', 'member', 'unknown')),
    CONSTRAINT usage_person_day_act_has_no_minutes CHECK (kind = 'module' OR minutes = 0),
    CONSTRAINT usage_person_day_app_of_key
        CHECK (app_id IS NULL
               OR key IN ('custom-app', 'app_made', 'app_published', 'app_shared'))
);

CREATE UNIQUE INDEX IF NOT EXISTS usage_person_day_once
    ON usage_person_day (organization_id, user_identity_id, day, kind, key,
                         COALESCE(app_id, '00000000-0000-0000-0000-000000000000'::uuid));
-- The read of a period, and the sweep of the old rows of each customer.
CREATE INDEX IF NOT EXISTS usage_person_day_org_day
    ON usage_person_day (organization_id, day);

CREATE TABLE IF NOT EXISTS usage_company_day (
    organization_id  UUID NOT NULL,
    day              DATE NOT NULL,
    kind             TEXT NOT NULL
                     CONSTRAINT usage_company_day_kind CHECK (kind IN ('module', 'act')),
    key              TEXT NOT NULL
                     CONSTRAINT usage_company_day_key_shape
                     CHECK (key ~ '^[a-z][a-z_-]{0,39}$'),
    people           INTEGER NOT NULL
                     CONSTRAINT usage_company_day_people CHECK (people >= 0),
    count            BIGINT NOT NULL
                     CONSTRAINT usage_company_day_count CHECK (count >= 0),
    minutes          BIGINT NOT NULL
                     CONSTRAINT usage_company_day_minutes CHECK (minutes >= 0),
    PRIMARY KEY (organization_id, day, kind, key)
);

CREATE TABLE IF NOT EXISTS usage_company_active (
    organization_id  UUID NOT NULL,
    day              DATE NOT NULL,
    active_1         INTEGER NOT NULL
                     CONSTRAINT usage_company_active_1 CHECK (active_1 >= 0),
    active_7         INTEGER NOT NULL
                     CONSTRAINT usage_company_active_7 CHECK (active_7 >= 0),
    active_30        INTEGER NOT NULL
                     CONSTRAINT usage_company_active_30 CHECK (active_30 >= 0),
    PRIMARY KEY (organization_id, day)
);

CREATE TABLE IF NOT EXISTS usage_report (
    organization_id  UUID NOT NULL,
    day              DATE NOT NULL,
    last_at          TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (organization_id, day)
);

COMMENT ON TABLE usage_person_day IS
    'USG-3: the use of one person on one India day, for a module or an act. No text '
    'of the customer. 13 months. operator_usage_analytics.md §5.4.';
COMMENT ON TABLE usage_company_day IS
    'USG-3: the totals of a customer for one India day and one key. It names nobody. Kept.';
COMMENT ON TABLE usage_company_active IS
    'USG-3: the different people of the 1, 7 and 30 India days that end on this day. '
    'It names nobody. Kept.';
COMMENT ON TABLE usage_report IS
    'USG-3: an India day with a report of the box, and the last moment of one. It '
    'names nobody. The 13-month sweep leaves it, and the purge deletes it.';
