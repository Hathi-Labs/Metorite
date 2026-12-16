-- ops sql agent_run_timings (AROH-OPS, task 6365): the in-app agent runs of
-- the last 7 days, newest first, at most 3000 rows. Numbers and names only:
-- no thread, no user, no error text, no trace, no tool summary.
-- Project viewers read the output on serial port 2.
BEGIN READ ONLY;
SET LOCAL statement_timeout = '60s';
SELECT to_char(started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS started_at,
       to_char(ended_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS ended_at,
       duration_ms, agent_name, model,
       prompt_tokens, completion_tokens, total_tokens, tool_count, status
  FROM agent_run
 WHERE started_at > now() - interval '7 days'
 ORDER BY started_at DESC
 LIMIT 3000;
ROLLBACK;
