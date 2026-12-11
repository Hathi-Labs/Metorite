-- ============================================================================
-- 682_email_insights_chosen_at.sql - the time of the member's Insights choice
-- (WS-17 EM-T14b-2, Metorite task 5644)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §13.2 (D-EM-39 and
-- D-EM-44, as amended on 2026-12-08) and §13.9.2 · R1 · R5 · R6.
-- R1: origin/main held 674 as its highest file on 2026-12-10. Open branches
-- held 675 and 676. So this file is 677 (was 658). Check the number again at merge
-- (scripts/premerge.sh).
--
-- Why: the owner decided on 2026-12-08 that Insights is ON by default for
--   each mailbox. Only a member who turned it off keeps it off. But the
--   column `insights_enabled` of 231 is NOT NULL with a default of false,
--   and each save of the AI settings screen writes the value of the body,
--   false by default. So a stored false today does not tell a choice of OFF
--   from a save of another field. No screen ever sent the field.
--
-- What: one nullable column on `email_assistant_settings`.
--   insights_chosen_at  TIMESTAMPTZ. When the member last chose Insights ON
--                       or OFF on purpose. NULL means no explicit choice.
--   And one nullable column on `email_messages` (review of b860c28001, P1-b):
--   insights_busy_since TIMESTAMPTZ. When the Insights job first found the
--                       mail busy (an outage, a timeout, a sign-in) in its
--                       current wait. NULL means no wait. After 24 h of wait
--                       the job adds a try and clears it, so a wait that
--                       never ends leaves the queue. It lives in the
--                       database because a release restarts the job every
--                       8 hours. Only `insights_job` writes it.
--
-- The rule: a mailbox reads Insights ON unless its row has a stamp AND
--   `insights_enabled = false`. No row, or a row with no stamp, reads ON.
--   The ONE text of that rule is `insights_store.opt_in_sql`.
--
-- Who writes it: only `PUT /email/assistant/settings`
--   (`gateway/routes/email/automation/assistant.py`), and only for a body
--   with the marker `insights_choice: true` and a value of
--   `insights_enabled`. Each such choice stamps it again.
--
-- Expand only (R6): two new nullable columns with no default and no
--   backfill. Old code names each column of its INSERT, so it never writes
--   this one. Old code reads `insights_enabled` only, so it keeps the old
--   opt-in rule until the release, and the job ships dark behind
--   EMAIL_INSIGHTS. The ALTER changes only the catalog.
--   Idempotent: ADD COLUMN IF NOT EXISTS. A second run changes nothing.
--
-- Tenancy (R5): `email_assistant_settings` and `email_messages` are
--   tenant-scoped, with FORCE RLS and the generated policies. A new column changes neither. So this file
--   adds no table, no policy and no `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: `ALTER TABLE` takes ACCESS EXCLUSIVE, and the
--   digest, the drafting jobs and each mail sync write these tables. Each
--   ALTER is catalog only and ends at once. So the file sets
--   `lock_timeout`, as 390 does. On a lock timeout the runner tries the
--   whole file again.
--
-- Depends on: 231_email_insights.sql (insights_enabled, insights_at).
-- Pinned by: tests/unit/test_email_insights_job.py (R8), which finds this
--   file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_assistant_settings
    ADD COLUMN IF NOT EXISTS insights_chosen_at TIMESTAMPTZ;

ALTER TABLE email_messages
    ADD COLUMN IF NOT EXISTS insights_busy_since TIMESTAMPTZ;

COMMENT ON COLUMN email_messages.insights_busy_since IS
    'Task 5644: when the Insights job first found this mail busy in its current wait. NULL means no wait. After 24 h the job adds a try and clears it.';

COMMENT ON COLUMN email_assistant_settings.insights_chosen_at IS
    'Task 5644: when the member last chose Insights ON or OFF on purpose. NULL means no explicit choice, and the mailbox reads ON. Only PUT /email/assistant/settings with insights_choice writes it.';
