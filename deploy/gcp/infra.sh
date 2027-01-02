#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The Google Cloud resources of the Aroh test stack (AROH-2, task 4239).
#
# Run it on the operator's machine (aroh-dev-1 or a laptop), as a person who
# has signed gcloud in. It never runs on the VM.
#
#   bash deploy/gcp/infra.sh plan          print each gcloud command, run none
#   bash deploy/gcp/infra.sh check         test that gcloud can act here
#   bash deploy/gcp/infra.sh apply         make the subnet, the rules and the service account
#   bash deploy/gcp/infra.sh apply --with-iap-ssh   also open TCP 22 from IAP
#   bash deploy/gcp/infra.sh secrets       make each missing secret (no value printed)
#   bash deploy/gcp/infra.sh github-app [replace]  put the GitHub App of this stack from
#                                          the drop folder into six secrets (GITHUB_APP.md).
#                                          `replace` writes over other values (rotation)
#   bash deploy/gcp/infra.sh dbuser        make the Cloud SQL user acb with its secret password
#   bash deploy/gcp/infra.sh vm            make the VM. It deploys at its first boot
#   bash deploy/gcp/infra.sh redeploy REF  point the VM at REF, then reset it (downtime)
#   bash deploy/gcp/infra.sh release REF   build REF beside the live release, then
#                                          switch, with NO VM restart (AROH-REL, RELEASE.md)
#   bash deploy/gcp/infra.sh rollback      switch back to the previous release
#   bash deploy/gcp/infra.sh status        read the VM, the rules and the secrets
#   bash deploy/gcp/infra.sh logs SINCE [UNIT]  the allow-listed events of a unit
#                                          (default acb-gateway), SINCE like 6h
#   bash deploy/gcp/infra.sh sql TEMPLATE  one fixed read-only query
#                                          (agent_run_timings, agent_run_summary)
#   bash deploy/gcp/infra.sh report NAME   one fixed read-only report, counts and org ids
#                                          only (signin_landing, task 6733)
#   bash deploy/gcp/infra.sh restart UNIT  restart one live acb-* unit, then wait for its health
#   bash deploy/gcp/infra.sh flags         the flag NAMES of the app .env and the fixed Console settings, on or off (never a value)
#   bash deploy/gcp/infra.sh psc           make the PSC endpoint of the Cloud SQL instance
#   bash deploy/gcp/infra.sh configure [REF]  write the metadata of a VM that exists, attach
#                                          its static IP. It never starts the VM. On
#                                          production, REF (default main) is pinned to its SHA.
#   bash deploy/gcp/infra.sh credit-contact  read the address for more credits from stdin,
#                                          and put it on the VM. It prints no address.
#
# PRODUCTION (AROH-7, task 4257): put AROH_CONF=gcp.prod.conf before each
# command. It then acts in the project aroh-prod, on aroh-prod-1 (README.md §12).
#
# What it makes, each with the name aroh-* and the label app=aroh:
#   1. the subnet aroh-test, 10.40.48.0/20, in aroh-vpc (docs/gcp_aroh.md §3),
#   2. the firewall rule for TCP 80 and 443 to the tag aroh-app,
#   3. the service account sa-aroh-app-test, with NO role,
#   4. the VM aroh-app-test, with the startup script deploy/gcp/startup.sh,
#   5. (dbuser) the Cloud SQL user acb on aroh-sql-test, and nothing more there.
#
# What it NEVER does:
#   - give a role to anybody. The admin gives the roles (README.md §3).
#   - make a key file. The organization blocks them, and the VM needs none.
#   - change the Cloud SQL instance. AROH-1 (task 4238) owns aroh-sql-test.
#     dbuser makes or updates one user, acb, and touches nothing else there.
#   - touch DNS, Hostinger, Supabase or Metorite production.
#   - print a secret value.
#
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say()  { printf '\n==> %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
fail() { printf '\n!! %s\n' "$*" >&2; exit 1; }

# The settings: gcp.conf (the test stack) by default, or gcp.prod.conf
# (production, project aroh-prod, AROH-7) with AROH_CONF=gcp.prod.conf.
# No other file name: the settings come from the repo, never from a path.
conf="${AROH_CONF:-gcp.conf}"
case "$conf" in gcp.conf|gcp.prod.conf) ;; *) fail "AROH_CONF must be gcp.conf or gcp.prod.conf" ;; esac
# Every setting comes from the file, never from the operator's shell: an
# exported AROH_DEMO_EMAIL, for one, must not reach production's metadata
# and then EXECUTIVE_EMAILS. So each inherited AROH_* name goes, except AROH_CONF.
# AROH_RELEASE_VIA stays too: it picks the channel, and it holds no value of
# the stack (task 6362). The check below allows only ssh or metadata.
for v in $(compgen -v AROH_); do case "$v" in AROH_CONF|AROH_RELEASE_VIA) ;; *) unset "$v" ;; esac; done
# shellcheck source=deploy/gcp/gcp.conf
. "$here/$conf"
# Optional settings. gcp.prod.conf sets them, and gcp.conf leaves them out.
AROH_SQL_ADDRESS_PREFIX="${AROH_SQL_ADDRESS_PREFIX:-10.41.}"
# How `release` and `rollback` reach the VM (task 6362): ssh (IAP SSH, needs
# the OS Login role on an OS Login VM) or metadata (aroh-ops-agent.sh,
# needs only project rights). gcp.prod.conf sets metadata.
AROH_RELEASE_VIA="${AROH_RELEASE_VIA:-ssh}"
case "$AROH_RELEASE_VIA" in ssh|metadata) ;; *) fail "AROH_RELEASE_VIA must be ssh or metadata" ;; esac
AROH_SQL_PSC_ADDRESS="${AROH_SQL_PSC_ADDRESS:-}"
AROH_STATIC_IP_NAME="${AROH_STATIC_IP_NAME:-}"
AROH_BASE_HOST="${AROH_BASE_HOST:-}"
AROH_DEMO_EMAIL="${AROH_DEMO_EMAIL:-}"
AROH_SEED="${AROH_SEED:-}"
AROH_DEPLOYMENT_LABEL="${AROH_DEPLOYMENT_LABEL:-}"
AROH_EMAIL_OTP="${AROH_EMAIL_OTP:-}"
# The Microsoft verified-domain check (task 6349): `on` renders
# AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN=true. Arm it only after the Entra
# app emits the optional claim xms_edov (README.md §5d).
AROH_MICROSOFT_VERIFIED_DOMAIN="${AROH_MICROSOFT_VERIFIED_DOMAIN:-}"
# The AI Router hop (task 5952): `on` renders ROUTER_SERVING_ENABLED=true.
AROH_ROUTER_SERVING="${AROH_ROUTER_SERVING:-}"
# Metorite parity (task 6346): `on` merges deploy/gcp/parity/metorite_flags.env
# into the gateway env. AROH_DECIDE `on` merges parity/decide.env (Jev).
AROH_METORITE_PARITY="${AROH_METORITE_PARITY:-}"
AROH_DECIDE="${AROH_DECIDE:-}"
# Agent access (task 7195): `on` opens it, and `off` empties AGENT_ACCESS_ORGS
# in the gateway env and in the edge env. Unset means that it never opened:
# the gateway switch is off too (README.md §7a). Ishaan approves each flip.
AROH_AGENT_ACCESS="${AROH_AGENT_ACCESS:-}"
# The WhatsApp link service (task 6398): `on` builds and runs it on the VM,
# and renders its secret into the gateway env (deploy/gcp/wa_link.sh).
AROH_WA_LINK="${AROH_WA_LINK:-}"
# Web push and the calendar reminders (task 7123): `on` makes the key pair on
# the VM and turns both on (deploy/gcp/web_push.sh).
AROH_WEB_PUSH="${AROH_WEB_PUSH:-}"
# The Outlook connect (task 6209): `on` renders the two outlook-oauth-* secrets.
AROH_OUTLOOK_CONNECT="${AROH_OUTLOOK_CONNECT:-}"
# Public self-serve signup (task 6336): `on` renders SELF_SERVE_SIGNUP_ENABLED=true
# for the workbench and the gateway.
AROH_SELF_SIGNUP="${AROH_SELF_SIGNUP:-}"
# The sign-in landing (task 6733): `on` renders SIGNIN_LANDING_ENABLED as true
# for the workbench and the gateway. Unset is off.
AROH_SIGNIN_LANDING="${AROH_SIGNIN_LANDING:-}"
# The waiting card for a member with no free seat (task 6956): `on` renders
# SEAT_WAITING_ORGS=*, for every org, because the landing covers the whole box.
AROH_SEAT_WAITING="${AROH_SEAT_WAITING:-}"
# The Usage pages of the operator console (USG-1, task 7034): on or off. `on`
# renders OPERATOR_USAGE=1 for the Customer Console. Ishaan approves each flip.
AROH_OPERATOR_USAGE="${AROH_OPERATOR_USAGE:-}"
# The clean start of customers (OPC-8, task 7048): on or off. `on` renders
# OPERATOR_CLEAN_START=1 for the Customer Console. Ishaan approves each flip.
AROH_OPERATOR_CLEAN_START="${AROH_OPERATOR_CLEAN_START:-}"
# How a new company starts (OPC-9, task 7055): the free credits, and the last
# day of the trial such as 2027-03-31. Blank or `none` keeps the normal start.
# This is a money setting. Ishaan approves each value.
AROH_START_CREDITS="${AROH_START_CREDITS:-}"
AROH_TRIAL_ENDS_ON="${AROH_TRIAL_ENDS_ON:-}"
# The credit limit (task 7139): on or off. `on` stops AI at the last credit of a
# company, and it charges a stopped answer by an estimate. It needs a contact
# address on the VM first (`infra.sh credit-contact`). A NEW VM needs it too, or
# its first boot stops at the render. The address is never in a
# file, because this repository is public.
# This is a money setting. Ishaan approves each flip.
AROH_CREDIT_LIMIT="${AROH_CREDIT_LIMIT:-}"
# The named sign-in of the operator console (OPC-ID-1, task 6968). Each one
# renders into the env of the Customer Console, of the console app, or of both,
# so a release keeps it. Unset is the behaviour of today: the staff secret.
#   IDENTITY             on = OPERATOR_IDENTITY_ENABLED=1. The LAST step of the flip.
#   PASSPHRASE_FALLBACK  on = the staff secret stays a second door. `on` comes first.
#   TOKEN_SOURCE         google or supabase. One key feeds both env files.
#   SIGNIN_PROVIDER      google or azure. One key feeds both env files.
#   ADMISSION_MODE       directory (the default of the Console) or registry.
#   GOOGLE_HD            the Workspace domain, one domain.
#   STAFF_DOMAINS        the email domains, separated by ";".
#   BOOTSTRAP_EMAIL      the first admin, while the staff list is empty.
AROH_OPERATOR_IDENTITY="${AROH_OPERATOR_IDENTITY:-}"
AROH_OPERATOR_PASSPHRASE_FALLBACK="${AROH_OPERATOR_PASSPHRASE_FALLBACK:-}"
AROH_OPERATOR_TOKEN_SOURCE="${AROH_OPERATOR_TOKEN_SOURCE:-}"
AROH_OPERATOR_SIGNIN_PROVIDER="${AROH_OPERATOR_SIGNIN_PROVIDER:-}"
AROH_OPERATOR_ADMISSION_MODE="${AROH_OPERATOR_ADMISSION_MODE:-}"
AROH_OPERATOR_GOOGLE_HD="${AROH_OPERATOR_GOOGLE_HD:-}"
AROH_OPERATOR_STAFF_DOMAINS="${AROH_OPERATOR_STAFF_DOMAINS:-}"
AROH_OPERATOR_BOOTSTRAP_EMAIL="${AROH_OPERATOR_BOOTSTRAP_EMAIL:-}"
# The sign-in with a code by mail and a passkey (OPC-PK-2c, task 7294).
# ⚠️ Do not turn it on before you read operator_passkey_signin.md §13.2. Each
# flip needs a yes of the owner.
#   PASSKEY_SIGNIN       on or off. `on` needs IDENTITY and PASSPHRASE_FALLBACK on,
#                        ADMISSION_MODE=registry, and the mail values below.
#   SIGNIN_BRAND_NAME    the name that the passkey prompt and the mail show.
#   MAIL_TRANSPORT       resend (the key is the secret resend-api-key) or smtp.
#   MAIL_FROM            one sender address, in lower case.
#   MAIL_SMTP_HOST, MAIL_SMTP_PORT   the relay, for smtp only.
# The way back is two words: set PASSKEY_SIGNIN and IDENTITY to off, and release.
AROH_OPERATOR_PASSKEY_SIGNIN="${AROH_OPERATOR_PASSKEY_SIGNIN:-}"
AROH_OPERATOR_SIGNIN_BRAND_NAME="${AROH_OPERATOR_SIGNIN_BRAND_NAME:-}"
AROH_OPERATOR_MAIL_TRANSPORT="${AROH_OPERATOR_MAIL_TRANSPORT:-}"
AROH_OPERATOR_MAIL_FROM="${AROH_OPERATOR_MAIL_FROM:-}"
AROH_OPERATOR_MAIL_SMTP_HOST="${AROH_OPERATOR_MAIL_SMTP_HOST:-}"
AROH_OPERATOR_MAIL_SMTP_PORT="${AROH_OPERATOR_MAIL_SMTP_PORT:-}"
# The role super_admin of the operator console (OPC-ID-9a, task 7017): on or
# off. `on` renders OPERATOR_SUPER_ADMIN=1 for the Customer Console. Then only a
# super admin changes the staff list. Ishaan approves each flip.
AROH_OPERATOR_SUPER_ADMIN="${AROH_OPERATOR_SUPER_ADMIN:-}"
# Which staff person sees which customer (OPC-ID-9b, task 7018): off, report or
# enforce. `report` changes no answer, and the Console logs ids. ⚠️ No `enforce`
# before OPC-ID-9c is live: six routes of the console app reach the tenant first.
# Ishaan approves each flip.
AROH_OPERATOR_CUSTOMER_SCOPE="${AROH_OPERATOR_CUSTOMER_SCOPE:-}"
# The ticket of the gateway operator door (OPC-ID-6, task 6975): off, report or
# require. One value goes to the gateway and to the operator console. A value
# other than off also gives the box key the capability door_redeem (cc_key.sh).
# Ishaan approves each flip (task 6976). Set report first.
AROH_OPERATOR_TICKET="${AROH_OPERATOR_TICKET:-}"
# The deployment-key arm (task 5999): `on` lets deploy.sh step 5b mint the box
# key and arm it. AROH_CC_ARM_ORG is the tenant org of the org key (Dewin).
AROH_CC_DEPLOYMENT_KEY="${AROH_CC_DEPLOYMENT_KEY:-}"
AROH_CC_ARM_ORG="${AROH_CC_ARM_ORG:-}"
# The members who may connect Gmail (task 5935), separated by ";".
AROH_GMAIL_CONNECT_MEMBERS="${AROH_GMAIL_CONNECT_MEMBERS:-}"
# Who may connect Gmail (task 6336): `members` (the default) means only the
# list above. `all` means every member of every org, with no list.
AROH_GMAIL_CONNECT="${AROH_GMAIL_CONNECT:-}"
# The organizations that may reach CRM and Knowledge (task 5936), as org ids
# separated by ";". Never "*": one box can serve more than one customer.
AROH_CRM_ORGS="${AROH_CRM_ORGS:-}"
AROH_KNOWLEDGE_ORGS="${AROH_KNOWLEDGE_ORGS:-}"
# The organizations whose private chats get a summary (task 6439), as org ids
# separated by ";". Never "*". The summary job spends the AI credits of each
# org with no request of a member, so an org goes here only after a named
# approver on task 6305.
AROH_CHAT_SUMMARY_ORGS="${AROH_CHAT_SUMMARY_ORGS:-}"
# The organizations that support took off Team chats (task 6472), as org ids
# separated by ";". The list closes, so a missing entry opens an org again.
AROH_TEAM_CHATS_OFF_ORGS="${AROH_TEAM_CHATS_OFF_ORGS:-}"
# The organizations that may pair a Business Central connector (task 6632), as
# tenant org ids separated by ";". Never "*": each org needs its own yes.
AROH_BC_CONNECTOR_ORGS="${AROH_BC_CONNECTOR_ORGS:-}"
# The GitHub App (task 6868): `on` renders GITHUB_APP_ENABLED=true, when the six
# secrets github-app-* are ready. The orgs are org ids separated by ";", `none`,
# or exactly `all` for every org. Never "*". GITHUB_APP.md.
AROH_GITHUB_APP="${AROH_GITHUB_APP:-}"
AROH_GITHUB_APP_ORGS="${AROH_GITHUB_APP_ORGS:-}"
# The Console slug of an org whose tenant slug differs, as slug=orgid entries
# separated by ";" (task 6417). The operator member doors find the tenant org
# by it. Empty: each Console slug must equal its tenant slug, as on Metorite.
AROH_OPERATOR_ORG_ALIASES="${AROH_OPERATOR_ORG_ALIASES:-}"
[[ "$AROH_SQL_ADDRESS_PREFIX" =~ ^10\.[0-9]{1,3}\.$ ]] || fail "AROH_SQL_ADDRESS_PREFIX must look like 10.41."
case "$AROH_SEED" in ""|demo|none) ;; *) fail "AROH_SEED must be demo or none" ;; esac
case "$AROH_EMAIL_OTP" in ""|on|off) ;; *) fail "AROH_EMAIL_OTP must be on or off" ;; esac
case "$AROH_MICROSOFT_VERIFIED_DOMAIN" in ""|on|off) ;; *) fail "AROH_MICROSOFT_VERIFIED_DOMAIN must be on or off" ;; esac
case "$AROH_ROUTER_SERVING" in ""|on|off) ;; *) fail "AROH_ROUTER_SERVING must be on or off" ;; esac
case "$AROH_METORITE_PARITY" in ""|on|off) ;; *) fail "AROH_METORITE_PARITY must be on or off" ;; esac
case "$AROH_DECIDE" in ""|on|off) ;; *) fail "AROH_DECIDE must be on or off" ;; esac
case "$AROH_AGENT_ACCESS" in ""|on|off) ;; *) fail "AROH_AGENT_ACCESS must be on or off" ;; esac
case "$AROH_WA_LINK" in ""|on|off) ;; *) fail "AROH_WA_LINK must be on or off" ;; esac
case "$AROH_WEB_PUSH" in ""|on|off) ;; *) fail "AROH_WEB_PUSH must be on or off" ;; esac
# Only the parity overlay opens TEAM_CHATS_CONNECT_ORGS on Aroh. With the
# link on and the flag closed, the render writes no secret, and the service
# holds each message (render_env.sh wa_door_gate). So refuse that pair here.
[ "$AROH_WA_LINK" != on ] || [ "$AROH_METORITE_PARITY" = on ] \
  || fail "AROH_WA_LINK=on needs AROH_METORITE_PARITY=on: only the parity overlay opens TEAM_CHATS_CONNECT_ORGS"
