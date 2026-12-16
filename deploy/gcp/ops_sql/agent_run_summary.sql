-- ops sql agent_run_summary (AROH-OPS, task 6365): the in-app agent runs of
-- the last 7 days by agent, model and status: count and duration centiles.
-- Numbers and names only. Project viewers read the output on serial port 2.
BEGIN READ ONLY;
SET LOCAL statement_timeout = '60s';
SELECT agent_name, model, status, count(*) AS runs,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
       percentile_disc(0.9) WITHIN GROUP (ORDER BY duration_ms) AS p90_ms,
       percentile_disc(0.99) WITHIN GROUP (ORDER BY duration_ms) AS p99_ms,
       max(duration_ms) AS max_ms,
       round(avg(total_tokens)) AS avg_tokens,
       round(avg(tool_count), 1) AS avg_tools
  FROM agent_run
 WHERE started_at > now() - interval '7 days'
 GROUP BY agent_name, model, status
 ORDER BY runs DESC
 LIMIT 500;
ROLLBACK;
