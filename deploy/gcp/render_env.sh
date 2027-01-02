#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Write the five env files of the Aroh VM from deploy/gcp/env/*.template
# (AROH-2, task 4239). startup.sh runs it as root at each boot.
#
# The secrets come from Secret Manager, read with the VM's own Google identity
# (sa-aroh-app-test on the test VM, sa-aroh-prod on aroh-prod-1). Root reads them over the REST API
# with the token of the metadata server. The user acb cannot reach that server
# (units/aroh-metadata-guard.service). No value is printed, and no value
# touches the disk outside the five env files, the CA file and the key file of
# the GitHub App (root:acb 0640). One value comes from the VM itself: the
# secret of the WhatsApp link service (wa_link.sh).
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
# shellcheck source=deploy/gcp/envfile.sh
. "$GCP_DIR/envfile.sh"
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
# The Microsoft verified-domain check (task 6349): ON only when the metadata
# says `on`. A missing key is OFF. On, auth.ts refuses an Entra sign-in with
# no xms_edov claim of true, so the Entra app must emit that claim first.
ms_verified="$(md_key instance/attributes/aroh-microsoft-verified-domain)" || exit 1
case "${ms_verified:-off}" in on) ms_verified=true ;; off) ms_verified=false ;; *) fail "aroh-microsoft-verified-domain must be on or off" ;; esac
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
# The download of the connector installer (CONN-11e, task 6376). Ishaan turned
# it on for every Aroh org on 2026-12-17. The gateway draws the Download button
# from LINK_DOWNLOAD_ON, so the render writes true only when the pin of this
# commit says `published`. While the pin says `unpublished`, deploy.sh step 4c
# places no file, and the button stays hidden. Any other state is off too.
link_download=false
dist_state="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("state") or "")' \
  "$GCP_DIR/connector_dist.json")" || fail "could not read the pin $GCP_DIR/connector_dist.json"
dist_link="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("link_url") or "")' \
  "$GCP_DIR/connector_dist.json")" || fail "could not read the pin $GCP_DIR/connector_dist.json"
# The installer of the pin pairs with the host in link_url. A box on another
# base host (the test stack) would hand out an installer that pairs with
# production, so its download stays off.
if [ "$dist_state" = published ] && [ "$dist_link" = "https://mcp.$base" ]; then link_download=true; fi
note "the connector pin says '${dist_state:-none}' for '${dist_link:-none}': LINK_DOWNLOAD_ON=$link_download"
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
# env, and parity/agent_edge.env into the env of the MCP edge (task 7195). The
# edge reads only its own file, so both files get the same flags. A line of an
# overlay replaces the line of the same key in the template.
parity_overlays=()
parity_wb=()
parity_edge=()
for pk in aroh-metorite-parity:metorite_flags.env aroh-decide:decide.env; do
  pv="$(md_key "instance/attributes/${pk%%:*}")" || exit 1
  case "${pv:-off}" in
    on)
      parity_overlays+=("$GCP_DIR/parity/${pk#*:}")
      if [ "${pk%%:*}" = aroh-metorite-parity ]; then
        parity_wb+=("$GCP_DIR/parity/workbench.env")
        parity_edge+=("$GCP_DIR/parity/agent_edge.env")
      fi
      note "${pk%%:*} is on: the gateway gets parity/${pk#*:}" ;;
    off) ;;
    *) fail "${pk%%:*} must be on or off" ;;
  esac
done
# The off switch of agent access (task 7195, Ishaan 2026-12-29, D270). The
# metadata key aroh-agent-access has three states (README.md §7a):
#   none or missing   agent access never opened. AGENT_ACCESS_ENABLED of the
#                     gateway is false, and AGENT_ACCESS_ORGS is empty in the env
#                     of the gateway AND of the edge. So a release alone opens
#                     nothing, whichever lane makes it.
#   on                the gateway switch is true, and the parity overlay decides
#                     the list. The switch also opens the approval of Studio
#                     record writes (APP_REQUESTS_ORGS).
#   off               the list is empty in both files, so no outside agent
#                     connects or calls. The gateway switch stays true, so a
#                     member can still see and revoke a connection.
# The local connector stays open in each state: it needs the edge line only.
agent_access="$(md_key instance/attributes/aroh-agent-access)" || exit 1
agent_access_on=true
case "$agent_access" in
  ""|none) agent_access_on=false
     note "aroh-agent-access is not set: agent access stays closed" ;;
  on) ;;
  off) note "aroh-agent-access is off: AGENT_ACCESS_ORGS is empty in the gateway env and in the edge env" ;;
  *) fail "aroh-agent-access must be on, off or none" ;;
