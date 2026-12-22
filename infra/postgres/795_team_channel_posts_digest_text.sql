-- ============================================================================
-- 795_team_channel_posts_digest_text.sql — the text of a computed post at Act
-- and report on the post ledger (CH-TEAM-3d, task 6437).
--
-- What:
--   * `team_channel_posts.digest_text`: the exact text of a computed post
--     (`"digest": "standup"`) that a step at Act and report sends. NULL on
--     each other row: a literal post, a post at Ask each run, and a
--     `refused` row. The claim writes it in the same INSERT that writes the
--     `sending` row, so the text is in the ledger before the send starts.
-- Why:  WS-47 CH-TEAM-3. project-docs/specs/whatsapp_assistant_channel.md
--       §19.3 CH-TEAM-3d and the owner answer 5bdbbf8a (`report_group`): the
--       report shows the exact text that went. The process can stop between
--       the send and the report of CH-TEAM-2e. Then the sweep of CH-TEAM-2f
--       files the report. Before this column, that report had no text,
--       because the step computes the text at each run and kept no copy.
--
-- ── The rules the column holds ─────────────────────────────────────────────
--
--   * The table keeps its tenant `organization_id` and FORCE RLS of 784. A
--     new column changes no policy, and it adds no column grant. It takes
--     the rights of its table, so it widens no reader.
--   * The text holds the task titles that the scope of the workflow owner
--     reads. Only the sweep reads it back, and the sweep files it only to
--     the owner of the row (`reader`). No route and no node result reads it.
--   * `gateway/team_channels/posts.py` stays the one writer. It writes the
--     column only on a `sending` row at Act and report.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new nullable column with no default, so the ADD is a change of
--     the catalog only. The code of 784 to 792 does not name it, so old
--     code that meets the new schema runs as before. An old row keeps NULL,
--     and the sweep files its report with no text, as before.
--
-- The file sets lock_timeout first, and the runner tries the whole file again
-- on a lock timeout.
-- Idempotent: ADD COLUMN IF NOT EXISTS. A second run changes nothing.
-- Grants: none. The column takes the rights of its table.
-- Depends on: 784 (`team_channel_posts`), 785 (`team_channel_posts.level`),
--   792 (`team_channel_posts.reported_at`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_workflow_channel_post_report_sweep_r8.py (R8),
--   tests/unit/test_workflow_channel_post_report_sweep.py (finds this file
--   by CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE team_channel_posts
    ADD COLUMN IF NOT EXISTS digest_text TEXT NULL;

COMMENT ON COLUMN team_channel_posts.digest_text IS
    'CH-TEAM-3d (task 6437): the exact text of a computed post that a step '
    'at Act and report sent. NULL on each other row. Only '
    'gateway/team_channels/posts.py writes it (claim_post).';

COMMIT;
