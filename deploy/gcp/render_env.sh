#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Write the five env files of the Aroh VM from deploy/gcp/env/*.template
# (AROH-2, task 4239). startup.sh runs it as root at each boot.
#
# The secrets come from Secret Manager, read with the VM's own Google identity
# (sa-aroh-app-test on the test VM, sa-aroh-prod on aroh-prod-1). Root reads them over the REST API
# with the token of the metadata server. The user acb cannot reach that server
# (units/aroh-metadata-guard.service). No value is printed, and no value
# touches the disk outside the five env files and the CA file.
#
# Each env file keeps its inode. The gateway sandbox binds the inode of .env
# at start (deploy/hostinger/AGENTS.md, tests/unit/test_env_inode.py). So the
# render writes the new bytes into the old file, and never renames onto it.
#
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# shellcheck source=deploy/gcp/gcp.conf
. "$GCP_DIR/gcp.conf"
# The rules of the "*" limit (task 6336): one table for this render and for
# scripts/flag_flip.py.
# shellcheck source=deploy/gcp/signup_limit.conf
. "$GCP_DIR/signup_limit.conf"
umask 077

require_aroh_vm
say "Env files from Secret Manager"

project="$(md project/project-id)"
prefix="$(md instance/attributes/aroh-secret-prefix)"
prefix="${prefix:-$AROH_SECRET_PREFIX}"
[[ "$prefix" =~ ^aroh-[a-z0-9-]+$ ]] || fail "the secret prefix '$prefix' must start with aroh-"

token="$(md instance/service-accounts/default/token \
  | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["access_token"])' 2>/dev/null || true)"
[ -n "$token" ] || fail "no token from the metadata server. Does the VM have its service account?"

# fetch ID: print the latest value of the secret <prefix>-ID, or exit 3 when it
# is missing or the VM may not read it. The value goes to stdout only.
fetch() {
  local name="$prefix-$1" body code
  body="$(mktemp -p "$AROH_RUN")"
  # The token goes to curl on stdin (-K -), never on the command line, where
  # any local user could read it in /proc (deploy/hostinger/gateway-drain.sh
  # keeps its bearer off the command line the same way).
  code="$(printf 'header = "Authorization: Bearer %s"\n' "$token" \
    | curl -sS -K - -o "$body" -w '%{http_code}' \
      "https://secretmanager.googleapis.com/v1/projects/$project/secrets/$name/versions/latest:access" || true)"
  if [ "$code" != 200 ]; then
    rm -f "$body"
    printf '%s' "$code" > "$err_file"
    return 3
  fi
  python3 -I -c 'import base64,json,sys; sys.stdout.write(base64.b64decode(json.load(open(sys.argv[1]))["payload"]["data"]).decode())' "$body"
  rm -f "$body"
}
err_file="$(mktemp -p "$AROH_RUN")"
trap 'rm -f "$err_file"' EXIT

declare -A cache=()
missing=""
# load ID OPTIONAL: read the secret into the cache. It runs in this shell,
# never in a command substitution, so the cache and the list of missing
# names stay. Each secret is read from Secret Manager once.
load() {
  local id="$1" optional="$2" v
  [ -n "${cache[$id]+x}" ] && return 0
  if v="$(fetch "$id")"; then
    # A value goes into a systemd env file, a compose env file and a URL.
    # So it holds only the unreserved characters of a URL (RFC 3986): no
    # space, quote, $, #, /, :, @ or newline.
    [[ "$v" =~ ^[A-Za-z0-9._~-]+$ ]] || fail "the secret $prefix-$id holds a character that is not allowed (use A-Z a-z 0-9 . _ ~ -)"
    cache[$id]="$v"
  else
    cache[$id]=""
    [ "$optional" = 1 ] || missing="$missing $prefix-$id(HTTP $(cat "$err_file"))"
  fi
}

