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
The superuser got the GIN index of migration 72. FS-4 dropped that index
(see "Drop an index that no read can use" below).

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

## Drop an index that no read can use (FS-4, task 5831)

**Rule.** Do not add a GIN index on `email_messages`. Under FORCE RLS the app
role gets no index condition from it, and each new mail pays to update it. A
migration that adds one must carry the comment line
`-- rls-index-ok: <the read and its role>`.

**What FS-4 dropped.** The migration `<n>_email_messages_drop_fts_gin.sql`
drops `idx_email_messages_fts` (migration 17) and
`idx_email_messages_fts_body` (migration 72). On production on 2026-12-09
they held 32 MB and 194 MB. The first had no scan, and the second had one.

**Why no role can use them.** The search reads
`COALESCE(em.fts, <the expression>)`. Postgres uses an expression index only
when the query holds the same expression. `COALESCE(...)` is a different
expression, so not even a superuser gets these two indexes.

**How to drop an index with no outage.** Use one
`DROP INDEX CONCURRENTLY IF EXISTS` for each index, and put no BEGIN in the
file. `scripts/apply_migrations.sh` pipes the file to psql with no single
transaction, and CONCURRENTLY cannot run inside one. Set `lock_timeout` to
10 minutes first, as 433 and 635 do.

- The statement takes a SHARE UPDATE EXCLUSIVE lock on the table. Reads and
  writes of rows go on. VACUUM, ANALYZE and ALTER TABLE wait.
- It then waits for each transaction that holds a lock on the table. That
  wait obeys `lock_timeout`.
- A failed drop can leave the index INVALID. The same statement drops it on
  the next run.
- The test ladder (`tests/unit/_tenant_ladder.py`) runs each file in a
  transaction, so it removes CONCURRENTLY from the statement.

**The fence.** `tests/unit/test_email_messages_no_expression_gin.py` refuses a
GIN index on `email_messages` in a numbered migration with no note. It also
pins the statements of the drop file.

## A vector index serves the app role, but the tenant filter runs after it (FS-5a, task 5851)

**Rule.** Set the iterative scan. Before each pgvector ANN read, call
`acb_common.vector_scan.set_iterative_scan(db)` on the session of the read.
Call it in the same transaction, right before the ANN statement. Then sort the
rows again by distance.

**Why.** A vector index has no tenant column. Postgres uses the index for the
app role, and it runs the tenant policy AFTER the scan. The account, folder
and visibility filters of the read also run after it. An ivfflat scan with
`ivfflat.probes = 1` reads one list. An HNSW scan reads about
`hnsw.ef_search` rows (40 by default), so it has the same defect.

**Measured on production (2026-12-09).** One list of `email_embeddings` held
about 1,500 vectors. An org with 480 of the 151,376 vectors found about 5 of
its own rows there.

**The cure.** The iterative scan of pgvector 0.8 reads more lists, or more of
the graph, until the filtered LIMIT is met or a bound stops it. Production has
pgvector 0.8.2. The helper sends one `DO` block, and each setting is LOCAL in
its own exception block. A server that does not know a name keeps the other
settings, and the transaction stays usable. `relaxed_order` can give the rows
slightly out of order, so each caller must sort the rows again.

**The numbers.** We measured them on pgvector 0.8.7, as the app role under
FORCE RLS, with `lists = 100` and the index plan forced. The corpus was 5,103
random vectors of 1,536 dimensions, with 10 queries and k = 10. "Recall"
compares the set with a brute-force sort.

- Z: the 50 rows of org B. RLS is the filter.
- Y: the 50 rows of one account in org A. The account scope is the filter.
- W: the 3 rows of one account, fewer than k.

| Setting | Z rows | Y rows | W rows | Big scope recall | Z time | W time |
|---|---|---|---|---|---|---|
| probes 1, no iterative scan (before) | 0.4 of 10 | 1.0 of 10 | 0 of 3 | 0.05 | 0.5 ms | 0.5 ms |
| probes 10, no iterative scan | 5.4 of 10 | 5.7 of 10 | 0.1 of 3 | 0.23 | 2.1 ms | 2.6 ms |
| probes 10, iterative, max 20 | 9.4 of 10 | 9.5 of 10 | 0.3 of 3 | 0.23 | 4.4 ms | 4.8 ms |
| **probes 10, iterative, max 40** | 10 of 10 | 10 of 10 | 0.9 of 3 | 0.23 | 3.6 ms | 9.3 ms |
| probes 10, iterative, max 100 | 10 of 10 | 10 of 10 | 3 of 3 | 0.23 | 3.9 ms | 23.9 ms |