esac
# The WhatsApp link service (AROH-WA, task 6398). The metadata key
# aroh-wa-link is `on` or `off`, and a missing key is OFF. `on` renders the
# secret of the service as WA_GROUP_TRIAL_SECRET of the gateway, at each
# render, so the two halves always hold the same secret. wa_link.sh makes the
# key and the env file of the service when they are missing, and prints the
# secret. A failure there never stops the render: the secret stays empty, and
# an empty secret closes the door of the gateway. `off` renders it empty.
wa_link="$(md_key instance/attributes/aroh-wa-link)" || exit 1
case "${wa_link:-off}" in on|off) ;; *) fail "aroh-wa-link must be on or off" ;; esac
wa_secret=""
if [ "${wa_link:-off}" = on ]; then
  if wa_secret="$(bash "$GCP_DIR/wa_link.sh" secret)" && [[ "$wa_secret" =~ ^[0-9a-f]{64}$ ]]; then
    note "aroh-wa-link is on: the gateway gets the secret of the WhatsApp link service"
  else
    wa_secret=""
    note "!! aroh-wa-link is on, but wa_link.sh gave no secret. The door of the gateway stays shut."
  fi
fi
# Web push (task 7123). The metadata key aroh-web-push is `on` or `off`, and a
# missing key is OFF. `on` renders the key pair of the VM (web_push.sh), the
# subject, WEB_PUSH_ENABLED and CALENDAR_REMINDERS. The one tick of the
# reminders sends each push (gateway/reach/push_channel.py push_on), so one
# key turns both switches. A failure there never stops the render: both stay
# off, and a note says so.
web_push_key="$(md_key instance/attributes/aroh-web-push)" || exit 1
case "${web_push_key:-off}" in on|off) ;; *) fail "aroh-web-push must be on or off" ;; esac
web_push=false
vapid_private=""
vapid_public=""
vapid_subject=""
if [ "${web_push_key:-off}" = on ]; then
  if vapid_pair="$(bash "$GCP_DIR/web_push.sh" keys)" && [[ "$vapid_pair" =~ ^([A-Za-z0-9_-]{43})\ (B[A-Za-z0-9_-]{86})$ ]]; then
    vapid_private="${BASH_REMATCH[1]}"
    vapid_public="${BASH_REMATCH[2]}"
    vapid_subject="https://app.$base"
    web_push=true
    note "aroh-web-push is on: the gateway gets the web push keys of this VM"
  else
    note "!! aroh-web-push is on, but web_push.sh gave no key pair. Web push and the calendar reminders stay off."
  fi
  unset vapid_pair
fi
# The deployment-key arm of the Router (task 5999). The metadata key
# aroh-cc-deployment-key turns it on. deploy/gcp/cc_key.sh mints the key into
# /etc/aroh/cc-deployment-key (root, 0600), mirrors the members of Dewin and
# Kaveri onto the Console, and writes /run/aroh/cc-ai-arm with `armed` only
# when its proof of the members passes. Only then does this render present the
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

# The GitHub App (task 6868, GITHUB_APP.md). Two metadata keys and six OPTIONAL
# secrets. aroh-github-app is `on` or `off`, and a missing key is OFF.
# aroh-github-app-orgs names the orgs: org ids, `none`, or exactly `all`, which
# renders "*". org_ids refuses "*", so `all` is read here, beside it.
# The six secrets count only together. A missing or bad one keeps the feature
# off, names the secret id, and never stops the deploy: no secret at all is the
# normal state. GITHUB_APP_ENABLED is true only with the key `on` AND all six.
gh_app="$(md_key instance/attributes/aroh-github-app)" || exit 1
case "${gh_app:-off}" in on|off) ;; *) fail "aroh-github-app must be on or off" ;; esac
gh_orgs="$(md_key instance/attributes/aroh-github-app-orgs)" || exit 1
if [ "$gh_orgs" = all ]; then gh_orgs='*'; else gh_orgs="$(org_ids aroh-github-app-orgs)" || exit 1; fi
gh_pem="$AROH_ETC/github-app.pem"
# The loop reads with fetch(), not load(): load() stops the deploy on a bad
# character, and the key is multi-line, so it does not fit that charset.
gh_bad=""; gh_none=0; gh_key_gone=false
for gh_id in github-app-id github-app-slug github-app-client-id github-app-client-secret \
             github-app-webhook-secret github-app-private-key; do
  # An answer that is not 200, 403 or 404 is a blip of Secret Manager. Two more
  # tries, so that one blip does not turn a live feature off.
  for _ in 1 2 3; do
    : > "$err_file"
    gh_v="$(fetch "$gh_id" 2>/dev/null)" || gh_v=""
    gh_code="$(cat "$err_file")"
    [ -z "$gh_v" ] || break
    case "$gh_code" in ""|403|404) break ;; esac
    sleep 2
  done
  # The charset of load(), for the five plain values.
  [ "$gh_id" = github-app-private-key ] || [[ "$gh_v" =~ ^[A-Za-z0-9._~-]+$ ]] || gh_v=""
  cache[$gh_id]="$gh_v"
  [ -z "$gh_v" ] || continue
  gh_bad="$gh_bad $prefix-$gh_id(${gh_code:+HTTP }${gh_code:-bad value})"
  case "$gh_code" in
    404) gh_none=$((gh_none + 1)); [ "$gh_id" != github-app-private-key ] || gh_key_gone=true ;;
    ""|403) ;;
    *) break ;;
  esac
