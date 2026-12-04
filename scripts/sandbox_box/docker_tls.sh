#!/usr/bin/env bash
# Docker over TLS on the sandbox box (task 5057, agent_sandbox.md §4.6).
#
# dockerd listens on the unix socket and on tcp://<internal ip>:2376 only,
# with --tlsverify, so a client needs a certificate that this box's CA signed.
# The CA, the server and client keys are made ON THE BOX. Every key file is
# mode 0600 and root-owned. This script never prints a key or a certificate.
# The client set (ca.pem, cert.pem, key.pem) waits in CLIENT_DIR until the
# owner says how it reaches the broker (docs/secrets_drop.md).
#
# ufw allows TCP 2376 from ONE named source only (SANDBOX_DOCKER_CLIENT_CIDR,
# a private address or a /24 or smaller private network). With
# SANDBOX_DOCKER_CLIENT_IFACE set, the rule also names the interface the
# source must arrive on. The route of SBX-G10 (owner answer bc0016e4) is
# WireGuard: source 10.77.0.1, interface wg-sbx (wireguard.sh).
#
# Usage:
#   docker_tls.sh --print    print the plan, change nothing (default)
#   docker_tls.sh --check    exit 0 when the certs, the modes, the listener
#                            and the ufw rule are in place
#   docker_tls.sh --apply    make the certs (once), write daemon.json, the
#                            docker.service drop-in, the ufw rule, restart
#                            (root, gates WS43-G1 and SBX-G10)
#   docker_tls.sh --rotate   make new certs; the old client set stops working
#                            (root, gates WS43-G1 and SBX-G10)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

# The two dirs can move for the fence test only (stub tools, no root).
readonly TLS_DIR="${SANDBOX_BOX_TLS_DIR:-/etc/docker/tls}"
readonly CLIENT_DIR="${SANDBOX_BOX_CLIENT_DIR:-/root/metorite-sandbox-client}"
readonly DROPIN=/etc/systemd/system/docker.service.d/metorite-tls.conf
readonly PORT=2376
readonly DAYS=825
readonly UFW_COMMENT=metorite-docker-tls
# The interface of the last apply, so a later --apply, --rotate or --check
# without SANDBOX_DOCKER_CLIENT_IFACE keeps the binding. Read as data.
readonly TLS_ENV="${SANDBOX_BOX_TLS_ENV:-$SANDBOX_BOX_ETC/docker_tls.env}"

