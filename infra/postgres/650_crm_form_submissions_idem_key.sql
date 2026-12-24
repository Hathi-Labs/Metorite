-- ============================================================================
-- 650_crm_form_submissions_idem_key.sql — the retry key of a public form post
-- (CRM-FORMS slice UX-1a, task 5011, CRM-M10).
--
-- What:
--   1. `crm_form_submissions.idem_key`: a nullable TEXT. The hosted page makes
--      one key on each page load and sends it as `idem` with each post. A
--      retry sends the same key. NULL means a post with no key, or a key of
--      the wrong shape (an old cached page).
--   2. The CHECK `crm_form_submissions_idem_key`: NULL, or 22 to 64 letters of
--      the url-safe set. Added NOT VALID, then validated.
--   3. The unique index `crm_form_submissions_idem_uniq` on
--      `(organization_id, form_id, idem_key)` WHERE `idem_key IS NOT NULL`.
--      The gateway looks for the key under the form lock first. The index is
--      the backstop, so one key on one form makes one row at most.
-- Why:  WS CRM-FORMS slice UX-1a (task 5011, epic 4933). A retry of a public
--       form post must never make a second lead. Spec
--       project-docs/specs/crm_conversational.md "UX-1a build notes".
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new nullable column with no default, so no row is written. The old
--     gateway never names it, and its INSERT leaves it NULL.
--   * The CHECK holds for each old row, because each old value is NULL.
--   * The index is partial. Old rows hold NULL, so they are not in it.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, the CHECK only when it is missing,
--   VALIDATE of a valid CHECK does nothing, CREATE UNIQUE INDEX IF NOT
--   EXISTS. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ADD
--   COLUMN and the ADD of a NOT VALID CHECK hold a short ACCESS EXCLUSIVE
--   lock. VALIDATE scans under a lock that lets reads and writes go on. The
--   table is small and dark, so the plain CREATE INDEX holds its lock for a
--   moment only.
-- Depends on: 612_crm_forms.sql (`crm_form_submissions`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_public_form_idem_r8.py (R8, finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1 and 2. The column and its CHECK, NOT VALID ───────────────────────────

BEGIN;

ALTER TABLE crm_form_submissions ADD COLUMN IF NOT EXISTS idem_key TEXT NULL;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_form_submissions')
           AND conname = 'crm_form_submissions_idem_key'
    ) THEN
        ALTER TABLE crm_form_submissions ADD CONSTRAINT crm_form_submissions_idem_key CHECK (
            idem_key IS NULL
            OR (char_length(idem_key) BETWEEN 22 AND 64 AND idem_key ~ '^[A-Za-z0-9_-]+$')
        ) NOT VALID;
    END IF;
END
$check$;

COMMENT ON COLUMN crm_form_submissions.idem_key IS
    'CRM-FORMS UX-1a (task 5011): the retry key of the hosted page, or NULL. '
    'Only gateway/routes/crm/public_form.py writes it. A post whose key is '
    'stored for its form gets the thank-you and writes nothing. '
    'crm_conversational.md UX-1a build notes.';

COMMIT;

-- 2b. VALIDATE scans under SHARE UPDATE EXCLUSIVE, so reads and writes go on.
ALTER TABLE crm_form_submissions VALIDATE CONSTRAINT crm_form_submissions_idem_key;

-- ── 3. One row for each key of a form ──────────────────────────────────────

CREATE UNIQUE INDEX IF NOT EXISTS crm_form_submissions_idem_uniq
    ON crm_form_submissions (organization_id, form_id, idem_key)
    WHERE idem_key IS NOT NULL;