done
if [ -z "$gh_bad" ]; then
  # The file has its owner and its tight mode BEFORE the bytes go in, and it
  # takes its name only as a whole. The gateway runs as acb and reads it.
  # Each step is a condition, so a failed write does not stop the deploy.
  if ! install -m 0640 -o root -g acb /dev/null "$gh_pem.tmp" \
     || ! cat > "$gh_pem.tmp" <<< "${cache[github-app-private-key]}"; then
    gh_bad=" $prefix-github-app-private-key(could not write $gh_pem)"
  elif ! rsa_private_key_ok "$gh_pem.tmp"; then
    gh_bad=" $prefix-github-app-private-key(not an RSA private key)"
  elif ! mv -f "$gh_pem.tmp" "$gh_pem"; then
    gh_bad=" $prefix-github-app-private-key(could not write $gh_pem)"
  fi
fi
cache[github-app-private-key]=""
gh_enabled=false
gh_key_path=""
if [ -z "$gh_bad" ]; then
  gh_key_path="$gh_pem"
  [ "${gh_app:-off}" != on ] || gh_enabled=true
  note "the GitHub App settings are ready: GITHUB_APP_ENABLED=$gh_enabled"
  if [ "$gh_enabled" = true ] && [ -z "$gh_orgs" ]; then
    note "!! aroh-github-app is on, but aroh-github-app-orgs names no org: every org stays off"
  fi
else
  # Blank in the cache, so no template line renders a part of the six.
  for gh_id in github-app-id github-app-slug github-app-client-id github-app-client-secret \
               github-app-webhook-secret; do cache[$gh_id]=""; done
  rm -f "$gh_pem.tmp"
  # The key file goes ONLY when its own secret answers 404: a person deleted
  # it. All releases share this file, and the .env of the live one may still
  # name it with the flag on. A refused release or a rollback restarts on that
  # .env. In each case this render is off, and its .env names no key file.
  [ "$gh_key_gone" != true ] || rm -f "$gh_pem"
  if [ "$gh_none" = 6 ]; then gh_bad="no github-app-* secret exists"; else gh_bad="missing or bad:$gh_bad"; fi
  if [ "${gh_app:-off}" = on ]; then note "!! aroh-github-app is on, but the GitHub App stays off: $gh_bad"
  else note "the GitHub App is off: $gh_bad"; fi
fi

# The map routes (task 7196, Ishaan 2026-12-29, D270). One OPTIONAL secret holds
# the key of openrouteservice (HeiGIT), and no metadata key and no conf file has
# a part in it. This render ties the flag to the key: MAPS_ROUTE_ORGS is `*`
# only when the key is readable and good. In each other case both lines are
# blank, so no member sees a route button that fails for want of a key.
# The routes need the tiles too (maps_flag.route_on). Only the parity overlay
# writes MAPS_ORGS and CRM_MAP_ORGS. So with parity off, or held back by the
# guard below, `*` here opens no route.
# It reads with fetch(), not load(): load() stops the deploy on a bad character,
# and it refuses the `=`, `+` and `/` of a base64 key. Those three are safe here:
# the value goes to one line of one env file, and to no URL.
# Fence: tests/unit/test_aroh_map_routes.py.
maps_route_orgs=""
for _ in 1 2 3; do
  # As for the GitHub App: only a blip of Secret Manager gets another try.
  : > "$err_file"
  maps_key="$(fetch maps-ors-api-key 2>/dev/null)" || maps_key=""
  maps_code="$(cat "$err_file")"
  [ -z "$maps_key" ] || break
  case "$maps_code" in ""|400|403|404) break ;; esac
  sleep 2
done
# LC_ALL=C: in another locale, a range such as a-z can take an accented letter.
if ( LC_ALL=C; [[ "$maps_key" =~ ^[A-Za-z0-9._+/=-]+$ ]] ); then
  maps_route_orgs="*"
  note "the map routes are ready: the secret $prefix-maps-ors-api-key has a good value"
elif [ "$maps_code" = 404 ]; then
  maps_key=""
  note "the map routes are off: no secret $prefix-maps-ors-api-key exists"
else
  maps_key=""
  note "!! the map routes are off: the secret $prefix-maps-ors-api-key gave no good value (${maps_code:+HTTP }${maps_code:-empty, or a character that is not allowed})"
fi
# In the cache, so the template line renders it, and load() never reads it.
cache[maps-ors-api-key]="$maps_key"
maps_key=""

