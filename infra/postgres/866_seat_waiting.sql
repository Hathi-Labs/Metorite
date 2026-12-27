-- ============================================================================
-- 866_seat_waiting.sql - who waits for a seat (WS-SGN SGN-7, Metorite task 6620)
-- ============================================================================
-- Spec: project-docs/specs/signin_and_joining.md §3.2 and §4.5 · R1 · R5 · R6.
--
-- R1: main held 864 on 2026-12-27, and PR 5226 holds 865. A gap is legal.
--   Check the number again at merge (scripts/premerge.sh).
--
-- Why: at the seat limit the person reads one card on the sign-in page, and no
--   session starts. The card says that the admin can see them. This table is
--   what the admin sees.
--
-- What: one row for each member who saw that card. `waiting_since` is the first
--   time, and `last_seen_at` is the newest one. The table holds no address and
--   no seat. It grants nothing: the Console alone gives a seat (D19.3).
--
--   A row goes when the person gets in, and when an admin suspends or removes
--   the member. The two foreign keys take it with the member or with the org.
--
-- Who writes it: only `packages/acb_auth/acb_auth/seat_waiting.py`, and only for
--   an org in SEAT_WAITING_ORGS. The default is empty.
--
-- R6, expand only: a new table that no old code names. No backfill. A second
--   run changes nothing.
--
-- Tenancy (R5): FORCE row level security, in the NULLIF form.
--
-- Never wait for the lock: the foreign keys take SHARE ROW EXCLUSIVE on
--   `organization` and `app_user` for a moment. So the file sets
--   `lock_timeout` first. On a lock timeout the runner tries the whole file
--   again.
--
-- Pinned by: tests/unit/test_seat_waiting_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS seat_waiting (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    waiting_since    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, user_id)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('seat_waiting')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE seat_waiting ENABLE ROW LEVEL SECURITY;
        ALTER TABLE seat_waiting FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS seat_waiting_tenant_isolation ON seat_waiting;
        CREATE POLICY seat_waiting_tenant_isolation ON seat_waiting
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE seat_waiting IS
    'SGN-7: a member who signed in when no seat was free for them. Only '
    'acb_auth/seat_waiting.py writes it. signin_and_joining.md §4.5.';

COMMIT;