case "$AROH_OUTLOOK_CONNECT" in ""|on|off) ;; *) fail "AROH_OUTLOOK_CONNECT must be on or off" ;; esac
case "$AROH_GITHUB_APP" in ""|on|off) ;; *) fail "AROH_GITHUB_APP must be on or off" ;; esac
case "$AROH_SELF_SIGNUP" in ""|on|off) ;; *) fail "AROH_SELF_SIGNUP must be on or off" ;; esac
case "$AROH_SIGNIN_LANDING" in ""|on|off) ;; *) fail "AROH_SIGNIN_LANDING must be on or off" ;; esac
case "$AROH_OPERATOR_USAGE" in ""|on|off) ;; *) fail "AROH_OPERATOR_USAGE must be on or off" ;; esac
case "$AROH_OPERATOR_CLEAN_START" in ""|on|off) ;; *) fail "AROH_OPERATOR_CLEAN_START must be on or off" ;; esac
[[ "$AROH_START_CREDITS" =~ ^(none|[1-9][0-9]{0,4})?$ ]] || fail "AROH_START_CREDITS must be a whole number from 1 to 99999, or none"
[[ "$AROH_TRIAL_ENDS_ON" =~ ^(none|20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01]))?$ ]] || fail "AROH_TRIAL_ENDS_ON must be a date such as 2027-03-31, or none"
case "$AROH_CREDIT_LIMIT" in ""|on|off) ;; *) fail "AROH_CREDIT_LIMIT must be on or off" ;; esac
# The customers of a person. The staff secret names nobody and has all customers.
case "$AROH_OPERATOR_CUSTOMER_SCOPE" in ""|off|report|enforce) ;; *) fail "AROH_OPERATOR_CUSTOMER_SCOPE must be off, report or enforce" ;; esac
if [ "$AROH_OPERATOR_CUSTOMER_SCOPE" = enforce ]; then
  if [ "$AROH_OPERATOR_IDENTITY" != on ] || [ "$AROH_OPERATOR_PASSPHRASE_FALLBACK" = on ]; then
    fail "AROH_OPERATOR_CUSTOMER_SCOPE=enforce needs AROH_OPERATOR_IDENTITY=on and AROH_OPERATOR_PASSPHRASE_FALLBACK=off"
  fi
fi
case "$AROH_SEAT_WAITING" in ""|on|off) ;; *) fail "AROH_SEAT_WAITING must be on or off" ;; esac
# Never the landing alone (signin_and_joining.md §4.8). A member with no free
# seat would read "Ask your admin for an invite", which is the wrong cause.
[ "$AROH_SIGNIN_LANDING" != on ] || [ "$AROH_SEAT_WAITING" = on ] \
  || fail "AROH_SIGNIN_LANDING=on needs AROH_SEAT_WAITING=on: a member with no free seat must see the waiting card"
case "$AROH_CC_DEPLOYMENT_KEY" in ""|on|off) ;; *) fail "AROH_CC_DEPLOYMENT_KEY must be on or off" ;; esac
case "$AROH_OPERATOR_TICKET" in
  ""|off) ;;
  report|require) [ "$AROH_CC_DEPLOYMENT_KEY" = on ] \
    || fail "AROH_OPERATOR_TICKET=$AROH_OPERATOR_TICKET needs AROH_CC_DEPLOYMENT_KEY=on: the gateway checks a ticket with that key" ;;
  *) fail "AROH_OPERATOR_TICKET must be off, report or require" ;;
esac
case "$AROH_GMAIL_CONNECT" in ""|members|all) ;; *) fail "AROH_GMAIL_CONNECT must be members or all" ;; esac
[ -z "$AROH_CC_ARM_ORG" ] || [[ "$AROH_CC_ARM_ORG" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
  || fail "AROH_CC_ARM_ORG is not an org id"
AROH_ACB_ENV="${AROH_ACB_ENV:-}"
AROH_ORG_NAME="${AROH_ORG_NAME:-}"
AROH_ORG_DOMAIN="${AROH_ORG_DOMAIN:-}"
AROH_ORG_ADMINS="${AROH_ORG_ADMINS:-}"
# The OWNER of the Kaveri demo on production (AROH-DEMO S11, task 6309).
# Empty: no key is written, and step 8e refuses the production demo.
AROH_DEMO_PROD_OWNER="${AROH_DEMO_PROD_OWNER:-}"
[ -z "$AROH_DEMO_PROD_OWNER" ] || [[ "$AROH_DEMO_PROD_OWNER" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] \
  || fail "AROH_DEMO_PROD_OWNER is not an address"
case "$AROH_ACB_ENV" in ""|staging|prod) ;; *) fail "AROH_ACB_ENV must be staging or prod" ;; esac
# A metadata value may hold no comma: gcloud --metadata splits on it. A list
# of admins uses ";" (lib.sh org_admins).
for v in "$AROH_ORG_NAME" "$AROH_ORG_DOMAIN" "$AROH_ORG_ADMINS" "$AROH_DEMO_EMAIL" "$AROH_DEMO_PROD_OWNER" \
         "$AROH_GMAIL_CONNECT_MEMBERS" "$AROH_CRM_ORGS" "$AROH_KNOWLEDGE_ORGS" "$AROH_CHAT_SUMMARY_ORGS" \
         "$AROH_TEAM_CHATS_OFF_ORGS" "$AROH_BC_CONNECTOR_ORGS" "$AROH_GITHUB_APP_ORGS" \
         "$AROH_OPERATOR_SIGNIN_BRAND_NAME" "$AROH_OPERATOR_MAIL_FROM" \
         "$AROH_OPERATOR_GOOGLE_HD" "$AROH_OPERATOR_STAFF_DOMAINS" "$AROH_OPERATOR_BOOTSTRAP_EMAIL" "$AROH_OPERATOR_ORG_ALIASES"; do
  case "$v" in *,*) fail "the setting '$v' holds a comma" ;; esac
