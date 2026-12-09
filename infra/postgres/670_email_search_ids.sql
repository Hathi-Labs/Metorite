-- ============================================================================
-- 670_email_search_ids.sql — FS-5b (Metorite task 5873, epic 5827): ONE
-- fenced SECURITY DEFINER function for the keyword search of mail (D264).
--
-- ⚠️ The number was taken at BUILD time (R1), and it is re-checked at merge
--    (`bash scripts/premerge.sh`). On 2026-12-10 origin/main held up to 668,
--    and open PR 4179 held 669. The fences find this file by CONTENT
--    (`FUNCTION public.email_search_ids`), never by number.
--
-- What: the extension `btree_gin`, and the function
--
--   email_search_ids(p_account_ids uuid[], p_query tsquery, p_limit integer,
--                    p_received_after timestamptz DEFAULT NULL,
--                    p_received_before timestamptz DEFAULT NULL)
--     RETURNS TABLE (id uuid)
--
-- The index that it reads, `idx_email_messages_account_fts`, comes in the
-- next file (`*_email_messages_account_fts_gin.sql`), because CREATE INDEX
-- CONCURRENTLY cannot run inside the transaction of this file.
--
-- Why: under FORCE ROW LEVEL SECURITY the app role gets no index condition
-- from `@@`, because `@@` is not LEAKPROOF (`docs/rls_and_indexes.md`). So a
-- keyword search tests each mail of the tenant. On production (Supabase
-- Medium, Postgres 17.6) one search took 0.5 s on 56k mails, and the time
-- grows with each mailbox. This function runs as its owner. On Supabase the
-- owner (`postgres`) bypasses RLS, so the planner may use the GIN index of
-- the next file for `account_id = ANY` and `fts @@` together.
--
-- ── The exception (owner decision, D264) ────────────────────────────────────
--
-- `docs/rls_and_indexes.md` says: do not add a SECURITY DEFINER function that
-- applies the tenant predicate itself, because that is a second tenant seam
-- (D15, R5). The owner allowed ONE such function, for the keyword search of
-- mail only (task 5832 Q1, answer 8a6c255a, 2026-12-09). Its limits:
--
--   * The tenant comes ONLY from `app.tenant_id`, the GUC that the tenant
--     seam binds (`acb_common.db`). No parameter names an org or a tenant. A
--     session with no tenant (NULL or '') gets no row.
--   * Each row is of the bound tenant: `em.organization_id = <tenant>`, and
--     its mailbox is of the bound tenant too (EXISTS on `email_accounts`).
--   * It returns ids only. No subject, no body, no address, no date and no
--     rank. The caller reads each row again with its own SQL, as the app
--     role, so FORCE RLS and `mailbox_predicate` check each row a second time.
--   * The caller gives the mailboxes. The gateway takes them from the
--     server-side mailbox seam (`_owned_accounts_sql`, level `read`), never
--     from request input.
--   * EXECUTE is revoked from PUBLIC and from the three Supabase roles. Only
--     `acb_app` gets it.
--   * The search path is fixed, and every table name is qualified.
--   * No other SECURITY DEFINER function may read `email_messages`.
--     Fence: `tests/unit/test_email_search_ids_source.py`.
--
-- ── The parameters ──────────────────────────────────────────────────────────
--
-- `p_query` is a tsquery, not a text. `/email/search` matches
-- `websearch_to_tsquery(q) || to_tsquery(<prefix form>)`, and its broadened
-- retry matches an OR of prefixes (`transport/search.py::_tsquery_sql`). A
-- text parameter would force one parser, and the answers would differ from
-- the old path. The caller builds the tsquery in SQL from bound parameters,
-- with the same functions as before.
--
-- The dates narrow the candidates of a read that has a date filter, with the
-- bounds of the routes (`>=` and `<=`). Every other filter of the route
-- (folder, labels, read state, sender) stays in the caller's own SQL.
--
-- `p_limit` is clamped to 1..1000. `transport/fts_index.py::INDEX_CAP` is the
-- same number. A caller that gets the cap back takes the old path, so a cut
-- list never reaches an answer.
--
-- ── No order and no rank (fix round 1 of PR 4186) ───────────────────────────
--
-- The one caller reads the ids only, and it throws away a list that reaches
-- the cap. The route reads the rows again and orders them itself. So the
-- function computes no rank and sorts nothing: the LIMIT stops the heap reads
-- at the cap. A word in every mail then costs at most 1000 heap rows here,
-- not a rank of each match and a sort. The rows of a cut list are any 1000
-- matches, and no caller reads them.
--
-- The first version of this file (never on production) returned
-- `(id, rank, received_at)`. CREATE OR REPLACE cannot change the type of the
-- result, so the file drops the function of that signature first. The DROP,
-- the CREATE and the grants run in one transaction, so no session sees the
-- function missing or with the default EXECUTE of PUBLIC.
--
-- ── A row with no stored vector ─────────────────────────────────────────────
--
-- The trigger of migration 314 fills `fts` on each insert, and
-- `scripts/backfill_email_fts.py` fills the old rows. On production on
-- 2026-12-09 no row had a NULL `fts`. A database that the backfill has not
-- reached can still hold one, so a second branch matches such a row with
-- the expression of the trigger, as `_FTS_MATCH` does with its COALESCE. The
-- partial index `idx_email_messages_fts_todo` of the next file holds only
-- those rows, so the branch reads an empty index when the backfill is done.
-- The expression is `transport/search.py::_FTS_VECTOR`, byte for byte.
--
-- ── Why plpgsql ─────────────────────────────────────────────────────────────
--
-- The ladder runs before `generated/`, and `generated/01_add_columns.sql`
-- adds `email_messages.organization_id`. A LANGUAGE sql body is checked at
-- CREATE, so it fails on a fresh ladder (as 566 says). `#variable_conflict
-- use_column` and an alias on each column keep the OUT names apart.
--
-- ── The owner ───────────────────────────────────────────────────────────────
--
-- The role that runs this file owns the function, as for
-- `record_detached_purges` (276) and `failure_tally` (466). On Supabase that
-- is `postgres`, which bypasses RLS. Where RLS binds the owner (Cloud SQL),
-- FORCE RLS still applies inside the function: the rows stay correct, and
-- the planner gets no index condition from `@@`. Do not move this function
-- to `acb_definer` (550): that role has a `USING (true)` policy, and this
-- function must never see another tenant.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. A new extension and a new function. No table changes, so
-- nothing for R5 to key. The running gateway does not call the function
-- until `MAIL_SEARCH_INDEX_ORGS` holds an org. One transaction, so no session
-- sees the function before its EXECUTE grants are narrowed.
--
-- `btree_gin` gives a GIN operator class for `uuid`, so one GIN index can
-- hold `account_id` and `fts`. It is a contrib extension, and it is TRUSTED
-- (Postgres 13+): a role with CREATE on the database may create it. On
-- production it is available (1.3) and not installed (2026-12-09).
--
-- Fences: tests/unit/test_email_search_ids_source.py (hermetic),
--         tests/unit/test_email_search_ids_r8.py (R8),
--         tests/unit/test_definer_lookups_r8.py (`_TENANT_BOUND`).
-- Depends on: 17 (`email_messages`), 314 (`email_messages.fts`),
--             generated/01 (`email_messages.organization_id`).
-- ============================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS btree_gin;

