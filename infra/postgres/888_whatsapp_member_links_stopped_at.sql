-- ============================================================================
-- 888_whatsapp_member_links_stopped_at.sql — when a member said no to WhatsApp
-- nudges.
--
-- What: `whatsapp_member_links` gains a nullable `stopped_at`.
-- Why:  WN-1, task 7152, `project-docs/specs/proactive_reach.md` §20.3. A nudge
--       goes only to a link with `opted_in_at`, and with no later stop.
-- Depends on: 235_whatsapp_member_links.sql (`opted_in_at` exists there).
--
-- The two columns only move forward. No act clears one, so a repeated or a late
-- WhatsApp message cannot turn a stop into a yes. A row with neither is a no.
-- The one reader and writer is `gateway/reach/consent.py`.
--
-- Expand only (R6): one nullable column with no default. No backfill, so no
-- member gets a yes from this file. Old code names no new object.
-- Idempotent per infra/postgres/README.md: a second run changes nothing.
-- Fence: tests/unit/test_reach_consent_r8.py, which finds this file by CONTENT.
-- ============================================================================

BEGIN;

ALTER TABLE whatsapp_member_links ADD COLUMN IF NOT EXISTS stopped_at TIMESTAMPTZ;

COMMIT;
