# The shared helpers of the Aroh VM scripts (AROH-2, task 4239).
# bootstrap.sh, render_env.sh and deploy.sh source this file. They run as root
# on the VM aroh-app-test only. Nothing here runs on the Hostinger box.
# shellcheck shell=bash disable=SC2034

# Two clones of one commit (startup.sh). Root runs code from SRC only. The app
# runs from APP, which acb owns, so root runs no file of APP.
SRC=/usr/local/lib/aroh/src
APP=/opt/acb/app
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

# The demo seed (deploy.sh step 8). `demo` (the default) seeds the two
# made-up organizations, as on the test stack. `none` seeds nothing: Aroh
# production starts empty, and a person makes the first real organization in
# the operator console (Ishaan, answer 145bd028, task 4257).
seed_mode() {
  local m
  m="$(md instance/attributes/aroh-seed)"
  case "${m:-demo}" in demo|none) printf '%s' "${m:-demo}" ;; *) fail "aroh-seed must be demo or none" ;; esac
}

# The deployment label that the operator console offers by default.
deployment_label() {
  local l
  l="$(md instance/attributes/aroh-deployment-label)"
  l="${l:-aroh-test}"
  [[ "$l" =~ ^aroh-[a-z0-9-]+$ ]] || fail "aroh-deployment-label '$l' must start with aroh-"
  printf '%s' "$l"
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
