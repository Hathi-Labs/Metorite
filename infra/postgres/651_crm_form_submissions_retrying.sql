-- ============================================================================
-- 651_crm_form_submissions_retrying.sql — the outcome `retrying` of a public
-- form post (CRM-FORMS slice UX-1b, task 5557, CRM-M10).
--
-- What:
--   1. The CHECK `crm_form_submissions_outcome_v2`: the five outcomes of 612
--      and `retrying`. Added NOT VALID, then validated.
--   2. The old CHECK `crm_form_submissions_outcome` goes, after the new one
--      is valid. The new CHECK holds every value that the old one held.
-- Why:  WS CRM-FORMS slice UX-1b (task 5557, epic 4933). A lead or deal write
--       that fails at the door now gets a retry job on the shared queue. The
--       row reads `retrying` while the job waits. Spec
--       project-docs/specs/crm_conversational.md "UX-1b build notes".
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The new CHECK is wider than the old one, so each old row passes it.
--   * The old gateway never writes `retrying`. It reads such a row as no
--     failure, which is safe.
--   * No column, no default and no data change.
--
-- Idempotent: each step runs only when it is still needed. The ADD runs
--   only when the new CHECK is missing. VALIDATE of a valid CHECK does
--   nothing. DROP CONSTRAINT IF EXISTS. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ADD of a
--   NOT VALID CHECK and the DROP hold a short ACCESS EXCLUSIVE lock. VALIDATE
--   scans under a lock that lets reads and writes go on.
-- Depends on: 612_crm_forms.sql (`crm_form_submissions`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_public_form_retry_r8.py (R8, finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The new CHECK, NOT VALID ────────────────────────────────────────────

BEGIN;

DO $retrying$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_form_submissions')
           AND conname = 'crm_form_submissions_outcome_v2'
    ) THEN
        ALTER TABLE crm_form_submissions ADD CONSTRAINT crm_form_submissions_outcome_v2
            CHECK (outcome IN ('created', 'linked', 'duplicate', 'failed', 'needs_fix',
                               'retrying'))
            NOT VALID;
    END IF;
END
$retrying$;

COMMIT;

-- 1b. VALIDATE scans under SHARE UPDATE EXCLUSIVE, so reads and writes go on.
ALTER TABLE crm_form_submissions VALIDATE CONSTRAINT crm_form_submissions_outcome_v2;

-- ── 2. The old CHECK goes, after the new one is valid ──────────────────────

ALTER TABLE crm_form_submissions DROP CONSTRAINT IF EXISTS crm_form_submissions_outcome;

COMMENT ON COLUMN crm_form_submissions.outcome IS
    'CRM-FORMS S3 and UX-1b (task 5557): created, linked, duplicate, failed, '
    'needs_fix or retrying. retrying: a crm.form_retry job waits for the next '
    'try. A retrying row older than 1 hour reads as failed. Only '
    'gateway/routes/crm/public_form.py writes it. crm_conversational.md '
    'UX-1b build notes.';
