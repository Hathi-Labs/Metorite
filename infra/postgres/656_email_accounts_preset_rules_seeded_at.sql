-- ============================================================================
-- 656_email_accounts_preset_rules_seeded_at.sql - the one-time seed of the
-- preset rules of a mailbox (WS-17, Metorite task 5636)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §12.3.13.7 · owner
--   2026-12-08 ("Have the default rules run by default") · R1 · R5 · R6.
--
-- R1: main held 653 and open branches held 654 and 655 on 2026-12-08. Check
--   the number again at merge (scripts/premerge.sh).
--
-- Why: a mailbox gets the preset rules ONE time, after its first sync. A
--   member who then deletes the rules must not get them again. So the seed
--   needs a mark of its own. A rule count cannot be that mark.
--
-- What: one column on `email_accounts`, `preset_rules_seeded_at
--   timestamptz`, nullable, with no default, no CHECK and no backfill. NULL
--   means "not seeded yet". Each row of today keeps NULL.
--
-- Who writes it: `automation/rules.seed_presets_once`, the one writer. It
--   claims the row with `UPDATE ... WHERE preset_rules_seeded_at IS NULL
--   RETURNING`, so two sync paths never seed twice. The sync hook calls it
--   only for an org of `EMAIL_DEFAULT_RULES_ORGS` (empty by default), and
--   `scripts/seed_default_email_rules.py` calls it with `--apply`.
-- Who reads it: `rules.seed_default_rules_once` and the backfill script.
--
-- R6, expand only: old code names no new column, so it runs on the new
--   schema unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`, so a second run changes nothing.
--
-- Tenancy (R5): no new table, so no `gen_tenant_migration.EXEMPT` row.
--   `email_accounts` is tenant-scoped with FORCE RLS, and the new column
--   falls under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each sync reads this table. So the file sets `lock_timeout` first, as
--   637 does. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_default_rules_r8.py, which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_accounts
    ADD COLUMN IF NOT EXISTS preset_rules_seeded_at TIMESTAMPTZ;
