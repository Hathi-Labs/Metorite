#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# ops_sql.sh TEMPLATE: run one fixed read-only template of the Aroh ops agent,
# command `sql` (AROH-OPS, task 6365).
#
# The agent (root) runs this. It reads the template file as root and gives it
# to psql on stdin, as acb, the user that owns the database login. Only the PG*
# names of the app .env reach psql's environment, as in the AROH-PROBE of
# deploy.sh. The session is read-only twice: PGOPTIONS sets
# default_transaction_read_only, and the script runs in BEGIN READ ONLY.
# The output is rows split by "|", and the agent sends it through redact().
# Fence: tests/unit/test_aroh_release_agent.py.
# ════════════════════════════════════════════════════════════════════════════
set -uo pipefail
lib="${AROH_AGENT_LIB:-/usr/local/lib/aroh}"
app="${AROH_APP_DIR:-/opt/acb/app}"
# gen_script TEMPLATE_FILE: the psql script for the org ids on stdin. One
# BEGIN READ ONLY transaction; for each org, bind app.tenant_id and set :org.
gen_script() {
  local oid n=0
  echo "BEGIN READ ONLY;"
  echo "SET LOCAL statement_timeout = '60s';"
  while IFS= read -r oid; do
    [[ "$oid" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || continue
    n=$((n + 1))
    [ "$n" = 2 ] && echo '\pset tuples_only on'
    echo "SELECT set_config('app.tenant_id', '$oid', true) \\g /dev/null"
    echo "\\set org $n"
    grep -v '^--' "$1"
  done
  echo "ROLLBACK;"
  echo "-- organizations=$n"
}
# --print TEMPLATE: print the script for the org ids on stdin, and touch no
# database (the R8 check of task 6365 runs it). The agent never sends this:
# release_request.py allows only the names of ops_sql/.
if [ "${1:-}" = --print ]; then
  if ! [[ "${2:-}" =~ ^[a-z_]{1,64}$ ]] || [ ! -f "$lib/ops_sql/$2.sql" ]; then echo "!! no such template" >&2; exit 2; fi
  gen_script "$lib/ops_sql/$2.sql"; exit 0
fi
tpl="$lib/ops_sql/${1:-}.sql"
if ! [[ "${1:-}" =~ ^[a-z_]{1,64}$ ]] || [ ! -f "$tpl" ]; then echo "!! no such template"; exit 2; fi
# The script that psql runs (stdin, as acb, who needs no read right on the
# template). agent_run is FORCE ROW LEVEL SECURITY, and the login has no
# BYPASSRLS on Cloud SQL, so a read with no tenant bound sees 0 rows. So the
# script lists the organizations (organization has no RLS), then binds
# app.tenant_id to each one in turn and runs the template, inside ONE
# BEGIN READ ONLY transaction. :org is the ordinal, never the id or the name.
psql_as_acb() {
  # shellcheck disable=SC2016  # $1 and $2 expand in the acb shell
  sudo -u acb -H bash -c '
    . "$2" || exit 2
    export_names "$1/.env" PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE PGSSLMODE PGSSLROOTCERT \
      PGCONNECT_TIMEOUT POSTGRES_DB || exit 2
    export PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=60000"
    exec psql -X -q -A -F "|" -P footer=off -v ON_ERROR_STOP=1 -d "${POSTGRES_DB:-$PGDATABASE}" "${@:3}" -f -' \
    sh "$app" "$lib/envfile.sh" "$@"
}
# Task 6400 (AROH-GEMINI 13): a router_* template reads the Console database,
# where the Router writes one usage_event row for each model call. The same
# read-only session and the same one transaction apply. ops_pgurl.py turns the
# Console URL into PG* names in the env of psql only, so no password reaches a
# command line or the output. The organizations are the Console's own rows,
# and each template binds its rows to the bound tenant by its WHERE clause.
psql_as_acb_console() {
  # shellcheck disable=SC2016  # $1 to $3 expand in the acb shell
  sudo -u acb -H bash -c '
    . "$2" || exit 2
    export_names "$1/apps/services/customer_console/.env" CUSTOMER_CONSOLE_DATABASE_URL PGSSLROOTCERT || exit 2
    export PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=60000"
    exec python3 -I "$3" -X -q -A -F "|" -P footer=off -v ON_ERROR_STOP=1 "${@:4}" -f -' \
    sh "$app" "$lib/envfile.sh" "$lib/ops_pgurl.py" "$@"
}
run_psql() {
  case "$1" in
    router_*) shift; psql_as_acb_console "$@" ;;
    *) shift; psql_as_acb "$@" ;;
  esac
}
orgs="$(echo "SELECT id FROM organization ORDER BY created_at, id;" | run_psql "$1" -t 2>&1)" \
  || { echo "!! could not list the organizations"; echo "$orgs" | tail -3; exit 3; }
script="$(mktemp)"; trap 'rm -f "$script"' EXIT
gen_script "$tpl" <<< "$orgs" > "$script"
n="$(sed -n 's/^-- organizations=//p' "$script")"
# At most 3000 lines leave, for ALL the organizations together, so the
# output stays well under the serial buffer of about 1 MB (task 6366). awk
# reads every line, so psql never meets a closed pipe.
run_psql "$1" < "$script" 2>&1 \
  | awk -v max=3000 'NR <= max { print } END { if (NR > max) printf "AROH-SQL-TRUNCATED lines=%d printed=%d\n", NR, max }'
rc=${PIPESTATUS[0]}
echo "AROH-SQL-SUMMARY template=$1 organizations=$n rc=$rc"
exit "$rc"