done
# Check each Gmail address here too, with the regex of lib.sh. Else a typo
# passes `configure` and then stops the boot of the VM (task 5935 review).
for e in ${AROH_GMAIL_CONNECT_MEMBERS//;/ }; do
  [[ "$e" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "AROH_GMAIL_CONNECT_MEMBERS holds '$e', which is not an address"
done
# Each CRM and Knowledge entry is an org id, with the regex of lib.sh org_ids.
# A "*" or a typo fails here, before `configure`, and not at the boot.
set -f
for e in ${AROH_CRM_ORGS//;/ } ${AROH_KNOWLEDGE_ORGS//;/ }; do
  [[ "$e" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || fail "AROH_CRM_ORGS or AROH_KNOWLEDGE_ORGS holds '$e', which is not an org id"
done
for e in ${AROH_CHAT_SUMMARY_ORGS//;/ }; do
  [[ "$e" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || fail "AROH_CHAT_SUMMARY_ORGS holds '$e', which is not an org id"
done
for e in ${AROH_TEAM_CHATS_OFF_ORGS//;/ }; do
  [[ "$e" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || fail "AROH_TEAM_CHATS_OFF_ORGS holds '$e', which is not an org id"
done
for e in ${AROH_BC_CONNECTOR_ORGS//;/ }; do
  [[ "$e" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || fail "AROH_BC_CONNECTOR_ORGS holds '$e', which is not an org id"
done
case "$AROH_GITHUB_APP_ORGS" in
  ""|none|all) ;;
  *) for e in ${AROH_GITHUB_APP_ORGS//;/ }; do
       [[ "$e" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || fail "AROH_GITHUB_APP_ORGS holds '$e', which is not an org id, none or all"
     done ;;
esac
# Each alias is slug=orgid, with the regex of lib.sh org_aliases (task 6417).
for e in ${AROH_OPERATOR_ORG_ALIASES//;/ }; do
  [[ "$e" =~ ^[a-z0-9][a-z0-9-]{0,62}=[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
    || fail "AROH_OPERATOR_ORG_ALIASES holds '$e', which is not slug=orgid"
done
set +f
# The named sign-in of the operator console (OPC-ID-1, task 6968). Every value
# is checked here first, because a bad one stops the boot of the VM later.
case "$AROH_OPERATOR_IDENTITY" in ""|on|off) ;; *) fail "AROH_OPERATOR_IDENTITY must be on or off" ;; esac
case "$AROH_OPERATOR_PASSPHRASE_FALLBACK" in ""|on|off) ;; *) fail "AROH_OPERATOR_PASSPHRASE_FALLBACK must be on or off" ;; esac
case "$AROH_OPERATOR_TOKEN_SOURCE" in ""|google|supabase) ;; *) fail "AROH_OPERATOR_TOKEN_SOURCE must be google or supabase" ;; esac
case "$AROH_OPERATOR_SIGNIN_PROVIDER" in ""|google|azure) ;; *) fail "AROH_OPERATOR_SIGNIN_PROVIDER must be google or azure" ;; esac
case "$AROH_OPERATOR_ADMISSION_MODE" in ""|directory|registry) ;; *) fail "AROH_OPERATOR_ADMISSION_MODE must be directory or registry" ;; esac
# The same patterns as operator_setting in render_env.sh, so a value that passes
# here never stops the boot.
operator_domain='[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+'
[ -z "$AROH_OPERATOR_GOOGLE_HD" ] || [[ "$AROH_OPERATOR_GOOGLE_HD" =~ ^$operator_domain$ ]] \
  || fail "AROH_OPERATOR_GOOGLE_HD is not one domain"
[ -z "$AROH_OPERATOR_STAFF_DOMAINS" ] || [[ "$AROH_OPERATOR_STAFF_DOMAINS" =~ ^$operator_domain(;$operator_domain)*$ ]] \
  || fail "AROH_OPERATOR_STAFF_DOMAINS is not a list of domains separated by ';'"
# The passkey sign-in (OPC-PK-2c, task 7294). render_env.sh has the same patterns,
# and the Console accepts each value that they accept (operator_mail.py).
# LC_ALL=C: in another locale, a range such as a-z can take an accented letter.
operator_value_ok() {  # VALUE REGEX [REGEX]
  [ -z "$1" ] || ( LC_ALL=C; [[ "$1" =~ $2 ]] && [[ "$1" =~ ${3:-.} ]] )
}
operator_label='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
operator_host="$operator_label(\.$operator_label)+"
operator_address="^[a-z0-9_%+-]+(\.[a-z0-9_%+-]+)*@$operator_host\$"
operator_port='^([1-9][0-9]{0,3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5])$'
operator_brand='^[A-Za-z0-9]([A-Za-z0-9 ._&-]{0,62}[A-Za-z0-9.])?$'
case "$AROH_OPERATOR_PASSKEY_SIGNIN" in ""|on|off) ;; *) fail "AROH_OPERATOR_PASSKEY_SIGNIN must be on or off" ;; esac
case "$AROH_OPERATOR_MAIL_TRANSPORT" in ""|resend|smtp) ;; *) fail "AROH_OPERATOR_MAIL_TRANSPORT must be resend or smtp" ;; esac
operator_value_ok "$AROH_OPERATOR_SIGNIN_BRAND_NAME" "$operator_brand" \
  || fail "AROH_OPERATOR_SIGNIN_BRAND_NAME is not a plain name of 64 characters or less"
operator_value_ok "$AROH_OPERATOR_MAIL_FROM" "$operator_address" '^[^@]{1,64}@.{1,253}$' \
  || fail "AROH_OPERATOR_MAIL_FROM is not a lower-case address"
operator_value_ok "$AROH_OPERATOR_MAIL_SMTP_HOST" "^(localhost|$operator_host)\$" '^.{1,253}$' \
  || fail "AROH_OPERATOR_MAIL_SMTP_HOST is not localhost or a domain name"
operator_value_ok "$AROH_OPERATOR_MAIL_SMTP_PORT" "$operator_port" \
  || fail "AROH_OPERATOR_MAIL_SMTP_PORT is not a port from 1 to 65535"
operator_value_ok "$AROH_OPERATOR_BOOTSTRAP_EMAIL" "$operator_address" '^[^@]{1,64}@.{1,253}$' \
  || fail "AROH_OPERATOR_BOOTSTRAP_EMAIL is not a lower-case address"
# The Console ignores a first admin outside the staff domains, with only a log
# line. So refuse that pair here. It is a rule of the Google sign-in only: the
# passkey sign-in takes any domain, and so does the way back from it.
operator_way_back="To go back from the passkey sign-in, set AROH_OPERATOR_IDENTITY=off too"
if [ -n "$AROH_OPERATOR_BOOTSTRAP_EMAIL" ] && [ "$AROH_OPERATOR_IDENTITY" = on ] \
   && [ "$AROH_OPERATOR_PASSKEY_SIGNIN" != on ]; then
  case ";$AROH_OPERATOR_STAFF_DOMAINS;" in
    *";${AROH_OPERATOR_BOOTSTRAP_EMAIL##*@};"*) ;;
    *) fail "AROH_OPERATOR_BOOTSTRAP_EMAIL is not on a domain of AROH_OPERATOR_STAFF_DOMAINS. $operator_way_back" ;;
  esac
fi
# The lock-out fence: the named sign-in with a part missing admits nobody. Aroh
# has no Supabase, so only Google works. The fallback stays on until OPC-ID-8
# (task 6978) removes the staff secret, and that slice changes this check.
# With the passkey sign-in on, its own list below is the check.
if [ "$AROH_OPERATOR_IDENTITY" = on ] && [ "$AROH_OPERATOR_PASSKEY_SIGNIN" != on ]; then
  if [ "$AROH_OPERATOR_TOKEN_SOURCE" != google ] || [ "$AROH_OPERATOR_SIGNIN_PROVIDER" != google ]; then
    fail "AROH_OPERATOR_IDENTITY=on needs AROH_OPERATOR_TOKEN_SOURCE=google and AROH_OPERATOR_SIGNIN_PROVIDER=google. $operator_way_back"
  fi
  if [ -z "$AROH_OPERATOR_GOOGLE_HD" ] || [ -z "$AROH_OPERATOR_STAFF_DOMAINS" ]; then
    fail "AROH_OPERATOR_IDENTITY=on needs AROH_OPERATOR_GOOGLE_HD and AROH_OPERATOR_STAFF_DOMAINS. $operator_way_back"
  fi
  [ "$AROH_OPERATOR_PASSPHRASE_FALLBACK" = on ] \
    || fail "AROH_OPERATOR_IDENTITY=on needs AROH_OPERATOR_PASSPHRASE_FALLBACK=on: with no way back, one wrong value locks out every operator"
fi
if [ "$AROH_OPERATOR_PASSKEY_SIGNIN" = on ]; then
  operator_lacks=""
  [ "$AROH_OPERATOR_IDENTITY" = on ] || operator_lacks="$operator_lacks AROH_OPERATOR_IDENTITY=on"
  [ "$AROH_OPERATOR_PASSPHRASE_FALLBACK" = on ] || operator_lacks="$operator_lacks AROH_OPERATOR_PASSPHRASE_FALLBACK=on"
  [ "$AROH_OPERATOR_ADMISSION_MODE" = registry ] || operator_lacks="$operator_lacks AROH_OPERATOR_ADMISSION_MODE=registry"
  # The word `none` in the metadata means blank, so it is no name.
  case "$AROH_OPERATOR_SIGNIN_BRAND_NAME" in ""|none) operator_lacks="$operator_lacks AROH_OPERATOR_SIGNIN_BRAND_NAME" ;; esac
  [ -n "$AROH_OPERATOR_MAIL_FROM" ] || operator_lacks="$operator_lacks AROH_OPERATOR_MAIL_FROM"
  [ -n "$AROH_OPERATOR_MAIL_TRANSPORT" ] || operator_lacks="$operator_lacks AROH_OPERATOR_MAIL_TRANSPORT"
  if [ "$AROH_OPERATOR_MAIL_TRANSPORT" = smtp ]; then
    [ -n "$AROH_OPERATOR_MAIL_SMTP_HOST" ] || operator_lacks="$operator_lacks AROH_OPERATOR_MAIL_SMTP_HOST"
    [ -n "$AROH_OPERATOR_MAIL_SMTP_PORT" ] || operator_lacks="$operator_lacks AROH_OPERATOR_MAIL_SMTP_PORT"
  fi
  [ -z "$operator_lacks" ] || fail "AROH_OPERATOR_PASSKEY_SIGNIN=on needs:$operator_lacks"
fi
# The role super_admin needs people with names, and no shared door beside them
# (operator_signin_and_record.md §11.3). ⚠️ The check above refuses the fallback
# off, so no Aroh box can turn this on before OPC-ID-8 (task 6978).
case "$AROH_OPERATOR_SUPER_ADMIN" in ""|on|off) ;; *) fail "AROH_OPERATOR_SUPER_ADMIN must be on or off" ;; esac
if [ "$AROH_OPERATOR_SUPER_ADMIN" = on ]; then
  if [ "$AROH_OPERATOR_IDENTITY" != on ] || [ "$AROH_OPERATOR_PASSPHRASE_FALLBACK" = on ]; then
    fail "AROH_OPERATOR_SUPER_ADMIN=on needs AROH_OPERATOR_IDENTITY=on and AROH_OPERATOR_PASSPHRASE_FALLBACK=off"
  fi
fi

cmd="${1:-plan}"
shift || true
with_iap_ssh=0
for a in "$@"; do
  case "$a" in
    --with-iap-ssh) with_iap_ssh=1 ;;
  esac
done

P=(--project="$AROH_PROJECT")
SA_EMAIL="$AROH_VM_SA_NAME@$AROH_PROJECT.iam.gserviceaccount.com"

