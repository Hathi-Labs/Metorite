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
  itself. That is a second tenant seam (D15, R5). The owner allowed ONE
  exception, for the keyword search of mail (D264). See "The one exception"
  below. Another one needs a new owner decision.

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

## The one exception: the keyword index of mail (FS-5b, task 5873, D264)

**Status.** Built behind `MAIL_SEARCH_INDEX_ORGS`, default off (2026-12-10).
Migrations `670_email_search_ids.sql` and
`671_email_messages_account_fts_gin.sql` hold it. No org has the flag yet.

**The decision.** The owner allowed ONE SECURITY DEFINER function that applies
the tenant predicate itself (task 5832 Q1, answer `8a6c255a`, 2026-12-09). It
is `email_search_ids`, and it serves the keyword search of mail only. No other
SECURITY DEFINER function may read tenant data without a new owner decision.

**Why.** Under FORCE RLS the app role gets no index for `@@`. On production a
keyword search read each mail of the tenant: 0.5 s on 56k mails, and more with
each mailbox. The function runs as its owner, and on Supabase the owner
bypasses RLS. So the planner reads the GIN index
`idx_email_messages_account_fts (account_id, fts)`. `btree_gin` gives the
operator class for `uuid`.

**The limits.** Each limit has a fence.

- The tenant comes only from `app.tenant_id`, in the NULLIF form. No parameter
  names an org or a tenant. A session with no tenant gets no row.
- Each row and its mailbox belong to the bound tenant. The function returns
  ids only, with no order and no rank.
- The gateway gives the mailboxes from the mailbox seam
  (`_owned_accounts_sql`, level `read`), never from request input.
- The route reads each row again with its own SQL, as the app role. So FORCE
  RLS and `mailbox_predicate` check each row a second time.
- EXECUTE goes to `acb_app` only. The migration revokes it from PUBLIC and
  from the Supabase roles. The function sets a fixed search path, and it
  qualifies each table name.
- A row with a NULL `fts` matches through a second branch, with the expression
  of the trigger. A small partial index holds those rows.

**The caller.** `transport/fts_index.py` holds the one reader of the flag and
the one call. A list of 1000 ids, or a failed call, takes the old read. A
read with the ids takes no FS-2 window, because it reads at most 1000 rows by
their key. The route orders the rows itself. So the function sorts nothing
and ranks nothing, and its LIMIT stops the read at 1000 rows (fix round 1 of
PR 4186).

**The failure log.** A failed call writes `email.fts_index_failed` with the
SQLSTATE of the driver error. 42501 means that the role of the gateway has no
EXECUTE. 42883 means that 670 is not applied. 57014 means that a time limit
stopped the call.

**Measured on a scratch base.** The base was on the PC, with Postgres 16 and
53k mails of one org, and a warm cache (2026-12-10). Each number is the best
of 5 calls, and the range covers 3 runs. For a rare word, the old page took 22
to 46 milliseconds. The call took 4 to 14, and the page with the ids took 2.

**The cost of a cut list.** For a word in every mail, the call took 5 to 12
milliseconds and gave 1000 ids. So the old page (27 to 52 milliseconds) ran
after it. Before fix round 1, the call ranked and sorted each match, and it
took 60 milliseconds. Measure production before a flip.

**Where RLS binds the owner** (Cloud SQL). The rows stay correct, and the
planner gets no index for `@@`. Do not move the function to `acb_definer`.
That role has a `USING (true)` policy, and this function must see one tenant
only.

**Before a flip.** An operator does these steps on production, in this order.

1. Apply 670 and 671.
2. Read the grants of the function:
   `SELECT proacl FROM pg_proc WHERE oid = 'public.email_search_ids(uuid[],tsquery,integer,timestamptz,timestamptz)'::regprocedure`.
   PUBLIC (an entry that starts with `=`) and the roles `anon`,
   `authenticated` and `service_role` must have no entry. The role of the
   gateway must hold `X`. Nobody has checked that role on production.
3. Measure a short PREFIX word across more than one mailbox. Use "5", for
   example: `/email/search` sends it as `5:*`. The GIN index holds the mail of
   every tenant. For a prefix, it collects the lists of each word with that
   prefix in all tenants. The tenant filter comes after. Compare the
   time of the call with the time of the old read.
4. Measure a word in every mail too, because a cut list runs the old read
   after the call.

**The fences.** `tests/unit/test_email_search_ids_source.py` pins the text of
the function and its callers. It also fails when a second SECURITY DEFINER
function reads `email_messages`. `tests/unit/test_email_search_ids_r8.py`
proves the tenant, the grant, the member, the answers and the plan on a real
Postgres. `tests/unit/test_definer_lookups_r8.py` lists the function as
tenant-bound.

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

## A vector index under FORCE RLS (task 6027)

**Rule.** A vector index gives its ORDER to the app role. It gives no index
condition, and the read does not need one. The tenant policy filters the rows
that the index gives. So read the nearest rows in a MATERIALIZED CTE with
`LIMIT`, and put EVERY filter of the read inside that CTE. A filter that runs
after the `LIMIT` can drop all the candidates.

**Measured (production, 2026-12-12).** The vector read of company search
joined the mail to its vectors and ordered by distance. The planner expected
566 rows and got 57,366. So it computed every distance and sorted them. That
took 10.9 seconds.

The ivfflat index of migration 73 does not help. Migration 73 built it on an
empty table, so its lists were never trained. One probe read 21,948 pages
(11.3 s).

**The pattern.** `semantic_messages` (`routes/email/transport/search.py`),
behind `MAIL_SEARCH_VECTOR_ORGS`:

- The CTE joins the mail, and holds the mailboxes, the folders and the date.
- A small scope: the CTE computes each distance. No index can serve a CTE
  scan, so the answer is exact. A count of the scope picks the path, and with
  a date it counts the dated scope.
- A large scope: the CTE orders by the HNSW index of migration 733, over
  `binary_quantize(embedding)::bit(1536)`. The outer query re-ranks the
  candidates by the exact distance.
- The read sets `enable_sort = off`, `jit = off` and `hnsw.iterative_scan`
  LOCAL. The planner cannot price a sort of large vectors. The iterative scan
  goes on until enough rows pass the filters, up to `hnsw.max_scan_tuples`.

**When the index loses hits, read each quantized copy (task 6214).** The walk
of an HNSW index is approximate. On production it held 82.5% of the exact top
10 at 57,000 vectors, and a wider scan did not repair it. A `bit(1536)` copy is
192 bytes and stays in the row, so a read of all the copies of one mailbox is
17 MB and not 497 MB. `email_embedding_bits` holds the copies, and a trigger
writes them. The read behind `MAIL_SEARCH_BITS_ORGS` sorts them all, tests the
nearest 1,000 against the full scope, and reads again with no window when too
few pass. Only the policy and the mailbox filter the table, so no index
condition is lost. `project-docs/specs/find_engine.md` §3.2 holds the numbers.

**Build an ivfflat index on data.** An ivfflat index trains its lists when it
is built. An index built with its table has untrained lists.

**The fences.** `tests/unit/test_company_search_vector_read_r8.py` and
`tests/unit/test_email_embedding_bits_r8.py` read the plan as the app role.
