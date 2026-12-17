-- ops sql router_usage_summary (task 6400, AROH-GEMINI 13): the model calls of
-- the last 7 days in the Console database, one row for each agent, tier,
-- served model and rank in the fallback chain. Counts, sums and averages only:
-- calls, runs, refusals, and the tokens in, out and cached. No id, no member,
-- no refusal text. A name that is not one plain word reads (other).
-- org and run are ordinals of the Console database only. They do not match
-- the org ordinal or the rows of the app templates (agent_run_*).
SELECT :org AS org,
       CASE WHEN u.agent ~ '^[A-Za-z0-9_.-]{1,40}$' THEN u.agent ELSE '(other)' END AS agent,
       CASE WHEN u.tier ~ '^[A-Za-z0-9_.:/-]{1,60}$' THEN u.tier ELSE '(other)' END AS tier,
       CASE WHEN u.model ~ '^[A-Za-z0-9_.:/-]{1,80}$' THEN u.model ELSE '(other)' END AS model,
       u.served_rank,
       count(*) AS calls,
       count(DISTINCT u.run_id) AS runs,
       count(u.refusal_reason) AS refused,
       sum(u.prompt_tokens) AS tokens_in,
       sum(u.completion_tokens) AS tokens_out,
       sum(u.cached_tokens) AS tokens_cached,
       round(avg(u.prompt_tokens)) AS avg_in,
       round(avg(u.completion_tokens)) AS avg_out
  FROM usage_event u
 WHERE u.organization_id = nullif(current_setting('app.tenant_id', true), '')::uuid
   AND u.created_at > now() - interval '7 days'
 GROUP BY 2, 3, 4, 5
 ORDER BY calls DESC;