# The computed values ({{var:NAME}}).
base="$(base_host)"
sslmode="$(md instance/attributes/aroh-sql-sslmode)"
sslmode="${sslmode:-verify-ca}"
case "$sslmode" in verify-ca|require) ;; *) fail "aroh-sql-sslmode must be verify-ca or require" ;; esac
seed="$(seed_mode)"
demo_email="$(md_key instance/attributes/aroh-demo-email)"
# The demo seed needs its executive, so `demo` keeps the dev_up.sh default.
# With `none` (production) there is NO default: EXECUTIVE_EMAILS stays blank
# until the metadata names a real person, so no stand-in address gets a role.
if [ "$seed" = demo ]; then demo_email="${demo_email:-dev@fracktal.in}"; fi
[ -z "$demo_email" ] || [[ "$demo_email" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "aroh-demo-email is not an address"
case "$AROH_BRAND" in aroh|metorite) ;; *) fail "AROH_BRAND in gcp.conf must be aroh or metorite" ;; esac
# The company domain of the gateway (task 6315). infra.sh writes the metadata
# key aroh-org-domain from AROH_ORG_DOMAIN (dewin.in on production). With no
# key the value is fracktal.in, the default of allowed_email_domain() in
# packages/acb_auth/acb_auth/deps.py, so the test stack keeps what it has.
email_domain="$(org_domain)" || exit 1
email_domain="${email_domain:-fracktal.in}"
# Each checked value is read into a plain variable first: a `fail` inside a
# command substitution of `declare -A var=(...)` does not stop the script.
sql_ip="$(sql_host)"
# Email sign-in (AROH-8, task 5001): ON only when the metadata says `on`. A
# missing key is OFF. md_key stops the render on an unclear answer, so a
# metadata blip never turns the switch on or off by accident.
email_otp="$(md_key instance/attributes/aroh-email-otp)" || exit 1
case "${email_otp:-off}" in on) email_otp=true ;; off) email_otp=false ;; *) fail "aroh-email-otp must be on or off" ;; esac
# The Gmail connect (task 5935): ON only for the members that the metadata
# names. No list is OFF. The gateway reads the flag with an empty list as
# "every member", so only the explicit mode `all` (task 6336, Ishaan
# 2026-12-14) renders that. A missing key is `members`. md_key stops the
# render on an unclear answer, so a metadata blip never opens Gmail to all.
# The sync sweep at gateway start goes on with the list, so a connected
# mailbox syncs again after a restart.
gmail_mode="$(md_key instance/attributes/aroh-gmail-connect)" || exit 1
gmail_members="$(gmail_connect_members)" || exit 1
case "${gmail_mode:-members}" in
  members)
    if [ -n "$gmail_members" ]; then gmail_connect=true; else gmail_connect=false; fi ;;
  all)
    [ -z "$gmail_members" ] || note "aroh-gmail-connect is all, so the Gmail list is not used"
    gmail_connect=true
    gmail_members="" ;;
  *) fail "aroh-gmail-connect must be members or all" ;;
esac
# The AI Router hop (task 5952): ON only when the metadata says `on`. A
# missing key is OFF. On a box that is not ACB_ENV=dev the gateway refuses
# the direct model arm, so the Router is the only way to a model. The hop
# needs CUSTOMER_CONSOLE_ORG_KEY too: with no key, the gateway is not wired,
# and each AI call fails as it does with the hop off.
router_serving="$(md_key instance/attributes/aroh-router-serving)" || exit 1
case "${router_serving:-off}" in on) router_serving=true ;; off) router_serving=false ;; *) fail "aroh-router-serving must be on or off" ;; esac
# Metorite parity (task 6346, Ishaan 2026-12-15). Two metadata keys, each
# `on` or `off`, and a missing key is OFF. `on` merges an overlay of
# deploy/gcp/parity/ into the env file of the gateway (README.md §5c):
#   aroh-metorite-parity  parity/metorite_flags.env: the per-org flags that
#                         Metorite production opens for every org, and its AI
#                         box switches.
#   aroh-decide           parity/decide.env: Jev decide. Turn it on only after
#                         tier-decide has a binding on the operator console.
#                         Before that, an email feature in `on` leaves each
#                         email undecided (D-EM-8).
# aroh-metorite-parity also merges parity/workbench.env into the workbench
# env. A line of an overlay replaces the line of the same key in the template.
parity_overlays=()
parity_wb=()
for pk in aroh-metorite-parity:metorite_flags.env aroh-decide:decide.env; do
  pv="$(md_key "instance/attributes/${pk%%:*}")" || exit 1
  case "${pv:-off}" in
    on)
      parity_overlays+=("$GCP_DIR/parity/${pk#*:}")
      [ "${pk%%:*}" = aroh-metorite-parity ] && parity_wb+=("$GCP_DIR/parity/workbench.env")
      note "${pk%%:*} is on: the gateway gets parity/${pk#*:}" ;;
    off) ;;
    *) fail "${pk%%:*} must be on or off" ;;
  esac
