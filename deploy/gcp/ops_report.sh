#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# ops_report.sh NAME: run one fixed read-only report of the Aroh ops agent,
# command `report` (task 6733).
#
# The agent (root) runs this. A report is a script of the LIVE release that
# reads both databases, which one template of ops_sql.sh cannot do. It runs as
# acb, the user that owns the database logins, never as root. Each database
# session is read-only twice: PGOPTIONS sets default_transaction_read_only, and
# the script opens each transaction with SET TRANSACTION READ ONLY.
#
# ⚠️ Project VIEWERS read the output. So the script prints counts and org ids
# (--counts), and allowed() then keeps only the lines of a fixed form. Any
# other line is dropped and counted, and the run then ends with rc 4. The error text of a failure never leaves,
# only the class name of the error. The agent sends the rest through redact().
#
#   signin_landing   scripts/signin_landing_report.py --counts, the check before
#                    a flip of the landing (signin_and_joining.md §4.8)
#
# Fence: tests/unit/test_aroh_ops_report.py.
# ════════════════════════════════════════════════════════════════════════════
set -uo pipefail
lib="${AROH_AGENT_LIB:-/usr/local/lib/aroh}"
app="${AROH_APP_DIR:-/opt/acb/app}"
case "${1:-}" in
  signin_landing) ;;
  *) echo "!! no such report"; exit 2 ;;
esac

# allowed: the only line forms that leave. An id is a uuid, and each other value
# is a number, a date or one lower-case word.
allowed() {
  local id='id=[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}' w='[a-z][a-z0-9_-]{0,31}'
  local label='aroh-[a-z0-9-]{1,40}'
  grep -E "^(BOX deployment=$label app=$w aliases=[0-9]{1,4}|STOPPED (no Console deployment $label|this is an app box, and its resolve takes no seat)|ORG $id state=$w trial_ends_on=(none|[0-9]{4}-[0-9]{2}-[0-9]{2})|MEMBERS $id status=$w rows=[0-9]{1,9}|SEATS $id tier=$w unseated=[0-9]{1,9} free=-?[0-9]{1,9}|COUNT $id type=[A-Z][A-Z-]{0,31} n=[0-9]{1,9}|UNWIRED|NOT-CHECKED microsoft-proof open-sessions|FINDINGS [0-9]{1,9}|CLEAN)\$"
}
# --filter: only the filter, on stdin (the tests run it). The agent never sends
# this: release_request.py allows only the names of REPORTS.
if [ "${2:-}" = --filter ]; then allowed; exit 0; fi

out="$(mktemp)" && err="$(mktemp)" || exit 3
trap 'rm -f "$out" "$err"' EXIT
# shellcheck disable=SC2016,SC2024  # $1 and $2 expand in the acb shell. The two files are of root.
sudo -u acb -H bash -c '
  . "$2" || exit 2
  export_names "$1/workbench/operator_console/.env.local" OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL || exit 2
  export_names "$1/apps/services/customer_console/.env" CUSTOMER_CONSOLE_DATABASE_URL \
    CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS || exit 2
  export_names "$1/.env" PGHOST PGPORT PGUSER PGPASSWORD PGSSLMODE PGSSLROOTCERT \
    POSTGRES_DB GATEWAY_OPERATOR_ORG_ALIASES \
    CUSTOMER_CONSOLE_URL CUSTOMER_CONSOLE_DEPLOYMENT_KEY || exit 2
  export PGCONNECT_TIMEOUT=10
  export PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=60000"
  cd "$1" || exit 2
  exec .venv/bin/python scripts/signin_landing_report.py --counts \
    --deployment-label "$OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL"' \
  sh "$app" "$lib/envfile.sh" > "$out" 2> "$err" < /dev/null
rc=$?
allowed < "$out"
total="$(wc -l < "$out")"; kept="$(allowed < "$out" | wc -l)"
if [ "$rc" != 0 ]; then
  class="$(grep -aoE '^[A-Za-z_][A-Za-z0-9_.]*(Error|Exception)\b' "$err" | tail -1)"
  echo "AROH-REPORT-FAILED report=$1 error=${class:-unknown}"
fi
# A dropped line of a good run can be a finding, so that run is not a result.
if [ "$rc" = 0 ] && [ "$kept" != "$total" ]; then rc=4; fi
echo "AROH-REPORT-SUMMARY report=$1 lines=$kept dropped=$((total - kept)) rc=$rc"
exit "$rc"