# ── The fences of the epic, checked on the settings before any call ─────────
for n in "$AROH_SUBNET" "$AROH_VM" "$AROH_VM_SA_NAME" "$AROH_FW_WEB" "$AROH_FW_IAP_SSH" \
         "$AROH_SQL_INSTANCE" "$AROH_SQL_PSC_ENDPOINT" "$AROH_NETWORK" "$AROH_SECRET_PREFIX" \
         "$AROH_FW_DENY_INTERNAL" "${AROH_STATIC_IP_NAME:-aroh-unset}" "${AROH_DEPLOYMENT_LABEL:-aroh-unset}"; do
  case "$n" in
    aroh-*|sa-aroh-*) ;;
    *) fail "the name '$n' does not start with aroh-. Every resource takes the name aroh (D229)." ;;
  esac
done
case ",$AROH_LABELS," in *,app=aroh,*) ;; *) fail "AROH_LABELS must hold app=aroh" ;; esac
[ "$AROH_REGION" = "asia-south1" ] || fail "the region must be asia-south1"
case "$AROH_ZONE" in asia-south1-*) ;; *) fail "the zone must be in asia-south1" ;; esac

# run CMD...: print it in plan mode, run it in apply mode.
mode=plan
run() {
  if [ "$mode" = plan ]; then
    printf '    $'; printf ' %q' "$@"; printf '\n'
  else
    "$@"
  fi
}
exists() { "$@" >/dev/null 2>&1; }

# ── check: can this gcloud identity act in the project? ─────────────────────
# The epic's test (task 4236): sa-aroh-dev has no roles, so this read fails
# until a person signs gcloud in. A failed check stops apply and secrets.
check() {
  local who
  who="$(gcloud config get-value account 2>/dev/null || true)"
  note "gcloud account: ${who:-none}"
  if ! timeout 60 gcloud sql instances list "${P[@]}" --format='value(name)' >/dev/null 2>&1; then
    fail "gcloud cannot read Cloud SQL in $AROH_PROJECT as '${who:-none}'.
   Sign gcloud in as a person (gcloud auth login), then run this again.
   Do not give a role to a service account, and do not make a key file."
  fi
  note "gcloud can read the project. OK."
}

# The private address of aroh-sql-test, or nothing when AROH-1 has not made it.
# Private services access gives the instance a PRIVATE ipAddress. Private
# Service Connect (AROH-1b) gives it none: the address is the endpoint
# $AROH_SQL_PSC_ENDPOINT, and only when that endpoint targets the service
# attachment of THIS instance.
sql_private_ip() {
  local ip att target status net
  ip="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" \
    --format='value(ipAddresses.filter(type=PRIVATE).ipAddress.list())' 2>/dev/null \
    | tr ';,' '\n' | head -1 || true)"
  if [ -z "$ip" ]; then
    att="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" \
      --format='value(pscServiceAttachmentLink)' 2>/dev/null || true)"
    read -r ip target status net < <(gcloud compute forwarding-rules describe "$AROH_SQL_PSC_ENDPOINT" "${P[@]}" \
      --region="$AROH_REGION" --format='value(IPAddress,target,pscConnectionStatus,network.basename())' 2>/dev/null || true)
    # Compare from "projects/" on: one link may carry the API prefix. The
    # endpoint must be ACCEPTED, and in aroh-vpc.
    if [ -z "$att" ] || [ -z "$target" ] || [ "${target#*projects/}" != "${att#*projects/}" ] \
       || [ "$status" != ACCEPTED ] || [ "$net" != "$AROH_NETWORK" ]; then ip=""; fi
  fi
  # The range of the stack: 10.41. for test (aroh-sql), 10.44. for production
  # (the subnet aroh-prod). AROH_SQL_ADDRESS_PREFIX is checked at the top.
  case "$ip" in "$AROH_SQL_ADDRESS_PREFIX"*) printf '%s' "$ip" ;; *) ;; esac
}

# The instance metadata of the VM. None of it is a secret. The optional keys
# go in only when the settings name them, so the test stack keeps its defaults.
vm_metadata() {  # SQL_IP [REF]
  local m="block-project-ssh-keys=TRUE,aroh-repo=$AROH_REPO,aroh-ref=${2:-$AROH_REF},aroh-sql-host=$1"
  # The release agent writes its state as guest attributes (task 6362).
  m="$m,enable-guest-attributes=TRUE"
  m="$m,aroh-project=$AROH_PROJECT,aroh-secret-prefix=$AROH_SECRET_PREFIX"
  [ -z "$AROH_BASE_HOST" ] || m="$m,aroh-base-host=$AROH_BASE_HOST"
  [ -z "$AROH_DEMO_EMAIL" ] || m="$m,aroh-demo-email=$AROH_DEMO_EMAIL"
  [ -z "$AROH_SEED" ] || m="$m,aroh-seed=$AROH_SEED"
  [ -z "$AROH_DEPLOYMENT_LABEL" ] || m="$m,aroh-deployment-label=$AROH_DEPLOYMENT_LABEL"
  # Always written: `configure` merges keys (add-metadata) and never removes
  # one, so a key left out would keep an old `on` (AROH-8, task 5001).
  m="$m,aroh-email-otp=${AROH_EMAIL_OTP:-off}"
  # The Microsoft verified-domain check (task 6349). Always written, for the
  # same reason: `off` clears an old `on`.
  m="$m,aroh-microsoft-verified-domain=${AROH_MICROSOFT_VERIFIED_DOMAIN:-off}"
  # The Gmail connect list (task 5935). Always written, for the same reason:
  # `none` clears an old list, and the render then turns Gmail off.
  m="$m,aroh-gmail-connect-members=${AROH_GMAIL_CONNECT_MEMBERS:-none}"
  # Who may connect Gmail (task 6336). Always written: `members` clears an
  # old `all`, and the render then goes back to the list.
  m="$m,aroh-gmail-connect=${AROH_GMAIL_CONNECT:-members}"
  # The AI Router hop (task 5952). Always written, for the same reason:
  # `off` clears an old `on`, and the render then turns the hop off.
  m="$m,aroh-router-serving=${AROH_ROUTER_SERVING:-off}"
  # Metorite parity and Jev decide (task 6346). Always written, for the same
  # reason: `off` clears an old `on`, and the render then merges no overlay.
  m="$m,aroh-metorite-parity=${AROH_METORITE_PARITY:-off}"
  m="$m,aroh-decide=${AROH_DECIDE:-off}"
  # Agent access (task 7195). Always written, for the same reason: `on` clears
  # an old `off`, and `off` clears an old `on`. Unset writes `none`, and the
  # render reads that as never opened.
  m="$m,aroh-agent-access=${AROH_AGENT_ACCESS:-none}"
  # The WhatsApp link service (task 6398). Always written, for the same
  # reason: `off` clears an old `on`, and the deploy then stops the unit.
  m="$m,aroh-wa-link=${AROH_WA_LINK:-off}"
  # Web push and the calendar reminders (task 7123). Always written: `off`
  # clears an old `on`.
  m="$m,aroh-web-push=${AROH_WEB_PUSH:-off}"
  # The deployment-key arm (task 5999). Always written, for the same reason:
  # `off` clears an old `on`, and `none` clears an old org.
  m="$m,aroh-cc-deployment-key=${AROH_CC_DEPLOYMENT_KEY:-off}"
  m="$m,aroh-cc-key-org=${AROH_CC_ARM_ORG:-none}"
  # The Outlook connect (task 6209). Always written, for the same reason:
  # `off` clears an old `on`, and the render then blanks the two secrets.
  m="$m,aroh-outlook-connect=${AROH_OUTLOOK_CONNECT:-off}"
  # Public signup (task 6336). Always written: `off` clears an old `on`.
  m="$m,aroh-self-signup=${AROH_SELF_SIGNUP:-off}"
  # The sign-in landing (task 6733). Always written: `off` clears an old `on`.
  m="$m,aroh-signin-landing=${AROH_SIGNIN_LANDING:-off}"
  # The waiting card (task 6956). Always written: `off` clears an old `on`.
  m="$m,aroh-seat-waiting=${AROH_SEAT_WAITING:-off}"
  m="$m,aroh-operator-usage=${AROH_OPERATOR_USAGE:-off}"
  m="$m,aroh-operator-clean-start=${AROH_OPERATOR_CLEAN_START:-off}"
  m="$m,aroh-start-credits=${AROH_START_CREDITS:-none}"
  m="$m,aroh-trial-ends-on=${AROH_TRIAL_ENDS_ON:-none}"
  m="$m,aroh-credit-limit=${AROH_CREDIT_LIMIT:-off}"
  # The CRM and Knowledge orgs (task 5936). Always written, for the same
  # reason: `none` clears an old list, and the render then turns both off.
  m="$m,aroh-crm-orgs=${AROH_CRM_ORGS:-none}"
  m="$m,aroh-knowledge-orgs=${AROH_KNOWLEDGE_ORGS:-none}"
  # The chat summary orgs (task 6439). Always written: `none` clears an old
  # list, and the render then turns the summaries off.
  m="$m,aroh-chat-summary-orgs=${AROH_CHAT_SUMMARY_ORGS:-none}"
  # The orgs with Team chats off (task 6472). Always written: `none` clears
  # an old list, and Team chats then opens for those orgs again.
  m="$m,aroh-team-chats-off-orgs=${AROH_TEAM_CHATS_OFF_ORGS:-none}"
  # The Business Central connector orgs (task 6632). Always written: `none`
  # clears an old list, and the render then closes the kind for every org.
  m="$m,aroh-bc-connector-orgs=${AROH_BC_CONNECTOR_ORGS:-none}"
  # The GitHub App and its orgs (task 6868). Always written: `off` clears an
  # old `on`, and `none` clears an old list.
  m="$m,aroh-github-app=${AROH_GITHUB_APP:-off}"
  m="$m,aroh-github-app-orgs=${AROH_GITHUB_APP_ORGS:-none}"
  # The operator org aliases (task 6417). Always written: `none` clears an
  # old list, and the render then writes an empty map.
  m="$m,aroh-operator-org-aliases=${AROH_OPERATOR_ORG_ALIASES:-none}"
  # The role super_admin (task 7017). Always written: `off` clears an old `on`.
  m="$m,aroh-operator-super-admin=${AROH_OPERATOR_SUPER_ADMIN:-off}"
  m="$m,aroh-operator-customer-scope=${AROH_OPERATOR_CUSTOMER_SCOPE:-off}"
  # The ticket of the operator door (task 6975). Always written: `off` clears
  # an old value, and the next release then mints a box key with no door_redeem.
  m="$m,aroh-operator-ticket=${AROH_OPERATOR_TICKET:-off}"
  # The named sign-in of the operator console (task 6968). Always written:
  # `off` and `none` clear an old value, and the render then writes a blank.
  m="$m,aroh-operator-identity=${AROH_OPERATOR_IDENTITY:-off}"
  m="$m,aroh-operator-passphrase-fallback=${AROH_OPERATOR_PASSPHRASE_FALLBACK:-off}"
  m="$m,aroh-operator-token-source=${AROH_OPERATOR_TOKEN_SOURCE:-none}"
  m="$m,aroh-operator-signin-provider=${AROH_OPERATOR_SIGNIN_PROVIDER:-none}"
  m="$m,aroh-operator-admission-mode=${AROH_OPERATOR_ADMISSION_MODE:-none}"
  m="$m,aroh-operator-google-hd=${AROH_OPERATOR_GOOGLE_HD:-none}"
  m="$m,aroh-operator-staff-domains=${AROH_OPERATOR_STAFF_DOMAINS:-none}"
  m="$m,aroh-operator-bootstrap-email=${AROH_OPERATOR_BOOTSTRAP_EMAIL:-none}"
  m="$m,aroh-operator-passkey-signin=${AROH_OPERATOR_PASSKEY_SIGNIN:-off}"
  m="$m,aroh-operator-signin-brand-name=${AROH_OPERATOR_SIGNIN_BRAND_NAME:-none}"
  m="$m,aroh-operator-mail-transport=${AROH_OPERATOR_MAIL_TRANSPORT:-none}"
  m="$m,aroh-operator-mail-from=${AROH_OPERATOR_MAIL_FROM:-none}"
  m="$m,aroh-operator-mail-smtp-host=${AROH_OPERATOR_MAIL_SMTP_HOST:-none}"
  m="$m,aroh-operator-mail-smtp-port=${AROH_OPERATOR_MAIL_SMTP_PORT:-none}"
  [ -z "$AROH_ACB_ENV" ] || m="$m,aroh-acb-env=$AROH_ACB_ENV"
  [ -z "$AROH_ORG_NAME" ] || m="$m,aroh-org-name=$AROH_ORG_NAME"
  [ -z "$AROH_ORG_DOMAIN" ] || m="$m,aroh-org-domain=$AROH_ORG_DOMAIN"
  [ -z "$AROH_ORG_ADMINS" ] || m="$m,aroh-org-admins=$AROH_ORG_ADMINS"
  [ -z "$AROH_DEMO_PROD_OWNER" ] || m="$m,aroh-demo-prod-owner=$AROH_DEMO_PROD_OWNER"
  printf '%s' "$m"
}