done
# The deployment-key arm of the Router (task 5999). The metadata key
# aroh-cc-deployment-key turns it on. deploy/gcp/cc_key.sh mints the key into
# /etc/aroh/cc-deployment-key (root, 0600), mirrors the members of Dewin and
# Kaveri onto the Console, and writes /run/aroh/cc-ai-arm with `armed` only
# when each member resolves. Only then does this render present the
# deployment key, set CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY=true and
# blank the org key (it wins a tie in router_credential()). In every other
# case the org key stays as it was, so the flag is never armed with a blank
# key. With the switch on, the org key also goes to /run/aroh/cc-org-key
# (tmpfs, root 0600): cc_key.sh reads it to find the Console org of Dewin.
cc_switch="$(md_key instance/attributes/aroh-cc-deployment-key)" || exit 1
case "${cc_switch:-off}" in on|off) ;; *) fail "aroh-cc-deployment-key must be on or off" ;; esac
cc_depl_key=""
cc_router_depl=false
rm -f "$AROH_RUN/cc-org-key"
if [ "${cc_switch:-off}" = on ]; then
  load cc-org-key 1
  # Root only, on tmpfs, and never on stdout: cc_key.sh reads it, and
  # deploy.sh deletes it after step 5b.
  ( umask 077; cat > "$AROH_RUN/cc-org-key" <<< "${cache[cc-org-key]}" )
  if [ "$(cat "$AROH_RUN/cc-ai-arm" 2>/dev/null || true)" = armed ] \
     && [ -s "$AROH_ETC/cc-deployment-key" ] && [ ! -L "$AROH_ETC/cc-deployment-key" ]; then
    # The tool strips the space around the token, so the render does too.
    cc_depl_key="$(tr -d '[:space:]' < "$AROH_ETC/cc-deployment-key")"
    [[ "$cc_depl_key" =~ ^cc_depl_[A-Za-z0-9_-]+$ ]] || fail "$AROH_ETC/cc-deployment-key does not hold a deployment key"
    cc_router_depl=true
    cache[cc-org-key]=""
    note "the Router hop presents the deployment key of this box. The org key is not rendered."
  else
    note "aroh-cc-deployment-key is on, but this boot has not proven the deployment arm yet (deploy.sh step 5b). The org key stays."
  fi
fi
# The Outlook connect (task 6209): ON only when the metadata says `on`. A
# missing key is OFF. The code has no member list for Outlook, so with the
# secrets every member of every org on the box may connect. OFF pins both
# secrets to blank in the cache, so the render never fetches them, and the
# gateway then offers no Outlook connect. With it ON, the sync sweep at
# gateway start runs too, so a connected mailbox syncs again after a restart.
outlook_connect="$(md_key instance/attributes/aroh-outlook-connect)" || exit 1
case "${outlook_connect:-off}" in on) outlook_connect=true ;; off) outlook_connect=false ;; *) fail "aroh-outlook-connect must be on or off" ;; esac
if [ "$outlook_connect" != true ]; then cache[outlook-oauth-id]=""; cache[outlook-oauth-secret]=""; fi
if [ "$gmail_connect" = true ] || [ "$outlook_connect" = true ]; then email_sync=true; else email_sync=false; fi

# The server CA of Cloud SQL: a public certificate, so 0644. It is written
# before the env files, because the sign-up check below asks the database.
install -d -m 0755 "$AROH_ETC"
if ca="$(fetch sql-server-ca)"; then
  case "$ca" in -----BEGIN\ CERTIFICATE-----*) ;; *) fail "the secret $prefix-sql-server-ca is not a PEM certificate" ;; esac
  printf '%s\n' "$ca" > "$AROH_ETC/sql-server-ca.pem.tmp"
  chmod 0644 "$AROH_ETC/sql-server-ca.pem.tmp"
  mv "$AROH_ETC/sql-server-ca.pem.tmp" "$AROH_ETC/sql-server-ca.pem"
  note "wrote $AROH_ETC/sql-server-ca.pem"
else
  missing="$missing $prefix-sql-server-ca(HTTP $(cat "$err_file"))"
fi