# Public self-serve signup (task 6336). `on` renders SELF_SERVE_SIGNUP_ENABLED=true
# in BOTH the workbench and the gateway env, so the two halves agree. A missing
# key is off.
self_signup="$(md_key instance/attributes/aroh-self-signup)" || exit 1
case "${self_signup:-off}" in on) self_signup=true ;; off) self_signup=false ;; *) fail "aroh-self-signup must be on or off" ;; esac
# What the metadata asks for, before the arm gate below. The fail-closed org
# key reads it (below the demo AI).
signup_key="$self_signup"
# signup_db_fact: does the tenant database hold a sign-up org? It prints
# `yes`, `no` or `unknown`, and it never stops the render. A sign-up org is a
# row with signup_core_seats set (only the sign-up writes it, migration 198).
# The fact lives in Cloud SQL, so it outlives a rebuilt VM and its marker.
#   - no tenant database, or no organization table yet (a new stack): `no`,
#   - a query that cannot run (no route, no CA, a bad password): `unknown`.
# The caller reads `unknown` as "sign-up has been on" (fail closed).
signup_db_fact() {
  local ca="$AROH_ETC/sql-server-ca.pem" out
  if [ ! -s "$ca" ] || [ -z "${cache[db-owner-password]:-}" ]; then printf unknown; return 0; fi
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
# Each org pays for its own AI only while the Router presents the deployment
# key: the Console then bills the Console org of each member, as on Metorite.
# With the org key, every org's chat would bill Dewin. So signup stays off
# until this boot proved the arm. (An Aroh difference that the infra forces:
# Metorite has no org key in the Router hop.)
if [ "$self_signup" = true ] && [ "$cc_router_depl" != true ]; then
  self_signup=false
  note "aroh-self-signup is on, but the deployment-key arm is not armed. Signup stays off, so no stranger bills the org key."
fi
# The sign-in landing (SGN-1, task 6733). `on` renders SIGNIN_LANDING_ENABLED
# as true in BOTH the workbench and the gateway env. A missing key is off.
# The landing refuses every person on a box with no Console deployment key, so
# it stays off until this boot proved the arm. Sign-in then works as before.
# The arm says nothing about seats, companies or the Microsoft claim. The
# report and the checks of RELEASE.md §9.5 cover those before a flip.
signin_landing="$(md_key instance/attributes/aroh-signin-landing)" || exit 1
case "${signin_landing:-off}" in on) signin_landing=true ;; off) signin_landing=false ;; *) fail "aroh-signin-landing must be on or off" ;; esac
if [ "$signin_landing" = true ] && [ "$cc_router_depl" != true ]; then
  signin_landing=false
  note "aroh-signin-landing is on, but the deployment-key arm is not armed. The landing stays off, because it refuses everybody on a box with no key."
fi
# The waiting card (SGN-7, task 6956). `on` renders SEAT_WAITING_ORGS=*, for
# every org of the box. A missing key is off. It acts on the landing path only,
# so alone it changes no sign-in. The gateway is its one reader.
seat_waiting="$(md_key instance/attributes/aroh-seat-waiting)" || exit 1
case "${seat_waiting:-off}" in on) seat_waiting_orgs="*" ;; off) seat_waiting_orgs="" ;; *) fail "aroh-seat-waiting must be on or off" ;; esac
# The Usage pages of the operator console (USG-1, task 7034). A missing key is off.
operator_usage="$(md_key instance/attributes/aroh-operator-usage)" || exit 1
case "${operator_usage:-off}" in on) operator_usage=1 ;; off) operator_usage="" ;; *) fail "aroh-operator-usage must be on or off" ;; esac

# The clean start of customers (OPC-8, task 7048). A missing key is off.
operator_clean_start="$(md_key instance/attributes/aroh-operator-clean-start)" || exit 1
case "${operator_clean_start:-off}" in on) operator_clean_start=1 ;; off) operator_clean_start="" ;; *) fail "aroh-operator-clean-start must be on or off" ;; esac

# How a new company starts (OPC-9, task 7055). `none` or no key keeps the
# normal start of the Customer Console: 500 credits and 14 days.
start_credits="$(md_key instance/attributes/aroh-start-credits)" || exit 1
case "${start_credits:-none}" in none) start_credits="" ;; esac
[[ "$start_credits" =~ ^([1-9][0-9]{0,4})?$ ]] || fail "aroh-start-credits must be a whole number from 1 to 99999, or none"
trial_ends_on="$(md_key instance/attributes/aroh-trial-ends-on)" || exit 1
case "${trial_ends_on:-none}" in none) trial_ends_on="" ;; esac
[[ "$trial_ends_on" =~ ^(20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01]))?$ ]] || fail "aroh-trial-ends-on must be a date such as 2027-03-31, or none"

# The credit limit and the contact for more credits (task 7139). A missing key
# is off, so a box with no key serves as before.
credit_limit="$(md_key instance/attributes/aroh-credit-limit)" || exit 1
case "${credit_limit:-off}" in on) credit_limit=1 ;; off) credit_limit="" ;; *) fail "aroh-credit-limit must be on or off" ;; esac
credit_contact="$(md_key instance/attributes/aroh-credit-contact)" || exit 1
case "${credit_contact:-none}" in none) credit_contact="" ;; esac
[[ "$credit_contact" =~ ^([A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})?$ ]] || fail "aroh-credit-contact must be one email address, or none"
[ -z "$credit_limit" ] || [ -n "$credit_contact" ] || fail "aroh-credit-limit=on needs aroh-credit-contact"