# pin_ref REF: the commit SHA of REF. Production never follows a branch:
# startup.sh deploys aroh-ref at EACH boot, with its migrations, so a branch
# name would put the newest commit on production at any restart, with no backup
# first. A SHA stays where it was put. An Aroh release needs no slot (D269).
pin_ref() {
  local ref="$1" sha
  if [[ "$ref" =~ ^[0-9a-f]{40}$ ]]; then printf '%s' "$ref"; return 0; fi
  [[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || fail "the ref '$ref' holds a character that is not allowed"
  sha="$(git ls-remote "$AROH_REPO" "refs/heads/$ref" 2>/dev/null | cut -f1)"
  [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || fail "the branch '$ref' is not in $AROH_REPO. Give a branch or a full commit SHA."
  printf '%s' "$sha"
}

# The ref to write: a pinned SHA for production, the ref as given for test.
ref_for_conf() {
  if [ "$conf" = gcp.prod.conf ]; then pin_ref "$1"; else printf '%s' "$1"; fi
}
sql_has_public_ip() {
  gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" \
    --format='value(settings.ipConfiguration.ipv4Enabled)' 2>/dev/null || true
}

# ── apply / plan ────────────────────────────────────────────────────────────
# Two parts, because the VM reads its secrets at its first boot. So the
# secrets and the admin's roles come between them (README.md §3).
infra() {
  say "1. The subnet $AROH_SUBNET ($AROH_SUBNET_RANGE) in $AROH_NETWORK"
  if [ "$mode" = apply ] && exists gcloud compute networks subnets describe "$AROH_SUBNET" --region="$AROH_REGION" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud compute networks subnets create "$AROH_SUBNET" "${P[@]}" \
      --network="$AROH_NETWORK" --region="$AROH_REGION" --range="$AROH_SUBNET_RANGE" \
      --enable-private-ip-google-access
  fi

  say "2. The firewall rule $AROH_FW_WEB: TCP 80 and 443 to the tag $AROH_TAG"
  if [ "$mode" = apply ] && exists gcloud compute firewall-rules describe "$AROH_FW_WEB" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud compute firewall-rules create "$AROH_FW_WEB" "${P[@]}" \
      --network="$AROH_NETWORK" --direction=INGRESS --action=ALLOW \
      --rules=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 --target-tags="$AROH_TAG" \
      --description="Aroh $AROH_VM: Caddy on 80 and 443 only (AROH-2 task 4239, AROH-7 task 4257)"
  fi
  say "2a. The firewall rule $AROH_FW_DENY_INTERNAL: the other aroh ranges may not reach the tag $AROH_TAG"
  if [ "$mode" = apply ] && exists gcloud compute firewall-rules describe "$AROH_FW_DENY_INTERNAL" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud compute firewall-rules create "$AROH_FW_DENY_INTERNAL" "${P[@]}" \
      --network="$AROH_NETWORK" --direction=INGRESS --action=DENY --priority=900 \
      --rules=all --source-ranges="$AROH_INTERNAL_DENY_RANGES" --target-tags="$AROH_TAG" \
      --description="Aroh: no other aroh subnet reaches $AROH_VM, the sandbox above all (AROH-2 task 4239, AROH-7 task 4257)"
  fi
  if [ "$with_iap_ssh" = 1 ]; then
    say "2b. The firewall rule $AROH_FW_IAP_SSH: TCP 22 from IAP only"
    if [ "$mode" = apply ] && exists gcloud compute firewall-rules describe "$AROH_FW_IAP_SSH" "${P[@]}"; then
      note "exists, kept"
    else
      run gcloud compute firewall-rules create "$AROH_FW_IAP_SSH" "${P[@]}" \
        --network="$AROH_NETWORK" --direction=INGRESS --action=ALLOW \
        --rules=tcp:22 --source-ranges="$AROH_IAP_RANGE" --target-tags="$AROH_TAG" \
        --description="Aroh test stack: SSH through Google IAP only (AROH-2, task 4239)"
    fi
  fi

  say "3. The service account $SA_EMAIL (no role)"
  if [ "$mode" = apply ] && exists gcloud iam service-accounts describe "$SA_EMAIL" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud iam service-accounts create "$AROH_VM_SA_NAME" "${P[@]}" \
      --display-name="$AROH_VM VM (reads $AROH_SECRET_PREFIX-* secrets only)"
  fi

}

vm() {
  say "4. The VM $AROH_VM ($AROH_MACHINE, ${AROH_DISK_GB} GB) in $AROH_SUBNET"
  local sql_ip="" pub="" ref
  if [ "$mode" = apply ]; then
    # Production never gets a branch name as aroh-ref (pin_ref).
    ref="$(ref_for_conf "$AROH_REF")"
    sql_ip="$(sql_private_ip)"
    pub="$(sql_has_public_ip)"
    [ -n "$sql_ip" ] || fail "$AROH_SQL_INSTANCE has no private address yet. AROH-1 (task 4238) makes it first."
    [ "$pub" != "True" ] || fail "$AROH_SQL_INSTANCE has a public IP. The epic forbids it. Stop, and tell AROH-1."
  else
    sql_ip='<the private IP of aroh-sql-test>'
    ref="$AROH_REF"
    [ "$conf" != gcp.prod.conf ] || ref="<the commit SHA of $AROH_REF>"
  fi
  if [ "$mode" = apply ] && exists gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}"; then
    note "exists, kept. To deploy another commit: bash deploy/gcp/infra.sh redeploy <ref>"
  else
    # No --no-address: the VM needs an external IP, because Ishaan opens it in
    # a browser and there is no load balancer. The address is ephemeral.
    # block-project-ssh-keys: a project-wide key never opens this VM
    # (docs/gcp_aroh.md §5).
    run gcloud compute instances create "$AROH_VM" "${P[@]}" \
      --zone="$AROH_ZONE" --machine-type="$AROH_MACHINE" \
      --subnet="$AROH_SUBNET" --tags="$AROH_TAG" --labels="$AROH_LABELS" \
      --image-family="$AROH_IMAGE_FAMILY" --image-project="$AROH_IMAGE_PROJECT" \
      --boot-disk-size="${AROH_DISK_GB}GB" --boot-disk-type=pd-balanced \
      --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring \
      --service-account="$SA_EMAIL" --scopes=cloud-platform \
      --metadata="$(vm_metadata "$sql_ip" "$ref")" \
      --metadata-from-file=startup-script="$here/startup.sh"
    # --labels labels the instance only. The boot disk takes the same name.
    run gcloud compute disks add-labels "$AROH_VM" "${P[@]}" --zone="$AROH_ZONE" --labels="$AROH_LABELS"
  fi
}

# credit_contact_on_vm: succeeds when the VM holds a contact address (task 7139).
# It prints no address.
credit_contact_on_vm() {
  gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" --format=json 2>/dev/null \
    | python3 -I -c '
import json, sys
items = (json.load(sys.stdin).get("metadata") or {}).get("items") or []
sys.exit(0 if any(i["key"] == "aroh-credit-contact" and "@" in i.get("value", "") for i in items) else 1)'
}

# require_credit_contact: a customer at zero must be able to ask for credits.
require_credit_contact() {
  [ "$AROH_CREDIT_LIMIT" = on ] || return 0
  credit_contact_on_vm || fail "AROH_CREDIT_LIMIT=on needs a contact address on $AROH_VM. Run: AROH_CONF=$conf bash deploy/gcp/infra.sh credit-contact"
}

# credit_contact: read ONE email address from stdin and put it on the VM. It is
# on no command line and in no output. `configure` never writes this key, so it
# stays. A release then renders it for the Customer Console.
credit_contact() {
  local address=""
  printf 'The email address that a customer writes to for more credits: ' >&2
  IFS= read -r address || true
  [[ "$address" =~ ^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || fail "that is not one email address"
  RUN_DIR="$(mktemp -d)"; trap 'rm -rf "${RUN_DIR:-}"' EXIT
  printf '%s' "$address" > "$RUN_DIR/contact"
  gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --metadata-from-file=aroh-credit-contact="$RUN_DIR/contact" >/dev/null
  note "the contact address is on $AROH_VM. The next release uses it."
}

# ── configure: the settings of a VM that exists (production, AROH-7) ────────
# aroh-prod-1 was made by hand on 2026-11-30, stopped, with no external IP.
# configure writes its metadata and its startup script, and attaches the
# reserved static IP $AROH_STATIC_IP_NAME. It NEVER starts the VM: the first
# boot deploys, and a person starts it on purpose (README.md §12).
configure() {  # [REF]
  local sql_ip pub ip="" status="" nat ref
  ref="$(ref_for_conf "${1:-$AROH_REF}")"
  say "The VM $AROH_VM: metadata, startup script and static IP (it is not started)"
  exists gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    || fail "$AROH_VM does not exist. configure changes a VM that exists, and makes none."
  require_credit_contact
  sql_ip="$(sql_private_ip)"
  pub="$(sql_has_public_ip)"
  [ -n "$sql_ip" ] || fail "$AROH_SQL_INSTANCE has no private address in $AROH_NETWORK yet. Run: AROH_CONF=$conf bash deploy/gcp/infra.sh psc"
  [ "$pub" != "True" ] || fail "$AROH_SQL_INSTANCE has a public IP. The epic forbids it. Stop."
  gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --metadata="$(vm_metadata "$sql_ip" "$ref")" --metadata-from-file=startup-script="$here/startup.sh" >/dev/null
  note "metadata written (aroh-ref=$ref, aroh-sql-host=$sql_ip${AROH_BASE_HOST:+, aroh-base-host=$AROH_BASE_HOST}${AROH_SEED:+, aroh-seed=$AROH_SEED})"
  [ -n "$AROH_STATIC_IP_NAME" ] || { note "no static IP in the settings, so none attached"; return 0; }
  read -r ip status < <(gcloud compute addresses describe "$AROH_STATIC_IP_NAME" --region="$AROH_REGION" "${P[@]}" \
    --format='value(address,status)' 2>/dev/null || true) || true
  [[ "${ip:-}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "the static IP $AROH_STATIC_IP_NAME does not exist in $AROH_REGION"
  nat="$(gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --format='value(networkInterfaces[0].accessConfigs[0].natIP)' 2>/dev/null || true)"
  if [ "$nat" = "$ip" ]; then
    note "$AROH_STATIC_IP_NAME ($ip) is attached already, kept"
  elif [ -n "$nat" ]; then
    fail "$AROH_VM has the external IP $nat, not $AROH_STATIC_IP_NAME ($ip). Stop and check it."
  elif [ "$status" != RESERVED ]; then
    fail "$AROH_STATIC_IP_NAME ($ip) is $status: another resource uses it. Stop and check it."
  else
    gcloud compute instances add-access-config "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
      --access-config-name="external-nat" --address="$ip" >/dev/null
    note "$AROH_STATIC_IP_NAME ($ip) attached"
  fi
  note "Start it on purpose: gcloud compute instances start $AROH_VM --zone=$AROH_ZONE --project=$AROH_PROJECT"
}

# ── psc: the private endpoint of the Cloud SQL instance (production, AROH-7) ─
# The same two steps as scripts/aroh/sql_test.sh --psc create, steps 3 and 4,
# for $AROH_SQL_INSTANCE: an internal address in $AROH_SUBNET, and a
# forwarding rule to the instance's service attachment. Google registers the
# endpoint in Service Directory, so the account needs servicedirectory rights.
psc() {
  local attach have
  [[ "$AROH_SQL_PSC_ADDRESS" =~ ^10\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "AROH_SQL_PSC_ADDRESS must be a 10.x address"
  case "$AROH_SQL_PSC_ADDRESS" in "$AROH_SQL_ADDRESS_PREFIX"*) ;; *) fail "AROH_SQL_PSC_ADDRESS is not in $AROH_SQL_ADDRESS_PREFIX" ;; esac
  attach="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" --format='value(pscServiceAttachmentLink)' 2>/dev/null || true)"
  [ -n "$attach" ] || fail "$AROH_SQL_INSTANCE has no PSC service attachment. Is PSC on?"
  [ "$(sql_has_public_ip)" != "True" ] || fail "$AROH_SQL_INSTANCE has a public IP. The epic forbids it. Stop."

  say "1. The endpoint address $AROH_SQL_PSC_ENDPOINT ($AROH_SQL_PSC_ADDRESS) in $AROH_SUBNET"
  if have="$(gcloud compute addresses describe "$AROH_SQL_PSC_ENDPOINT" --region="$AROH_REGION" "${P[@]}" \
      --format='value(address,subnetwork.basename())' 2>/dev/null)"; then
    [ "$(printf '%s' "$have" | tr -s '[:space:]' ' ' | sed 's/ $//')" = "$AROH_SQL_PSC_ADDRESS $AROH_SUBNET" ] \
      || fail "the address $AROH_SQL_PSC_ENDPOINT exists as '$have'. Stop and check it."
    note "exists, kept"
  else
    gcloud compute addresses create "$AROH_SQL_PSC_ENDPOINT" --region="$AROH_REGION" "${P[@]}" \
      --subnet="$AROH_SUBNET" --addresses="$AROH_SQL_PSC_ADDRESS" \
      --description="PSC endpoint of $AROH_SQL_INSTANCE (AROH-7, task 4257)"
    gcloud compute addresses update "$AROH_SQL_PSC_ENDPOINT" --region="$AROH_REGION" "${P[@]}" --update-labels="$AROH_LABELS" \
      || note "!! the address has no app=aroh label. Add it: gcloud compute addresses update $AROH_SQL_PSC_ENDPOINT --region=$AROH_REGION --project=$AROH_PROJECT --update-labels=$AROH_LABELS"
  fi

  say "2. The endpoint (forwarding rule) $AROH_SQL_PSC_ENDPOINT to the service attachment"
  if exists gcloud compute forwarding-rules describe "$AROH_SQL_PSC_ENDPOINT" --region="$AROH_REGION" "${P[@]}"; then
    note "exists, kept"
  else
    gcloud compute forwarding-rules create "$AROH_SQL_PSC_ENDPOINT" --region="$AROH_REGION" "${P[@]}" \
      --network="$AROH_NETWORK" --address="$AROH_SQL_PSC_ENDPOINT" --target-service-attachment="$attach" \
      --description="PSC endpoint of $AROH_SQL_INSTANCE (AROH-7, task 4257)"
    gcloud compute forwarding-rules update "$AROH_SQL_PSC_ENDPOINT" --region="$AROH_REGION" "${P[@]}" --update-labels="$AROH_LABELS" \
      || note "!! the endpoint has no app=aroh label. Add it: gcloud compute forwarding-rules update $AROH_SQL_PSC_ENDPOINT --region=$AROH_REGION --project=$AROH_PROJECT --update-labels=$AROH_LABELS"
  fi
  local found
  found="$(sql_private_ip)"
  [ -n "$found" ] || fail "the endpoint exists, but it is not ACCEPTED for $AROH_SQL_INSTANCE yet. Run psc again in a minute."
  note "$AROH_SQL_INSTANCE answers on $found through $AROH_SQL_PSC_ENDPOINT"
}

# ── secrets: make each missing secret, with a generated value ───────────────
# Each name is <prefix>-<id>. A generated value is 64 hex characters, so it is
# safe in a URL, in a systemd env file and in compose. The value goes from
# openssl to gcloud through a pipe, and nothing prints it.
#   gen       a fresh random value
#   sqlca     the server CA of aroh-sql-test (a public cert, kept here so the
#             VM needs no Cloud SQL role to read it)
#   operator  a person adds it (README.md §4). The script only reports it.
SECRETS=(
  "db-owner-password:gen"
  "db-app-password:gen"
  "acb-master-key:gen"
  "gateway-internal-token:gen"
  "gateway-operator-token:gen"
  "litellm-master-key:gen"
  "gateway-session-secret:gen"
  "agent-edge-signing-key:gen"
  "auth-secret:gen"
  "cc-operator-token:gen"
  "cc-internal-token:gen"
  "cc-encryption-key:gen"
  "operator-staff-secret:gen"
  "postgres-password:gen"
  "sql-server-ca:sqlca"
  "auth-google-id:operator"
  "auth-google-secret:operator"
  "auth-microsoft-id:operator"
  "auth-microsoft-secret:operator"
  "resend-api-key:operator"
  "operator-google-id:operator"
  "operator-google-secret:operator"
  # The code hash of the passkey sign-in. An owner gate says that a person adds it
  # (operator_passkey_signin.md §16), so never `gen`. Its form is the output of
  # `openssl rand -hex 32`. Not base64: a `+`, `/` or `=` stops each render.
  "operator-code-secret:operator"
  "gmail-oauth-id:operator"
  "gmail-oauth-secret:operator"
  "outlook-oauth-id:operator"
  "outlook-oauth-secret:operator"
  "zoho-client-id:operator"
  "zoho-client-secret:operator"
  "cc-org-key:operator"
  "github-app-id:operator"
  "github-app-slug:operator"
  "github-app-client-id:operator"
  "github-app-client-secret:operator"
  "github-app-webhook-secret:operator"
  "github-app-private-key:operator"
  "maps-ors-api-key:operator"
)

secrets() {
  local item id kind name
  for item in "${SECRETS[@]}"; do
    id="${item%%:*}"; kind="${item#*:}"; name="$AROH_SECRET_PREFIX-$id"
    if exists gcloud secrets versions access latest --secret="$name" "${P[@]}"; then
      note "$name: has a value, kept"
      continue
    fi
    case "$kind" in
      operator)
        note "$name: MISSING. A person adds it (README.md §4)." ;;
      gen)
        exists gcloud secrets describe "$name" "${P[@]}" || \
          gcloud secrets create "$name" "${P[@]}" --replication-policy=user-managed \
            --locations="$AROH_REGION" --labels="$AROH_LABELS" >/dev/null
        openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add "$name" "${P[@]}" --data-file=- >/dev/null
        note "$name: made, with a generated value" ;;
      sqlca)
        local ca
        ca="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" --format='value(serverCaCert.cert)' 2>/dev/null || true)"
        if [ -z "$ca" ]; then note "$name: MISSING. $AROH_SQL_INSTANCE does not exist yet (AROH-1)."; continue; fi
        exists gcloud secrets describe "$name" "${P[@]}" || \
          gcloud secrets create "$name" "${P[@]}" --replication-policy=user-managed \
            --locations="$AROH_REGION" --labels="$AROH_LABELS" >/dev/null
        printf '%s\n' "$ca" | gcloud secrets versions add "$name" "${P[@]}" --data-file=- >/dev/null
        note "$name: made from the server CA of $AROH_SQL_INSTANCE" ;;
    esac
  done
  say "$SA_EMAIL must hold roles/secretmanager.secretAccessor on each secret above."
  note "The admin gives it (per secret on test, on the project for aroh-prod). We never give it."
}

# ── github-app: the GitHub App of this stack, into Secret Manager (task 6868) ─
# A person runs it on their own machine, after scripts/github_app_manifest.py
# --env aroh wrote the two files (GITHUB_APP.md). It gives no role.
# A value goes from the file to gcloud on stdin only: never on a command line,
# in the output, in the environment or in a temp file. bash 3.2 makes a temp
# file for `<<<`, so no value goes through one. `test` and `printf` are builtins,
# so their arguments reach no process list. Every check comes before the first
# write, so a refusal changes nothing.
GITHUB_APP_KEYS="github-app-id=GITHUB_APP_ID github-app-slug=GITHUB_APP_SLUG
  github-app-client-id=GITHUB_APP_CLIENT_ID github-app-client-secret=GITHUB_APP_CLIENT_SECRET
  github-app-webhook-secret=GITHUB_APP_WEBHOOK_SECRET github-app-private-key=PEM"

github_app() {  # [replace]
  # `bash -x infra.sh` would print each value.
  { set +x; } 2>/dev/null
  local dir="$HOME/.metorite/secrets" want env pem f item id key v cur name names have new="" differ="" write=""
  case "${1:-}" in ""|replace) ;; *) fail "github-app takes no word but replace" ;; esac
  [ -n "$AROH_BASE_HOST" ] \
    || fail "$conf names no AROH_BASE_HOST, and a GitHub App serves one host. Use AROH_CONF=gcp.prod.conf. Nothing was written."
  # shellcheck source=deploy/gcp/envfile.sh
  . "$here/envfile.sh"
  env="$dir/github-app-aroh.env"; pem="$dir/github-app-aroh.pem"
  for f in "$env" "$pem"; do
    if [ ! -f "$f" ] || [ -L "$f" ]; then
      fail "$f is missing or is a symlink. Run: uv run python scripts/github_app_manifest.py --env aroh --owner <org>. Nothing was written."
    fi
  done
  # The last line of the name, as data: the file is never sourced.
  gh_line() { { grep -E "^$1=" "$env" || true; } | tail -1 | cut -d= -f2- | tr -d '\r'; }
  want="https://app.$AROH_BASE_HOST"
  [ "$(gh_line APP_PUBLIC_URL)" = "$want" ] \
    || fail "APP_PUBLIC_URL in $env is not $want, so this App is not the App of this stack. Nothing was written."
  for item in $GITHUB_APP_KEYS; do
    key="${item#*=}"
    [ "$key" != PEM ] || continue
    v="$(gh_line "$key")"
    # The characters that render_env.sh accepts. Else the VM would refuse it.
    [[ "$v" =~ ^[A-Za-z0-9._~-]+$ ]] || fail "$key in $env is empty or holds a character that is not allowed. Nothing was written."
  done
  rsa_private_key_ok "$pem" || fail "$pem is not an RSA private key in PEM form. Nothing was written."
  mode=apply; check
  names="$(gcloud secrets list "${P[@]}" --filter="name~$AROH_SECRET_PREFIX-github-app-" --format='value(name.basename())')" \
    || fail "gcloud could not list the secrets of $AROH_PROJECT. Nothing was written."
  for item in $GITHUB_APP_KEYS; do
    id="${item%%=*}"; key="${item#*=}"; name="$AROH_SECRET_PREFIX-$id"
    if ! grep -qx -- "$name" <<< "$names"; then new="$new $id"; write="$write $item"; continue; fi
    have="$(gcloud secrets versions list "$name" "${P[@]}" --filter="state=ENABLED" --limit=1 --format='value(name)')" \
      || fail "gcloud could not list the versions of $name. Nothing was written."
    if [ -z "$have" ]; then write="$write $item"; continue; fi
    cur="$(gcloud secrets versions access latest --secret="$name" "${P[@]}")" \
      || fail "gcloud could not read $name, so nobody can say if it differs. Nothing was written.
   Its newest version may be disabled or destroyed. Enable that version, or add a version by hand (gcloud secrets versions add $name). Then run the same command again."
    if [ "$key" = PEM ]; then v="$(cat "$pem")"; else v="$(gh_line "$key")"; fi
    if [ "$cur" = "$v" ]; then note "$name: has this value, kept"
    else differ="$differ $name"; write="$write $item"; fi
  done
  if [ -n "$differ" ] && [ "${1:-}" != replace ]; then
    fail "these secrets hold another value:$differ. Nothing was written.
   To rotate the App, run: AROH_CONF=$conf bash deploy/gcp/infra.sh github-app replace"
  fi
  for item in $write; do
    id="${item%%=*}"; key="${item#*=}"; name="$AROH_SECRET_PREFIX-$id"
    case " $new " in
      *" $id "*) gcloud secrets create "$name" "${P[@]}" --replication-policy=user-managed \
                   --locations="$AROH_REGION" --labels="$AROH_LABELS" >/dev/null \
                   || fail "could not make $name. Run the same command again: it goes on from here." ;;
    esac
    if [ "$key" = PEM ]; then gcloud secrets versions add "$name" "${P[@]}" --data-file=- < "$pem" >/dev/null
    else printf '%s' "$(gh_line "$key")" | gcloud secrets versions add "$name" "${P[@]}" --data-file=- >/dev/null; fi \
      || fail "could not write $name. Run the same command again: it goes on from here."
    note "$name: written"
  done
  say "Done. $SA_EMAIL must hold roles/secretmanager.secretAccessor on the six secrets. We never give it."
  note "The VM does not hold them yet. A release of a commit that is NOT live renders them (GITHUB_APP.md §2)."
  note "A release of the live commit renders nothing. For that commit: infra.sh redeploy <sha>, which resets the VM (downtime)."
}