# Public self-serve signup (task 6336). `on` renders SELF_SERVE_SIGNUP_ENABLED=true
# in BOTH the workbench and the gateway env, so the two halves agree. A missing
# key is off.
self_signup="$(md_key instance/attributes/aroh-self-signup)" || exit 1
case "${self_signup:-off}" in on) self_signup=true ;; off) self_signup=false ;; *) fail "aroh-self-signup must be on or off" ;; esac
# What the metadata asks for, before the arm gate below. The limit of the "*"
# and the fail-closed org key read it (below the demo AI).
signup_key="$self_signup"
# The home orgs (task 6336): org ids, joined with ",". With sign-up on, each
# "*" of an org list becomes this list (limit_stars, below).
home_orgs="$(org_ids aroh-home-orgs)" || exit 1
# signup_db_fact: does the tenant database hold a sign-up org? It prints
# `yes`, `no` or `unknown`, and it never stops the render. A sign-up org is a
# row with signup_core_seats set (only the sign-up writes it, migration 198).
# The fact lives in Cloud SQL, so it outlives a rebuilt VM and its marker.
#   - no tenant database, or no organization table yet (a new stack): `no`,
#   - a query that cannot run (no route, no CA, a bad password): `unknown`.
# The caller reads `unknown` as "sign-up has been on" (fail closed).
signup_db_fact() {
  local ca="$AROH_ETC/sql-server-ca.pem" out
  [ -s "$ca" ] && [ -n "${cache[db-owner-password]:-}" ] || { printf unknown; return 0; }
  # q DB: the SQL on stdin, the one value on stdout. The password goes in the
  # env of psql, never on its command line.
  q() {
    PGHOST="$sql_ip" PGPORT=5432 PGUSER="$AROH_SQL_OWNER" PGPASSWORD="${cache[db-owner-password]}" \
      PGSSLMODE="$sslmode" PGSSLROOTCERT="$ca" PGCONNECT_TIMEOUT=10 \
      timeout 30 psql -X -tA -q -v ON_ERROR_STOP=1 -v db="$AROH_SQL_TENANT_DB" -d "$1" 2>/dev/null | tr -d '\r' | tail -1
  }
  out="$(q postgres <<< "SELECT count(*) FROM pg_database WHERE datname = :'db';")" || { printf unknown; return 0; }
  case "$out" in 0) printf no; return 0 ;; 1) ;; *) printf unknown; return 0 ;; esac
  out="$(q "$AROH_SQL_TENANT_DB" <<< "SELECT to_regclass('public.organization') IS NOT NULL;")" || { printf unknown; return 0; }
  case "$out" in f) printf no; return 0 ;; t) ;; *) printf unknown; return 0 ;; esac
  out="$(q "$AROH_SQL_TENANT_DB" <<< "SELECT EXISTS (SELECT 1 FROM organization WHERE signup_core_seats IS NOT NULL);")" \
    || { printf unknown; return 0; }
  case "$out" in t) printf yes ;; f) printf no ;; *) printf unknown ;; esac
}
load db-owner-password 0
signup_db="$(signup_db_fact)"
case "$signup_db" in yes|no) ;; *) signup_db=unknown ;; esac
[ "$signup_db" = no ] || note "the tenant database says sign-up orgs: $signup_db"
# A new org gets no AI only while the Router presents the deployment key: the
# Console cannot resolve a stranger then. With the org key, a stranger's chat
# would bill Dewin. So signup stays off until this boot proved the arm.
if [ "$self_signup" = true ] && [ "$cc_router_depl" != true ]; then
  self_signup=false
  note "aroh-self-signup is on, but the deployment-key arm is not armed. Signup stays off, so no stranger bills the org key."