- `ivfflat.probes = 10` is the square root of `lists`, as pgvector advises.
  On random vectors, the recall of the big scope went from 0.05 to 0.23. With
  `lists = 100`, the estimated cost of the forced index plan stayed the same
  from probes 1 to 20. With `lists = 10` and probes 10 (each list), it went
  from 4,303 to 38,670. We did not check if the planner of production keeps
  the index at probes 10.
- `ivfflat.max_probes = 40` gave each 1 % scope its 10 rows. It also bounds a
  scope that has fewer rows than the LIMIT, because that scan reads all 40
  lists on each call.
- `hnsw.ef_search = 100`. On 5,050 random vectors, the recall of the top 10 of
  a big scope was 0.29 at 40, 0.59 at 100 and 0.76 at 200. The time was 1.8,
  3.3 and 5.7 ms. Each iterative scan gave the 1 % scope 10 of 10 rows.
- `hnsw.max_scan_tuples = 20000` is pgvector's default.

**The cost at production size, not measured on production.** We put about
1,500 rows in each list, as production has. Warm on the dev PC, one list took
about 3 ms for the plain read. It took 9 to 13 ms for the email join. So a
scope with fewer rows than the LIMIT costs about 0.4 to 0.5 s warm (40 lists).
A cold list reads about 9 MB of the index.

**The statement limit.** `semantic_messages` owns its transaction, so it sets
a `statement_timeout` of 1.5 s with the helper. The drafting few-shot shares
its session, so it sets no statement limit. Before you change a number, run
`EXPLAIN (ANALYZE, BUFFERS)` as the app role on a large org and a small one.

**The plan.** At 5,100 rows the planner sorted the scope exactly and did not
use the index. The R8 test turns `enable_sort` off for the app role in its own
clone. So it reads the plan that production showed for a plain ANN top 20.

**Open: the production plan of `semantic_messages`.** That read joins
`email_messages` and filters by the account scope. Nobody has read its plan on
production. Run `EXPLAIN (ANALYZE, BUFFERS)` of that statement as the app
role, for a large org and a small one (OWNER-GATE).

**A second sort key and the Postgres version.** `kb_index.query`,
`note_search` and `task_vectors.nearest` read an HNSW index and order by the
distance, then an id. On Postgres 16.16, Postgres cannot use the HNSW order
for two keys, also with the sequential scan and the sort turned off. So these
reads sort their rows exactly, and the helper has no effect there.

On Postgres 17.11, Postgres reads the HNSW index and adds an incremental sort.
Then the filters run after the scan, and the helper applies. Both runs used
pgvector 0.8.7.

**Open: the Postgres version of production.** Nobody has checked it. The R8
image of pr-check is Postgres 16, so no R8 test covers these three reads with
the iterative scan.

**The sites.** The email semantic read, the drafting few-shot, the Knowledge
query, the CRM note search and the task nearest read call the helper. Three
reads are exempt, each with its reason in `NOT_ANN`: the hybrid email search,
the hybrid WhatsApp search and the capability scores. No vector index serves
their order.

**The fences.** `tests/unit/test_vector_scan.py` checks the statement. Its
source scan fails a new read with a distance operator and no helper call
before it. The call must use the same session, in the same block.
`tests/unit/test_vector_scan_r8.py` proves the org filter and the account
filter against a brute-force sort, and its control proves the defect.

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

**The fences.** Migration 608 moved the live policies. The generator
(`scripts/gen_tenant_migration.py`, `TENANT_PREDICATE_RHS`) writes the new
form. `tests/unit/test_tenant_policy_nullif.py` fails when a new numbered file
writes the old form. `tests/unit/test_tenant_policy_empty_setting_r8.py`
proves the behaviour on a real Postgres.