# ── dbuser: the Cloud SQL user of the stack ─────────────────────────────────
# The stack owns its own user and databases on aroh-sql-test. It never uses
# AROH-1's user postgres or its databases. The user gets the value of the
# secret <prefix>-db-owner-password. The token and the body go to the Admin
# API in 0600 files and on stdin, never in argv: `gcloud sql users
# set-password --password=...` would put the password in the process list.
dbuser() {
  local name="$AROH_SECRET_PREFIX-db-owner-password" api code method url tmp
  exists gcloud secrets versions access latest --secret="$name" "${P[@]}" \
    || fail "$name has no value. Run: bash deploy/gcp/infra.sh secrets"
  api="https://sqladmin.googleapis.com/v1/projects/$AROH_PROJECT/instances/$AROH_SQL_INSTANCE/users"
  tmp="$(mktemp -d)"; chmod 0700 "$tmp"
  # EXIT, not RETURN: `fail` exits, and an exit runs no RETURN trap. The
  # token and the password must not stay on disk on an error path. The trap
  # runs after this function has returned, so it reads a global copy.
  DBUSER_TMP="$tmp"
  trap 'rm -rf "${DBUSER_TMP:-}"' EXIT
  ( umask 077
    printf 'header = "Authorization: Bearer %s"\nheader = "Content-Type: application/json"\n' \
      "$(gcloud auth print-access-token)" > "$tmp/curl.cfg"
    # The same value that render_env.sh gives the VM: no trailing newline,
    # and only the characters A-Z a-z 0-9 . _ ~ -. Else the two would differ.
    gcloud secrets versions access latest --secret="$name" "${P[@]}" \
      | python3 -I -c 'import json,re,sys
pw = sys.stdin.read().rstrip("\n")
if not re.fullmatch(r"[A-Za-z0-9._~-]+", pw):
    sys.exit(3)
print(json.dumps({"name": sys.argv[1], "password": pw}))' \
        "$AROH_SQL_OWNER" > "$tmp/user.json" ) \
    || fail "$name holds a character that render_env.sh refuses (use A-Z a-z 0-9 . _ ~ -), or the read failed"
  if gcloud sql users list --instance="$AROH_SQL_INSTANCE" "${P[@]}" --format='value(name)' 2>/dev/null \
      | grep -qx "$AROH_SQL_OWNER"; then
    method=PUT; url="$api?name=$AROH_SQL_OWNER"
  else
    method=POST; url="$api"
  fi
  case "$url" in "$api"|"$api?name=$AROH_SQL_OWNER") ;; *) fail "dbuser may call the users API only" ;; esac
  code="$(curl -sS -K "$tmp/curl.cfg" -X "$method" --data @"$tmp/user.json" -o "$tmp/out.json" -w '%{http_code}' "$url" || true)"
  rm -f "$tmp/curl.cfg" "$tmp/user.json"
  # The answer holds no secret: an Operation, or an error.
  local op msg
  msg="$(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print((d.get("error") or {}).get("message",""))' "$tmp/out.json" 2>/dev/null || true)"
  [ "$code" = 200 ] || fail "the Admin API answered HTTP $code to $method $AROH_SQL_OWNER: ${msg:-no message}"
  # HTTP 200 only says that the API took the request. The user exists when
  # the operation is DONE with no error (CLAUDE.md §3 rule 8).
  op="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("name",""))' "$tmp/out.json" 2>/dev/null || true)"
  [[ "$op" =~ ^[A-Za-z0-9-]+$ ]] || fail "the Admin API gave no operation name"
  gcloud sql operations wait "$op" "${P[@]}" --timeout=300 >/dev/null \
    || fail "the operation $op did not finish well. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  local st err
  st="$(gcloud sql operations describe "$op" "${P[@]}" --format='value(status)')" \
    || fail "could not read the operation $op. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  err="$(gcloud sql operations describe "$op" "${P[@]}" --format='value(error.errors[0].code)')" \
    || fail "could not read the operation $op. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  if [ "$st" != DONE ] || [ -n "$err" ]; then
    fail "the operation $op ended as '$st' ${err:+with the error $err}. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  fi
  gcloud sql users list --instance="$AROH_SQL_INSTANCE" "${P[@]}" --format='value(name)' | grep -qx "$AROH_SQL_OWNER" \
    || fail "the user $AROH_SQL_OWNER is not on $AROH_SQL_INSTANCE after the operation"
  note "Cloud SQL user $AROH_SQL_OWNER on $AROH_SQL_INSTANCE: $([ "$method" = POST ] && echo made || echo password set again) (operation $op DONE)"
}

