# Row level security and indexes

**Rule.** Under FORCE ROW LEVEL SECURITY, Postgres uses a clause as an index
condition only when each function in it is LEAKPROOF. The tenant policy runs
first, and a clause that is not leakproof must wait for it. So an index on an
expression helps a superuser or a BYPASSRLS role, and it does not help the app
role.

**What is not leakproof.** `to_tsvector`, `websearch_to_tsquery`, `@@`, `||`,
`->>` and `ILIKE` are not. To mark a function LEAKPROOF needs a superuser. A
Supabase project does not give one, so do not plan on it.

**`numeric` is not leakproof.** In Postgres 16 each `numeric` comparison
(`=`, `<>`, `<`, `<=`, `>`, `>=`) is not leakproof. So an index on a `numeric`
column gives the app role no index condition. The comparisons of `text`,
`timestamptz`, `uuid`, `boolean` and the integer types are leakproof. An
index still gives its order to a sort. WS-STU C2a measured it on
`studio_record_hot.v_num` (`tests/unit/test_studio_query_r8.py`).

**Measured (KG-3a, 2026-10-28).** On staging, as `acb_app`, the email search
parsed each of 7243 bodies, and one COUNT took 2.5 to 5 seconds. On 20000
ladder rows it took 0.46 ms as a superuser and 5.8 seconds as the app role.

**The pattern: a stored column.** Store the value that the clause computes,
and test the column. Migration 314 adds `email_messages.fts`, and a trigger
fills it. The search reads `COALESCE(em.fts, <the expression>)`, so a row that
the backfill has not reached gives the same answer. The scan stays, but the
test of each row is cheap: 0.07 to 0.15 seconds for 20000 rows.

- Add the column nullable, with no default. A STORED generated column rewrites
  the table under an ACCESS EXCLUSIVE lock (16.5 seconds on 20000 rows).
- Fill the old rows with a batched script through the tenant seam
  (`scripts/backfill_email_fts.py`). Do not fill them in the migration.
- Keep one expression. The trigger, the backfill and the search must agree.
- Do not add a SECURITY DEFINER function that applies the tenant predicate
  itself. That is a second tenant seam (D15, R5).

**Probably affected, and not checked.** `/projects/search` uses `ILIKE` with
the trigram indexes of `170_projects_search_trgm.sql`. `ILIKE` is not
leakproof, so the app role probably scans `pm_tasks`. Test it with
`EXPLAIN (ANALYZE)` as the app role.

**Production may differ.** A role that bypasses RLS gets the index. Nobody has
checked the role of the production gateway.

**How to check a query.** Run `EXPLAIN (ANALYZE)` as the app role, with the
tenant bound by `set_config`. A superuser skips the policy and sees an index
that the app never gets.

## The form of a tenant policy (task 4420)

**Rule.** A tenant policy reads the tenant as
`NULLIF(current_setting('app.tenant_id', true), '')::uuid`, in USING and in
WITH CHECK. Do not write `current_setting('app.tenant_id', true)::uuid`.

**Why.** A connection that bound a tenant once reads the setting as `''` after
the commit, not NULL. `RESET` and `set_config(NULL)` also give `''`. The cast
`''::uuid` raises 22P02. With NULLIF, an empty setting reads as no tenant, and
the policy matches no row.

**Who meets it.** A role that bypasses RLS never meets it. On Cloud SQL no
role bypasses RLS, so the owner meets it.

**The index.** The NULLIF form still uses the index on `organization_id`
(Index Scan, measured on PG16).

**The fences.** Migration 606 moved the live policies. The generator
(`scripts/gen_tenant_migration.py`, `TENANT_PREDICATE_RHS`) writes the new
form. `tests/unit/test_tenant_policy_nullif.py` fails when a new numbered file
writes the old form. `tests/unit/test_tenant_policy_empty_setting_r8.py`
proves the behaviour on a real Postgres.