fi
# CRM and Knowledge (task 5936): ON only for the org ids that the metadata
# names. No list is OFF. The gateway reads "*" as every org, and org_ids
# refuses it, so this path never turns either on for every org.
# The Kaveri demo playground (AROH-DEMO S7, task 6286): ON only on a demo
# stack (seed_mode allows `demo` in the test project only) whose metadata key
# aroh-demo-playground is exactly `on`. Any other value, or no key, is OFF.
# The key is read only on a demo stack, so production reads nothing new.
# ON adds the Kaveri org id of gcp.conf to the CRM and Knowledge lists, and
# writes it as the only org of Team chats, Studio and the company map. It
# also turns on the artifact registry and the calendar events of the box.
# It never touches ASSISTANT_CHAT_SUMMARY_ORGS: that list spends model credits.
# Production has its own path (AROH-DEMO S11, task 6309). With seed mode
# none, the render reads only the key aroh-demo-playground-prod, never the
# test key. Exactly `on`, on the VM aroh-prod-1 in the project aroh-prod
# with ACB_ENV=prod, turns on the same Kaveri lines. The demo AI is never
# read there. ARTIFACT_REGISTRY_ENABLED and CALENDAR_EVENTS stay off there
# unless the key aroh-demo-prod-boxwide is `on` too (below).
demo_org=""
demo_where=""
if [ "$seed" = none ]; then
  playground="$(md_key instance/attributes/aroh-demo-playground-prod && printf x)" || exit 1
  playground="${playground%x}"
  if [ "$playground" = on ]; then
    vm_name="$(md_key instance/name)" || exit 1
    vm_project="$(md_key project/project-id)" || exit 1
    vm_env="$(acb_env)" || exit 1
    if [ "$vm_name" = aroh-prod-1 ] && [ "$vm_project" = aroh-prod ] && [ "$vm_env" = prod ]; then
      [[ "${AROH_DEMO_ORG_ID:-}" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
        || fail "AROH_DEMO_ORG_ID in gcp.conf is not an org id"
      demo_org="$AROH_DEMO_ORG_ID"
      demo_where='prod'
    else
      note "no playground flags: this VM is '${vm_name:-none}' in '${vm_project:-none}', not aroh-prod-1 in aroh-prod with ACB_ENV=prod"
    fi
  fi
fi
if [ "$seed" = demo ]; then
  # The "x" keeps a trailing newline, so only the exact value `on` passes.
  playground="$(md_key instance/attributes/aroh-demo-playground && printf x)" || exit 1
  playground="${playground%x}"
  if [ "$playground" = on ]; then
    # The VM check of deploy.sh step 8e: the test VM of gcp.conf only. A
    # second VM in the test project renders the playground OFF.
    vm_name="$(md_key instance/name)" || exit 1
    if [ "$vm_name" = "$AROH_VM" ] && [ "$vm_name" = aroh-app-test ]; then
      [[ "${AROH_DEMO_ORG_ID:-}" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
        || fail "AROH_DEMO_ORG_ID in gcp.conf is not an org id"
      demo_org="$AROH_DEMO_ORG_ID"
      demo_where='test'
    else
      note "no playground flags: this VM is '${vm_name:-none}', not the test VM aroh-app-test"
    fi
  fi
fi
# The two box switches ARTIFACT_REGISTRY_ENABLED and CALENDAR_EVENTS have no
# org list. The test path turns them on with the Kaveri flags. On production
# they would reach the live org Dewin too, so the production path turns them
# on only when a SECOND key, aroh-demo-prod-boxwide, is exactly `on`. The key
# is read only inside the open production path. infra.sh never writes it.
demo_on=false
if [ "$demo_where" = test ]; then
  demo_on=true
elif [ "$demo_where" = prod ]; then
  boxwide="$(md_key instance/attributes/aroh-demo-prod-boxwide && printf x)" || exit 1
  boxwide="${boxwide%x}"
  if [ "$boxwide" = on ]; then
    demo_on=true
    note "aroh-demo-prod-boxwide is on: the artifact registry and the calendar events reach every org of the box, Dewin too"
  fi
fi
# with_org LIST ORG: the comma LIST with ORG added once. An empty ORG keeps LIST.
with_org() {
  [ -n "$2" ] || { printf '%s' "$1"; return 0; }
  case ",$1," in *",$2,"*) printf '%s' "$1" ;; *) printf '%s' "${1:+$1,}$2" ;; esac
}
crm_orgs="$(org_ids aroh-crm-orgs)" || exit 1
crm_orgs="$(with_org "$crm_orgs" "$demo_org")"
if [ -n "$crm_orgs" ]; then crm_enabled=true; else crm_enabled=false; fi
knowledge_orgs="$(org_ids aroh-knowledge-orgs)" || exit 1
knowledge_orgs="$(with_org "$knowledge_orgs" "$demo_org")"
if [ -n "$knowledge_orgs" ]; then knowledge_enabled=true; else knowledge_enabled=false; fi
label="$(deployment_label)"
env_name="$(acb_env)"
# The demo AI of the Kaveri playground (AROH-DEMO S10, task 6305). It works
# only inside the playground gate above: $demo_org is set only on the test VM
# of a demo stack whose key aroh-demo-playground is `on`. There, AROH_DEMO_AI
# of gcp.conf picks the model path of the Console:
#   off     no change (the default),
#   vendor  a vendor key that a person connects in the operator console,
#   vertex  Gemini on Vertex, signed with the identity of the VM.
# Both `vendor` and `vertex` turn on the AI lists for the Kaveri org only.
# They also turn on ROUTER_SERVING_ENABLED and JOB_QUEUE, and these two reach
# every org of the test box, as aroh-router-serving=on does (task 5952).
# `vertex` also names the project in the env of the Console. Another value
# stops the render. Outside the gate the setting is not read, so the
# production VM (seed none) renders as before. The cap of the email model
# calls is not touched: it binds every org of the box. DEMO_PLAYGROUND.md §5.
# 🔴 OWNER ONLY: EMAIL_INSIGHTS and ASSISTANT_CHAT_SUMMARY_ORGS cost money.
# A change from off needs a named approver on task 6305 first.
demo_ai=off
# The test path only: production never reads AROH_DEMO_AI (S11).
if [ "$demo_where" = test ]; then
  case "${AROH_DEMO_AI:-off}" in
    off|vendor|vertex) demo_ai="${AROH_DEMO_AI:-off}" ;;
    *) fail "AROH_DEMO_AI in gcp.conf must be off, vendor or vertex" ;;
  esac
fi
demo_ai_on=false
demo_ai_orgs=""
vertex_project=""
vertex_location=""
if [ "$demo_ai" != off ]; then
  demo_ai_on=true
  demo_ai_orgs="$demo_org"
  # The Router hop is a switch of the whole box, and so is JOB_QUEUE.
  router_serving=true
  if [ "$demo_ai" = vertex ]; then
    vertex_project="$AROH_DEMO_PROJECT"
    vertex_location=global
  fi
  # The hop needs the org key of the Console. With no key, every AI call
  # fails as it does with the hop off, so say it here.
  load cc-org-key 1
  [ -n "${cache[cc-org-key]}" ] \
    || note "the demo AI is $demo_ai, but the secret $prefix-cc-org-key is missing. Every AI call fails until a person adds it (DEMO_PLAYGROUND.md §5)."
  note "the demo AI is $demo_ai: the AI lists name Kaveri only, and the Router hop and the job worker serve every org of the box"
