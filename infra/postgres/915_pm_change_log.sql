-- ============================================================================
-- 915_pm_change_log.sql — the permanent log of the projects and their sharing
-- (WS-39 LOG-3, Metorite task 7215, parent 7162, D288).
--
-- What: one new table, `pm_change_log`, its guard, one trigger function, and
--       the triggers of `pm_projects` and `pm_project_grants`.
--       * A row is one change of one project or one grant: who, for whom,
--         through what, when, and the values before and after.
--       * The table has no foreign key to a project, so a delete of the project
--         cannot take its rows. They go with the organization.
--       * `pm_change_log_write()` is the ONE writer. No route, tool or script
--         inserts a row.
-- Why:  project-docs/specs/project_management_app.md §3.8a. `pm_activities` goes
--       with its project, so nobody can say who deleted a project, or what the
--       project held.
-- Depends on: 130_org_access_control.sql (organization), 146 (pm_projects) and
--       147 (pm_project_grants). The four `app.*` settings come from
--       `acb_common.db.tenant_session` (LOG-2). With no setting, a row reads
--       `direct`, which is right for a direct SQL fix and wrong for old code.
--       So LOG-2 must be live in an EARLIER release than this file.
--
-- How the triggers work (§3.8a.5).
--   * INSERT and UPDATE: one AFTER trigger for each STATEMENT. It reads the rows
--     as a set and writes all log rows with one INSERT.
--   * DELETE: one BEFORE trigger for each ROW. The row of a project carries its
--     grants, because the cascade removes them after that. A grant that finds
--     no project is part of a cascade, so it writes nothing.
--   * An organization that is gone gets no row. The check is that of 168. It is
--     also on the UPDATE path: `archived_root_id` has ON DELETE SET NULL, so a
--     delete of an organization can UPDATE a project before it removes it.
--   * The function must not stop a normal write. It shortens a long value, and
--     the table has no CHECK. An error in it would undo the change of a member.
-- Privacy (§3.8a.7). `is_private` is true for a project with `personal_owner` or
--   `sealed_at`, at the time of the change. A second policy, RESTRICTIVE and FOR
--   SELECT only, hides a private row from each read. It does not bind an INSERT,
--   so the trigger can save a row that its own session cannot read.
-- ⚠️ `app.change_log_all` = `on` opens the private rows. Only the retention job
--   (LOG-8) and the script (LOG-4) may set it.
--
-- THE OFF SWITCH. The write has no flag (§3.8a.5 item 8). If a trigger breaks the
-- writes of projects, the operator runs these as the owner of the tables:
--   ALTER TABLE pm_projects       DISABLE TRIGGER trg_pm_projects_log_insert;
--   ALTER TABLE pm_projects       DISABLE TRIGGER trg_pm_projects_log_update;
--   ALTER TABLE pm_projects       DISABLE TRIGGER trg_pm_projects_log_delete;
--   ALTER TABLE pm_project_grants DISABLE TRIGGER trg_pm_project_grants_log_insert;
--   ALTER TABLE pm_project_grants DISABLE TRIGGER trg_pm_project_grants_log_update;
--   ALTER TABLE pm_project_grants DISABLE TRIGGER trg_pm_project_grants_log_delete;
-- ENABLE TRIGGER with the same names turns them on again.
--
-- Expand only (R6): one new table, four indexes, new functions, and triggers. No
-- rename, no drop, no UPDATE and no change of a column. Old code names no new
-- object. CREATE TRIGGER takes a SHARE ROW EXCLUSIVE lock on the two tables, and
-- the foreign key takes one on `organization`. So the file sets lock_timeout.
-- Idempotent per infra/postgres/README.md: IF NOT EXISTS, CREATE OR REPLACE, and
-- an RLS block guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id`, FORCE row level security and the NULLIF
-- form of 608. `REFERENCES` comes before `DEFAULT` for the tenancy ratchet. The
-- GRANT to `acb_app` is explicit (see it below). An identity column needs no
-- right on its sequence.
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_pm_change_log_r8.py and
-- tests/unit/test_pm_change_log_coverage_r8.py (R8, both), and
-- tests/unit/test_pm_change_log_writers.py (the source).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS pm_change_log (
    -- The order inside one transaction. No route sends it (§3.8a.3).
    seq             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id UUID NOT NULL
                    REFERENCES organization (id) ON DELETE CASCADE
                    DEFAULT nullif(current_setting('app.tenant_id', true), '')::uuid,
    at              TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    -- One act that changes many rows has one tx_id.
    tx_id           BIGINT NOT NULL DEFAULT (pg_current_xact_id()::text)::bigint,
    entity          TEXT NOT NULL,
    entity_id       UUID NULL,
    -- The person or the group of a grant.
    entity_key      TEXT NULL,
    -- Plain ids with NO reference, so a delete keeps the row.
    project_id      UUID NULL,
    task_id         UUID NULL,
    action          TEXT NOT NULL,
    -- An address, `agent:<name>` or `system:<name>`. NULL when nobody is known.
    actor           TEXT NULL,
    on_behalf_of    TEXT NULL,
    channel         TEXT NOT NULL,
    stamp           TEXT NULL,
    db_role         TEXT NOT NULL DEFAULT session_user,
    before          JSONB NULL,
    after           JSONB NULL,
    labels          JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- {column: full length} of each value that was too long to keep.
    cut             JSONB NULL,
    is_private      BOOLEAN NOT NULL,
    private_owner   TEXT NULL
);

CREATE INDEX IF NOT EXISTS idx_pm_change_log_task
    ON pm_change_log (organization_id, task_id, seq);
CREATE INDEX IF NOT EXISTS idx_pm_change_log_project
    ON pm_change_log (organization_id, project_id, seq);
CREATE INDEX IF NOT EXISTS idx_pm_change_log_at
    ON pm_change_log (organization_id, at);
CREATE INDEX IF NOT EXISTS idx_pm_change_log_deletes
    ON pm_change_log (organization_id, at) WHERE action = 'delete';

-- ── The guard: a row never changes ─────────────────────────────────────────
-- For each role, the owner of the table too.
CREATE OR REPLACE FUNCTION pm_change_log_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $fn$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'pm_change_log: a row of the log never changes'
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.at > clock_timestamp() - interval '365 days'
       AND EXISTS (SELECT 1 FROM organization o WHERE o.id = OLD.organization_id) THEN
        RAISE EXCEPTION 'pm_change_log: a row stays for 365 days'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
END
$fn$;

CREATE OR REPLACE TRIGGER pm_change_log_guard
    BEFORE UPDATE OR DELETE ON pm_change_log
    FOR EACH ROW EXECUTE FUNCTION pm_change_log_guard();

-- ── Three helpers. Each is pure: it reads and writes no table ──────────────

-- The rows that one change gives (§3.8a.7 items 4 and 5). A side is NULL when it
-- does not exist. When the private answer changes, the private row holds both
-- sides, and the shared row holds only the side that the team saw or now sees.
CREATE OR REPLACE FUNCTION pm_change_log_sides(
    p_old jsonb, p_new jsonb, p_was_private boolean, p_now_private boolean
) RETURNS TABLE (ord integer, action text, old_side jsonb, new_side jsonb, private boolean)
LANGUAGE plpgsql IMMUTABLE ROWS 2 SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
    IF p_old IS NULL THEN
        RETURN QUERY SELECT 1, 'create'::text, NULL::jsonb, p_new, p_now_private;
    ELSIF p_new IS NULL THEN
        RETURN QUERY SELECT 1, 'delete'::text, p_old, NULL::jsonb, p_was_private;
    ELSIF p_old IS DISTINCT FROM p_new THEN
        RETURN QUERY
        SELECT 1, 'change'::text,
               (SELECT jsonb_object_agg(e.key, e.value) FROM jsonb_each(p_old) e
                 WHERE e.value IS DISTINCT FROM p_new -> e.key),
               (SELECT jsonb_object_agg(e.key, e.value) FROM jsonb_each(p_new) e
                 WHERE e.value IS DISTINCT FROM p_old -> e.key),
               p_was_private OR p_now_private;
        IF p_was_private AND NOT p_now_private THEN
            RETURN QUERY SELECT 2, 'became_shared'::text, NULL::jsonb, p_new, false;
        ELSIF p_now_private AND NOT p_was_private THEN
            RETURN QUERY SELECT 2, 'became_private'::text, p_old, NULL::jsonb, false;
        END IF;
    END IF;
END
$fn$;

-- One side with each long value made short (§3.8a.6). A text keeps its first
-- 100,000 characters. An object keeps its keys, and an array becomes empty.
CREATE OR REPLACE FUNCTION pm_change_log_short(p_side jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $fn$
    SELECT CASE
        WHEN p_side IS NULL OR octet_length(p_side::text) <= 100000 THEN p_side
        ELSE (SELECT jsonb_object_agg(e.key, CASE
                WHEN jsonb_typeof(e.value) = 'string'
                    THEN to_jsonb(left(e.value #>> '{}', 100000))
                WHEN length(e.value::text) <= 100000 THEN e.value
                WHEN jsonb_typeof(e.value) = 'object'
                    THEN (SELECT jsonb_object_agg(k, NULL) FROM jsonb_object_keys(e.value) k)
                ELSE '[]'::jsonb END)
              FROM jsonb_each(p_side) e)
    END
$fn$;

-- {column: full length} of the values that pm_change_log_short() cut. NULL when
-- it cut none. A column that is long on both sides gives the longer length.
CREATE OR REPLACE FUNCTION pm_change_log_cut(p_old jsonb, p_new jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $fn$
    SELECT CASE
        WHEN coalesce(octet_length(p_old::text), 0) <= 100000
         AND coalesce(octet_length(p_new::text), 0) <= 100000 THEN NULL
        ELSE (SELECT jsonb_object_agg(s.key, s.len) FROM (
                SELECT e.key, max(length(e.value #>> '{}')) AS len
                  FROM (SELECT * FROM jsonb_each(p_old)
                        UNION ALL SELECT * FROM jsonb_each(p_new)) e
                 GROUP BY e.key) s
               WHERE s.len > 100000)
    END
$fn$;

-- ── The one writer ─────────────────────────────────────────────────────────
-- It runs with the rights of the writer, as 168 does. It has no RETURNING,
-- because that needs the right to READ a private row.
-- ⚠️ `jit = off` is load-bearing. The planner guesses 1,000 rows for a transition
-- table, so it compiles the statement for each write. That took 20 ms for an update
-- of one project, and 0.8 ms without it (PostgreSQL 16, 2026-12-31).
CREATE OR REPLACE FUNCTION pm_change_log_write() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp SET jit = off AS $fn$
DECLARE
    -- §3.8a.6: each other column is saved, a new one too. The fence asks the
    -- author of a new column to decide.
    c_left    constant text[] := ARRAY['updated_at', 'position', 'clickup_id', 'clickup_kind'];
    -- A reused connection gives '' for a setting that is not set, so NULLIF.
    v_actor   text := left(nullif(current_setting('app.actor', true), ''), 320);
    v_behalf  text := left(nullif(current_setting('app.on_behalf_of', true), ''), 320);
    v_stamp   text := left(nullif(current_setting('app.stamp', true), ''), 400);
    v_channel text := coalesce(nullif(current_setting('app.channel', true), ''), 'direct');
    v_project record;
    v_old     jsonb;
BEGIN
    IF v_channel NOT IN ('app', 'chat', 'agent', 'import', 'automation', 'direct') THEN
        v_channel := 'app';
    END IF;

    IF TG_OP = 'DELETE' THEN
        -- The tenant itself is gone, so there is nothing to keep (168).
        IF NOT EXISTS (SELECT 1 FROM organization o WHERE o.id = OLD.organization_id) THEN
            RETURN OLD;
        END IF;
        v_old := to_jsonb(OLD) - c_left;
        IF TG_TABLE_NAME = 'pm_projects' THEN
            v_old := v_old || jsonb_build_object('grants', coalesce((
                SELECT jsonb_agg(jsonb_build_object(
                           'subject', g.subject, 'role', g.role,
                           'created_by', g.created_by, 'created_at', g.created_at)
                       ORDER BY g.created_at, g.subject)
                  FROM pm_project_grants g WHERE g.project_id = OLD.id), '[]'::jsonb));
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, action, actor, on_behalf_of,
                channel, stamp, before, labels, cut, is_private, private_owner
            ) VALUES (
                OLD.organization_id, 'project', OLD.id, OLD.id, 'delete', v_actor, v_behalf,
                v_channel, v_stamp, pm_change_log_short(v_old),
                jsonb_build_object('title', left(OLD.name, 1000), 'status', OLD.status,
                                   'type', OLD.kind),
                pm_change_log_cut(v_old, NULL),
                OLD.personal_owner IS NOT NULL OR OLD.sealed_at IS NOT NULL,
                lower(OLD.personal_owner));
        ELSE
            SELECT p.name, p.personal_owner, p.sealed_at INTO v_project
              FROM pm_projects p WHERE p.id = OLD.project_id;
            -- No project means a cascade. The row of the project holds the grant.
            IF NOT FOUND THEN
                RETURN OLD;
            END IF;
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, entity_key, project_id, action, actor,
                on_behalf_of, channel, stamp, before, labels, cut, is_private, private_owner
            ) VALUES (
                OLD.organization_id, 'grant', OLD.id, OLD.subject, OLD.project_id, 'delete',
                v_actor, v_behalf, v_channel, v_stamp, pm_change_log_short(v_old),
                jsonb_build_object('project', left(v_project.name, 1000)),
                pm_change_log_cut(v_old, NULL),
                v_project.personal_owner IS NOT NULL OR v_project.sealed_at IS NOT NULL,
                lower(v_project.personal_owner));
        END IF;
        RETURN OLD;
    END IF;

    -- INSERT and UPDATE. A statement that changed no row costs one test.
    -- The FULL JOIN is for a direct fix that changes an id: it gives a delete
    -- row and a create row, and no change is lost.
    IF TG_TABLE_NAME = 'pm_projects' THEN
        IF TG_OP = 'INSERT' THEN
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, action, actor, on_behalf_of,
                channel, stamp, after, labels, cut, is_private, private_owner
            )
            SELECT n.organization_id, 'project', n.id, n.id, 'create', v_actor, v_behalf,
                   v_channel, v_stamp, pm_change_log_short(j.side),
                   jsonb_build_object('title', left(n.name, 1000), 'status', n.status,
                                      'type', n.kind),
                   pm_change_log_cut(NULL, j.side),
                   n.personal_owner IS NOT NULL OR n.sealed_at IS NOT NULL,
                   lower(n.personal_owner)
              FROM new_rows n
             CROSS JOIN LATERAL (SELECT to_jsonb(n) - c_left AS side) j
             ORDER BY n.id;
        ELSE
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, action, actor, on_behalf_of,
                channel, stamp, before, after, labels, cut, is_private, private_owner
            )
            SELECT r.org, 'project', r.id, r.id, s.action, v_actor, v_behalf,
                   v_channel, v_stamp, pm_change_log_short(s.old_side),
                   pm_change_log_short(s.new_side),
                   -- The shared row of a project that became private names only
                   -- what the team saw.
                   CASE WHEN s.new_side IS NULL THEN r.old_labels ELSE r.new_labels END,
                   pm_change_log_cut(s.old_side, s.new_side), s.private,
                   CASE WHEN s.private THEN r.owner END
              FROM (
                SELECT coalesce(n.id, o.id) AS id,
                       coalesce(n.organization_id, o.organization_id) AS org,
                       CASE WHEN o.id IS NOT NULL THEN to_jsonb(o) - c_left END AS old_side,
                       CASE WHEN n.id IS NOT NULL THEN to_jsonb(n) - c_left END AS new_side,
                       jsonb_build_object('title', left(o.name, 1000), 'status', o.status,
                                          'type', o.kind) AS old_labels,
                       jsonb_build_object('title', left(n.name, 1000), 'status', n.status,
                                          'type', n.kind) AS new_labels,
                       o.personal_owner IS NOT NULL OR o.sealed_at IS NOT NULL AS was_private,
                       n.personal_owner IS NOT NULL OR n.sealed_at IS NOT NULL AS now_private,
                       lower(coalesce(n.personal_owner, o.personal_owner)) AS owner
                  FROM old_rows o FULL JOIN new_rows n ON n.id = o.id
              ) r
             CROSS JOIN LATERAL pm_change_log_sides(
                 r.old_side, r.new_side, r.was_private, r.now_private) s
             WHERE EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
             ORDER BY r.id, s.ord;
        END IF;
    ELSIF TG_OP = 'INSERT' THEN
        INSERT INTO pm_change_log (
            organization_id, entity, entity_id, entity_key, project_id, action, actor,
            on_behalf_of, channel, stamp, after, labels, cut, is_private, private_owner
        )
        SELECT n.organization_id, 'grant', n.id, n.subject, n.project_id, 'create', v_actor,
               v_behalf, v_channel, v_stamp, pm_change_log_short(j.side),
               CASE WHEN p.id IS NULL THEN '{}'::jsonb
                    ELSE jsonb_build_object('project', left(p.name, 1000)) END,
               pm_change_log_cut(NULL, j.side),
               -- In doubt, private (§3.8a.7 item 2).
               p.id IS NULL OR p.personal_owner IS NOT NULL OR p.sealed_at IS NOT NULL,
               lower(p.personal_owner)
          FROM new_rows n
          LEFT JOIN pm_projects p ON p.id = n.project_id
         CROSS JOIN LATERAL (SELECT to_jsonb(n) - c_left AS side) j
         ORDER BY n.id;
    ELSE
        INSERT INTO pm_change_log (
            organization_id, entity, entity_id, entity_key, project_id, action, actor,
            on_behalf_of, channel, stamp, before, after, labels, cut, is_private, private_owner
        )
        SELECT r.org, 'grant', r.id,
               CASE WHEN s.new_side IS NULL THEN r.old_subject ELSE r.new_subject END,
               CASE WHEN s.new_side IS NULL THEN r.old_project ELSE r.new_project END,
               s.action, v_actor, v_behalf, v_channel, v_stamp,
               pm_change_log_short(s.old_side), pm_change_log_short(s.new_side),
               CASE WHEN s.new_side IS NULL THEN r.old_labels ELSE r.new_labels END,
               pm_change_log_cut(s.old_side, s.new_side), s.private,
               CASE WHEN s.private THEN r.owner END
          FROM (
            SELECT coalesce(n.id, o.id) AS id,
                   coalesce(n.organization_id, o.organization_id) AS org,
                   o.subject AS old_subject, n.subject AS new_subject,
                   o.project_id AS old_project, n.project_id AS new_project,
                   CASE WHEN o.id IS NOT NULL THEN to_jsonb(o) - c_left END AS old_side,
                   CASE WHEN n.id IS NOT NULL THEN to_jsonb(n) - c_left END AS new_side,
                   jsonb_strip_nulls(jsonb_build_object('project', left(po.name, 1000)))
                       AS old_labels,
                   jsonb_strip_nulls(jsonb_build_object('project', left(pn.name, 1000)))
                       AS new_labels,
                   po.id IS NULL OR po.personal_owner IS NOT NULL
                       OR po.sealed_at IS NOT NULL AS was_private,
                   pn.id IS NULL OR pn.personal_owner IS NOT NULL
                       OR pn.sealed_at IS NOT NULL AS now_private,
                   lower(coalesce(pn.personal_owner, po.personal_owner)) AS owner
              FROM old_rows o FULL JOIN new_rows n ON n.id = o.id
              LEFT JOIN pm_projects po ON po.id = o.project_id
              LEFT JOIN pm_projects pn ON pn.id = n.project_id
          ) r
         CROSS JOIN LATERAL pm_change_log_sides(
             r.old_side, r.new_side, r.was_private, r.now_private) s
         WHERE EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
         ORDER BY r.id, s.ord;
    END IF;
    RETURN NULL;
END
$fn$;

CREATE OR REPLACE TRIGGER trg_pm_projects_log_insert
    AFTER INSERT ON pm_projects REFERENCING NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write();
CREATE OR REPLACE TRIGGER trg_pm_projects_log_update
    AFTER UPDATE ON pm_projects REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write();
CREATE OR REPLACE TRIGGER trg_pm_projects_log_delete
    BEFORE DELETE ON pm_projects
    FOR EACH ROW EXECUTE FUNCTION pm_change_log_write();

CREATE OR REPLACE TRIGGER trg_pm_project_grants_log_insert
    AFTER INSERT ON pm_project_grants REFERENCING NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write();
CREATE OR REPLACE TRIGGER trg_pm_project_grants_log_update
    AFTER UPDATE ON pm_project_grants
    REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write();
CREATE OR REPLACE TRIGGER trg_pm_project_grants_log_delete
    BEFORE DELETE ON pm_project_grants
    FOR EACH ROW EXECUTE FUNCTION pm_change_log_write();

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_change_log')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_change_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_change_log FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_change_log_tenant_isolation ON pm_change_log;
        CREATE POLICY pm_change_log_tenant_isolation ON pm_change_log
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
        -- §3.8a.7 item 6. RESTRICTIVE: it only takes rows away.
        DROP POLICY IF EXISTS pm_change_log_private_rows ON pm_change_log;
        CREATE POLICY pm_change_log_private_rows ON pm_change_log
            AS RESTRICTIVE FOR SELECT
            USING (NOT is_private
                   OR coalesce(current_setting('app.change_log_all', true), '') = 'on');
    END IF;
END
$rls$;

-- The trigger writes with the rights of the writer, so a role with no INSERT here
-- could write no project at all. A platform without the default privileges must
-- fail HERE and not on the first save of a member. No UPDATE right: a row never
-- changes. The role exists on a deployment that has passed §H3.
DO $grants$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT SELECT, INSERT, DELETE ON pm_change_log TO acb_app;
        IF NOT has_table_privilege('acb_app', 'pm_change_log', 'INSERT') THEN
            RAISE EXCEPTION 'pm_change_log: acb_app cannot write the log, so it could '
                            'write no project';
        END IF;
    END IF;
END
$grants$;

COMMENT ON TABLE pm_change_log IS
    'WS-39 LOG-3: one change of one project or grant, kept for one year, also after a '
    'delete. Only the trigger function pm_change_log_write writes it. '
    'project_management_app.md §3.8a.';

COMMIT;
