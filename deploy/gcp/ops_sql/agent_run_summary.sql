-- ops sql agent_run_summary (AROH-OPS, task 6365): the in-app agent runs of
-- the last 7 days by agent, model and status: count and duration centiles.
-- Numbers and plain names only. ops_sql.sh runs it once for each
-- organization, with app.tenant_id bound and :org set (see agent_run_timings).
SELECT :org AS org,
       CASE WHEN agent_name ~ '^[A-Za-z0-9_.-]{1,40}$' THEN agent_name ELSE '(other)' END AS agent_name,
       CASE WHEN model ~ '^[A-Za-z0-9_.:/-]{1,60}$' THEN model ELSE '(other)' END AS model,
       status, count(*) AS runs,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
       percentile_disc(0.9) WITHIN GROUP (ORDER BY duration_ms) AS p90_ms,
       percentile_disc(0.99) WITHIN GROUP (ORDER BY duration_ms) AS p99_ms,
       max(duration_ms) AS max_ms,
       round(avg(total_tokens)) AS avg_tokens,
       round(avg(tool_count), 1) AS avg_tools
  FROM agent_run
 WHERE started_at > now() - interval '7 days'
 GROUP BY 1, 2, 3, 4
 ORDER BY runs DESC
 LIMIT 500;