fi
# Sign-up was on (task 6336). The marker stays when sign-up goes off, because
# the sign-up orgs stay. Only a person removes it, after removing those orgs.
# A new VM has no $AROH_ETC yet (the render makes it further down).
# Three sources say "sign-up is or was on": the key, the marker, and the
# tenant database (signup_db above). The database outlives a rebuilt VM. A
# `yes` there writes the marker again.
signup_marker="$AROH_ETC/signup-was-on"
if { [ "$signup_key" = true ] || [ "$signup_db" = yes ]; } && [ ! -e "$signup_marker" ]; then
  install -d -m 0755 "$AROH_ETC"
  ( umask 022; : > "$signup_marker" )
fi
signup_seen=false
if [ "$signup_key" = true ] || [ -e "$signup_marker" ] || [ "$signup_db" = yes ]; then signup_seen=true; fi
# An `unknown` database answer turns the limit on too (fail closed).
star_limit="$signup_seen"
[ "$signup_db" != unknown ] || star_limit=true
# The org key fails CLOSED once sign-up has been on (task 6336, review P0 of
# PR #4614). The Router bills every org of the box to the Console org of the
# org key (Dewin). So on a boot where the deployment arm is not proven, the
# render blanks the org key and turns the Router hop off. Every org, Dewin
# too, then gets no AI until a good step 5b renders again. The file
# $AROH_RUN/cc-org-key for cc_key.sh is written above, so step 5b still runs.
if [ "$star_limit" = true ] && [ "${cc_router_depl:-false}" != true ]; then
  cache[cc-org-key]=""
  router_serving=false
  note "sign-up is or was on, and the deployment arm is not proven on this boot: the org key is not rendered and the Router hop is off, so no org gets AI"
fi
# The limit of the "*" (task 6336, Ishaan 2026-12-15). With sign-up on, a "*"
# of a per-org flag reaches each sign-up org, and the Metorite parity features
# stay for the home orgs only. So limit_stars (below) writes the home orgs in
# place of each "*" in the gateway and workbench env. With no home orgs it
# cannot, so the render refuses.
# An `unknown` database answer alone (no key, no marker) does not stop the
# render: a stack with no home orgs then limits each "*" to Kaveri only, which
# never opens more than before.
if [ "$star_limit" = true ] && [ -z "$home_orgs" ]; then
  if [ "$signup_seen" = true ]; then
    fail "sign-up is or was on, but aroh-home-orgs names no org. Set AROH_HOME_ORGS (README.md §5c), then run infra.sh configure."
  fi
  note "the sign-up check could not ask the database, and aroh-home-orgs names no org: each \"*\" goes to Kaveri only on this render"
