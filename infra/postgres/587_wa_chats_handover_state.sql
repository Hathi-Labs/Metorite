-- ============================================================================
-- 587_wa_chats_handover_state.sql — the hand-over state of a WhatsApp thread
-- on `wa_chats`.
--
-- What:
--   1. `wa_chats.conversation_state` TEXT NULL. The CHECK
--      `wa_chats_conversation_state` holds `pending`, `open` or `resolved`.
--      NULL means that the bot answers (no hand-over).
--   2. `wa_chats.handover_task_id` UUID NULL, a foreign key to `pm_tasks`
--      with ON DELETE SET NULL, and the partial index
--      `wa_chats_handover_task_idx`. It names the task of the hand-over.
--   3. `wa_chats.state_version` INTEGER NULL DEFAULT 0. Each act of WB-5b is a
--      compare-and-set on it. The constant default gives each old row 0 and
--      rewrites no row. The compare-and-set still reads
--      `COALESCE(state_version, 0)`, because the column stays nullable.
--   4. `wa_chats.conversation_state_at` TIMESTAMPTZ NULL. The time of the last
--      change of the state. WB-5b reads it for the late rule.
--   5. The check-only trigger `trg_wa_chats_same_org_handover_task`, with the
--      function `wa_chats_same_org_task()`. A key to a task of another org,
--      or to no task, is refused with SQLSTATE 23503 for each role.
-- Why:  WS-WB WB-5a (task 2656), spec project-docs/specs/whatsapp_bots.md
--       §6.3 and §14.3 WB-5a. WB-5b (the consumer and the acts) writes the
--       columns. In WB-5a nothing reads or writes them.
--
-- The same-org guard: a foreign key check ignores RLS, so a session bound to
--   org A could store the id of a task of org B. The guard follows the named
--   guards of 558 and 560 (one function for the key of one table), with the
--   body of 486: it reads the org of the new row through `to_jsonb(NEW)`. On
--   a fresh ladder the generated phases add `wa_chats.organization_id` after
--   the numbered files. So the attachment lists only `UPDATE OF
--   handover_task_id`, and `organization_id` is not in the list. An UPDATE
--   that moves a row to another org meets the WITH CHECK of the RLS policy of
--   `wa_chats` for the app role. A NULL key passes, so the cascade of a task
--   delete (SET NULL) passes. The function compares the org of the task with
--   the org of the row for each role, so a superuser gets the same refusal.
--   It is NOT `SECURITY DEFINER`.
--
-- Expand only (R6): four nullable columns, one constraint, one index, one
--   function and one trigger. Old code names none of the columns, so each of
--   its INSERTs passes the CHECK and the guard (the key is NULL). The CHECK
--   is added NOT VALID and then validated. Each value is NULL, so the scan is
--   short. The constant default of `state_version` rewrites no row.
-- Idempotent: ADD COLUMN IF NOT EXISTS, a CHECK only while `pg_constraint`
--   lacks its name, CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE FUNCTION
--   and CREATE OR REPLACE TRIGGER. A second run changes nothing.
-- Tenancy (R5): no new table, so no `gen_tenant_migration.EXEMPT` row and no
--   generated policy change. `wa_chats` keeps its generated policy. No
--   database connection site.
-- Locks: ADD COLUMN takes ACCESS EXCLUSIVE on `wa_chats`, and the foreign key
--   takes SHARE ROW EXCLUSIVE on `pm_tasks`. The file is one transaction, so
--   both hold until COMMIT. No live code writes `pm_tasks` and then
--   `wa_chats` in one transaction today. Never wait for the lock: the file
--   sets `lock_timeout` first.
--
-- Depends on: 102_whatsapp.sql (`wa_chats`), 146_projects.sql (`pm_tasks`),
--   161_projects_tenancy.sql (the org of `pm_tasks`), and the generated
--   phases for `wa_chats.organization_id`.
-- The number was taken at build time (R1): main held 568, and open work held
--   569, 570, 572 and 573. Check it again at merge.
-- Pinned by tests/unit/test_wa_handover_setting_r8.py (R8), which finds this
--   file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

