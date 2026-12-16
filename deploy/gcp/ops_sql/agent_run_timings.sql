-- ops sql agent_run_timings (AROH-OPS, task 6365): the in-app agent runs of
-- the last 7 days, newest first, at most 3000 rows for each organization.
-- Numbers and plain names only: no thread, no user, no error text, no trace,
-- no tool summary. A name that is not one plain word reads (other).
-- ops_sql.sh runs it once for each organization, in one READ ONLY
-- transaction, with app.tenant_id bound (agent_run is FORCE RLS) and :org
-- set to the ordinal of that organization. Project viewers read the output.
SELECT :org AS org,
       to_char(started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS started_at,
       to_char(ended_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS ended_at,
       duration_ms,
       CASE WHEN agent_name ~ '^[A-Za-z0-9_.-]{1,40}$' THEN agent_name ELSE '(other)' END AS agent_name,
       CASE WHEN model ~ '^[A-Za-z0-9_.:/-]{1,60}$' THEN model ELSE '(other)' END AS model,
       prompt_tokens, completion_tokens, total_tokens, tool_count, status
  FROM agent_run
 WHERE started_at > now() - interval '7 days'
 ORDER BY started_at DESC
 LIMIT 3000;
