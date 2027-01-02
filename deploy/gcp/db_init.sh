#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Build or update the two databases of the Aroh test stack on Cloud SQL
# (AROH-2, task 4239). deploy.sh runs it as acb, at each boot. Its first word is
# the phase of deploy.sh. With no word it acts as in a release.
#
# It runs the SAME steps, in the same order, as `build_database` of
# scripts/dev_up.sh, over libpq instead of `docker exec`:
#   1. the databases, if they are missing (the tenant one and the Console one),
#   2. the app role acb_app (NOSUPERUSER, NOBYPASSRLS), BEFORE any migration,
#      because some migrations grant to it only when it exists (222, 230),
#   3. on an empty tenant database: the extensions and 01_schema.sql,
#   4. the ladder, through scripts/apply_migrations.sh (PG_MODE=local). It
#      skips each file that the ledger already holds. The switch of the change
#      record runs before and after it (change_record.sh, task 7485),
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
# shellcheck source=deploy/gcp/envfile.sh
. "$(dirname "${BASH_SOURCE[0]}")/envfile.sh"
export_names "$APP/.env" "${DB_ENV_NAMES[@]}"
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${POSTGRES_DB:?}" "${DATABASE_URL:?}"
owner="$PGUSER"; db="$POSTGRES_DB"
# The app role and its password, from DATABASE_URL (role:password@host).
app_role="$(printf '%s' "$DATABASE_URL" | sed -E 's#^[^:]+://([^:]+):.*#\1#')"
APP_PW="$(printf '%s' "$DATABASE_URL" | sed -E 's#^[^:]+://[^:]+:([^@]+)@.*#\1#')"
export APP_PW
[[ "$app_role" =~ ^[a-z_][a-z0-9_]*$ ]] || fail "DATABASE_URL names no plain app role"
[ "$app_role" != "$owner" ] || fail "the app role must not be the owner role, which runs the migrations and may hold BYPASSRLS."
cc_env="$APP/apps/services/customer_console/.env"
cc_db="$(sed -nE 's#^CUSTOMER_CONSOLE_DATABASE_URL=[^/]+//[^/]+/([A-Za-z0-9_]+).*#\1#p' "$cc_env" | tail -1)"
[ -n "$cc_db" ] || fail "$cc_env names no Console database"

# The switch of the change record (task 7485, CHANGE_RECORD.md).
# shellcheck source=deploy/gcp/change_record.sh
. "$(dirname "${BASH_SOURCE[0]}")/change_record.sh"
AROH_DEPLOY_PHASE="${1:-}"  # the phase of deploy.sh. With none, it acts as in a release

q()  { psql -X -q -v ON_ERROR_STOP=1 -d "$db" "$@"; }
qv() { psql -X -tA -v ON_ERROR_STOP=1 -d "$db" "$@" | tr -d '\r'; }

change_record_read  # a wrong setting stops here, before any change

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
# Cloud SQL gives the owner no SUPERUSER, and only a superuser may name the
# SUPERUSER or BYPASSRLS attribute in ALTER ROLE. A new role has neither, so
# the statement names neither, and the SELECT after it proves it.
# The password goes as a SCRAM-SHA-256 verifier, made here. So no plain
# password reaches the server, its log (a failed statement is logged) or a
# command line. psql reads the verifier from the environment (\getenv).
# shellcheck disable=SC2016  # Python text, not shell
APP_PW_SCRAM="$(python3 -I -c '
import base64, hashlib, hmac, os
pw = os.environ["APP_PW"].encode()
salt, n = os.urandom(16), 4096
salted = hashlib.pbkdf2_hmac("sha256", pw, salt, n)
stored = hashlib.sha256(hmac.new(salted, b"Client Key", "sha256").digest()).digest()
server = hmac.new(salted, b"Server Key", "sha256").digest()
b = lambda x: base64.b64encode(x).decode()
print(f"SCRAM-SHA-256${n}:{b(salt)}${b(stored)}:{b(server)}")
')"
export APP_PW_SCRAM
q <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$app_role') THEN CREATE ROLE "$app_role"; END IF;
END \$\$;
\\getenv app_pw_scram APP_PW_SCRAM
ALTER ROLE "$app_role" WITH LOGIN PASSWORD :'app_pw_scram' NOCREATEDB NOCREATEROLE INHERIT CONNECTION LIMIT -1 VALID UNTIL 'infinity';
GRANT CONNECT ON DATABASE "$db" TO "$app_role";
GRANT USAGE ON SCHEMA public TO "$app_role";
SQL
unset APP_PW_SCRAM
# FORCE RLS binds only a role that is not SUPERUSER and not BYPASSRLS. Only
# a role with REPLICATION may name REPLICATION in ALTER ROLE, and the Cloud SQL
# owner has none, so the SELECT checks that attribute too.
[ "$(qv -c "SELECT rolsuper OR rolbypassrls OR rolreplication FROM pg_roles WHERE rolname = '$app_role'")" = f ] \
  || fail "$app_role is SUPERUSER, BYPASSRLS or REPLICATION. The gateway role may have none of them. Stop."
# A role that an R8 run left behind may hold a membership. A member gets the
# rights of the other role, so the app role must be a member of none.
[ "$(qv -c "SELECT count(*) FROM pg_auth_members WHERE member = '$app_role'::regrole")" = 0 ] \
  || fail "$app_role is a member of another role. Drop the role, as the user that made it, and boot again."
note "$app_role: not SUPERUSER, not BYPASSRLS, not REPLICATION, a member of no role. OK."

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
change_record_before
APP_DIR="$APP" PG_MODE=local PG_USER="$owner" PG_DB="$db" SKIP_PRE_MIGRATION_BACKUP=1 \
  bash scripts/apply_migrations.sh < /dev/null
change_record_after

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
# The runner gives the DSN to psql on its command line. So the DSN here holds
# no password, and libpq takes it from PGPASSWORD (the owner's, from .env).
(
  export_names "$cc_env" CUSTOMER_CONSOLE_DATABASE_URL PGSSLROOTCERT
  CUSTOMER_CONSOLE_DATABASE_URL="$(printf '%s' "$CUSTOMER_CONSOLE_DATABASE_URL" | sed -E 's#^([^:]+://[^:@/]+):[^@]*@#\1@#')"
  case "$CUSTOMER_CONSOLE_DATABASE_URL" in *"$PGPASSWORD"*) fail "the Console DSN still holds the password" ;; esac
  export CUSTOMER_CONSOLE_DATABASE_URL
  bash scripts/apply_customer_console_migrations.sh < /dev/null
)
say "Databases ready"
