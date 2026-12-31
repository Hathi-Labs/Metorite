-- ============================================================================
-- 907_app_user_whatsapp_invite.sql — when an admin invited a member to WhatsApp.
--
-- What: `app_user` gains a nullable `whatsapp_invited_at` and
--       `whatsapp_invited_by`.
-- Why:  WN-6, task 7157, `project-docs/specs/proactive_reach.md` §20.7. An admin
--       asks the team to link WhatsApp. The member then sees one bell row, and a
--       second invite in 7 days writes nothing.
-- Depends on: 09_app_user.sql, 130_org_access_control.sql.
--
-- An invite is not a consent and not a link. No column here gives access, and
-- none holds a phone number. The one reader and writer is
-- `gateway/routes/whatsapp_channel/team.py`.
--
-- Expand only (R6): two nullable columns with no default and no backfill, so no
-- member is invited by this file. `app_user` has FORCE ROW LEVEL SECURITY
-- already, and a purge of the member deletes the row.
-- Idempotent per infra/postgres/README.md: a second run changes nothing.
-- Fence: tests/unit/test_whatsapp_team_r8.py, which finds this file by CONTENT.
-- ============================================================================

BEGIN;

ALTER TABLE app_user
    ADD COLUMN IF NOT EXISTS whatsapp_invited_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS whatsapp_invited_by TEXT;

COMMIT;