-- ── 1 to 4. The columns ──────────────────────────────────────────────────────

ALTER TABLE wa_chats ADD COLUMN IF NOT EXISTS conversation_state TEXT;
ALTER TABLE wa_chats ADD COLUMN IF NOT EXISTS handover_task_id UUID
    REFERENCES pm_tasks (id) ON DELETE SET NULL;
ALTER TABLE wa_chats ADD COLUMN IF NOT EXISTS state_version INTEGER DEFAULT 0;
ALTER TABLE wa_chats ADD COLUMN IF NOT EXISTS conversation_state_at TIMESTAMPTZ;

DO $wa_state$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_chats_conversation_state') THEN
        ALTER TABLE wa_chats
            ADD CONSTRAINT wa_chats_conversation_state
            CHECK (conversation_state IN ('pending', 'open', 'resolved'))
            NOT VALID;
    END IF;
END
$wa_state$;

ALTER TABLE wa_chats VALIDATE CONSTRAINT wa_chats_conversation_state;

CREATE INDEX IF NOT EXISTS wa_chats_handover_task_idx
    ON wa_chats (handover_task_id)
    WHERE handover_task_id IS NOT NULL;

COMMENT ON COLUMN wa_chats.conversation_state IS
    'WS-WB WB-5: NULL (the bot answers), pending (waits for a person), open '
    '(a person holds it) or resolved. whatsapp_bots.md §6.3.';
COMMENT ON COLUMN wa_chats.handover_task_id IS
    'WS-WB WB-5: the task of the hand-over, a task of the same org. '
    'whatsapp_bots.md §9.2.';
COMMENT ON COLUMN wa_chats.state_version IS
    'WS-WB WB-5: the counter of the compare-and-set of each act. Read it as '
    'COALESCE(state_version, 0). whatsapp_bots.md §7.4 E5.';
COMMENT ON COLUMN wa_chats.conversation_state_at IS
    'WS-WB WB-5: the time of the last change of the state. A message at or '
    'before it on a resolved or NULL thread is late. whatsapp_bots.md §9.2.';

-- ── 5. The same-org guard of the task key ───────────────────────────────────

CREATE OR REPLACE FUNCTION wa_chats_same_org_task() RETURNS trigger
LANGUAGE plpgsql AS $wa_ref$
DECLARE
    new_row JSONB := to_jsonb(NEW);
    ref_task UUID;
    new_org UUID;
    task_org UUID;
    task_rows BIGINT;
BEGIN
    ref_task := (new_row ->> 'handover_task_id')::uuid;
    new_org := (new_row ->> 'organization_id')::uuid;
    IF ref_task IS NULL OR new_org IS NULL THEN
        -- No link, or no org yet: NOT NULL and RLS WITH CHECK decide.
        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE'
       AND (to_jsonb(OLD) ->> 'handover_task_id') IS NOT DISTINCT FROM ref_task::text
       AND (to_jsonb(OLD) ->> 'organization_id') IS NOT DISTINCT FROM new_org::text THEN
        -- The write keeps the link and the org.
        RETURN NEW;
    END IF;

    SELECT t.organization_id INTO task_org FROM public.pm_tasks t WHERE t.id = ref_task;
    GET DIAGNOSTICS task_rows = ROW_COUNT;

    IF task_rows = 0 OR task_org IS DISTINCT FROM new_org THEN
        -- No task the caller can read (under FORCE RLS a task of another org,
        -- or no task at all), or a task of another org that a bypass role reads.
        RAISE EXCEPTION 'wa_chats.handover_task_id names no pm_tasks row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$wa_ref$;

CREATE OR REPLACE TRIGGER trg_wa_chats_same_org_handover_task
    BEFORE INSERT OR UPDATE OF handover_task_id ON wa_chats
    FOR EACH ROW EXECUTE FUNCTION wa_chats_same_org_task();

COMMIT;
