-- ============================================================================
-- 043_membership_seat_tier.sql — the seat tier that an invite named
-- ============================================================================
-- Spec: seat_plans.md §5 and §11.2 (slice PLN-2). Metorite task 1281.
--
-- One nullable column on the membership. The first sign-in takes a seat of this
-- tier and of no other. NULL means that nobody named a tier. The code then
-- picks the default, which is `core` until PLN-4 adds a default per role.
--
-- The foreign key points at `seat_tier` and not at `plan_catalog`, so a Center,
-- an app seat or a bundle can never land here.
--
-- R6: expand only. Code that is older than this file never writes the column,
-- so its rows read NULL and get the default. Every statement replays safely.
-- R1: 042 is the highest number on disk at build time. Check again at merge.
--
-- This file contains no per-cent character, for the reason 003 gives.
--
-- Fence: tests/unit/test_customer_console_seat_tier_signin.py (R8).
-- ============================================================================

ALTER TABLE org_membership
    ADD COLUMN IF NOT EXISTS seat_tier TEXT REFERENCES seat_tier(plan_slug);
