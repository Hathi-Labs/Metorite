-- 040 — the key of one Studio build, and the cap that sums it.
--
-- Spec: `project-docs/specs/ai_studio_rows/J3b.md`, "J3b-2", decision 5
-- (STU-J3b-2a, task 1201). Owner: option A, 2026-12-02.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- A chat build has many turns, so it has many run ids. No key joined the
-- turns of one build, so no sum could stop a build at its cap. The gateway
-- now sends `X-CC-Build`, a key that it derives on the server from the
-- tenant and the chat session. This file gives the key a column, an index
-- and a refusal slug.
--
-- The Console plane has no RLS by design (001_customer_console.sql). So this
-- file adds no policy. Tenant safety is the `organization_id` clause of
-- `store.build_spend`, which keys on the org of the credential.
--
-- R6: expand only. The column is nullable with no default. Old code writes no
-- value, and each old row reads NULL. A wider CHECK admits each old row.
--
-- ⚠️ The index takes a lock. A plain CREATE INDEX on `usage_event` blocks
-- inserts while it scans. The test ladder runs each file in a transaction, so
-- CONCURRENTLY fails there. Migration 003 made the same choice. Count the
-- `usage_event` rows in production before the release.
--
-- Fences (R7): `tests/unit/test_customer_console_sql.py::TestBuildSpend` and
-- `tests/unit/test_customer_console_router.py::TestTheBuildCap`.

ALTER TABLE usage_event
    ADD COLUMN IF NOT EXISTS build_id TEXT;

-- The shape of `usage_event_run_idx` (migration 003), so the cap stays an
-- index lookup on the hot path.
CREATE INDEX IF NOT EXISTS usage_event_build_idx
    ON usage_event (organization_id, build_id) WHERE build_id IS NOT NULL;

-- ⚠️ A GUARDED widening of the CHECK of migration 020. The ladder has no
-- ledger and replays each file on each deploy. An unguarded drop and add
-- scans `usage_event` under ACCESS EXCLUSIVE at each release. So the block
-- runs only when the CHECK does not hold `build_cap_exceeded` yet.
--
-- ⚠️ A later migration that widens this CHECK must keep `build_cap_exceeded`
-- in its list. `main._REFUSAL_REASONS` names the same four slugs, and
-- `test_customer_console_sql.py` fails when the two lists disagree.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'usage_event_refusal_reason_known'
          AND strpos(pg_get_constraintdef(oid), 'build_cap_exceeded') > 0
    ) THEN
        ALTER TABLE usage_event
            DROP CONSTRAINT IF EXISTS usage_event_refusal_reason_known;
        ALTER TABLE usage_event ADD CONSTRAINT usage_event_refusal_reason_known
            CHECK (
                refusal_reason IS NULL
                OR refusal_reason IN (
                    'insufficient_credits',
                    'run_ceiling_exceeded',
                    'tier_unknown',
                    'build_cap_exceeded'
                )
            );
    END IF;
END $$;

COMMENT ON COLUMN usage_event.build_id IS
    'The key of one Studio build (X-CC-Build): b- and 32 hex characters of a '
    'hash of the tenant and the chat session. NULL for each call outside a '
    'Studio turn. store.build_spend sums it for the org of the credential.';
