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

# The private address of the Cloud SQL instance, from the metadata that infra.sh set.
sql_host() {
  local h
  h="$(md instance/attributes/aroh-sql-host)"
  [[ "$h" =~ ^10\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "aroh-sql-host '${h:-none}' is not a private 10.x address. Cloud SQL must use its private IP."
  printf '%s' "$h"
}

# val NAME FILE: the value of the last NAME= line, or nothing.
val() { { grep -E "^$1=" "$2" 2>/dev/null || true; } | tail -1 | cut -d= -f2-; }
