# The shared helpers of the Aroh VM scripts (AROH-2, task 4239).
# bootstrap.sh, render_env.sh and deploy.sh source this file. They run as root
# on the VM aroh-app-test only. Nothing here runs on the Hostinger box.
# shellcheck shell=bash disable=SC2034

# Two clones of one commit (startup.sh). Root runs code from SRC only. The app
# runs from APP, which acb owns, so root runs no file of APP.
SRC=/usr/local/lib/aroh/src
# APP is the live path that every unit names. In the release layout (AROH-REL,
# task 6345) it is a symlink to RELEASES/<sha>. release.sh builds the next
# release in its own folder, and sets AROH_APP_DIR to that folder for the
# build steps only. Any other value stops the script.
APP_LINK=/opt/acb/app
AROH_RELEASES=/opt/aroh/releases
AROH_SHARED=/opt/aroh/shared
# The street map file (task 6441). It sits outside each release folder, so a
# release, a rollback and a VM reset keep it. deploy.sh step 6b places it, and
# render_env.sh names it as MAPS_PMTILES_PATH of the gateway. The path holds
# in the old layout too: step 4c makes /opt/aroh/shared on each box.
AROH_STREET_MAP="$AROH_SHARED/maps/street_map.pmtiles"
APP="${AROH_APP_DIR:-$APP_LINK}"
[[ "$APP" == "$APP_LINK" || "$APP" =~ ^/opt/aroh/releases/[0-9a-f]{40}$ ]] \
  || { printf '\n!! [aroh] AROH_APP_DIR must be %s or %s/<sha>, not %s\n' "$APP_LINK" "$AROH_RELEASES" "$APP" >&2; exit 1; }
GCP_DIR="$SRC/deploy/gcp"
HOSTINGER_DIR="$SRC/deploy/hostinger"
AROH_ETC=/etc/aroh
AROH_RUN=/run/aroh