# The named sign-in of the operator console (OPC-ID-1, task 6968). Eight
# metadata keys, always written by infra.sh, feed the env of the Customer
# Console and of the console app. No key, `off` or `none` renders a blank, and
# both programs read a blank as they read a missing line: the staff secret is
# the door. A bad value stops the render, and infra.sh refuses it before that.
operator_setting() {  # KEY REGEX [REGEX]
  local v
  v="$(md_key "instance/attributes/$1")" || exit 1
  [ "$v" != none ] || v=""
  # LC_ALL=C: in another locale, a range such as a-z can take an accented letter.
  [ -z "$v" ] || ( LC_ALL=C; [[ "$v" =~ $2 ]] && [[ "$v" =~ ${3:-.} ]] ) || fail "$1 holds a value that is not allowed"
  printf '%s' "$v"
}
operator_domain='[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+'
operator_identity="$(operator_setting aroh-operator-identity '^(on|off)$')" || exit 1
operator_fallback="$(operator_setting aroh-operator-passphrase-fallback '^(on|off)$')" || exit 1
operator_token_source="$(operator_setting aroh-operator-token-source '^(google|supabase)$')" || exit 1
operator_provider="$(operator_setting aroh-operator-signin-provider '^(google|azure)$')" || exit 1
operator_admission="$(operator_setting aroh-operator-admission-mode '^(directory|registry)$')" || exit 1
operator_hd="$(operator_setting aroh-operator-google-hd "^$operator_domain\$")" || exit 1
operator_domains="$(operator_setting aroh-operator-staff-domains "^$operator_domain(;$operator_domain)*\$")" || exit 1
operator_domains="${operator_domains//;/,}"
# The passkey sign-in (OPC-PK-2c, task 7294). infra.sh has the same patterns, and
# the Console accepts each value that they accept (operator_mail.py).
operator_label='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
operator_host="$operator_label(\.$operator_label)+"
operator_address="^[a-z0-9_%+-]+(\.[a-z0-9_%+-]+)*@$operator_host\$"
operator_first_admin="$(operator_setting aroh-operator-bootstrap-email "$operator_address" '^[^@]{1,64}@.{1,253}$')" || exit 1
operator_passkey="$(operator_setting aroh-operator-passkey-signin '^(on|off)$')" || exit 1
operator_brand="$(operator_setting aroh-operator-signin-brand-name '^[A-Za-z0-9]([A-Za-z0-9 ._&-]{0,62}[A-Za-z0-9.])?$')" || exit 1
operator_transport="$(operator_setting aroh-operator-mail-transport '^(resend|smtp)$')" || exit 1
operator_mail_from="$(operator_setting aroh-operator-mail-from "$operator_address" '^[^@]{1,64}@.{1,253}$')" || exit 1
operator_smtp_host="$(operator_setting aroh-operator-mail-smtp-host "^(localhost|$operator_host)\$" '^.{1,253}$')" || exit 1
operator_smtp_port="$(operator_setting aroh-operator-mail-smtp-port \
  '^([1-9][0-9]{0,3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5])$')" || exit 1
if [ "$operator_fallback" = on ]; then operator_fallback=1; else operator_fallback=""; fi
if [ "$operator_identity" = on ]; then operator_identity=1; else operator_identity=""; fi
# The passkey sign-in comes first, because it needs no Google part. ⚠️ Read
# operator_passkey_signin.md §13.2 before a flip. With a part missing it stays
# off, and one line names each part and no value. The check of the named sign-in
# below then runs as before, and the staff secret is the door.
operator_mail_key=""
if [ "$operator_passkey" = on ]; then
  # operator_secret ID: load it. HTTP 400, 403 or 404 means that it is missing.
  # Any other answer is a failed read, and not a missing secret. It reads 3 times,
  # and then it stops the render: a release then keeps the live release.
  operator_secret() {
    local http try
    for try in 1 2 3; do
      [ "$try" = 1 ] || sleep 1
      : > "$err_file"
      unset "cache[$1]"
      load "$1" 1
      [ -z "${cache[$1]}" ] || return 0
      http="$(cat "$err_file")"
      case "$http" in 400|403|404) return 0 ;; esac
    done
    fail "Secret Manager gave no clear answer for $prefix-$1 (HTTP ${http:-none}). Run it again."
  }
  operator_lacks=""
  [ "$operator_identity" = 1 ] || operator_lacks="$operator_lacks, the named sign-in on"
  [ "$operator_fallback" = 1 ] || operator_lacks="$operator_lacks, the passphrase fallback on"
  [ "$operator_admission" = registry ] || operator_lacks="$operator_lacks, the admission mode registry"
  [ -n "$operator_brand" ] || operator_lacks="$operator_lacks, the brand name"
  [ -n "$operator_mail_from" ] || operator_lacks="$operator_lacks, the sender address"
  case "$operator_transport" in
    resend)
      operator_secret resend-api-key
      operator_mail_key="${cache[resend-api-key]}"
      [ -n "$operator_mail_key" ] || operator_lacks="$operator_lacks, the secret $prefix-resend-api-key" ;;
    smtp)
      [ -n "$operator_smtp_host" ] || operator_lacks="$operator_lacks, the SMTP host"
      [ -n "$operator_smtp_port" ] || operator_lacks="$operator_lacks, the SMTP port" ;;
    *) operator_lacks="$operator_lacks, the mail transport" ;;
  esac
  # The Console refuses a shorter one (CODE_SECRET_MIN_CHARS).
  operator_secret operator-code-secret
  [ "${#cache[operator-code-secret]}" -ge 32 ] || operator_lacks="$operator_lacks, the secret $prefix-operator-code-secret with 32 characters or more"
  if [ -n "$operator_lacks" ]; then
    operator_passkey=""
    operator_mail_key=""
    note "!! aroh-operator-passkey-signin is on, but it needs: ${operator_lacks#, }. The passkey sign-in stays off."
  elif [ -z "$operator_first_admin" ]; then
    note "the passkey sign-in is on with no first admin: nobody can start an empty staff list"
  fi