status() {
  gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --format='yaml(status,machineType.basename(),labels,tags.items,networkInterfaces[0].networkIP,networkInterfaces[0].accessConfigs[0].natIP,metadata.items[].key)' || true
  gcloud compute firewall-rules list "${P[@]}" --filter="network~/$AROH_NETWORK\$ AND name~^aroh-" \
    --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list(),targetTags.list())' || true
  gcloud secrets list "${P[@]}" --filter="name~$AROH_SECRET_PREFIX-" --format='value(name)' || true
  # The VM itself, from its ops agent (task 6362): no SSH. Only when an agent
  # answers, so the status of a stack without one stays as it was.
  if [[ "$(ga_get agent | head -1)" == ready* ]]; then
    say "The VM, from its ops agent (live sha, units, disk, memory, last AROH-* lines)"
    local rc=0
    RELEASE_OUT="$(mktemp)"; trap 'rm -f "${RELEASE_OUT:-}" "${REQ_FILE:-}"; rm -rf "${RUN_DIR:-}"' EXIT
    vm_release_md status - - || rc=$?
    [ -s "$RELEASE_OUT" ] || ga_get status aroh-ops
    [ "$rc" = 0 ] || note "!! the status request ended with rc $rc"
  else
    note "no ops agent answers on $AROH_VM (the guest attribute aroh-release/agent is empty)"
  fi
}

redeploy() {
  local ref="${1:?redeploy needs a git ref, such as a commit SHA}"
  [[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || fail "the ref '$ref' holds a character that is not allowed"
  ref="$(ref_for_conf "$ref")"
  mode=apply; check
  gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --metadata="aroh-ref=$ref,enable-guest-attributes=TRUE" --metadata-from-file=startup-script="$here/startup.sh"
  # A reset is a hard restart. The VM holds no data (the database is Cloud
  # SQL), so nothing is lost. The startup script deploys $ref at boot.
  gcloud compute instances reset "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}"
  note "The VM restarts and deploys $ref. Follow it in the serial port:"
  note "gcloud compute instances tail-serial-port-output $AROH_VM --zone=$AROH_ZONE --project=$AROH_PROJECT"
}

# ── release / rollback: no VM restart (AROH-REL, task 6345) ─────────────────
# The VM runs deploy/gcp/release.sh as a transient unit, over IAP SSH. This
# side takes the Cloud SQL backup first (CLAUDE.md §3a rule 1), writes aroh-ref
# so that a later boot deploys the same commit, and copies each AROH-* line
# of the VM to Cloud Logging (log aroh-release). It never calls
# `instances reset`, `stop` or `start`. RELEASE.md is the runbook.

# The script that runs as root on the VM is deploy/gcp/remote_release.sh.
# Over SSH this side sends it on stdin. Over metadata the agent on the VM runs
# its own copy of it (aroh-ops-agent.sh).

# vm_release CMD SHA BACKUP: run remote_release.sh on the VM over the channel
# of AROH_RELEASE_VIA, keep its output in the file $RELEASE_OUT, and copy each
# AROH-* line to Cloud Logging. Over SSH the file holds member addresses
# (AROH-ORG), so it goes at the exit.
vm_release() {
  local rc=0 line
  RELEASE_OUT="$(mktemp)"
  trap 'rm -f "${RELEASE_OUT:-}" "${REQ_FILE:-}"; rm -rf "${RUN_DIR:-}"' EXIT
  if [ "$AROH_RELEASE_VIA" = metadata ]; then
    vm_release_md "$1" "$2" "$3" || rc=$?
  else
    gcloud compute ssh "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" --tunnel-through-iap \
      --command="sudo bash -s -- $1 $2 $3" < "$here/remote_release.sh" 2>&1 | tee "$RELEASE_OUT" || rc=$?
  fi
  grep -aE '^AROH-[A-Z-]+ ' "$RELEASE_OUT" | while IFS= read -r line; do
    gcloud logging write aroh-release "$AROH_VM: $line" "${P[@]}" --severity=NOTICE >/dev/null 2>&1 \
      || note "!! could not write to Cloud Logging: ${line:0:80}"
  done
  return "$rc"
}

# ga_get KEY [NS]: one guest attribute of the agent (NS/KEY, NS aroh-release
# by default), or nothing. The whole value: a multi-line value is a list.
ga_get() {
  gcloud compute instances get-guest-attributes "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --query-path="${2:-aroh-release}/$1" --format='value(value)' 2>/dev/null || true
}

# serial_follow ID [PORT PREFIX]: print the new lines "aroh-release[ID]: ..."
# of serial port 1 (or "PREFIX[ID]: ..." of PORT), without the prefix, from the
# byte offset in $SERIAL_OFF (port 1) or $SERIAL2_OFF (another port). Only
# whole lines count, so a line that the port still writes waits for the next call.
serial_follow() {
  local out port="${2:-1}" pre="${3:-aroh-release}" off
  if [ "$port" = 1 ]; then off="$SERIAL_OFF"; else off="$SERIAL2_OFF"; fi
  out="$(gcloud compute instances get-serial-port-output "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --port="$port" --start="$off" --format=json 2>/dev/null)" || return 0
  python3 -I -c '
import json, sys
rid, off, prefix = sys.argv[1], int(sys.argv[2]), sys.argv[3]
try:
    d = json.loads(sys.stdin.read())
except Exception:
    print(off); sys.exit(0)
data = (d.get("contents") or "").encode("utf-8", "replace")
start = int(d.get("start") or off)
if start > off:
    sys.stderr.write("!! the serial port dropped %d bytes before this read (its buffer is about 1 MB)\n" % (start - off))
cut = data.rfind(b"\n") + 1
pre = "%s[%s]: " % (prefix, rid)
for raw in data[:cut].decode("utf-8", "replace").splitlines():
    line = raw.strip("\r")
    i = line.find(pre)
    if i >= 0:
        sys.stderr.write(line[i + len(pre):] + "\n")
print(start + cut)
' "$1" "$off" "$pre" <<<"$out" 2> "$RUN_DIR/new" > "$RUN_DIR/off" || true
  tee -a "$RELEASE_OUT" < "$RUN_DIR/new"
  local next; next="$(cat "$RUN_DIR/off" 2>/dev/null)"
  if [[ "$next" =~ ^[0-9]+$ ]]; then
    if [ "$port" = 1 ]; then SERIAL_OFF="$next"; else SERIAL2_OFF="$next"; fi
  fi
  return 0
}

# vm_release_md CMD SHA BACKUP [FIELDS]: the metadata channel (task 6362). Write
# the request, then follow serial port 1 and the guest attributes until the
# agent says done. FIELDS is more JSON for logs and sql (task 6365), checked by
# the caller, such as ,"since":"6h","unit":"acb-gateway". Their rows come on
# serial port 2, read once the agent says done. It needs no SSH: setMetadata, getGuestAttributes and
# getSerialPortOutput on the project.
vm_release_md() {
  local cmd="$1" sha="$2" backup="$3" fields="${4:-}" id agent st t0 rc="" taken=0
  agent="$(ga_get agent | head -1)"
  if [[ "$agent" == boot-wait* ]]; then
    note "!! the boot deploy of $AROH_VM still runs. The agent takes requests after it. Wait, then run again. Nothing changed."
    return 4
  fi
  if [[ "$agent" != ready* ]]; then
    note "!! no release agent answers on $AROH_VM (the guest attribute aroh-release/agent is empty)."
    note "   The agent comes with the boot of a commit that has it: run ONE redeploy (RELEASE.md §9.4). Nothing changed on the VM."
    return 4
  fi
  st="$(ga_get state | head -1)"
  case "$st" in *" running "*) note "!! a request runs on $AROH_VM ($st). Wait for it. Nothing changed."; return 3 ;; esac
  RUN_DIR="$(mktemp -d)"
  SERIAL_OFF="$(gcloud compute instances get-serial-port-output "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --port=1 --start=0 --format='value(next)' 2>/dev/null || echo 0)"
  [[ "$SERIAL_OFF" =~ ^[0-9]+$ ]] || SERIAL_OFF=0
  SERIAL2_OFF=0
  if [ -n "$fields" ]; then
    SERIAL2_OFF="$(gcloud compute instances get-serial-port-output "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
      --port=2 --start=0 --format='value(next)' 2>/dev/null || echo 0)"
    [[ "$SERIAL2_OFF" =~ ^[0-9]+$ ]] || SERIAL2_OFF=0
  fi
  id="$(date -u +%Y%m%dT%H%M%SZ)-$cmd-${sha:0:12}"
  REQ_FILE="$RUN_DIR/request.json"
  # "by" names the operator with no e-mail address: project viewers read the
  # console. The audit log of setMetadata holds the Google identity.
  local by; by="$(printf '%s.%s' "$(id -un)" "$(hostname -s)" | tr -c 'A-Za-z0-9._-' '_' | cut -c1-64)"
  printf '{"id":"%s","cmd":"%s","sha":"%s","backup":"%s","at":%s,"by":"%s"%s}\n' \
    "$id" "$cmd" "$sha" "$backup" "$(date +%s)" "$by" "$fields" > "$REQ_FILE"
  note "request $id (agent: $agent)"
  gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --metadata-from-file=aroh-release-request="$REQ_FILE" >/dev/null \
    || { note "!! could not write the request. Nothing changed."; return 5; }
  t0="$(date +%s)"
  while :; do
    sleep 5
    serial_follow "$id"
    st="$(ga_get state | head -1)"
    case "$st" in
      "$id done "*) rc="${st##* }"; sleep 3; serial_follow "$id"; break ;;
      "$id "*) taken=1 ;;
    esac
    if [ "$taken" = 0 ] && [ $(( $(date +%s) - t0 )) -gt 180 ]; then
      # Remove the key only while it still holds this id: a second operator
      # may have written a newer request. Then read the state once more: the
      # agent may have taken it just before the removal.
      if gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
           --format='value(metadata.items.aroh-release-request)' 2>/dev/null | grep -qF "\"$id\""; then
        gcloud compute instances remove-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" --keys=aroh-release-request >/dev/null 2>&1 || true
      fi
      case "$(ga_get state | head -1)" in
        "$id "*) taken=1; continue ;;
      esac
      note "!! the agent did not take request $id in 180 s. The request is removed, or the key holds another request now. The agent refuses $id after 15 min."
      return 5
    fi
    if [ $(( $(date +%s) - t0 )) -gt 3600 ]; then
      note "!! request $id runs for more than 60 min. It may still run: read the guest attribute aroh-release/state."
      return 6
    fi
  done
  # logs and sql: the rows on serial port 2, up to the end line of this id.
  if [ -n "$fields" ]; then
    local _
    for _ in $(seq 1 60); do
      serial_follow "$id" 2 aroh-ops
      grep -q '^AROH-OPS-END ' "$RELEASE_OUT" && break
      sleep 3
    done
    grep -q '^AROH-OPS-END ' "$RELEASE_OUT" \
      || note "!! serial port 2 gave no end line. The agent says: $(ga_get result aroh-ops | head -1)"
  fi
  # The serial port can lose a line. The guest attribute holds the AROH-* lines.
  if [ "$cmd" = release ] || [ "$cmd" = rollback ] && ! grep -q '^AROH-REMOTE ' "$RELEASE_OUT"; then
    note "the serial port gave no AROH-REMOTE line. The AROH-* lines of the guest attribute:"
    ga_get lines | tee -a "$RELEASE_OUT"
  fi
  rm -rf "$RUN_DIR"
  [[ "$rc" =~ ^[0-9]+$ ]] || rc=99
  return "$rc"
}

