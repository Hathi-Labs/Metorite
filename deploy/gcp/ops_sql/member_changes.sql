-- ops sql member_changes (AROH-OPS, task 6395): when the members of each
-- organization changed in the last 7 days, as counts per 5-minute window and
-- per kind (created, invited, joined, updated, login). Numbers and fixed kind
-- names only: no email, no name, no id. It answers "did a member or seat act
-- run near this failure?" with no person named.
-- ops_sql.sh runs it once for each organization, in one READ ONLY
-- transaction, with app.tenant_id bound and :org set to the ordinal of that
-- organization. The WHERE binds the rows to that organization, so the count
-- stays per organization on a table with no row level security.
SELECT :org AS org,
       to_char(date_bin(interval '5 minutes', t.at, timestamptz '2026-01-01') AT TIME ZONE 'UTC',
               'YYYY-MM-DD"T"HH24:MI"Z"') AS window_utc,
       t.kind,
       count(*) AS members
  FROM app_user u
 CROSS JOIN LATERAL (VALUES ('created', u.created_at), ('invited', u.invited_at), ('joined', u.joined_at),
                            ('updated', u.updated_at), ('login', u.last_login_at)) AS t(kind, at)
 WHERE u.organization_id = nullif(current_setting('app.tenant_id', true), '')::uuid
   AND t.at > now() - interval '7 days'
 GROUP BY 2, 3
 ORDER BY 2 DESC, 3
 LIMIT 2000;
