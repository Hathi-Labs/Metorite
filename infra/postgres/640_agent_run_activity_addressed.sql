-- ============================================================================
-- 640_agent_run_activity_addressed.sql — a person takes an agent question
-- that names nobody (task 5284, AP-16 "Send to me", waiting_on_me.md).
--
-- What: the CHECK of `pm_agent_run_activities.type` (267) also takes
--       `addressed`. A person writes one such row when they take a question
--       with no named decider. `content.for` holds the address of that
--       person, from the session, and `content.question` holds the id of the
--       question. The question row stays as the agent wrote it (append-only).
--       The read of "the person a question is for" takes the NEWEST
--       `addressed` row of the question over its own `content.for`
--       (`filters.addressee_sql`).
-- Why:  the owner's answers on task 5284 (9be4c03b: option (a), a new kind
--       of person activity, and d645ffb5: build it with this migration).
-- Depends on: 267_pm_agent_runs.sql.
--
-- Expand only (R6). The new CHECK takes the six old kinds and one more, so
-- each old row passes, and old code that writes the six kinds keeps working.
-- No column, no index and no row changes.
-- Idempotent per infra/postgres/README.md: the CHECK is dropped and added
-- again only while `pg_constraint` lacks `addressed` in its definition.
-- VALIDATE of a valid CHECK changes nothing on a second run.
-- Lock: the ALTER TABLE statements take the ACCESS EXCLUSIVE lock of the
-- table, and the file holds it until COMMIT, because it is one transaction.
-- So VALIDATE reads every row of the table under that lock too. The table
-- holds one row for each agent activity. Its size on production is not known
-- here: the cap of 20 rows binds only the ephemeral rows, and the other rows
-- stay. The file sets lock_timeout to 5s first, as 342 does, so a busy table
-- makes the file fail fast and not wait. The runner then tries the whole file
-- again.
--
-- Tenant-scoped (R5): no new table. RLS and the policies of 267 cover the
-- table, and the generated phases already carry it.
--
-- The number is taken at build time (R1). On 2026-12-05 origin/main held 634,
-- and the open pull requests held 631 (#3825) and 637 (#3874). Check it again
-- at merge.
-- Pinned by tests/unit/test_question_send_to_me_r8.py, which finds this file
-- by CONTENT, never by number (R1), and by
-- tests/unit/test_question_send_to_me.py (the mirror of the kinds).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $addressed$
BEGIN
    -- 267 named the CHECK inline, so Postgres gave it this name.
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('pm_agent_run_activities')
           AND conname = 'pm_agent_run_activities_type_check'
           AND pg_get_constraintdef(oid) LIKE '%addressed%'
    ) THEN
        ALTER TABLE pm_agent_run_activities
            DROP CONSTRAINT IF EXISTS pm_agent_run_activities_type_check;
        ALTER TABLE pm_agent_run_activities
            ADD CONSTRAINT pm_agent_run_activities_type_check
            CHECK (type = ANY (ARRAY['prompt', 'thought', 'action', 'response',
                                     'elicitation', 'error', 'addressed']))
            NOT VALID;
    END IF;
END
$addressed$;

-- Each old row holds one of the six old kinds, so each passes.
ALTER TABLE pm_agent_run_activities
    VALIDATE CONSTRAINT pm_agent_run_activities_type_check;

COMMENT ON TABLE pm_agent_run_activities IS
    'WS-55 EA-12a: one typed activity of an agent run (prompt, thought, '
    'action, response, elicitation, error). Task 5284: addressed, the row of '
    'a person who took a question with no named decider. seq is the '
    'long-poll cursor. MCP-P1b-1: an activity of an app run names its app and '
    'no task. The writers are those of pm_agent_runs. '
    'external_agent_access.md §12.1 and §19.5.';

COMMIT;
