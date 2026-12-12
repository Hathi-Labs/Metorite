-- ============================================================================
-- 770_mcp_call_approvals.sql — "approved once" for an MCP operation (task 6229,
-- PR 2 of 2).
--
-- What: `mcp_call_approvals`, one row for each member, server and operation.
--   When a member approves a card for one operation of one MCP server, the same
--   member's later calls of that operation run with no card for 30 days.
--   The member can withdraw the row in Settings.
-- Why:  owner request, 2026-12-12: "if the MCP was already approved once, there
--   is no need for continuously asking for reading approval." Spec
--   project-docs/specs/agent_architecture.md §12.2, WS-8c item 38.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 727 and 760. The generated phase 4 carries it.
--   * `server_identity` is the SHA-256 hex of the server URL and the registry
--     row id. A server that moves to another URL gets a new identity, so the
--     old approval no longer matches and the card asks again.
--   * `server` and `label` are for display only. No code decides on them.
--   * A new approval of the same operation updates the row. It resets
--     `approved_at` and `expires_at`, and it clears `withdrawn_at`.
--   * Only `orchestrator/mcp_approvals.py` writes the row on an approval, and
--     only `gateway/routes/mcp_approvals.py` withdraws one.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it, and no old table changes.
--
-- Idempotent: IF NOT EXISTS, and the RLS block only while FORCE is off.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 727 and 760.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was free on 2026-12-12 (R1). Check it again at merge.
-- Fences: tests/unit/test_mcp_approvals_r8.py (R8), tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS mcp_call_approvals (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    member_email     TEXT NOT NULL,
    -- The registry name of the server, for display.
    server           TEXT NOT NULL,
    -- SHA-256 hex of the server URL and the registry row id.
    server_identity  TEXT NOT NULL,
    -- The operation_id of a call_operation, else the remote tool name.
    operation        TEXT NOT NULL,
    -- The summary of the operation, or the tool name. For display only.
    label            TEXT NULL,
    approved_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at       TIMESTAMPTZ NOT NULL,
    withdrawn_at     TIMESTAMPTZ NULL,
    CONSTRAINT mcp_call_approvals_once
        UNIQUE (organization_id, member_email, server_identity, operation),
    CONSTRAINT mcp_call_approvals_member
        CHECK (char_length(member_email) BETWEEN 1 AND 320),
    CONSTRAINT mcp_call_approvals_label CHECK (label IS NULL OR char_length(label) <= 200)
);

-- The active rows of one member, for the list in Settings.
CREATE INDEX IF NOT EXISTS mcp_call_approvals_member_idx
    ON mcp_call_approvals (organization_id, member_email, expires_at DESC);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('mcp_call_approvals')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE mcp_call_approvals ENABLE ROW LEVEL SECURITY;
        ALTER TABLE mcp_call_approvals FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS mcp_call_approvals_tenant_isolation ON mcp_call_approvals;
        CREATE POLICY mcp_call_approvals_tenant_isolation ON mcp_call_approvals
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE mcp_call_approvals IS
    'Task 6229: one approved-once operation of an MCP server for one member, '
    'for 30 days. agent_architecture.md 12.2, WS-8c item 38.';

COMMIT;

RESET lock_timeout;
