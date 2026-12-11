-- ============================================================================
-- 706_crm_value_groups.sql — the value groups of a CRM field (CRX rung 2b,
-- task 6056, epic 2732).
--
-- What:
--   1. `crm_value_groups`: one group of the values of one free-text field, for
--      example the lead sources of an org. It holds the entity, the field, the
--      name of the group and its state: `proposed` (a suggestion that waits)
--      or `approved` (an admin said yes). Only an approved group changes a
--      count.
--   2. `crm_value_group_members`: the values of a group. `value_norm` is the
--      value with its case and its spaces folded
--      (`gateway/crm_sync/terms.py::value_key`), and `value` is the value as a
--      person wrote it.
-- Why:  two people who count the leads of one source get two numbers, because
--       the source is free text. The owner chose groups that an admin approves
--       (Q9 A). Spec project-docs/specs/crm_complete.md §5 2b.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 612 and 693. The generated phase 4 carries
--     each.
--   * One value is in at most one group of a field, a suggestion too: the
--     primary key of the members. So no value is counted twice.
--   * Two groups of one field never have the same name, with the case and the
--     spaces folded: the unique index on `label_norm`.
--   * A member names its group by `(organization_id, group_id, entity,
--     field_key)`. So it is a member of a group of its own org and of its own
--     field. A foreign key check skips RLS, and this key closes that gap.
--   * A value and a name are text that people type, some of them strangers on
--     a web form. The CHECKs bound each one.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables. No old code reads or writes them, and no old table
--     changes.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 612 and 693.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was booked for this branch in the ledger (R1). Check it again at
--   merge.
-- Fences: tests/unit/test_crm_value_groups_r8.py (R8, finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py, tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The groups ───────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_value_groups (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The API slug of the entity, such as `leads`.
    entity           TEXT NOT NULL,
    -- The key of the field, such as `lead_source`.
    field_key        TEXT NOT NULL,
    label            TEXT NOT NULL,
    -- The name with its case and its spaces folded.
    label_norm       TEXT NOT NULL,
    state            TEXT NOT NULL DEFAULT 'proposed',
    -- The member who made the group, or who asked for the suggestion.
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The admin who approved it. A suggestion has none.
    approved_by      TEXT NULL,
    approved_at      TIMESTAMPTZ NULL,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_value_groups_entity CHECK (entity ~ '^[a-z][a-z_]{0,39}$'),
    CONSTRAINT crm_value_groups_field_key CHECK (field_key ~ '^[a-z][a-z0-9_]{0,59}$'),
    CONSTRAINT crm_value_groups_label CHECK (label = btrim(label)
                                             AND char_length(label) BETWEEN 1 AND 60),
    CONSTRAINT crm_value_groups_label_norm CHECK (char_length(label_norm) BETWEEN 1 AND 400),
    CONSTRAINT crm_value_groups_state CHECK (state IN ('proposed', 'approved')),
    CONSTRAINT crm_value_groups_created_by CHECK (created_by = lower(created_by)
                                                  AND char_length(created_by) BETWEEN 3 AND 320),
    CONSTRAINT crm_value_groups_approved_by CHECK (approved_by = lower(approved_by)),
    CONSTRAINT crm_value_groups_approved CHECK (
        (state = 'approved') = (approved_by IS NOT NULL AND approved_at IS NOT NULL)),
    -- The target of the composite key of a member.
    CONSTRAINT crm_value_groups_key UNIQUE (organization_id, id, entity, field_key)
);

CREATE UNIQUE INDEX IF NOT EXISTS crm_value_groups_one_name
    ON crm_value_groups (organization_id, entity, field_key, label_norm);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_value_groups')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_value_groups ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_value_groups FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_value_groups_tenant_isolation ON crm_value_groups;
        CREATE POLICY crm_value_groups_tenant_isolation ON crm_value_groups
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_value_groups IS
    'CRX 2b (task 6056): one group of the values of a free-text CRM field. Only '
    'an approved group changes a count. Only '
    'gateway/routes/crm/value_groups.py writes it. crm_complete.md 2b.';

COMMIT;

-- ── 2. The values of a group ────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS crm_value_group_members (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    entity           TEXT NOT NULL,
    field_key        TEXT NOT NULL,
    -- The value with its case and its spaces folded.
    value_norm       TEXT NOT NULL,
    group_id         UUID NOT NULL,
    -- The value as a person wrote it. Outside data.
    value            TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- One value is in at most one group of a field.
    CONSTRAINT crm_value_group_members_pkey
        PRIMARY KEY (organization_id, entity, field_key, value_norm),
    CONSTRAINT crm_value_group_members_group
        FOREIGN KEY (organization_id, group_id, entity, field_key)
        REFERENCES crm_value_groups (organization_id, id, entity, field_key)
        ON DELETE CASCADE,
    CONSTRAINT crm_value_group_members_value_norm
        CHECK (char_length(value_norm) BETWEEN 1 AND 400),
    CONSTRAINT crm_value_group_members_value
        CHECK (char_length(value) BETWEEN 1 AND 120)
);

-- The values of one group, and the cascade of a group.
CREATE INDEX IF NOT EXISTS crm_value_group_members_group_idx
    ON crm_value_group_members (organization_id, group_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_value_group_members')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_value_group_members ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_value_group_members FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_value_group_members_tenant_isolation
            ON crm_value_group_members;
        CREATE POLICY crm_value_group_members_tenant_isolation ON crm_value_group_members
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_value_group_members IS
    'CRX 2b (task 6056): the values of a value group. One value is in at most '
    'one group of a field. Only gateway/routes/crm/value_groups.py writes it. '
    'crm_complete.md 2b.';

COMMIT;
