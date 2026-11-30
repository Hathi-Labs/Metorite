-- ============================================================================
-- 551_pm_alignment_findings.sql — the one shared findings store of ALN.
--
-- What: one new table, `pm_alignment_findings`. Each row is one finding of a
--       check on one task. SF-3b writes the first check kind,
--       `triage_verdict`: one row for each intake item, which says that the
--       item is a duplicate of a task, related to a task, or new. ALN-7
--       (task 1381) adds the `rule` rows and its own unique index later. The
--       row holds typed keys, closed words and numbers. It holds no task
--       text, because the `reason` comes from closed words that the server
--       writes (gateway/align/verdict.py). `task_quote` is for `rule` rows
--       only. Only gateway/align/triage.py writes and reads it today.
-- Why:  WS-SF SF-3b (task 4384), spec project-docs/specs/software_factory.md
--       §3.3b, and project-docs/specs/project_alignment.md §4.3.
-- Depends on: 130_org_access_control.sql (organization), 146_projects.sql
--       (pm_projects, pm_tasks), 340_pm_agent_guidance.sql (pm_agent_guidance).
--
-- Expand only (R6): one new table, its indexes and its trigger. No rename, no
-- drop, and no change to an existing table. Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS, CREATE
-- INDEX IF NOT EXISTS, an RLS block guarded on relforcerowsecurity, and
-- CREATE OR REPLACE for the trigger function. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 541_pm_task_vectors.sql. `REFERENCES` comes before `DEFAULT`, because the
-- tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two with
-- no comma between. The foreign key is inline, never `ADD CONSTRAINT
-- <table>_org_fk`, because generated phase 3 adds that name.
-- `target_task_id` cascades and is not SET NULL: a SET NULL would break the
-- kind CHECK of a `duplicate_of` or `related_to` row.
-- The number is taken at build time (R1). Booked 550 on 2026-11-30, and 551
-- after AROH-1c took 550 on main. Check it
-- again at merge.
-- Pinned by tests/unit/test_alignment_findings_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS pm_alignment_findings (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id       UUID NOT NULL
                          REFERENCES organization (id) ON DELETE CASCADE
                          DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The project of the task at the check.
    project_id            UUID NOT NULL REFERENCES pm_projects (id) ON DELETE CASCADE,
    subject_kind          TEXT NOT NULL DEFAULT 'task',
    -- The task that the check read.
    subject_id            UUID NOT NULL REFERENCES pm_tasks (id) ON DELETE CASCADE,
    check_kind            TEXT NOT NULL DEFAULT 'rule',
    -- `rule` only (ALN-7): the rule row and its version.
    rule_id               UUID NULL REFERENCES pm_agent_guidance (id) ON DELETE CASCADE,
    rule_version          INTEGER NULL,
    -- `gateway.align.trigger.content_hash` of the task at the check.
    content_hash          TEXT NOT NULL,
    verdict               TEXT NOT NULL,
    -- `rule` only: the task words that conflict.
    task_quote            TEXT NULL,
    -- `triage_verdict` only. The task of a `duplicate_of` or `related_to`.
    target_task_id        UUID NULL REFERENCES pm_tasks (id) ON DELETE CASCADE,
    suggested_project_id  UUID NULL REFERENCES pm_projects (id) ON DELETE SET NULL,
    suggested_epic_id     UUID NULL REFERENCES pm_tasks (id) ON DELETE SET NULL,
    suggested_rung        SMALLINT NULL,
    -- Closed words that the server writes, never tenant text.
    reason                TEXT NULL,
    origin                TEXT NULL,
    score                 REAL NULL,
    state                 TEXT NOT NULL DEFAULT 'open',
    -- A `shadow` row reaches no one.
    visibility            TEXT NOT NULL DEFAULT 'shadow',
    raised_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    surfaced_at           TIMESTAMPTZ NULL,
    -- The one person column. No query groups by it (ALN-Q5).
    answered_by           TEXT NULL,
    answered_at           TIMESTAMPTZ NULL,
    answer_reason         TEXT NULL,
    -- ALN-2. ALN-7 adds its foreign key later.
    decision_id           UUID NULL,
    CONSTRAINT pm_alignment_findings_subject_kind CHECK (subject_kind IN ('task')),
    CONSTRAINT pm_alignment_findings_check_kind
        CHECK (check_kind IN ('rule', 'triage_verdict')),
    CONSTRAINT pm_alignment_findings_state
        CHECK (state IN ('open', 'fixed', 'accepted', 'dismissed')),
    CONSTRAINT pm_alignment_findings_visibility CHECK (visibility IN ('shadow', 'live')),
    CONSTRAINT pm_alignment_findings_origin CHECK (origin IS NULL OR origin IN ('model', 'exact')),
    CONSTRAINT pm_alignment_findings_rung
        CHECK (suggested_rung IS NULL OR suggested_rung BETWEEN 0 AND 9),
    CONSTRAINT pm_alignment_findings_quote_len
        CHECK (task_quote IS NULL OR char_length(task_quote) <= 300),
    CONSTRAINT pm_alignment_findings_reason_len
        CHECK (reason IS NULL OR char_length(reason) <= 200),
    CONSTRAINT pm_alignment_findings_answer_len
        CHECK (answer_reason IS NULL OR char_length(answer_reason) <= 500),
    -- The shape of each kind (project_alignment.md §4.3).
    CONSTRAINT pm_alignment_findings_kind_shape CHECK (
        (check_kind = 'rule'
            AND verdict IN ('deviates', 'unclear')
            AND rule_id IS NOT NULL AND rule_version IS NOT NULL
            AND task_quote IS NOT NULL
            AND target_task_id IS NULL AND suggested_project_id IS NULL
            AND suggested_epic_id IS NULL AND suggested_rung IS NULL
            AND reason IS NULL AND origin IS NULL AND score IS NULL)
        OR
        (check_kind = 'triage_verdict'
            AND verdict IN ('duplicate_of', 'related_to', 'new')
            AND rule_id IS NULL AND rule_version IS NULL AND task_quote IS NULL
            AND (verdict IN ('duplicate_of', 'related_to')) = (target_task_id IS NOT NULL))
    )
);