else
  operator_passkey=""
fi
# The lock-out fence, for a metadata key that a person wrote by hand. With a
# part missing, the named sign-in admits nobody. So it stays off, and the staff
# secret opens the console as before. OPC-ID-8 (task 6978) changes this check.
if [ "$operator_identity" = 1 ] && [ "$operator_passkey" != on ]; then
  if [ "$operator_token_source" != google ] || [ "$operator_provider" != google ] \
     || [ -z "$operator_hd" ] || [ -z "$operator_domains" ] || [ "$operator_fallback" != 1 ]; then
    operator_identity=""
    note "!! aroh-operator-identity is on, but a part is missing (token source and provider google, Google domain, staff domains, passphrase fallback on). The named sign-in stays off."
  else
    # A secret that cannot be read renders blank, and the Google button goes
    # away. The staff secret still works, because the fallback is on.
    load operator-google-id 1
    load operator-google-secret 1
    if [ -z "${cache[operator-google-id]}" ] || [ -z "${cache[operator-google-secret]}" ]; then
      note "!! the named sign-in is on, but $prefix-operator-google-id or $prefix-operator-google-secret is not readable. The Google button is gone until a render reads both."
    fi
  fi
fi
# The ticket of the operator door (OPC-ID-6, task 6975). A missing key is off.
# The gateway and the operator console get the same word.
operator_ticket="$(operator_setting aroh-operator-ticket '^(off|report|require)$')" || exit 1
[ -n "$operator_ticket" ] || operator_ticket=off
# The role super_admin (OPC-ID-9a, task 7017). A missing key is off. A key that
# a person wrote by hand stays off without the named sign-in, and beside the
# staff secret: off is the safe side, because an admin then administers the staff.
operator_super_admin="$(operator_setting aroh-operator-super-admin '^(on|off)$')" || exit 1
if [ "$operator_super_admin" != on ]; then
  operator_super_admin=""
elif [ "$operator_identity" = 1 ] && [ "$operator_fallback" != 1 ]; then
  operator_super_admin=1
else
  operator_super_admin=""
  note "!! aroh-operator-super-admin is on, but it needs the named sign-in on and the passphrase fallback off. It stays off."
fi
# Which staff person sees which customer (OPC-ID-9b, task 7018). A missing key is
# off. The value goes through as it is: it binds only a named person whose row
# says `assigned`. So to drop a value here would OPEN customers. infra.sh refuses
# `enforce` in an unsafe config.
operator_customer_scope="$(operator_setting aroh-operator-customer-scope '^(off|report|enforce)$')" || exit 1
[ "$operator_customer_scope" != off ] || operator_customer_scope=""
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
# read there. The key aroh-demo-prod-boxwide (below) sets DEMO_ON, which no
# template line reads now: the artifact registry and the calendar events are
# on for every org (task 6359).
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
# DEMO_ON: true on the test path, and on the production path only when a
# SECOND key, aroh-demo-prod-boxwide, is exactly `on`. The key is read only
# inside the open production path. infra.sh never writes it. Since task 6359
# no template line reads DEMO_ON: the artifact registry and the calendar
# events are on for every org of every box.
demo_on=false
if [ "$demo_where" = test ]; then
  demo_on=true
elif [ "$demo_where" = prod ]; then
  boxwide="$(md_key instance/attributes/aroh-demo-prod-boxwide && printf x)" || exit 1
  boxwide="${boxwide%x}"
  if [ "$boxwide" = on ]; then
    demo_on=true
    note "aroh-demo-prod-boxwide is on: DEMO_ON is true"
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
operator_org_aliases="$(org_aliases aroh-operator-org-aliases)" || exit 1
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
# The chat summaries of production (task 6439, Ishaan 2026-12-22, D270): ON
# only for the org ids that the metadata key aroh-chat-summary-orgs names.
# infra.sh always writes the key, and `none` or no key is OFF. org_ids
# refuses "*", so this path never turns the summaries on for every org. The
# summary job spends the AI credits of each listed org with no request of a
# member. 🔴 OWNER ONLY: an org goes on the list only after a named approver
# on task 6305. The demo AI org of the test path above joins the list once,
# so the demo path renders as before.
chat_summary_orgs="$(org_ids aroh-chat-summary-orgs)" || exit 1
chat_summary_orgs="$(with_org "$chat_summary_orgs" "$demo_ai_orgs")"
[ -z "$chat_summary_orgs" ] || note "the chat summaries are on for: $chat_summary_orgs"
# Team chats off for one org (task 6472): the org ids of the metadata key
# aroh-team-chats-off-orgs. The parity overlay writes TEAM_CHATS_ORGS=*, and
# this list wins over it (team_channels/flags.py). A flip on the box is lost
# at each render, so the metadata holds the list. A bad entry or an unclear
# answer stops the render, so it never opens a closed org by accident.
team_chats_off_orgs="$(org_ids aroh-team-chats-off-orgs)" || exit 1
# The Business Central kind of the local connector (task 6632): ON only for
# the org ids of the metadata key aroh-bc-connector-orgs. `none` or no key is
# OFF. org_ids refuses "*", so this path never opens the kind for every org.
bc_connector_orgs="$(org_ids aroh-bc-connector-orgs)" || exit 1
# Sign-up is or was on (task 6336). Three sources say so: the key, the marker
# and the tenant database (signup_db above). The database outlives a rebuilt
# VM, and a `yes` there writes the marker again. The marker stays when sign-up
# goes off, because the sign-up orgs stay. Only a person removes it, after
# removing those orgs. A new VM has no $AROH_ETC yet (the render makes it).
signup_marker="$AROH_ETC/signup-was-on"
if { [ "$signup_key" = true ] || [ "$signup_db" = yes ]; } && [ ! -e "$signup_marker" ]; then
  install -d -m 0755 "$AROH_ETC"
  ( umask 022; : > "$signup_marker" )
