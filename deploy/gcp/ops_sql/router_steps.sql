-- ops sql router_steps (task 6400, AROH-GEMINI 13): one row for each model
-- call that the Router served or refused in the last 2 days, newest first, at
-- most 3000 rows for each organization. It reads the Console database
-- (ops_sql.sh runs each router_* template there), where usage_event holds the
-- served model, its tier, its rank in the fallback chain and the tokens.
-- Numbers and plain words only. `run` is an ordinal of the run in this output
-- (0 for a call outside a run), and `step` is the number of the call in its
-- run. No run, request, member or org id leaves, and no refusal text: a
-- refusal reason that is not one plain word reads (other).
-- org and run are ordinals of the Console database only. They do not match
-- the org ordinal or the rows of the app templates (agent_run_*).
SELECT :org AS org,
       to_char(s.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS at,
       s.run, s.step,
       CASE WHEN s.agent ~ '^[A-Za-z0-9_.-]{1,40}$' THEN s.agent ELSE '(other)' END AS agent,
       CASE WHEN s.tier ~ '^[A-Za-z0-9_.:/-]{1,60}$' THEN s.tier ELSE '(other)' END AS tier,
       CASE WHEN s.model ~ '^[A-Za-z0-9_.:/-]{1,80}$' THEN s.model ELSE '(other)' END AS model,
       s.served_rank, s.prompt_tokens, s.completion_tokens, s.cached_tokens,
       CASE WHEN s.refusal_reason IS NULL THEN ''
            WHEN s.refusal_reason ~ '^[a-z_]{1,40}$' THEN s.refusal_reason ELSE '(other)' END AS refusal
  FROM (SELECT u.created_at, u.agent, u.tier, u.model, u.served_rank,
               u.prompt_tokens, u.completion_tokens, u.cached_tokens, u.refusal_reason,
               CASE WHEN u.run_id IS NULL THEN 0 ELSE dense_rank() OVER (ORDER BY u.run_id) END AS run,
               CASE WHEN u.run_id IS NULL THEN 0
                    ELSE row_number() OVER (PARTITION BY u.run_id ORDER BY u.created_at) END AS step
          FROM usage_event u
         WHERE u.organization_id = nullif(current_setting('app.tenant_id', true), '')::uuid
           AND u.created_at > now() - interval '2 days') s
 ORDER BY s.created_at DESC
 LIMIT 3000;