MD=http://metadata.google.internal/computeMetadata/v1
md() { curl -fsS -H 'Metadata-Flavor: Google' "$MD/$1" 2>/dev/null || true; }
say()  { printf '\n==> [aroh] %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
fail() { printf '\n!! [aroh] %s\n' "$*" >&2; exit 1; }
as_acb() { sudo -u acb -H "$@"; }

# Refuse anywhere but a root shell on an aroh-* VM of Google Cloud. The
# Hostinger box has no Google metadata server, so the name read is empty there.
require_aroh_vm() {
  [ "$(id -u)" = 0 ] || fail "run as root"
  local name
  name="$(md instance/name)"
  case "$name" in aroh-*) ;; *) fail "this is not an aroh-* VM on Google Cloud (name '${name:-none}'). Refusing." ;; esac
  [ -d "$APP/.git" ] || fail "$APP is not a checkout. startup.sh makes it."
  [ -d "$SRC/.git" ] || fail "$SRC is not a checkout. startup.sh makes it."
  if [ "$(stat -c %u "$SRC")" != 0 ] || [ "$(stat -c %u "$SRC/.git")" != 0 ]; then
    fail "$SRC is not owned by root"
  fi
  case "$(readlink -f "${BASH_SOURCE[1]:-$0}")" in
    "$SRC"/*) ;;
    *) fail "run the root scripts from $SRC, the root clone, never from $APP" ;;
  esac
  install -d -m 0700 -o root -g root "$AROH_RUN"
}

# The commit of the root clone. The app clone must be at the same one.
src_sha() { git -C "$SRC" rev-parse HEAD; }

# The base host name of the stack. There is no domain yet (task 4239), so the
# default is the sslip.io name of the external IP: 34.1.2.3 -> 34-1-2-3.sslip.io.
# sslip.io answers each such name with the IP inside it. So no DNS record is
# made, and Caddy gets a real Let's Encrypt certificate for each host.
# The metadata key aroh-base-host overrides it (a real domain, later).
base_host() {
  local h ip
  h="$(md instance/attributes/aroh-base-host)"
  if [ -z "$h" ]; then
    ip="$(md instance/network-interfaces/0/access-configs/0/external-ip)"
    [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "the VM has no external IP, and the metadata sets no aroh-base-host"
    h="${ip//./-}.sslip.io"
  fi
  [[ "$h" =~ ^[a-z0-9.-]+$ ]] || fail "the base host '$h' holds a character that is not allowed"
  printf '%s' "$h"
}

# TLS: `acme` (the default) asks Let's Encrypt. `internal` makes Caddy sign
# its own certificate, for a test with no outbound ACME. The browser then
# shows a warning once.
tls_mode() {
  local m
  m="$(md instance/attributes/aroh-tls)"
  case "${m:-acme}" in acme|internal) printf '%s' "${m:-acme}" ;; *) fail "aroh-tls must be acme or internal" ;; esac
}

# md_key PATH: like md, but STRICT. HTTP 200 prints the value, HTTP 404 (the
# key is not set) prints nothing, and any other answer is retried, then stops
# the boot. md turns every error into "", and for a key that decides between
# the demo seed and production, an error must never read as "not set".
md_key() {
  local out code="" _
  out="$(mktemp -p "$AROH_RUN")"
  for _ in 1 2 3 4 5; do
    code="$(curl -sS -o "$out" -w '%{http_code}' -m 5 -H 'Metadata-Flavor: Google' "$MD/$1" 2>/dev/null || true)"
    case "$code" in
      200) cat "$out"; rm -f "$out"; return 0 ;;
      404) rm -f "$out"; return 0 ;;
    esac
    sleep 2
  done
  rm -f "$out"
  fail "the metadata server gave no clear answer for $1 (HTTP ${code:-none}). Stopping, to be safe."
}

# The project that the demo seed may run in: the test stack only.
AROH_DEMO_PROJECT=metorite-513907

# The demo seed (deploy.sh step 8). `demo` (the default) seeds the two
# made-up organizations, as on the test stack. `none` seeds nothing: Aroh
# production gets no demo tenant, and a person makes the first real
# organization in the operator console (Ishaan, answer 145bd028, task 4257).
# It fails CLOSED: `demo` runs only in the test project, so a production VM
# whose key cannot be read stops, and never seeds.
seed_mode() {
  local m project
  # `|| exit 1`: errexit is off inside a command substitution, so a failed
  # inner read must end this function by hand.
  m="$(md_key instance/attributes/aroh-seed)" || exit 1
  m="${m:-demo}"
  case "$m" in demo|none) ;; *) fail "aroh-seed must be demo or none" ;; esac
  if [ "$m" = demo ]; then
    project="$(md_key project/project-id)" || exit 1
    [ "$project" = "$AROH_DEMO_PROJECT" ] \
      || fail "the demo seed runs only in $AROH_DEMO_PROJECT, and this VM is in '${project:-none}'. Set aroh-seed=none."
  fi
  printf '%s' "$m"
}

# The deployment label that the operator console offers by default.
deployment_label() {
  local l
  l="$(md_key instance/attributes/aroh-deployment-label)" || exit 1
  l="${l:-aroh-test}"
  [[ "$l" =~ ^aroh-[a-z0-9-]+$ ]] || fail "aroh-deployment-label '$l' must start with aroh-"
  printf '%s' "$l"
}

# The ACB_ENV of the stack: `staging` (the default, the test stack) or `prod`
# (Aroh production, task 4927). Only `dev` changes behaviour in the code, so
# both are safe; the value is what /health reports.
acb_env() {
  local e
  e="$(md_key instance/attributes/aroh-acb-env)" || exit 1
  case "${e:-staging}" in staging|prod) printf '%s' "${e:-staging}" ;; *) fail "aroh-acb-env must be staging or prod" ;; esac
}

# The first organization of a stack with no seed (deploy.sh step 8c): its
# name, its domain and its extra admins, from the metadata. Each one is empty
# when the key is not set, and then step 8c changes nothing.
org_name() {
  local n
  n="$(md_key instance/attributes/aroh-org-name)" || exit 1
  [ -z "$n" ] || [[ "$n" =~ ^[A-Za-z0-9][A-Za-z0-9\ .\&-]{0,79}$ ]] || fail "aroh-org-name '$n' holds a character that is not allowed"
  printf '%s' "$n"
}
org_domain() {
  local d
  d="$(md_key instance/attributes/aroh-org-domain)" || exit 1
  [ -z "$d" ] || [[ "$d" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] || fail "aroh-org-domain '$d' is not a domain"
  printf '%s' "$d"
}
# The admins, separated by ";" (a comma would split the gcloud --metadata list).
org_admins() {
  local a e
  a="$(md_key instance/attributes/aroh-org-admins)" || exit 1
  for e in ${a//;/ }; do
    [[ "$e" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "aroh-org-admins holds '$e', which is not an address"
  done
  printf '%s' "${a//;/ }"
}

# The members who may connect Gmail (task 5935, the live test of EM-G7b).
# infra.sh writes the key always, with `none` for no list. A missing, empty
# or `none` key prints nothing, and the render then keeps Gmail off. The
# function checks each address as org_admins does. It prints the list with a
# comma between addresses, the form of EMAIL_GMAIL_CONNECT_MEMBERS.
gmail_connect_members() {
  local a e out=""
  a="$(md_key instance/attributes/aroh-gmail-connect-members)" || exit 1
  [ "$a" != none ] || a=""
  local IFS=$'; \t\n'
  set -f
  for e in $a; do
    [[ "$e" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "aroh-gmail-connect-members holds '$e', which is not an address"
    out="${out:+$out,}$e"
  done
  set +f
  printf '%s' "$out"
}

# org_ids KEY: the org ids that the metadata key KEY names, separated by ","
# for the gateway. `none` or no key is empty. Each entry must be a lower-case
# org id, so "*" (every org) can never reach CRM_ORGS or KNOWLEDGE_ORGS.
org_ids() {
  local a e out=""
  a="$(md_key "instance/attributes/$1")" || exit 1
  [ "$a" != none ] || a=""
  local IFS=$'; \t\n'
  set -f
  for e in $a; do
    [[ "$e" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || fail "$1 holds '$e', which is not an org id"
    out="${out:+$out,}$e"
  done
  set +f
  printf '%s' "$out"
}

# org_aliases KEY: the slug=orgid entries that the metadata key KEY names,
# separated by "," for the gateway (GATEWAY_OPERATOR_ORG_ALIASES, task 6417).
# `none` or no key is empty. A malformed entry stops the render.
org_aliases() {
  local a e out=""
  a="$(md_key "instance/attributes/$1")" || exit 1
  [ "$a" != none ] || a=""
  local IFS=$'; \t\n'
  set -f
  for e in $a; do
    [[ "$e" =~ ^[a-z0-9][a-z0-9-]{0,62}=[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
      || fail "$1 holds '$e', which is not slug=orgid"
    out="${out:+$out,}$e"
  done
  set +f
  printf '%s' "$out"
}

# The private address of the Cloud SQL instance, from the metadata that infra.sh set.
sql_host() {
  local h
  h="$(md instance/attributes/aroh-sql-host)"
  [[ "$h" =~ ^10\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "aroh-sql-host '${h:-none}' is not a private 10.x address. Cloud SQL must use its private IP."
  printf '%s' "$h"
}

# val NAME FILE: the value of the last NAME= line, or nothing.
val() { { grep -E "^$1=" "$2" 2>/dev/null || true; } | tail -1 | cut -d= -f2-; }

# opens_an_org VALUE: 0 when the comma list VALUE holds `*` or one org id,
# as the gateway reads a list of orgs (team_channels/flags.py _listed). An
# empty list, or a list of commas, opens no org (AROH-WA, task 6398).
opens_an_org() {
  local item items
  [ -n "$1" ] || return 1
  IFS=, read -ra items <<< "$1"
  for item in "${items[@]}"; do
    item="${item//[[:space:]]/}"
    [ "$item" != "*" ] || return 0
    [[ ! "$item" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]] || return 0
  done
  return 1
}

# tell_stop ENV-FILE PORT: the gateway on PORT tells the Console that we stop
# something now, so an AI answer that this cuts is free (task 7069). Call it
# before a stop of a front end or of Caddy. The gateway says it again in its own
# stop step. 3 s at most, and a failure never stops a release.
tell_stop() {
  local out
  out="$(
    # shellcheck source=deploy/gcp/envfile.sh
    . "$GCP_DIR/envfile.sh"
    export_names "$1" GATEWAY_INTERNAL_TOKEN
    GATEWAY_DRAIN_URL="http://127.0.0.1:$2/internal/drain" bash "$GCP_DIR/../hostinger/gateway-drain.sh" cut
  )" 2>/dev/null || true
  case "$out" in
    *"the Console knows"*) note "the Console knows that we stop: a cut answer is free" ;;
    *) note "the Console did NOT take the stop notice from port $2: a cut answer takes the estimate" ;;
  esac
}