-- 1. One open verdict for each item. ALN-7 adds its own index for `rule`.
CREATE UNIQUE INDEX IF NOT EXISTS pm_alignment_findings_open_triage_uq
    ON pm_alignment_findings (organization_id, subject_id, check_kind)
    WHERE state = 'open' AND check_kind = 'triage_verdict';

-- 2. The view of a project.
CREATE INDEX IF NOT EXISTS pm_alignment_findings_project_state_idx
    ON pm_alignment_findings (organization_id, project_id, state);

-- 3. The dismissal skip.
CREATE INDEX IF NOT EXISTS pm_alignment_findings_hash_idx
    ON pm_alignment_findings (organization_id, subject_id, check_kind, content_hash);

-- 4. The pair memory of SF-4.
CREATE INDEX IF NOT EXISTS pm_alignment_findings_pair_idx
    ON pm_alignment_findings (organization_id, subject_id, target_task_id)
    WHERE check_kind = 'triage_verdict';

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_alignment_findings')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_alignment_findings ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_alignment_findings FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_alignment_findings_tenant_isolation ON pm_alignment_findings;
        CREATE POLICY pm_alignment_findings_tenant_isolation ON pm_alignment_findings
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_alignment_findings IS
    'WS-ALN and WS-SF SF-3b: the one shared findings store of ALN. '
    'Typed keys, closed words and numbers, never task text. '
    'project_alignment.md §4.3, software_factory.md §3.3b.';

-- Each key names a row of the SAME organization (R5, the fence of
-- tests/unit/test_pm_fk_same_org_r8.py: `test_every_pm_key_has_a_guard`, the
-- NAMED_GUARDS entries). It checks each key that is not NULL. On an UPDATE it
-- checks a key only when that key or the org changed. So a SET NULL of a
-- cascade passes, and a cascade from a deleted parent never reads the parent.
CREATE OR REPLACE FUNCTION pm_alignment_findings_same_org() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
    prev pm_alignment_findings;
    org_moved boolean;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        prev := OLD;
        org_moved := NEW.organization_id IS DISTINCT FROM OLD.organization_id;
    ELSE
        org_moved := true;
    END IF;
    IF NEW.project_id IS NOT NULL
       AND (org_moved OR NEW.project_id IS DISTINCT FROM prev.project_id)
       AND NOT EXISTS (SELECT 1 FROM public.pm_projects
                        WHERE id = NEW.project_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_alignment_findings: project_id is not a row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.subject_id IS NOT NULL
       AND (org_moved OR NEW.subject_id IS DISTINCT FROM prev.subject_id)
       AND NOT EXISTS (SELECT 1 FROM public.pm_tasks
                        WHERE id = NEW.subject_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_alignment_findings: subject_id is not a row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.rule_id IS NOT NULL
       AND (org_moved OR NEW.rule_id IS DISTINCT FROM prev.rule_id)
       AND NOT EXISTS (SELECT 1 FROM public.pm_agent_guidance
                        WHERE id = NEW.rule_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_alignment_findings: rule_id is not a row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.target_task_id IS NOT NULL
       AND (org_moved OR NEW.target_task_id IS DISTINCT FROM prev.target_task_id)
       AND NOT EXISTS (SELECT 1 FROM public.pm_tasks
                        WHERE id = NEW.target_task_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_alignment_findings: target_task_id is not a row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.suggested_project_id IS NOT NULL
       AND (org_moved OR NEW.suggested_project_id IS DISTINCT FROM prev.suggested_project_id)
       AND NOT EXISTS (SELECT 1 FROM public.pm_projects
                        WHERE id = NEW.suggested_project_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_alignment_findings: suggested_project_id is not a row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.suggested_epic_id IS NOT NULL
       AND (org_moved OR NEW.suggested_epic_id IS DISTINCT FROM prev.suggested_epic_id)
       AND NOT EXISTS (SELECT 1 FROM public.pm_tasks
                        WHERE id = NEW.suggested_epic_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_alignment_findings: suggested_epic_id is not a row of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS pm_alignment_findings_same_org ON pm_alignment_findings;
CREATE TRIGGER pm_alignment_findings_same_org
    BEFORE INSERT OR UPDATE OF organization_id, project_id, subject_id, rule_id,
        target_task_id, suggested_project_id, suggested_epic_id
    ON pm_alignment_findings
    FOR EACH ROW EXECUTE FUNCTION pm_alignment_findings_same_org();

COMMIT;
