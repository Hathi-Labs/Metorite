-- ============================================================================
-- 789_team_channel_posts_reported_at.sql — the mark of the report of a post
-- at Act and report on the post ledger (CH-TEAM-2f, task 6333).
--
-- What:
--   * `team_channel_posts.reported_at`: the time when the owner's report of
--     a post at Act and report was filed. NULL until then. A row with
--     `level = 'act_and_report'`, a state of `sending`, `sent` or `unsure`,
--     and no `reported_at` is open: its report is not filed yet.
--   * A backfill: each row of that kind from before this migration gets
--     `reported_at = updated_at`, so the sweep never files a late report
--     for an old row.
-- Why:  WS-47 CH-TEAM-2. project-docs/specs/whatsapp_assistant_channel.md
--       §19.3 CH-TEAM-2f and D131.3 (each run reports what changed). The
--       run files the report in a detached task after the node returns
--       (CH-TEAM-2e). A hard crash in that gap lost the report. Now the run
--       and the sweep (`scheduler.scan_channel_reports`) take the same
--       conditional UPDATE of this column, so exactly one of them files it.
--
-- ── The rules the column holds ─────────────────────────────────────────────
--
--   * The table keeps its tenant `organization_id` and FORCE RLS of 784. A
--     new column changes no policy.
--   * `gateway/team_channels/posts.py` stays the one writer
--     (`posts.claim_report`).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new nullable column with no default, so the ADD is a change of
--     the catalog only. The code of 784 to 788 does not name it, so old
--     code that meets the new schema runs as before.
--   * The backfill touches only the rows of Act and report, and the step is
--     dark, so the set is small. A role that RLS binds fills the rows of
--     each org in turn, because FORCE RLS binds the table owner too.
--   * The old code can file a report between this migration and the
--     restart, and then the sweep can file a second one. The step is dark,
--     so the spec accepts this risk.
--
-- The file sets lock_timeout first, and the runner tries the whole file again
-- on a lock timeout.
-- Idempotent: ADD COLUMN IF NOT EXISTS, and the backfill sets only a row
-- with no `reported_at`. A second run in the same deploy, before the new
-- code runs, changes nothing. A replay after the new code runs marks each
-- open row as reported, so the sweep never files the report of that row.
-- That report is lost.
-- Grants: none. The column takes the rights of its table.
-- Depends on: 784 (`team_channel_posts`), 785 (`team_channel_posts.level`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_workflow_channel_post_report_sweep_r8.py (R8),
--   tests/unit/test_workflow_channel_post_report_sweep.py (finds this file
--   by CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE team_channel_posts
    ADD COLUMN IF NOT EXISTS reported_at TIMESTAMPTZ NULL;

-- The backfill. A role that RLS does not bind (a superuser, or BYPASSRLS)
-- fills every row in one UPDATE. Otherwise the block binds each org in turn,
-- as 620 does, because FORCE RLS binds a table owner that is not a
-- superuser, and an unbound UPDATE would change no row and say nothing.
-- The first path sets no `app.tenant_id`. A set_config that is local to a
-- transaction leaves the setting as '' in the session after COMMIT, and
-- the test ladder runs the generated phases on that same session.
DO $backfill_reported_at$
DECLARE
    org uuid;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles
                WHERE rolname = current_user AND (rolsuper OR rolbypassrls)) THEN
        UPDATE team_channel_posts
           SET reported_at = updated_at
         WHERE level = 'act_and_report'
           AND state IN ('sending', 'sent', 'unsure')
           AND reported_at IS NULL;
        RETURN;
    END IF;
    FOR org IN SELECT o.id FROM organization o LOOP
        PERFORM set_config('app.tenant_id', org::text, true);
        UPDATE team_channel_posts
           SET reported_at = updated_at
         WHERE organization_id = org
           AND level = 'act_and_report'
           AND state IN ('sending', 'sent', 'unsure')
           AND reported_at IS NULL;
    END LOOP;
    PERFORM set_config('app.tenant_id', '', true);
END
$backfill_reported_at$;

COMMENT ON COLUMN team_channel_posts.reported_at IS
    'CH-TEAM-2f (task 6333): when the owner report of a post at Act and '
    'report was filed. NULL until then. Only '
    'gateway/team_channels/posts.py writes it (claim_report).';

COMMIT;