client_cidr() {
  local raw="${SANDBOX_DOCKER_CLIENT_CIDR:-}" ip bits
  if [[ -z "$raw" ]]; then
    echo "refused: set SANDBOX_DOCKER_CLIENT_CIDR to the one source of the broker" >&2
    exit 4
  fi
  ip="${raw%/*}"; bits=32
  [[ "$raw" == */* ]] && bits="${raw#*/}"
  if [[ ! "$bits" =~ ^[0-9]+$ ]] || (( bits < 24 || bits > 32 )) || ! is_private_v4 "$ip"; then
    echo "refused: SANDBOX_DOCKER_CLIENT_CIDR must be a private /24 to /32, got '$raw'" >&2
    exit 4
  fi
  printf '%s/%s\n' "$ip" "$bits"
}

# The interface of the one source, or nothing. A plain Linux name only.
client_iface() {
  local i
  if [[ -n "${SANDBOX_DOCKER_CLIENT_IFACE+set}" ]]; then
    i="$SANDBOX_DOCKER_CLIENT_IFACE"
  elif [[ -f "$TLS_ENV" ]]; then
    i="$(sed -n 's/^SANDBOX_DOCKER_CLIENT_IFACE=//p' "$TLS_ENV" | head -1)"
  else
    i=""
  fi
  if [[ -n "$i" && ! "$i" =~ ^[a-z][a-z0-9-]{0,14}$ ]]; then
    echo "refused: SANDBOX_DOCKER_CLIENT_IFACE must be an interface name, got '$i'" >&2
    exit 4
  fi
  printf '%s\n' "$i"
}

# The ufw words of the one rule: "in on <iface>" when an interface is set.
ufw_rule() {
  local src="$1" addr="$2" iface="$3"
  if [[ -n "$iface" ]]; then
    printf '%s\n' allow in on "$iface" from "$src" to "$addr" port "$PORT" proto tcp comment "$UFW_COMMENT"
  else
    printf '%s\n' allow from "$src" to "$addr" port "$PORT" proto tcp comment "$UFW_COMMENT"
  fi
}

# The WireGuard tunnel source (10.77.0.0/24) is valid only on its interface.
tunnel_needs_iface() {
  if [[ "$1" == 10.77.0.* && -z "$2" ]]; then
    echo "refused: the tunnel source $1 needs SANDBOX_DOCKER_CLIENT_IFACE=wg-sbx" >&2
    exit 4
  fi
}

print_plan() {
  local addr src iface
  addr="$(box_addr)"; src="$(client_cidr)"; iface="$(client_iface)"
  tunnel_needs_iface "$src" "$iface"
  cat <<PLAN
openssl: CA (EC P-384, $DAYS days) in $TLS_DIR/ca.pem, key $TLS_DIR/ca-key.pem (0600)
openssl: server cert, SAN IP:$addr, extendedKeyUsage serverAuth, in $TLS_DIR/server-*.pem (key 0600)
openssl: client cert, CN metorite-sandbox-broker, extendedKeyUsage clientAuth, in $CLIENT_DIR (0700 dir, 0600 files)
daemon.json: hosts unix:///var/run/docker.sock and tcp://$addr:$PORT, tlsverify
drop-in: $DROPIN (ExecStart without -H fd://)
interface: ${iface:-none} (recorded in $TLS_ENV; set SANDBOX_DOCKER_CLIENT_IFACE= to clear it)
ufw $(ufw_rule "$src" "$addr" "$iface" | tr '\n' ' ')
PLAN
}

make_certs() {
  local addr="$1" tmp old_umask
  old_umask="$(umask)"
  umask 077
  install -d -m 0700 "$TLS_DIR" "$CLIENT_DIR"
  tmp="$(mktemp -d)"
  openssl ecparam -name secp384r1 -genkey -noout -out "$TLS_DIR/ca-key.pem" 2>/dev/null
  openssl req -new -x509 -sha384 -days "$DAYS" -key "$TLS_DIR/ca-key.pem" \
    -subj "/CN=metorite-sandbox-ca" -out "$TLS_DIR/ca.pem" 2>/dev/null
  openssl ecparam -name secp384r1 -genkey -noout -out "$TLS_DIR/server-key.pem" 2>/dev/null
  openssl req -new -key "$TLS_DIR/server-key.pem" -subj "/CN=$addr" -out "$tmp/server.csr" 2>/dev/null
  printf 'subjectAltName=IP:%s\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature\n' "$addr" >"$tmp/server.ext"
  openssl x509 -req -sha384 -days "$DAYS" -in "$tmp/server.csr" -CA "$TLS_DIR/ca.pem" \
    -CAkey "$TLS_DIR/ca-key.pem" -CAcreateserial -extfile "$tmp/server.ext" \
    -out "$TLS_DIR/server-cert.pem" 2>/dev/null
  openssl ecparam -name secp384r1 -genkey -noout -out "$CLIENT_DIR/key.pem" 2>/dev/null
  openssl req -new -key "$CLIENT_DIR/key.pem" -subj "/CN=metorite-sandbox-broker" -out "$tmp/client.csr" 2>/dev/null
  printf 'extendedKeyUsage=clientAuth\nkeyUsage=digitalSignature\n' >"$tmp/client.ext"
  openssl x509 -req -sha384 -days "$DAYS" -in "$tmp/client.csr" -CA "$TLS_DIR/ca.pem" \
    -CAkey "$TLS_DIR/ca-key.pem" -CAcreateserial -extfile "$tmp/client.ext" \
    -out "$CLIENT_DIR/cert.pem" 2>/dev/null
  cp "$TLS_DIR/ca.pem" "$CLIENT_DIR/ca.pem"
  rm -rf "$tmp" "$TLS_DIR/ca.srl"
  chmod 0600 "$TLS_DIR"/*.pem "$CLIENT_DIR"/*.pem
  chown -R root:root "$TLS_DIR" "$CLIENT_DIR"
  umask "$old_umask"
}

# Delete every ufw rule of this script, so a new source replaces the old one.
drop_ufw_rules() {
  local n
  while n="$(ufw status numbered | grep -F "# $UFW_COMMENT" | head -1 | sed -E 's/^\[ *([0-9]+)\].*/\1/')" && [[ -n "$n" ]]; do
    [[ "$n" =~ ^[0-9]+$ ]] || { echo "cannot read the ufw rule number from: $n" >&2; return 1; }
    ufw --force delete "$n" >/dev/null
  done
}

apply() {
  local rotate="$1" addr src iface tmp
  local -a rule
  need_gate WS43-G1
  need_gate SBX-G10
  need_root --apply
  addr="$(box_addr)"; src="$(client_cidr)"; iface="$(client_iface)"
  tunnel_needs_iface "$src" "$iface"
  mapfile -t rule < <(ufw_rule "$src" "$addr" "$iface")
  if [[ "$rotate" == 1 || ! -f "$TLS_DIR/server-cert.pem" || ! -f "$CLIENT_DIR/key.pem" ]]; then
    make_certs "$addr"
    echo "certs made on the box (not printed)"
  fi
  # The ufw rule first: a failure here stops before any Docker change.
  drop_ufw_rules
  ufw "${rule[@]}" >/dev/null
  install -d -m 0755 "$(dirname "$TLS_ENV")"
  printf 'SANDBOX_DOCKER_CLIENT_IFACE=%s\n' "$iface" >"$TLS_ENV.tmp"
  chmod 0644 "$TLS_ENV.tmp"; mv -f "$TLS_ENV.tmp" "$TLS_ENV"
  tmp="$(mktemp)"
  python3 "$here/daemon_config.py" --file /etc/docker/daemon.json --tls "$addr" >"$tmp"
  cp -p /etc/docker/daemon.json "/etc/docker/daemon.json.bak-$(date -u +%Y%m%dT%H%M%SZ)" 2>/dev/null || true
  install -m 0644 "$tmp" /etc/docker/daemon.json
  rm -f "$tmp"
  install -d -m 0755 "$(dirname "$DROPIN")"
  install -m 0644 "$here/units/docker-tls.conf" "$DROPIN"
  systemctl daemon-reload
  systemctl restart docker
  check
}

check() {
  local addr iface fail=0 f mode listen
  addr="$(box_addr)"; iface="$(client_iface)"
  for f in "$TLS_DIR/ca-key.pem" "$TLS_DIR/server-key.pem" "$CLIENT_DIR/key.pem" "$CLIENT_DIR/cert.pem" "$CLIENT_DIR/ca.pem"; do
    if [[ ! -f "$f" ]]; then echo "FAIL missing $f" >&2; fail=1; continue; fi
    mode="$(stat -c '%a %U' "$f")"
    [[ "$mode" == "600 root" ]] || { echo "FAIL $f is $mode, want 600 root" >&2; fail=1; }
  done
  listen="$(ss -ltnH '( sport = :2376 or sport = :2375 )' | awk '{print $4}' | sort -u)"
  [[ "$listen" == "$addr:$PORT" ]] \
    || { echo "FAIL dockerd TCP listeners are '${listen//$'\n'/ }', want only $addr:$PORT" >&2; fail=1; }
  if ufw status | grep -E "^$PORT/tcp .*ALLOW IN +Anywhere" >/dev/null \
     || ufw status | grep -E "$PORT.*ALLOW.*Anywhere" >/dev/null; then
    echo "FAIL ufw opens $PORT to Anywhere" >&2; fail=1
  fi
  [[ "$(ufw status | grep -c "$UFW_COMMENT")" == 1 ]] \
    || { echo "FAIL want exactly one ufw rule $UFW_COMMENT" >&2; fail=1; }
  if [[ -n "$iface" ]] && ! ufw status | grep "$UFW_COMMENT" | grep -q " on $iface "; then
    echo "FAIL the ufw rule $UFW_COMMENT is not bound to $iface" >&2; fail=1
  fi
  (( fail == 0 )) && echo "PASS docker TLS on $addr:$PORT, one source, key files 600"
  return "$fail"
}

case "${1:---print}" in
  --print) print_plan ;;
  --check) check ;;
  --apply) apply 0 ;;
  --rotate) apply 1 ;;
  *) echo "usage: $0 [--print|--check|--apply|--rotate]" >&2; exit 64 ;;
esac