fi
# The Kaveri demo is always a home org while the limit is on. Its id lives in
# gcp.conf only (test_the_demo_org_id_is_in_gcp_conf_only), so the conf of
# production names Dewin, and the render adds Kaveri here, after the check
# above. It does not wait for the playground gate: with "*", Kaveri has each
# parity flag today, gate or not. An id with no org on the box opens nothing.
if [ "$star_limit" = true ]; then
  [[ "${AROH_DEMO_ORG_ID:-}" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
    || fail "AROH_DEMO_ORG_ID in gcp.conf is not an org id"
  home_orgs="$(with_org "$home_orgs" "$AROH_DEMO_ORG_ID")"
fi
# The limit file tells scripts/flag_flip.py that this box limits "*" (and to
# which orgs), so a flip cannot open what the render closed. Public, 0644.
install -d -m 0755 "$AROH_ETC"
if [ "$star_limit" = true ]; then
  ( umask 022; printf '%s\n' "$home_orgs" > "$AROH_ETC/signup-limit" )
else
  rm -f "$AROH_ETC/signup-limit"
fi
declare -A var=(
  [APP_URL]="https://app.$base"
  [API_URL]="https://api.$base"
  [OPERATOR_URL]="https://operator.$base"
  [MCP_URL]="https://mcp.$base"
  [FORMS_URL]="https://forms.$base"
  [SQL_HOST]="$sql_ip"
  [SQL_SSLMODE]="$sslmode"
  [SQL_OWNER]="$AROH_SQL_OWNER"
  [SQL_APP_ROLE]="$AROH_SQL_APP_ROLE"
  [TENANT_DB]="$AROH_SQL_TENANT_DB"
  [CONSOLE_DB]="$AROH_SQL_CONSOLE_DB"
  [DEMO_EMAIL]="$demo_email"
  [ALLOWED_EMAIL_DOMAIN]="${email_domain:-fracktal.in}"
  [BRAND]="$AROH_BRAND"
  [DEPLOYMENT_LABEL]="$label"
  [EMAIL_OTP_ENABLED]="$email_otp"
  [EMAIL_OTP_FROM]="no-reply@$base"
  [ACB_ENV]="$env_name"
  [EMAIL_GMAIL_CONNECT]="$gmail_connect"
  [EMAIL_GMAIL_CONNECT_MEMBERS]="$gmail_members"
  [EMAIL_SYNC_ENABLED]="$email_sync"
  [SELF_SERVE_SIGNUP]="$self_signup"
  [ROUTER_SERVING_ENABLED]="$router_serving"
  [CC_DEPLOYMENT_KEY]="${cc_depl_key:-}"
  [CC_ROUTER_USES_DEPLOYMENT_KEY]="${cc_router_depl:-false}"
  [CRM_ENABLED]="$crm_enabled"
  [CRM_ORGS]="$crm_orgs"
  [KNOWLEDGE_ENABLED]="$knowledge_enabled"
  [KNOWLEDGE_ORGS]="$knowledge_orgs"
  [DEMO_ORGS]="$demo_org"
  [DEMO_ON]="$demo_on"
  [DEMO_AI_ON]="$demo_ai_on"
  [DEMO_AI_ORGS]="$demo_ai_orgs"
  [VERTEX_PROJECT]="$vertex_project"
  [VERTEX_LOCATION]="$vertex_location"
)

# render TEMPLATE TARGET [OVERLAY...]: fill each placeholder, merge each
# OVERLAY (overlay above), then write TARGET in place.
render() {
  local tpl="$1" target="$2" out line pre kind arg rest val ov
  shift 2
  out="$(mktemp -p "$AROH_RUN")"
  while IFS= read -r line || [ -n "$line" ]; do
    # A comment passes as it is. The header of each template names the
    # placeholder forms, and they must not resolve.
    if [[ "$line" =~ ^[[:space:]]*# ]]; then printf '%s\n' "$line" >> "$out"; continue; fi
    rest="$line"; line=""
    while [[ "$rest" =~ ^(.*)\{\{(secret|secret\?|var):([A-Za-z0-9_-]+)\}\}(.*)$ ]]; do
      # The regex is greedy, so it takes the LAST placeholder first.
      pre="${BASH_REMATCH[1]}"; kind="${BASH_REMATCH[2]}"; arg="${BASH_REMATCH[3]}"
      line="${BASH_REMATCH[4]}$line"
      case "$kind" in
        secret)  load "$arg" 0; val="${cache[$arg]}" ;;
        secret\?) load "$arg" 1; val="${cache[$arg]}" ;;
        var)     [ -n "${var[$arg]+x}" ] || fail "$tpl names an unknown {{var:$arg}}"; val="${var[$arg]}" ;;
      esac
      line="$val$line"
      rest="$pre"
    done
    printf '%s\n' "$rest$line" >> "$out"
  done < "$tpl"
  if [ -n "$missing" ]; then rm -f "$out"; return 0; fi
  for ov in "$@"; do overlay "$out" "$ov"; done
  # The limit of the "*" (above): the gateway and the workbench env only.
  if [ "$star_limit" = true ]; then
    case "$tpl" in */app.env.template|*/workbench.env.local.template) limit_stars "$out" ;; esac
  fi
  # acb writes the file, not root. The target is in a tree that acb owns, so
  # a symlink there could point root at any file. As acb, it can reach only
  # what acb can write already. `cat >` writes in place: the inode stays (see
  # the header). The bytes go on stdin, never on a command line.
  # shellcheck disable=SC2016  # $1 expands in the acb shell
  as_acb sh -c 'umask 077; cat > "$1" && chmod 0600 "$1"' sh "$target" < "$out" \
    || { rm -f "$out"; fail "acb could not write $target"; }
  rm -f "$out"
  note "wrote $target"
}

# overlay OUT FILE: each KEY=VALUE line of FILE replaces the line of KEY in
# OUT, or goes at the end when OUT has no such line. A comment and a blank
# line of FILE pass over. A line that is not KEY=VALUE, or a value with a
# character outside the closed set, stops the render: an overlay never
# carries a placeholder, a quote or a space.
overlay() {
  local out="$1" file="$2" line key merged
  [ -f "$file" ] || { rm -f "$out"; fail "the overlay $file is missing"; }
  merged="$(mktemp -p "$AROH_RUN")"
  cp "$out" "$merged"
  while IFS= read -r line || [ -n "$line" ]; do
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    # The files hold the secrets of the render, so none stays behind a fail.
    [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=([A-Za-z0-9_.,=*:-]*)$ ]] \
      || { rm -f "$merged" "$merged.n" "$out"; fail "$file: not KEY=VALUE: ${line:0:60}"; }
    key="${BASH_REMATCH[1]}"
    if grep -q "^$key=" "$merged"; then
      awk -v k="$key" -v l="$line" 'index($0, k "=") == 1 { print l; next } { print }' "$merged" > "$merged.n"
      mv "$merged.n" "$merged"
    else
      printf '%s\n' "$line" >> "$merged"
    fi
  done < "$file"
  mv "$merged" "$out"
}