release() {
  local ref="${1:?release needs a git ref, such as a commit SHA}" sha bid bstatus
  [[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || fail "the ref '$ref' holds a character that is not allowed"
  # A release always pins a sha, on test and on production (pin_ref).
  sha="$(pin_ref "$ref")"
  mode=apply; check
  say "1. The Cloud SQL backup of $AROH_SQL_INSTANCE, before any migration"
  gcloud sql backups create --instance="$AROH_SQL_INSTANCE" "${P[@]}" \
    --description="aroh release ${sha:0:12}" >/dev/null \
    || fail "the backup failed. Nothing changed on the VM."
  read -r bid bstatus < <(gcloud sql backups list --instance="$AROH_SQL_INSTANCE" "${P[@]}" \
    --filter="description='aroh release ${sha:0:12}'" --sort-by=~windowStartTime --limit=1 \
    --format='value(id,status)' 2>/dev/null || true) || true
  { [ "${bstatus:-}" = SUCCESSFUL ] && [[ "${bid:-}" =~ ^[0-9]+$ ]]; } \
    || fail "the backup is not SUCCESSFUL (id '${bid:-none}', status '${bstatus:-none}'). Nothing changed on the VM."
  printf 'AROH-BACKUP instance=%s id=%s status=%s sha=%s\n' "$AROH_SQL_INSTANCE" "$bid" "$bstatus" "$sha"
  gcloud logging write aroh-release "$AROH_VM: AROH-BACKUP instance=$AROH_SQL_INSTANCE id=$bid status=$bstatus sha=$sha" \
    "${P[@]}" --severity=NOTICE >/dev/null 2>&1 || note "!! could not write AROH-BACKUP to Cloud Logging"
  say "2. The startup script of this checkout (aroh-ref stays until the switch)"
  gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --metadata-from-file=startup-script="$here/startup.sh" >/dev/null
  say "3. release.sh on $AROH_VM, over $AROH_RELEASE_VIA"
  local rc=0
  vm_release release "$sha" "$bid" || rc=$?
  ref_follows_live
  [ "$rc" = 0 ] || fail "the release did not switch, or its after phase failed. Read the output above. The AROH-SWITCH line says which."
}

# ref_follows_live: aroh-ref names the commit that serves, so a boot deploys
# what serves and never a refused commit. It reads the live folder from the
# VM (AROH-LIVE), or over a new SSH call when the first one dropped.
ref_follows_live() {
  local live
  live="$(tr -d '\r' < "$RELEASE_OUT" | sed -nE 's/^AROH-LIVE sha=([0-9a-f]{40})$/\1/p' | tail -1)"
  if ! [[ "$live" =~ ^[0-9a-f]{40}$ ]] && [ "$AROH_RELEASE_VIA" = metadata ]; then
    # The agent writes the live sha after each run, so it is safe to read
    # only when no request runs.
    case "$(ga_get state | head -1)" in
      *" running "*) note "a request still runs on $AROH_VM. aroh-release/live is not read." ;;
      *) live="$(ga_get live | head -1)" ;;
    esac
  elif ! [[ "$live" =~ ^[0-9a-f]{40}$ ]]; then
    # The SSH session dropped. The release unit may still run, and the live
    # folder changes at its switch. So read it only when no release runs:
    # the VM prints "busy" while one does, and then nothing is written.
    note "the SSH session gave no AROH-LIVE line. Reading the live folder once no release runs (up to 60 min)"
    # shellcheck disable=SC2016  # the text runs on the VM
    live="$(gcloud compute ssh "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" --tunnel-through-iap \
      --command='for i in $(seq 1 720); do [ -z "$(systemctl list-units --plain --no-legend --state=active,activating "aroh-release-[0-9]*")" ] && { basename "$(readlink /opt/acb/app)"; exit 0; }; sleep 5; done; echo busy' \
      2>/dev/null | tr -d '\r' | tail -1 || true)"
  fi
  if [[ "$live" =~ ^[0-9a-f]{40}$ ]]; then
    gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" --metadata="aroh-ref=$live" >/dev/null \
      || { note "!! could not write aroh-ref=$live. Set it by hand before any restart."; return 0; }
    note "aroh-ref=$live: the commit that serves, so a later boot deploys it"
  else
    note "!! could not read the live commit of $AROH_VM. aroh-ref is NOT changed. Set it by hand to the live sha before any restart:"
    note "   ssh, then readlink /opt/acb/app"
  fi
}

# ops CMD ARG [UNIT]: logs and sql over the metadata channel (task 6365). The
# rows print on stdout. They come from serial port 2, which project viewers
# read, so the agent sends only allow-listed fields, through its redact filter.
ops() {
  local cmd="$1" fields rc=0
  mode=apply; check
  case "$cmd" in
    logs)
      [[ "${2:-}" =~ ^[1-9][0-9]{0,3}[mhd]$ ]] || fail "logs SINCE [UNIT]: SINCE like 30m, 6h or 2d (at most 7d)"
      [[ "${3:-acb-gateway}" =~ ^(acb|acb-[a-z-]+|caddy)$ ]] || fail "logs: UNIT is acb, acb-* or caddy"
      fields=",\"since\":\"$2\",\"unit\":\"${3:-acb-gateway}\"" ;;
    sql)
      [[ "${2:-}" =~ ^[a-z_]{1,64}$ ]] || fail "sql TEMPLATE: agent_run_timings, agent_run_summary, member_changes, router_steps or router_usage_summary"
      fields=",\"template\":\"$2\"" ;;
    report)
      [ "${2:-}" = signin_landing ] || fail "report NAME: signin_landing"
      fields=",\"report\":\"$2\"" ;;
    restart)
      [[ "${2:-}" =~ ^(acb|acb-[a-z-]+)$ ]] || fail "restart UNIT: acb or an acb-* unit, such as acb-gateway"
      fields=",\"unit\":\"$2\"" ;;
    flags)
      fields=",\"what\":\"names\"" ;;
  esac
  [ "$AROH_RELEASE_VIA" = metadata ] || [[ "$(ga_get agent | head -1)" == ready* ]] \
    || fail "$cmd needs the ops agent of $AROH_VM (RELEASE.md §11)"
  say "$cmd on $AROH_VM, over metadata (rows from serial port 2)"
  RELEASE_OUT="$(mktemp)"; trap 'rm -f "${RELEASE_OUT:-}" "${REQ_FILE:-}"; rm -rf "${RUN_DIR:-}"' EXIT
  vm_release_md "$cmd" - - "$fields" || rc=$?
  [ "$rc" = 0 ] || fail "$cmd ended with rc $rc. Read the output above."
}

rollback() {
  local rc=0
  mode=apply; check
  say "Rollback on $AROH_VM, over $AROH_RELEASE_VIA"
  vm_release rollback - - || rc=$?
  ref_follows_live
  [ "$rc" = 0 ] || fail "the rollback did not switch. Read the output above."
}

case "$cmd" in
  plan)     say "PLAN: nothing runs. Each command that apply and vm run:"; mode=plan; infra; vm ;;
  check)    check ;;
  apply)    mode=apply; check; infra; say "Done. Next: bash deploy/gcp/infra.sh secrets" ;;
  vm)       mode=apply; check; vm ;;
  secrets)  mode=apply; check; secrets ;;
  github-app) github_app "${1:-}" ;;
  dbuser)   mode=apply; check; dbuser ;;
  status)   mode=apply; check; status ;;
  psc)      mode=apply; check; psc ;;
  configure) mode=apply; check; configure "${1:-}" ;;
  credit-contact) mode=apply; check; credit_contact ;;
  redeploy) redeploy "${1:-}" ;;
  release)  release "${1:-}" ;;
  rollback) rollback ;;
  logs)     ops logs "${1:-}" "${2:-}" ;;
  sql)      ops sql "${1:-}" ;;
  report)   ops report "${1:-}" ;;
  restart)  ops restart "${1:-}" ;;
  flags)    ops flags ;;
  *) fail "unknown command '$cmd'. Use plan, check, apply, secrets, github-app, dbuser, psc, vm, configure, credit-contact, status, redeploy, release, rollback, logs, sql, report, restart or flags." ;;
esac
