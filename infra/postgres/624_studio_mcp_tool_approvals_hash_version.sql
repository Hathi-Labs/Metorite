-- ============================================================================
-- 620_studio_mcp_tool_approvals_hash_version.sql — the version of the hash of
-- each approved MCP tool (WS-STU B1b-6 S2, Metorite task 5176).
--
-- What: one column on `studio_mcp_tool_approvals`. `hash_version` tells which
--       hash rule wrote `text_hash`.
--       * 1: `mcp_actions.tool_text_hash`. It covers the name, 1,000 cleaned
--         code points of the description and the four hints.
--       * 2: `mcp_actions.tool_text_hash_v2`. It also covers the title, the
--         full cleaned description, the input schema and the output schema.
--       The CHECK `studio_mcp_tool_approvals_hash_version` holds 1 or 2.
-- Why:  ai_studio_rows/B1b-6.md S2. The old hash does not cover all the text
--       that a model reads. New code reads a version 1 row as changed, so an
--       admin approves each tool again. Nothing approves a tool by itself.
-- Depends on: 455_studio_mcp_tool_approvals.sql (the table).
--
-- Expand only (R6). One new column, NOT NULL with the constant DEFAULT 1, so
-- the ALTER does not rewrite the table, and each old row reads 1. Old code
-- never names the column. An upsert of old code writes 1 on a new row, and it
-- keeps the old value on a conflict. New code reads such a row as changed
-- (fail closed). No rename, no drop. The CHECK is added NOT VALID, and a
-- guarded block validates it, as 513 does.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS, and the
-- constraint guarded on pg_constraint. A second run changes nothing.
-- Tenant-bound (R5): no new table. The table keeps its tenant
-- `organization_id` and its FORCE row level security (455). The file writes
-- no row, so it binds no organization.
--
-- The number is taken at build time (R1): 620 was booked for this task.
-- Check it again at merge. Pinned by tests/unit/test_studio_mcp_approvals.py
-- and tests/unit/test_studio_mcp_approvals_r8.py, which find this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_mcp_tool_approvals
    ADD COLUMN IF NOT EXISTS hash_version SMALLINT NOT NULL DEFAULT 1;

DO $add$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'studio_mcp_tool_approvals_hash_version'
           AND conrelid = 'studio_mcp_tool_approvals'::regclass
    ) THEN
        ALTER TABLE studio_mcp_tool_approvals
            ADD CONSTRAINT studio_mcp_tool_approvals_hash_version
            CHECK (hash_version IN (1, 2)) NOT VALID;
    END IF;
END
$add$;

DO $validate$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'studio_mcp_tool_approvals_hash_version'
           AND conrelid = 'studio_mcp_tool_approvals'::regclass
           AND NOT convalidated
    ) THEN
        ALTER TABLE studio_mcp_tool_approvals
            VALIDATE CONSTRAINT studio_mcp_tool_approvals_hash_version;
    END IF;
END
$validate$;

COMMENT ON COLUMN studio_mcp_tool_approvals.hash_version IS
    'WS-STU B1b-6 S2: the hash rule of text_hash. 1 is tool_text_hash, '
    '2 is tool_text_hash_v2. A row of version 1 reads as changed.';

COMMIT;