# limit_stars OUT: with sign-up on (task 6336), no "*" and no empty
# every-org list stays in OUT. The rules come from signup_limit.conf. In each
# KEY=VALUE line that is not a comment:
#   - a key that matches STAR_KEEP_RE (the Jev decide lists) stays as it is,
#   - a "*" item of a *_ORGS value becomes the home orgs, once each,
#   - another "*" stops the render (a *_MODES pair, a glob, a key that is not
#     an org list, or a key of STAR_REFUSED_KEYS): the render cannot limit it,
#     so it fails closed,
#   - a key of EMPTY_MEANS_ALL_KEYS with an empty value, or with no line,
#     takes the home orgs.
limit_stars() {
  local out="$1" line key value item items new k limited bad=""
  limited="$(mktemp -p "$AROH_RUN")"
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" =~ ^[[:space:]]*# ]] || [[ ! "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
      printf '%s\n' "$line" >> "$limited"; continue
    fi
    key="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
    if [[ "$key" =~ $STAR_KEEP_RE ]]; then
      printf '%s\n' "$line" >> "$limited"; continue
    fi
    if [[ "$value" == *"*"* ]]; then
      if [[ "$key" != *_ORGS ]] || [[ " $STAR_REFUSED_KEYS " == *" $key "* ]]; then bad="$key"; break; fi
      new=""
      IFS=, read -r -a items <<< "$value"
      for item in "${items[@]}" ${home_orgs//,/ }; do
        [ "$item" = "*" ] && continue
        [[ "$item" == *"*"* ]] && { bad="$key"; break 2; }
        [ -n "$item" ] || continue
        case ",$new," in *",$item,"*) ;; *) new="${new:+$new,}$item" ;; esac
      done
      line="$key=$new"
    elif [ -z "$value" ] && [[ " $EMPTY_MEANS_ALL_KEYS " == *" $key "* ]]; then
      line="$key=$home_orgs"
    fi
    printf '%s\n' "$line" >> "$limited"
  done < "$out"
  # The files hold the secrets of the render, so none stays behind a fail.
  if [ -n "$bad" ]; then
    rm -f "$limited" "$out"
    fail "sign-up is on, and $bad holds a \"*\" that the render cannot limit to the home orgs"
  fi
  for k in $EMPTY_MEANS_ALL_KEYS; do
    grep -q "^$k=" "$limited" || printf '%s=%s\n' "$k" "$home_orgs" >> "$limited"
  done
  mv "$limited" "$out"
}

# The parity guard (task 6346, review P1). The overlays open paid AI paths for
# every org of the box. While the Router hop presents the org key of Dewin,
# the Console bills Dewin for each org (router_credential() returns the org
# key first). So no overlay is merged until this render presents the
# deployment key. deploy.sh step 5b renders again after it proves the arm.
if [ "${cc_router_depl:-false}" != true ] && [ -n "${parity_overlays[*]+x}${parity_wb[*]+x}" ]; then
  parity_overlays=()
  parity_wb=()
  note "the parity overlays wait for the deployment arm: no overlay this render (deploy.sh step 5b)"
fi
render "$GCP_DIR/env/app.env.template" "$APP/.env" ${parity_overlays[@]+"${parity_overlays[@]}"}
render "$GCP_DIR/env/customer_console.env.template" "$APP/apps/services/customer_console/.env"
render "$GCP_DIR/env/workbench.env.local.template" "$APP/workbench/control_plane/.env.local" ${parity_wb[@]+"${parity_wb[@]}"}
render "$GCP_DIR/env/operator_console.env.local.template" "$APP/workbench/operator_console/.env.local"
# The MCP edge (AROH-7b, task 4927). systemd reads this file as root, and the
# edge, a DynamicUser, cannot open it.
render "$GCP_DIR/env/agent_edge.env.template" "$APP/apps/services/agent_edge/.env"

# The public facts that deploy.sh prints. No secret.
{
  printf 'APP_URL=%s\nAPI_URL=%s\nOPERATOR_URL=%s\nDEMO_EMAIL=%s\nBRAND=%s\nSEED=%s\n' \
    "${var[APP_URL]}" "${var[API_URL]}" "${var[OPERATOR_URL]}" "${var[DEMO_EMAIL]}" "${var[BRAND]}" "$seed"
} > "$AROH_ETC/stack.conf"
chmod 0644 "$AROH_ETC/stack.conf"

if [ -n "$missing" ]; then
  fail "these secrets are missing, or the VM may not read them:$missing
   HTTP 403: the VM's service account has no accessor role on them (README.md §3, step 3).
   HTTP 404: run  bash deploy/gcp/infra.sh secrets  on the operator's machine."
fi
say "Env files done"
