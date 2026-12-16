#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# ops_sql.sh TEMPLATE: run one fixed read-only template of the Aroh ops agent,
# command `sql` (AROH-OPS, task 6365).
#
# The agent (root) runs this. It reads the template file as root and gives it
# to psql on stdin, as acb, the user that owns the database login. Only the PG*
# names of the app .env reach psql's environment, as in the AROH-PROBE of
# deploy.sh. The session is read-only twice: PGOPTIONS sets
# default_transaction_read_only, and each template runs in BEGIN READ ONLY.
# The output is rows split by "|", and the agent sends it through redact().
# Fence: tests/unit/test_aroh_release_agent.py.
# ════════════════════════════════════════════════════════════════════════════
set -uo pipefail
lib="${AROH_AGENT_LIB:-/usr/local/lib/aroh}"
app="${AROH_APP_DIR:-/opt/acb/app}"
tpl="$lib/ops_sql/${1:-}.sql"
if ! [[ "${1:-}" =~ ^[a-z_]{1,64}$ ]] || [ ! -f "$tpl" ]; then echo "!! no such template"; exit 2; fi
# Root reads the template; acb gets it on stdin and needs no read right.
# shellcheck disable=SC2016,SC2024  # $1 expands in the acb shell
sudo -u acb -H bash -c '
  . "$2" || exit 2
  export_names "$1/.env" PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE PGSSLMODE PGSSLROOTCERT \
    PGCONNECT_TIMEOUT POSTGRES_DB || exit 2
  export PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=60000"
  exec psql -X -q -A -F "|" -P footer=off -v ON_ERROR_STOP=1 -d "${POSTGRES_DB:-$PGDATABASE}" -f -' \
  sh "$app" "$lib/envfile.sh" < "$tpl" 2>&1