fi
signup_seen=false
if [ "$signup_key" = true ] || [ -e "$signup_marker" ] || [ "$signup_db" != no ]; then signup_seen=true; fi
# The org key fails CLOSED once sign-up has been on (task 6336, review P0 of
# PR #4614). The Router bills every org of the box to the Console org of the
# org key (Dewin). So on a boot where the deployment arm is not proven, the
# render blanks the org key and turns the Router hop off. A database that
# cannot answer counts as "has been on". Every org, Dewin too, then gets no AI
# until a good step 5b renders again. The file $AROH_RUN/cc-org-key for
# cc_key.sh is written above, so step 5b still runs.
if [ "$signup_seen" = true ] && [ "${cc_router_depl:-false}" != true ]; then
  cache[cc-org-key]=""
  router_serving=false
  note "sign-up is or was on, and the deployment arm is not proven on this boot: the org key is not rendered and the Router hop is off, so no org gets AI"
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
  [MICROSOFT_VERIFIED_DOMAIN]="$ms_verified"
  [EMAIL_OTP_FROM]="no-reply@$base"
  [ACB_ENV]="$env_name"
  [EMAIL_GMAIL_CONNECT]="$gmail_connect"
  [EMAIL_GMAIL_CONNECT_MEMBERS]="$gmail_members"
  [EMAIL_SYNC_ENABLED]="$email_sync"
  [SELF_SERVE_SIGNUP]="$self_signup"
  [SIGNIN_LANDING]="${signin_landing:-false}"
  [ROUTER_SERVING_ENABLED]="$router_serving"
  [CC_DEPLOYMENT_KEY]="${cc_depl_key:-}"
  [CC_ROUTER_USES_DEPLOYMENT_KEY]="${cc_router_depl:-false}"
  [CRM_ENABLED]="$crm_enabled"
  [CRM_ORGS]="$crm_orgs"
  [KNOWLEDGE_ENABLED]="$knowledge_enabled"
  [KNOWLEDGE_ORGS]="$knowledge_orgs"
  [OPERATOR_ORG_ALIASES]="$operator_org_aliases"
  [DEMO_ORGS]="$demo_org"
  [DEMO_ON]="$demo_on"
  [DEMO_AI_ON]="$demo_ai_on"
  [DEMO_AI_ORGS]="$demo_ai_orgs"
  [CHAT_SUMMARY_ORGS]="$chat_summary_orgs"
  [TEAM_CHATS_OFF_ORGS]="$team_chats_off_orgs"
  [BC_CONNECTOR_ORGS]="$bc_connector_orgs"
  [SEAT_WAITING_ORGS]="${seat_waiting_orgs:-}"
  [OPERATOR_USAGE]="${operator_usage:-}"
  [OPERATOR_CLEAN_START]="${operator_clean_start:-}"
  [CUSTOMER_CONSOLE_STARTER_CREDITS]="${start_credits:-}"
  [CUSTOMER_CONSOLE_TRIAL_ENDS_ON]="${trial_ends_on:-}"
  [CREDIT_LIMIT]="${credit_limit:-}"
  [CREDIT_CONTACT]="${credit_contact:-}"
  [OPERATOR_IDENTITY_ENABLED]="${operator_identity:-}"
  [OPERATOR_PASSPHRASE_FALLBACK]="${operator_fallback:-}"
  [OPERATOR_TOKEN_SOURCE]="${operator_token_source:-}"
  [OPERATOR_SIGNIN_PROVIDER]="${operator_provider:-}"
  [OPERATOR_ADMISSION_MODE]="${operator_admission:-}"
  [OPERATOR_GOOGLE_HD]="${operator_hd:-}"
  [OPERATOR_STAFF_DOMAINS]="${operator_domains:-}"
  [OPERATOR_BOOTSTRAP_EMAIL]="${operator_first_admin:-}"
  [OPERATOR_PASSKEY_SIGNIN]="${operator_passkey:-}"
  [OPERATOR_SIGNIN_BRAND_NAME]="${operator_brand:-}"
  [OPERATOR_MAIL_TRANSPORT]="${operator_transport:-}"
  [OPERATOR_MAIL_FROM]="${operator_mail_from:-}"
  [OPERATOR_MAIL_SMTP_HOST]="${operator_smtp_host:-}"
  [OPERATOR_MAIL_SMTP_PORT]="${operator_smtp_port:-}"
  [OPERATOR_MAIL_RESEND_KEY]="${operator_mail_key:-}"
  [OPERATOR_SUPER_ADMIN]="${operator_super_admin:-}"
  [OPERATOR_CUSTOMER_SCOPE]="${operator_customer_scope:-}"
  [OPERATOR_TICKET]="${operator_ticket:-off}"
  [VERTEX_PROJECT]="$vertex_project"
  [VERTEX_LOCATION]="$vertex_location"
  [GITHUB_APP_ENABLED]="${gh_enabled:-false}"
  [GITHUB_APP_ORGS]="${gh_orgs:-}"
  [GITHUB_APP_KEY_PATH]="${gh_key_path:-}"
  [AGENT_ACCESS_ON]="${agent_access_on:-false}"
  [LINK_DOWNLOAD_ON]="${link_download:-false}"
  [WA_GROUP_TRIAL_SECRET]="${wa_secret:-}"
  [STREET_MAP_PATH]="$AROH_STREET_MAP"
  [MAPS_ROUTE_ORGS]="${maps_route_orgs:-}"
  [WEB_PUSH]="${web_push:-false}"
  [VAPID_PRIVATE_KEY]="${vapid_private:-}"
  [VAPID_PUBLIC_KEY]="${vapid_public:-}"
  [VAPID_SUBJECT]="${vapid_subject:-}"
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
  agent_access_gate "$out" "$target"
  wa_door_gate "$out"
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

