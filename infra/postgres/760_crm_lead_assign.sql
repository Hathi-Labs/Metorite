-- ============================================================================
-- 760_crm_lead_assign.sql — who gets a new lead (CRX rung 10b, task 6195, epic 2732).
--
-- What:
--   1. `crm_lead_assign_rules`: the rules of one lead list, in order. A rule
--      names a value of a lead field (`lead_source` or `source`), or no value
--      ("the rest"). It gives the lead to one member, or to a list of members in
--      turn. `turn` is the cursor of the turn, and `routes/crm/assign.py` moves
--      it under a row lock (`FOR UPDATE`).
--   2. `crm_leads.owner_reason`: why a rule gave the lead its owner, such as
--      "Rule 1: source Expo". NULL for each lead that no rule placed.
-- Why:  only a web form shares leads in turn. A typed, imported or mail lead
--       has no owner rule. Spec project-docs/specs/crm_complete.md §16 10b.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on the
--     pattern of 740. The generated phase 4 carries it.
--   * `pipeline_id` NULL is the default lead list: each lead with no pipeline.
--     It has no foreign key, as `crm_record_tags.record_id` has none. A rule of
--     a pipeline that went matches no lead, and the CRM start over removes it.
--   * `emails` holds one address for `member`, and 1 to 20 for `turn`.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table, and one column that can be NULL with no default. So the
--     ALTER does not rewrite `crm_leads`, and no old code names either.
--
-- Idempotent: IF NOT EXISTS, and the RLS block only while FORCE is off. A second
--   run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 740.
-- Depends on: 130_org_access_control.sql (`organization`), 386_crm_lead_pipelines.sql.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_assign_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_lead_assign_rules (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    -- The lead pipeline, or NULL for the default lead list.
    pipeline_id      UUID NULL,
    -- The order of the rules of one list. The first rule that fits wins.
    position         INT NOT NULL DEFAULT 0,
    -- The field that the rule reads, or NULL for "the rest".
    match_field      TEXT NULL,
    match_value      TEXT NULL,
    kind             TEXT NOT NULL,
    emails           TEXT[] NOT NULL,
    -- The index of the next member of a turn.
    turn             INT NOT NULL DEFAULT 0,
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_lead_assign_rules_pkey PRIMARY KEY (organization_id, id),
    CONSTRAINT crm_lead_assign_rules_kind CHECK (kind IN ('member', 'turn')),
    CONSTRAINT crm_lead_assign_rules_field
        CHECK (match_field IS NULL OR match_field IN ('lead_source', 'source')),
    CONSTRAINT crm_lead_assign_rules_match
        CHECK ((match_field IS NULL) = (match_value IS NULL)),
    CONSTRAINT crm_lead_assign_rules_value
        CHECK (match_value IS NULL OR char_length(match_value) BETWEEN 1 AND 200),
    CONSTRAINT crm_lead_assign_rules_emails CHECK (
        cardinality(emails) BETWEEN 1 AND 20
        AND (kind = 'turn' OR cardinality(emails) = 1)),
    CONSTRAINT crm_lead_assign_rules_turn CHECK (turn >= 0),
    CONSTRAINT crm_lead_assign_rules_position CHECK (position BETWEEN 0 AND 49),
    CONSTRAINT crm_lead_assign_rules_created_by
        CHECK (char_length(created_by) BETWEEN 1 AND 320)
);

-- The rules of one list, in order.
CREATE INDEX IF NOT EXISTS crm_lead_assign_rules_list_idx
    ON crm_lead_assign_rules (organization_id, pipeline_id, position);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_lead_assign_rules') AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_lead_assign_rules ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_lead_assign_rules FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_lead_assign_rules_tenant_isolation ON crm_lead_assign_rules;
        CREATE POLICY crm_lead_assign_rules_tenant_isolation ON crm_lead_assign_rules
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_lead_assign_rules IS
    'CRX 10b (task 6195): the rules that give a new lead its owner, for each lead '
    'list. Only gateway/routes/crm/assign.py runs SQL on it. crm_complete.md 16.';

COMMIT;

-- Why a rule gave the lead its owner. NULL when no rule placed it.
ALTER TABLE crm_leads ADD COLUMN IF NOT EXISTS owner_reason TEXT NULL;
