-- ============================================================================
-- 044_seat_tier_change.sql — a seat downgrade that waits for the period end
-- ============================================================================
-- Spec: seat_plans.md §5.4 and §11.2 (slice PLN-3b). Metorite task 6788.
--
-- A row is a change that WAITS. The sweep of the Console applies it and deletes
-- it in one transaction. An upgrade, a release, a removal and a cancel delete it
-- too. `control_audit` keeps the history, so this table holds no old row.
--
-- The primary key allows one waiting change per member and org.
-- `effective_at` is frozen when the admin asks. A later change of the
-- subscription does not move it.
--
-- R6: expand only. One new table. Code that is older than this file never reads
-- it. Every statement replays safely.
-- R1: 043 is the highest number on disk at build time. Check again at merge.
--
-- This file contains no per-cent character, for the reason 003 gives.
--
-- Fence: tests/unit/test_customer_console_seat_tier_change.py (R8).
-- ============================================================================

CREATE TABLE IF NOT EXISTS seat_tier_change (
    organization_id  UUID NOT NULL REFERENCES organization (id) ON DELETE CASCADE,
    user_identity_id UUID NOT NULL REFERENCES user_identity (id),
    -- The tier that the member held when the admin asked. When the member holds
    -- another one at the due time, the row is stale and the sweep drops it.
    from_tier        TEXT NOT NULL REFERENCES seat_tier (plan_slug),
    to_tier          TEXT NOT NULL REFERENCES seat_tier (plan_slug),
    effective_at     TIMESTAMPTZ NOT NULL,
    -- The first time that the lower tier was full at the due time. The sweep
    -- tries again on each pass, and it writes one audit row and not one per pass.
    blocked_at       TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, user_identity_id),
    CHECK (from_tier <> to_tier)
);

CREATE INDEX IF NOT EXISTS seat_tier_change_due_idx ON seat_tier_change (effective_at);