# wa_door_gate OUT: the secret of the WhatsApp link service (AROH-WA, task
# 6398) stays in OUT only when OUT, with each overlay merged, opens an org in
# both TEAM_CHATS_CONNECT_ORGS and TEAM_CHATS_ORGS (`*` or an org id, lib.sh
# opens_an_org). Else the line goes empty. A
# gateway that holds the secret with a closed flag answers a SIGNED 404, and
# the service then lets WhatsApp forget the message for good. With no secret,
# the gateway answers a plain 404, and the service holds each message. The
# parity guard below can hold back the overlay that opens the flags.
wa_door_gate() {
  local out="$1"
  grep -q '^WA_GROUP_TRIAL_SECRET=.' "$out" || return 0
  if opens_an_org "$(val TEAM_CHATS_CONNECT_ORGS "$out")" && opens_an_org "$(val TEAM_CHATS_ORGS "$out")"; then return 0; fi
  awk 'index($0, "WA_GROUP_TRIAL_SECRET=") == 1 { print "WA_GROUP_TRIAL_SECRET="; next } { print }' "$out" > "$out.n"
  mv "$out.n" "$out"
  note "!! the env opens no connect flag of Team chats: the secret of the WhatsApp link service is not rendered, and the service holds each message"
}

# agent_access_gate OUT TARGET: unless aroh-agent-access is `on`, AGENT_ACCESS_ORGS
# goes empty in the env of the gateway and of the edge, after each overlay. It
# touches no other line and no other file. An empty list opens no org
# (agent_oauth.org_allowed). A file with no such line gets the empty one too.
agent_access_gate() {
  local out="$1"
  [ "${agent_access:-}" != on ] || return 0
  case "$2" in "$APP/.env"|"$APP/apps/services/agent_edge/.env") ;; *) return 0 ;; esac
  awk 'index($0, "AGENT_ACCESS_ORGS=") != 1 { print } END { print "AGENT_ACCESS_ORGS=" }' "$out" > "$out.n"
  mv "$out.n" "$out"
}

# The parity guard (task 6346, review P1). The overlays open paid AI paths for
# every org of the box. While the Router hop presents the org key of Dewin,
# the Console bills Dewin for each org (router_credential() returns the org
# key first). So no overlay is merged until this render presents the
# deployment key. deploy.sh step 5b renders again after it proves the arm.
# The overlay of the edge waits too, so the two services never differ.
if [ "${cc_router_depl:-false}" != true ] && [ -n "${parity_overlays[*]+x}${parity_wb[*]+x}" ]; then
  parity_overlays=()
  parity_wb=()
  parity_edge=()
  note "the parity overlays wait for the deployment arm: no overlay this render (deploy.sh step 5b)"
fi
render "$GCP_DIR/env/app.env.template" "$APP/.env" ${parity_overlays[@]+"${parity_overlays[@]}"}
render "$GCP_DIR/env/customer_console.env.template" "$APP/apps/services/customer_console/.env"
render "$GCP_DIR/env/workbench.env.local.template" "$APP/workbench/control_plane/.env.local" ${parity_wb[@]+"${parity_wb[@]}"}
render "$GCP_DIR/env/operator_console.env.local.template" "$APP/workbench/operator_console/.env.local"
# The MCP edge (AROH-7b, task 4927). systemd reads this file as root, and the
# edge, a DynamicUser, cannot open it.
render "$GCP_DIR/env/agent_edge.env.template" "$APP/apps/services/agent_edge/.env" ${parity_edge[@]+"${parity_edge[@]}"}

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
