-- ============================================================================
-- 788_team_channel_posts_offered_at.sql — the mark of Mira's offer on the
-- post ledger (CH-TEAM-2d-2, task 6327).
--
-- What:
--   * `team_channel_posts.offered_at`: the time when Mira offered the owner
--     the next level (Act and report) after this post. NULL on each other
--     row. The offer marks the newest row of five approved runs in a row.
-- Why:  WS-47 CH-TEAM-2. project-docs/specs/whatsapp_assistant_channel.md
--       §19.3 CH-TEAM-2d, D131.5, and the owner answer 4a90cff3
--       (`after_edit`). Mira offers once for each post text. She offers
--       again only after an edit gives a new `post_digest`, and after five
--       new approved runs. The mark is how the offer finds an old offer.
--
-- ── The rules the column holds ─────────────────────────────────────────────
--
--   * The table keeps its tenant `organization_id` and FORCE RLS of 784. A
--     new column changes no policy.
--   * `gateway/team_channels/posts.py` stays the one writer
--     (`posts.mark_offered`).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new nullable column with no default, so the ADD is a change of
--     the catalog only. The code of 784 and 785 does not name it, so old
--     code that meets the new schema runs as before.
--
-- The file sets lock_timeout first, and the runner tries the whole file again
-- on a lock timeout.
-- Idempotent: ADD COLUMN IF NOT EXISTS. A second run changes nothing.
-- Grants: none. The column takes the rights of its table.
-- Depends on: 784 (`team_channel_posts`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_workflow_channel_post_offer_r8.py (R8),
--   tests/unit/test_workflow_channel_post_offer.py (finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE team_channel_posts
    ADD COLUMN IF NOT EXISTS offered_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN team_channel_posts.offered_at IS
    'CH-TEAM-2d-2 (task 6327): when Mira offered the owner Act and report '
    'after this post. NULL on each other row. Only '
    'gateway/team_channels/posts.py writes it.';

COMMIT;
