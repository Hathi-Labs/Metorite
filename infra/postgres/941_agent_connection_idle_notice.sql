-- ============================================================================
-- 941_agent_connection_idle_notice.sql - when a member got the notice that an
-- unused agent sign-in ends (Metorite task 7332)
-- ============================================================================
-- Spec: project-docs/specs/external_agent_access.md §10.10, EA-20b · R1 · R6.
--
-- R1: booked 941 on 2027-01-02 in ~/lanes/merge-queue.log. Check the number
--   again at merge (scripts/premerge.sh).
--
-- What: one nullable column on `agent_connection`, with no default. NULL means
--   that the member got no notice. Only `acb_auth.agent_tokens.settle_unused`
--   writes it. The column counts only while it is newer than the last use of
--   the sign-in, so a use cancels the notice with no write.
--
-- R6, expand only: old code does not name the column. A nullable column with no
--   default rewrites no row. Idempotent.
--
-- Tenancy (R5): `agent_connection` has FORCE RLS (migration 248). A column
--   changes no policy.
--
-- Pinned by: tests/unit/test_agent_unused_signins_r8.py, which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE agent_connection
    ADD COLUMN IF NOT EXISTS idle_notice_at TIMESTAMPTZ;

COMMENT ON COLUMN agent_connection.idle_notice_at IS
    'When the member got the notice that this unused sign-in ends (EA-20b). NULL: no notice. It counts only while it is newer than the last use.';
