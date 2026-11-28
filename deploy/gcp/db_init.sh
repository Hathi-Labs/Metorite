#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Build or update the two databases of the Aroh test stack on Cloud SQL
# (AROH-2, task 4239). deploy.sh runs it as acb, at each boot.
#
# It runs the SAME steps, in the same order, as `build_database` of
# scripts/dev_up.sh, over libpq instead of `docker exec`:
#   1. the databases, if they are missing (the tenant one and the Console one),
#   2. the app role acb_app (NOSUPERUSER, NOBYPASSRLS), BEFORE any migration,
#      because some migrations grant to it only when it exists (222, 230),
#   3. on an empty tenant database: the extensions and 01_schema.sql,
#   4. the ladder, through scripts/apply_migrations.sh (PG_MODE=local). It
#      skips each file that the ledger already holds,
#   5. the RLS promotion of infra/postgres/generated/, once,
#   6. the grants to acb_app,
#   7. the Console ladder, through scripts/apply_customer_console_migrations.sh.
# It edits no migration. AROH-1 (task 4238) records each failure on Cloud SQL.
#
# The connection values come from /opt/acb/app/.env, which render_env.sh
# wrote. No value is printed.
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
APP="${APP_DIR:-/opt/acb/app}"
cd "$APP"
say()  { printf '\n==> [aroh-db] %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
fail() { printf '\n!! [aroh-db] %s\n' "$*" >&2; exit 1; }

[ "$(id -un)" = acb ] || fail "run as acb"
set -a
# shellcheck disable=SC1091
. "$APP/.env"
set +a
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${POSTGRES_DB:?}" "${DATABASE_URL:?}"
owner="$PGUSER"; db="$POSTGRES_DB"
# The app role and its password, from DATABASE_URL (role:password@host).
app_role="$(printf '%s' "$DATABASE_URL" | sed -E 's#^[^:]+://([^:]+):.*#\1#')"
APP_PW="$(printf '%s' "$DATABASE_URL" | sed -E 's#^[^:]+://[^:]+:([^@]+)@.*#\1#')"
export APP_PW
[[ "$app_role" =~ ^[a-z_][a-z0-9_]*$ ]] || fail "DATABASE_URL names no plain app role"
[ "$app_role" != "$owner" ] || fail "the app role must not be the owner role. FORCE RLS binds only a non-owner."
cc_env="$APP/apps/services/customer_console/.env"
cc_db="$(sed -nE 's#^CUSTOMER_CONSOLE_DATABASE_URL=[^/]+//[^/]+/([A-Za-z0-9_]+).*#\1#p' "$cc_env" | tail -1)"
[ -n "$cc_db" ] || fail "$cc_env names no Console database"

q()  { psql -X -q -v ON_ERROR_STOP=1 -d "$db" "$@"; }
qv() { psql -X -tA -v ON_ERROR_STOP=1 -d "$db" "$@" | tr -d '\r'; }

say "1. The databases $db and $cc_db on $PGHOST"
for d in "$db" "$cc_db"; do
  [[ "$d" =~ ^[a-z_][a-z0-9_]*$ ]] || fail "the database name '$d' is not plain"
  if [ "$(psql -X -tA -d postgres -c "SELECT 1 FROM pg_database WHERE datname = '$d'")" != 1 ]; then
    psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "CREATE DATABASE \"$d\" OWNER \"$owner\""
    note "made $d"
  fi
done
# Cloud SQL gives no SUPERUSER. The SECURITY DEFINER lookups need an owner
# that RLS does not bind (AROH-1 records it). Say what this owner has.
note "owner $owner: $(qv -c "SELECT 'bypassrls=' || rolbypassrls || ', createrole=' || rolcreaterole FROM pg_roles WHERE rolname = current_user")"

say "2. The app role $app_role"
# The password comes from the environment (\getenv), never from the command line.
q <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$app_role') THEN CREATE ROLE "$app_role"; END IF;
END \$\$;
\getenv app_pw APP_PW
ALTER ROLE "$app_role" WITH LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT;
GRANT CONNECT ON DATABASE "$db" TO "$app_role";
GRANT USAGE ON SCHEMA public TO "$app_role";
SQL

say "3. The base schema"
tables="$(qv -c "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")"
if [ "${tables:-0}" = 0 ]; then
  q -c 'CREATE EXTENSION IF NOT EXISTS "uuid-ossp"; CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS vector;'
  q -f infra/postgres/01_schema.sql
  note "applied 01_schema.sql (the database was empty)"
else
  note "skipped: $tables tables already here"
fi

say "4. The ladder"
APP_DIR="$APP" PG_MODE=local PG_USER="$owner" PG_DB="$db" SKIP_PRE_MIGRATION_BACKUP=1 \
  bash scripts/apply_migrations.sh < /dev/null

say "5. The RLS promotion"
marker="$(qv -c "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '$db'")"
if [ "$marker" != "aroh: rls promoted" ]; then
  for p in 01_add_columns 02_backfill 03_constraints 04_policies; do
    q -f "infra/postgres/generated/$p.sql"
  done
  q -c "COMMENT ON DATABASE \"$db\" IS 'aroh: rls promoted'"
  note "promoted"
else
  note "done before"
fi
note "$(qv -c "SELECT count(*) FILTER (WHERE relforcerowsecurity) || ' of ' || count(*) || ' tables force RLS' FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace")"

say "6. The grants to $app_role"
q <<SQL
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "$app_role";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "$app_role";
ALTER DEFAULT PRIVILEGES FOR ROLE "$owner" IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "$app_role";
ALTER DEFAULT PRIVILEGES FOR ROLE "$owner" IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO "$app_role";
SQL

say "7. The Console ladder"
(
  set -a
  # shellcheck disable=SC1090
  . "$cc_env"
  set +a
  bash scripts/apply_customer_console_migrations.sh < /dev/null
)
say "Databases ready"