DROP FUNCTION IF EXISTS public.email_search_ids(
    uuid[], tsquery, integer, timestamptz, timestamptz);

CREATE OR REPLACE FUNCTION public.email_search_ids(
    p_account_ids     uuid[],
    p_query           tsquery,
    p_limit           integer,
    p_received_after  timestamptz DEFAULT NULL,
    p_received_before timestamptz DEFAULT NULL
)
RETURNS TABLE (id uuid)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn$
#variable_conflict use_column
DECLARE
    v_tenant uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    v_limit  integer := LEAST(GREATEST(COALESCE(p_limit, 1), 1), 1000);
BEGIN
    IF v_tenant IS NULL OR p_query IS NULL OR p_account_ids IS NULL THEN
        RETURN;
    END IF;
    RETURN QUERY
    SELECT hit.id
      FROM (
            SELECT em.id
              FROM public.email_messages em
             WHERE em.organization_id = v_tenant
               AND em.account_id = ANY (p_account_ids)
               AND em.fts @@ p_query
               AND (p_received_after IS NULL OR em.received_at >= p_received_after)
               AND (p_received_before IS NULL OR em.received_at <= p_received_before)
               AND EXISTS (SELECT 1 FROM public.email_accounts ea
                            WHERE ea.id = em.account_id
                              AND ea.organization_id = v_tenant)
            UNION ALL
            SELECT em.id
              FROM public.email_messages em
             WHERE em.fts IS NULL
               AND em.organization_id = v_tenant
               AND em.account_id = ANY (p_account_ids)
               AND to_tsvector('english', coalesce(em.subject,'') || ' ' || coalesce(em.body_text,'') || ' ' || coalesce(em.from_address->>'name','') || ' ' || coalesce(em.from_address->>'email','')) @@ p_query
               AND (p_received_after IS NULL OR em.received_at >= p_received_after)
               AND (p_received_before IS NULL OR em.received_at <= p_received_before)
               AND EXISTS (SELECT 1 FROM public.email_accounts ea
                            WHERE ea.id = em.account_id
                              AND ea.organization_id = v_tenant)
           ) hit
     LIMIT v_limit;
END
$fn$;

REVOKE ALL ON FUNCTION public.email_search_ids(
    uuid[], tsquery, integer, timestamptz, timestamptz) FROM PUBLIC;

DO $grants$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new function to these roles.
    -- PostgREST would then expose it as an RPC.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE pg_catalog.format(
                'REVOKE ALL ON FUNCTION public.email_search_ids('
                'uuid[], tsquery, integer, timestamptz, timestamptz) FROM %I', r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT EXECUTE ON FUNCTION public.email_search_ids(
            uuid[], tsquery, integer, timestamptz, timestamptz) TO acb_app;
    END IF;
END
$grants$;

COMMIT;
